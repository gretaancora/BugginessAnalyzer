package control;

import config.AppConfig;
import config.ExperimentSettings;
import dao.ExperimentResultsDAO;
import dao.WekaDatasetDAO;
import entity.ClassDataset;
import entity.ClassifierType;
import entity.FoldOutcome;
import entity.HoldoutOutcome;
import entity.Metrics;
import entity.ModelConfiguration;
import entity.Recipe;
import entity.RecipeResult;
import entity.ReleaseSplit;
import exception.ClassificationException;
import exception.ConfigException;
import exception.PersistenceException;
import weka.core.Instance;

import java.nio.file.Path;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import java.util.logging.Logger;

/**
 * Passo 5 (Milestone 2): confronto di RandomForest, NaiveBayes e IBk sul dataset finale, con e senza feature
 * selection (CFS) e balancing (undersampling, SMOTE), validati con ordered holdout 80-20 per release e con
 * 10x10 cross-validation. In ogni validazione tutte le ricette (feature selection, balancing e, per IBk, k) si
 * valutano su un validation set ricavato dal training e per ogni classificatore si sceglie la migliore; poi le
 * ricette si riaddestrano sul training e si valutano sul test. Contano le ricette scelte: i valori sul test delle
 * altre servono solo a verificare quanto la scelta e' robusta. Non si sceglie un campione tra i classificatori. L'holdout viene eseguito e scritto per primo (e' piu' veloce).
 */
public final class ClassificationController {

    public static final String ARFF_SUFFIX = "_dataset.arff";

    private static final Logger LOG = Logger.getLogger(ClassificationController.class.getName());

    private final AppConfig config;

    public ClassificationController(AppConfig config) {
        this.config = config;
    }

    public void run() throws ConfigException, PersistenceException, ClassificationException {
        ExperimentSettings settings = config.experimentSettings().validate();
        Path out = config.outputDir();
        Path csv = out.resolve(new LabelingController(config).datasetFileName());
        ClassDataset dataset = WekaDatasetDAO.read(csv);
        WekaDatasetDAO.writeArff(dataset, out.resolve(config.projectName() + ARFF_SUFFIX));
        LOG.info(describe(dataset, settings));
        List<Recipe> recipes = Recipe.all(settings.kValues());

        // 1. ordered holdout
        if (settings.runHoldout()) {
            long start = System.nanoTime();
            HoldoutOutcome holdout = new HoldoutExperiment(dataset, settings).run();
            ExperimentResultsDAO.writeHoldout(holdout, dataset, out);
            LOG.info(holdoutReport(holdout, seconds(start)));
        }

        // 2. 10x10 cross-validation
        if (settings.runCrossValidation()) {
            long start = System.nanoTime();
            List<FoldOutcome> folds = new CrossValidationExperiment(dataset, settings).run();
            ExperimentResultsDAO.writeCrossValidation(folds, recipes, out);
            LOG.info(cvReport(folds, recipes, seconds(start)));
        }
        LOG.info(() -> "Risultati scritti in " + out.toAbsolutePath() + " (file ml_*.csv)");
    }

    private static double seconds(long start) {
        return (System.nanoTime() - start) / 1e9;
    }

    // ---------------------------------------------------------------- riepiloghi

