package dao;

import entity.ClassDataset;
import entity.FoldOutcome;
import entity.HoldoutOutcome;
import entity.Metrics;
import entity.ModelConfiguration;
import entity.Predictions;
import entity.Recipe;
import entity.RecipeResult;
import exception.PersistenceException;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.function.ToDoubleFunction;

/**
 * Scrive i risultati degli esperimenti di classificazione in CSV, una riga per esperimento e validazione.
 */
public final class ExperimentResultsDAO {

    public static final String HOLDOUT_RESULTS_FILE = "ml_holdout_results.csv";
    public static final String HOLDOUT_PREDICTIONS_FILE = "ml_holdout_predictions.csv";
    public static final String CV_RESULTS_FILE = "ml_cv_results.csv";

    private static final List<String> RECIPE_COLUMNS = List.of("Classifier", "FeatureSelection", "Balancing", "K");
    private static final List<String> REFERENCE_NAMES = List.of("OptimalNPofB10", "OptimalNPofB20",
            "SmallestFirstNPofB10", "SmallestFirstNPofB20");

    private ExperimentResultsDAO() {
    }

    // ---------------------------------------------------------------- holdout

    /** Una riga per esperimento con le metriche sul test, piu' le predizioni per classe. */
    public static void writeHoldout(HoldoutOutcome h, ClassDataset dataset, Path dir) throws PersistenceException {
        List<String> header = new ArrayList<>(List.of("TrainReleases", "TestReleases"));
        header.addAll(RECIPE_COLUMNS);
        header.addAll(List.of("BalancedTrainRows", "BalancedTrainBuggy", "NumFeatures", "Features", "TP", "FP", "TN",
                "FN"));
        header.addAll(Arrays.asList(Metrics.NAMES));
        header.addAll(REFERENCE_NAMES);
        CsvTable results = new CsvTable(header);
        CsvTable predictions = new CsvTable(concat(RECIPE_COLUMNS, List.of("Class", ClassDataset.RELEASE_ID,
                ClassDataset.SIZE, "Actual", "Predicted", "ProbabilityYes", "RiskDensity")));
        String train = h.split().trainReleases();
        String test = h.split().evaluationReleases();
        for (RecipeResult r : h.results()) {
            Metrics m = r.metrics();
            List<String> row = new ArrayList<>(List.of(train, test));
            row.addAll(recipe(r.recipe()));
            row.addAll(List.of(Integer.toString(r.trainRows()), Integer.toString(r.trainBuggy()),
                    Integer.toString(r.features().size()), String.join(";", r.features()), num(m.tp()), num(m.fp()),
                    num(m.tn()), num(m.fn())));
            for (double v : m.values()) {
                row.add(num(v));
            }
            row.addAll(List.of(num(m.optimalNPofB10()), num(m.optimalNPofB20()), num(m.smallestFirstNPofB10()),
                    num(m.smallestFirstNPofB20())));
            results.add(row);
            Predictions p = r.predictions();
            for (int i = 0; i < p.size(); i++) {
                predictions.add(concat(recipe(r.recipe()), List.of(dataset.className(p.rowId(i)),
                        Integer.toString(dataset.releaseId(p.rowId(i))), num(p.classSize(i)), yesNo(p.actual(i)),
                        yesNo(p.predicted(i)), Double.toString(p.probabilityYes(i)),
                        Double.toString(p.riskDensity(i)))));
            }
        }
        results.write(dir.resolve(HOLDOUT_RESULTS_FILE));
        predictions.write(dir.resolve(HOLDOUT_PREDICTIONS_FILE));
    }

    // ---------------------------------------------------------------- cross-validation

    /**
     * Una riga per esperimento: media (e deviazione standard) di ogni metrica sui fold di test, numero medio di
     * feature tenute e, per CFS, quante volte e' stata tenuta ogni feature.
     */
    public static void writeCrossValidation(List<FoldOutcome> folds, List<Recipe> recipes, Path dir)
            throws PersistenceException {
        crossValidationTable(folds, recipes).write(dir.resolve(CV_RESULTS_FILE));
    }

