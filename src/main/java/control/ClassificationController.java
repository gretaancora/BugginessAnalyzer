package control;

import config.AppConfig;
import config.ExperimentSettings;
import dao.ExperimentResultsDAO;
import dao.WekaDatasetDAO;
import entity.ClassDataset;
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
 * 10x10 cross-validation. Ogni esperimento (configurazione e, per IBk, valore di k) si addestra sul training e si
 * valuta sul test; il risultato e' una riga per esperimento e validazione. L'holdout viene eseguito e scritto per
 * primo (e' veloce).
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
        sb.append(String.format(Locale.ROOT, "Configurazioni: %d; k di IBk: %s; esperimenti: %d; CV %dx%d; thread: %d; "
                        + "validazioni: %s", ModelConfiguration.all().size(), s.kValues(),
                Recipe.all(s.kValues()).size(), s.repetitions(), s.folds(), s.threads(),
                (s.runHoldout() ? "holdout " : "") + (s.runCrossValidation() ? "cv" : "")));
        return sb.toString();
    }

    static String holdoutReport(HoldoutOutcome h, double seconds) {
        ReleaseSplit s = h.split();
        StringBuilder sb = new StringBuilder();
        sb.append(String.format(Locale.ROOT, "=== Ordered holdout (%.0f s) ===%n", seconds));
        sb.append(String.format(Locale.ROOT, "Training release %s (%d righe, %d buggy), test release %s (%d righe, "
                        + "%d buggy), training = %.1f%%%n", s.trainReleases(), s.trainRows(), s.trainBuggy(),
                s.evaluationReleases(), s.evaluationRows(), s.evaluationBuggy(), 100 * s.trainFraction()));
        sb.append(String.format(Locale.ROOT, "  %-38s %7s %7s %7s %7s %7s %8s %8s%n", "Esperimento", "Kappa", "AUC",
                "Prec", "Recall", "Acc", "NPofB10", "NPofB20"));
        for (RecipeResult r : h.results()) {
            Metrics m = r.metrics();
            sb.append(String.format(Locale.ROOT, "  %-38s %7.3f %7.3f %7.3f %7.3f %7.3f %8.3f %8.3f%n",
                    r.recipe().label(), m.kappa(), m.auc(), m.precision(), m.recall(), m.accuracy(), m.npofb10(),
                    m.npofb20()));
        }
        Metrics any = h.results().getFirst().metrics();
        sb.append(String.format(Locale.ROOT, "  Riferimenti NPofB10/NPofB20: ottimo %.3f/%.3f, prima le piu' piccole "
                        + "%.3f/%.3f%n", any.optimalNPofB10(), any.optimalNPofB20(), any.smallestFirstNPofB10(),
                any.smallestFirstNPofB20()));
        return sb.toString();
    }

    static String cvReport(List<FoldOutcome> folds, List<Recipe> recipes, double seconds) {
        StringBuilder sb = new StringBuilder();
        sb.append(String.format(Locale.ROOT, "=== 10x10 cross-validation (%d fold, %.0f s): media sui fold ===%n",
                folds.size(), seconds));
        sb.append(String.format(Locale.ROOT, "  %-38s %16s  %16s  %16s%n", "Esperimento", "Kappa", "AUC",
                "NPofB20"));
        for (Recipe recipe : recipes) {
            List<RecipeResult> rs = folds.stream().map(f -> f.result(recipe)).toList();
            sb.append(String.format(Locale.ROOT, "  %-38s %6.3f +/- %.3f  %6.3f +/- %.3f  %6.3f +/- %.3f%n",
                    recipe.label(), mean(rs, "Kappa"), std(rs, "Kappa"), mean(rs, "AUC"), std(rs, "AUC"),
                    mean(rs, "NPofB20"), std(rs, "NPofB20")));
        }
        List<RecipeResult> first = folds.stream().map(f -> f.results().getFirst()).toList();
        sb.append(String.format(Locale.ROOT, "  Riferimenti NPofB10/NPofB20 (media): ottimo %.3f/%.3f, prima le piu' "
                        + "piccole %.3f/%.3f%n",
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