    static String describe(ClassDataset d, ExperimentSettings s) {
        int yes = d.instances().classAttribute().indexOfValue(ClassDataset.YES);
        int buggy = 0;
        int withMissing = 0;
        int buggyWithMissing = 0;
        int zeroSize = 0;
        weka.core.Attribute sizeAttribute = d.instances().attribute(ClassDataset.SIZE);
        int sizeIndex = sizeAttribute == null ? -1 : sizeAttribute.index();
        for (Instance inst : d.instances()) {
            zeroSize += sizeIndex >= 0 && inst.value(sizeIndex) == 0 ? 1 : 0;
            boolean b = (int) inst.classValue() == yes;
            boolean missing = inst.hasMissingValue();
            buggy += b ? 1 : 0;
            withMissing += missing ? 1 : 0;
            buggyWithMissing += b && missing ? 1 : 0;
        }
        StringBuilder sb = new StringBuilder();
        sb.append(String.format(Locale.ROOT, "Dataset: %d righe, %d buggy (%.1f%%), %d feature: %s%n", d.size(), buggy,
                100.0 * buggy / d.size(), d.featureNames().size(), d.featureNames()));
        sb.append(String.format(Locale.ROOT, "Righe con valori mancanti: %d (buggy: %d; per SMOTE le loro distanze "
                + "non sono definite)%n", withMissing, buggyWithMissing));
        sb.append(String.format(Locale.ROOT, "Classi con Size = 0: %d (per NPofBX la densita' usa Size = 1)%n",
                zeroSize));
        sb.append(String.format(Locale.ROOT, "Configurazioni: %d; k di IBk: %s; esperimenti: %d; CV %dx%d; validation "
                        + "%.0f%% del training; thread: %d; validazioni: %s", ModelConfiguration.all().size(),
                s.kValues(), Recipe.all(s.kValues()).size(), s.repetitions(), s.folds(), 100 * s.validationFraction(),
                s.threads(),
                (s.runHoldout() ? "holdout " : "") + (s.runCrossValidation() ? "cv" : "")));
        return sb.toString();
    }

    static String holdoutReport(HoldoutOutcome h, double seconds) {
        ReleaseSplit s = h.split();
        ReleaseSplit v = h.validationSplit();
        StringBuilder sb = new StringBuilder();
        sb.append(String.format(Locale.ROOT, "=== Ordered holdout (%.0f s) ===%n", seconds));
        sb.append(String.format(Locale.ROOT, "Scelta: training release %s (%d righe), validation release %s (%d righe, "
                        + "%d buggy)%n", v.trainReleases(), v.trainRows(), v.evaluationReleases(), v.evaluationRows(),
                v.evaluationBuggy()));
        sb.append(String.format(Locale.ROOT, "Test: training release %s (%d righe, %d buggy), test release %s (%d righe, "
                        + "%d buggy), training = %.1f%%%n", s.trainReleases(), s.trainRows(), s.trainBuggy(),
                s.evaluationReleases(), s.evaluationRows(), s.evaluationBuggy(), 100 * s.trainFraction()));
        sb.append(String.format(Locale.ROOT, "Tutte le ricette sul validation (* = scelta):%n"));
        appendHeader(sb);
        for (RecipeResult r : h.selection().validationResults()) {
            appendRow(sb, (h.selection().isChosen(r.recipe()) ? "* " : "  ") + r.recipe().label(), r.metrics());
        }
        sb.append(String.format(Locale.ROOT, "Ricette scelte sul test:%n"));
        appendHeader(sb);
        for (ClassifierType c : ClassifierType.values()) {
            RecipeResult r = h.chosenResult(c);
            appendRow(sb, "  " + r.recipe().label(), r.metrics());
        }
        sb.append(String.format(Locale.ROOT, "Tutte le ricette sul test, solo per la robustezza della scelta (* = "
                + "scelta):%n"));
        appendHeader(sb);
        for (RecipeResult r : h.testResults()) {
            appendRow(sb, (h.selection().isChosen(r.recipe()) ? "* " : "  ") + r.recipe().label(), r.metrics());
        }
        Metrics any = h.chosenResult(ClassifierType.values()[0]).metrics();
        sb.append(String.format(Locale.ROOT, "  Riferimenti NPofB10/NPofB20 sul test: ottimo %.3f/%.3f, prima le piu' "
                        + "piccole %.3f/%.3f%n", any.optimalNPofB10(), any.optimalNPofB20(), any.smallestFirstNPofB10(),
                any.smallestFirstNPofB20()));
        return sb.toString();
    }

    private static void appendHeader(StringBuilder sb) {
        sb.append(String.format(Locale.ROOT, "  %-40s %7s %7s %7s %7s %7s %8s %8s%n", "Ricetta", "Kappa", "AUC",
                "Prec", "Recall", "Acc", "NPofB10", "NPofB20"));
    }

    private static void appendRow(StringBuilder sb, String label, Metrics m) {
        sb.append(String.format(Locale.ROOT, "  %-40s %7.3f %7.3f %7.3f %7.3f %7.3f %8.3f %8.3f%n", label, m.kappa(),
                m.auc(), m.precision(), m.recall(), m.accuracy(), m.npofb10(), m.npofb20()));
    }