    static CsvTable crossValidationTable(List<FoldOutcome> folds, List<Recipe> recipes) {
        List<String> header = new ArrayList<>(RECIPE_COLUMNS);
        header.addAll(List.of("Folds", "NumFeatures_Mean", "FeatureFrequency"));
        for (String name : Metrics.NAMES) {
            header.addAll(List.of(name + "_Mean", name + "_Std"));
        }
        header.addAll(REFERENCE_NAMES);
        CsvTable t = new CsvTable(header);
        for (Recipe recipe : recipes) {
            List<RecipeResult> results = folds.stream().map(f -> f.result(recipe)).toList();
            List<String> row = new ArrayList<>(recipe(recipe));
            row.add(Integer.toString(results.size()));
            row.add(num(mean(results, r -> r.features().size())));
            row.add(featureFrequency(results));
            for (String name : Metrics.NAMES) {
                row.add(num(mean(results, r -> r.metrics().value(name))));
                row.add(num(std(results, r -> r.metrics().value(name))));
            }
            row.add(num(mean(results, r -> r.metrics().optimalNPofB10())));
            row.add(num(mean(results, r -> r.metrics().optimalNPofB20())));
            row.add(num(mean(results, r -> r.metrics().smallestFirstNPofB10())));
            row.add(num(mean(results, r -> r.metrics().smallestFirstNPofB20())));
            t.add(row);
        }
        return t;
    }

    /** "Feature:volte" in ordine di frequenza, es. "Size:100;CBO:98" (con tutte le feature, il loro numero). */
    private static String featureFrequency(List<RecipeResult> results) {
        Map<String, Integer> counts = new LinkedHashMap<>();
        results.forEach(r -> r.features().forEach(f -> counts.merge(f, 1, Integer::sum)));
        return String.join(";", counts.entrySet().stream()
                .sorted((a, b) -> b.getValue() - a.getValue())
                .map(e -> e.getKey() + ":" + e.getValue()).toList());
    }

    // ---------------------------------------------------------------- utilita'

    private static List<String> recipe(Recipe r) {
        ModelConfiguration c = r.configuration();
        return List.of(c.classifier().label(), c.featureSelection().name(), c.balancing().name(),
                c.classifier().hasK() ? Integer.toString(r.k()) : "-");
    }

    private static List<String> concat(List<String> a, List<String> b) {
        List<String> all = new ArrayList<>(a);
        all.addAll(b);
        return all;
    }

    private static String yesNo(boolean b) {
        return b ? ClassDataset.YES : ClassDataset.NO;
    }

    /** Numero con 6 decimali (interi senza decimali); NaN diventa "?", come i valori mancanti. */
    static String num(double v) {
        if (Double.isNaN(v)) {
            return CsvTable.MISSING;
        }
        if (Double.isInfinite(v)) {
            return v > 0 ? "Inf" : "-Inf";
        }
        if (v == Math.rint(v) && Math.abs(v) < 1e15) {
            return Long.toString((long) v);
        }
        return String.format(Locale.ROOT, "%.6f", v);
    }

    /** Media sui valori definiti (una Precision senza predizioni buggy e' NaN e non conta). */
    static double mean(List<RecipeResult> results, ToDoubleFunction<RecipeResult> value) {
        return results.stream().mapToDouble(value).filter(x -> !Double.isNaN(x)).average().orElse(Double.NaN);
    }

    static double std(List<RecipeResult> results, ToDoubleFunction<RecipeResult> value) {
        double[] x = results.stream().mapToDouble(value).filter(d -> !Double.isNaN(d)).toArray();
        if (x.length < 2) {
            return Double.NaN;
        }
        double m = Arrays.stream(x).average().orElseThrow();
        return Math.sqrt(Arrays.stream(x).map(d -> (d - m) * (d - m)).sum() / (x.length - 1));
    }
}