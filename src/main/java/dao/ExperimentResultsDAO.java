package dao;

import entity.ClassDataset;
import entity.ClassifierType;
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
import java.util.List;
import java.util.Locale;
import java.util.function.BiFunction;

/**
 * Scrive i risultati degli esperimenti di classificazione in CSV: per ogni validazione, i risultati di tutte le
 * ricette sul validation (da cui viene la scelta) e sul test, con la colonna Chosen che segna le ricette scelte.
 * Sul test contano le ricette scelte; i valori delle altre servono solo a verificare quanto la scelta e' robusta.
 */
public final class ExperimentResultsDAO {

    public static final String HOLDOUT_VALIDATION_FILE = "ml_holdout_validation.csv";
    public static final String HOLDOUT_TEST_FILE = "ml_holdout_test.csv";
    public static final String HOLDOUT_PREDICTIONS_FILE = "ml_holdout_predictions.csv";
    public static final String CV_VALIDATION_FILE = "ml_cv_validation.csv";
    public static final String CV_TEST_FILE = "ml_cv_test.csv";

    private static final List<String> RECIPE_COLUMNS = List.of("Classifier", "FeatureSelection", "Balancing", "K");
    private static final List<String> REFERENCE_NAMES = List.of("OptimalNPofB10", "OptimalNPofB20",
            "SmallestFirstNPofB10", "SmallestFirstNPofB20");
    /** Colonne di un risultato: training bilanciato, feature, matrice di confusione, metriche e riferimenti. */
    private static final List<String> RESULT_COLUMNS = resultHeader();

    private ExperimentResultsDAO() {
    }

    // ---------------------------------------------------------------- holdout

    /**
     * Tre file: una riga per ricetta con le metriche sul validation e una con le metriche sul test (Chosen = yes per
     * la ricetta scelta per il classificatore sul validation), piu' le predizioni per classe delle ricette scelte
     * sul test.
     */
    public static void writeHoldout(HoldoutOutcome h, ClassDataset dataset, Path dir) throws PersistenceException {
        CsvTable validation = new CsvTable(concat(concat(List.of("TrainReleases", "ValidationReleases"),
                RECIPE_COLUMNS), concat(List.of("Chosen"), RESULT_COLUMNS)));
        for (RecipeResult r : h.selection().validationResults()) {
            validation.add(concat(concat(List.of(h.validationSplit().trainReleases(),
                            h.validationSplit().evaluationReleases()), recipe(r.recipe())),
                    concat(List.of(yesNo(h.selection().isChosen(r.recipe()))), result(r))));
        }
        CsvTable test = new CsvTable(concat(concat(List.of("TrainReleases", "TestReleases"), RECIPE_COLUMNS),
                concat(List.of("Chosen"), RESULT_COLUMNS)));
        for (RecipeResult r : h.testResults()) {
            test.add(concat(concat(List.of(h.split().trainReleases(), h.split().evaluationReleases()),
                    recipe(r.recipe())), concat(List.of(yesNo(h.selection().isChosen(r.recipe()))), result(r))));
        }
        CsvTable predictions = new CsvTable(concat(RECIPE_COLUMNS, List.of("Class", ClassDataset.RELEASE_ID,
                ClassDataset.SIZE, "Actual", "Predicted", "ProbabilityYes", "RiskDensity")));
        for (ClassifierType c : ClassifierType.values()) {
            RecipeResult r = h.chosenResult(c);
            Predictions p = r.predictions();
            for (int i = 0; i < p.size(); i++) {
                predictions.add(concat(recipe(r.recipe()), List.of(dataset.className(p.rowId(i)),
                        Integer.toString(dataset.releaseId(p.rowId(i))), num(p.classSize(i)), yesNo(p.actual(i)),
                        yesNo(p.predicted(i)), Double.toString(p.probabilityYes(i)),
                        Double.toString(p.riskDensity(i)))));
            }
        }
        validation.write(dir.resolve(HOLDOUT_VALIDATION_FILE));
        test.write(dir.resolve(HOLDOUT_TEST_FILE));
        predictions.write(dir.resolve(HOLDOUT_PREDICTIONS_FILE));
    }

    // ---------------------------------------------------------------- cross-validation

    /**
     * Due file, una riga per fold e ricetta: il risultato sulla validation interna del fold e quello sul fold di
     * test (Chosen = yes per la ricetta scelta per il classificatore sulla validation di quel fold).
     */
    public static void writeCrossValidation(List<FoldOutcome> folds, List<Recipe> recipes, Path dir)
            throws PersistenceException {
        foldTable(folds, recipes, FoldOutcome::validationResult).write(dir.resolve(CV_VALIDATION_FILE));
        foldTable(folds, recipes, FoldOutcome::testResult).write(dir.resolve(CV_TEST_FILE));
    }

    static CsvTable foldTable(List<FoldOutcome> folds, List<Recipe> recipes,
                              BiFunction<FoldOutcome, Recipe, RecipeResult> result) {
        CsvTable t = new CsvTable(concat(concat(List.of("Repetition", "Fold"), RECIPE_COLUMNS),
                concat(List.of("Chosen"), RESULT_COLUMNS)));
        for (FoldOutcome f : folds) {
            for (Recipe recipe : recipes) {
                t.add(concat(concat(foldColumns(f), recipe(recipe)),
                        concat(List.of(yesNo(f.selection().isChosen(recipe))), result(result.apply(f, recipe)))));
            }
        }
        return t;
    }

    private static List<String> foldColumns(FoldOutcome f) {
        return List.of(Integer.toString(f.repetition() + 1), Integer.toString(f.fold() + 1));
    }

    // ---------------------------------------------------------------- utilita'

    private static List<String> resultHeader() {
        List<String> header = new ArrayList<>(List.of("BalancedTrainRows", "BalancedTrainBuggy", "NumFeatures",
                "Features", "TP", "FP", "TN", "FN"));
        header.addAll(Arrays.asList(Metrics.NAMES));
        header.addAll(REFERENCE_NAMES);
        return List.copyOf(header);
    }

    private static List<String> result(RecipeResult r) {
        Metrics m = r.metrics();
        List<String> row = new ArrayList<>(List.of(Integer.toString(r.trainRows()), Integer.toString(r.trainBuggy()),
                Integer.toString(r.features().size()), String.join(";", r.features()), num(m.tp()), num(m.fp()),
                num(m.tn()), num(m.fn())));
        for (double v : m.values()) {
            row.add(num(v));
        }
        row.addAll(List.of(num(m.optimalNPofB10()), num(m.optimalNPofB20()), num(m.smallestFirstNPofB10()),
                num(m.smallestFirstNPofB20())));
        return row;
    }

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
}