    static String cvReport(List<FoldOutcome> folds, List<Recipe> recipes, double seconds) {
        StringBuilder sb = new StringBuilder();
        sb.append(String.format(Locale.ROOT, "=== 10x10 cross-validation (%d fold, %.0f s) ===%n", folds.size(),
                seconds));
        sb.append(String.format(Locale.ROOT, "Tutte le ricette sulle validation interne (media +/- dev. std sui fold; "
                + "tra parentesi i fold in cui e' scelta):%n"));
        sb.append(String.format(Locale.ROOT, "  %-44s %16s  %16s  %16s%n", "Ricetta", "Kappa", "AUC", "NPofB20"));
        for (Recipe recipe : recipes) {
            List<RecipeResult> rs = folds.stream().map(f -> f.validationResult(recipe)).toList();
            long chosen = folds.stream().filter(f -> f.selection().isChosen(recipe)).count();
            sb.append(String.format(Locale.ROOT, "  %-44s %6.3f +/- %.3f  %6.3f +/- %.3f  %6.3f +/- %.3f%n",
                    recipe.label() + (chosen > 0 ? " (" + chosen + ")" : ""), mean(rs, "Kappa"), std(rs, "Kappa"),
                    mean(rs, "AUC"), std(rs, "AUC"), mean(rs, "NPofB20"), std(rs, "NPofB20")));
        }
        sb.append(String.format(Locale.ROOT, "Tutte le ricette sui fold di test, solo per la robustezza della scelta "
                + "(media +/- dev. std sui fold):%n"));
        for (Recipe recipe : recipes) {
            List<RecipeResult> rs = folds.stream().map(f -> f.testResult(recipe)).toList();
            sb.append(String.format(Locale.ROOT, "  %-44s %6.3f +/- %.3f  %6.3f +/- %.3f  %6.3f +/- %.3f%n",
                    recipe.label(), mean(rs, "Kappa"), std(rs, "Kappa"), mean(rs, "AUC"), std(rs, "AUC"),
                    mean(rs, "NPofB20"), std(rs, "NPofB20")));
        }
        sb.append(String.format(Locale.ROOT, "Ricette scelte sul fold di test (media +/- dev. std sui fold):%n"));
        for (ClassifierType c : ClassifierType.values()) {
            List<RecipeResult> rs = folds.stream().map(f -> f.chosenResult(c)).toList();
            sb.append(String.format(Locale.ROOT, "  %-44s %6.3f +/- %.3f  %6.3f +/- %.3f  %6.3f +/- %.3f%n",
                    c.label(), mean(rs, "Kappa"), std(rs, "Kappa"), mean(rs, "AUC"), std(rs, "AUC"),
                    mean(rs, "NPofB20"), std(rs, "NPofB20")));
        }
        List<RecipeResult> first = folds.stream().map(f -> f.chosenResult(ClassifierType.values()[0])).toList();
        sb.append(String.format(Locale.ROOT, "  Riferimenti NPofB10/NPofB20 sul test (media): ottimo %.3f/%.3f, prima "
                        + "le piu' piccole %.3f/%.3f%n",
                first.stream().mapToDouble(r -> r.metrics().optimalNPofB10()).average().orElse(Double.NaN),
                first.stream().mapToDouble(r -> r.metrics().optimalNPofB20()).average().orElse(Double.NaN),
                first.stream().mapToDouble(r -> r.metrics().smallestFirstNPofB10()).average().orElse(Double.NaN),
                first.stream().mapToDouble(r -> r.metrics().smallestFirstNPofB20()).average().orElse(Double.NaN)));
        return sb.toString();
    }

    private static double mean(List<RecipeResult> rs, String metric) {
        return Arrays.stream(values(rs, metric)).average().orElse(Double.NaN);
    }

    private static double std(List<RecipeResult> rs, String metric) {
        double[] x = values(rs, metric);
        if (x.length < 2) {
            return Double.NaN;
        }
        double m = Arrays.stream(x).average().orElseThrow();
        return Math.sqrt(Arrays.stream(x).map(d -> (d - m) * (d - m)).sum() / (x.length - 1));
    }

    private static double[] values(List<RecipeResult> rs, String metric) {
        return rs.stream().mapToDouble(r -> r.metrics().value(metric)).filter(x -> !Double.isNaN(x)).toArray();
    }
}