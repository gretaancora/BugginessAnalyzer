package control;

import config.ExperimentSettings;
import dao.CsvTable;
import dao.ExperimentResultsDAO;
import dao.WekaDatasetDAO;
import entity.BalancingType;
import entity.ClassDataset;
import entity.ClassifierType;
import entity.FeatureSelectionType;
import entity.FoldOutcome;
import entity.HoldoutOutcome;
import entity.ModelConfiguration;
import entity.Recipe;
import entity.RecipeResult;
import entity.Selection;
import org.junit.jupiter.api.Test;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** Prova completa dei due esperimenti su un dataset sintetico piccolo (CV ridotta a 2x3, k in {1, 3}). */
class ClassificationExperimentsTest {

    private static final ExperimentSettings SETTINGS = new ExperimentSettings(2, 3, 0.8, 0.2, List.of(1, 3), 1, 2);

    /** 6 esperimenti per RandomForest e NaiveBayes, 6 x 2 per IBk. */
    private static final int EXPERIMENTS = 6 + 6 + 12;

    private static ClassDataset dataset() throws Exception {
        return WekaDatasetDAO.fromTable(SyntheticDataset.table(5, 120, 7), "test");
    }

    @Test
    void everyIbkValueOfKIsASeparateExperiment() {
        List<Recipe> all = Recipe.all(List.of(1, 3, 5));
        assertEquals(6 + 6 + 18, all.size());
        assertEquals(60, Recipe.all(List.of(1, 3, 5, 7, 9, 11, 13, 15)).size());
        assertEquals(new Recipe(new ModelConfiguration(ClassifierType.IBK, FeatureSelectionType.NONE,
                BalancingType.NONE), 1), all.get(12));
    }

    @Test
    void holdoutChoosesOnTheValidationReleasesAndMeasuresTheChoiceOnTheTest() throws Exception {
        ClassDataset d = dataset();
        HoldoutOutcome h = new HoldoutExperiment(d, SETTINGS).run();
        assertEquals(4, h.split().lastTrainRelease());           // 480/600 = 80%
        assertEquals(3, h.validationSplit().lastTrainRelease()); // dentro il training: 360/480 = 75%
        assertEquals(4, h.validationSplit().lastRelease());      // il validation non tocca il test
        assertEquals(EXPERIMENTS, h.selection().validationResults().size());
        assertChosenOncePerClassifier(h.selection());
        assertEquals(EXPERIMENTS, h.testResults().size());       // sul test tutte, per la robustezza
        for (RecipeResult r : h.testResults()) {                 // predizioni solo per le ricette scelte
            assertEquals(h.selection().isChosen(r.recipe()), r.predictions() != null);
        }
        int size = d.instances().attribute(ClassDataset.SIZE).index();
        for (ClassifierType c : ClassifierType.values()) {
            RecipeResult r = h.chosenResult(c);
            assertEquals(h.selection().chosen(c), r.recipe());
            assertEquals(120, r.predictions().size());                // solo la release 5
            for (int i = 0; i < r.predictions().size(); i++) {
                assertEquals(5, d.releaseId(r.predictions().rowId(i)));
                assertEquals(d.instances().instance(r.predictions().rowId(i)).value(size),
                        r.predictions().classSize(i), 0);           // NPofBX usa Size originale
            }
            if (r.recipe().configuration().balancing() != BalancingType.NONE) {
                assertEquals(r.trainRows(), 2 * r.trainBuggy(), 2.0); // training bilanciato 1:1
            }
            assertTrue(r.metrics().npofb20() >= r.metrics().npofb10());
            assertTrue(r.metrics().npofb20() <= r.metrics().optimalNPofB20() + 1e-12);
        }
        // CFS non dipende dal classificatore ne' da k: stesse feature per tutti a parita' di balancing
        Set<List<String>> cfs = new HashSet<>();
        h.selection().validationResults().stream()
                .filter(r -> r.recipe().configuration().featureSelection() == FeatureSelectionType.CFS
                        && r.recipe().configuration().balancing() == BalancingType.NONE)
                .forEach(r -> cfs.add(r.features()));
        assertEquals(1, cfs.size());

        Path dir = Files.createTempDirectory("ml-holdout");
        ExperimentResultsDAO.writeHoldout(h, d, dir);
        CsvTable validation = CsvTable.read(dir.resolve(ExperimentResultsDAO.HOLDOUT_VALIDATION_FILE));
        assertEquals(EXPERIMENTS, validation.rows().size());
        assertEquals("1-3", validation.rows().getFirst().get(validation.column("TrainReleases")));
        assertEquals("4-4", validation.rows().getFirst().get(validation.column("ValidationReleases")));
        assertEquals(3, validation.rows().stream()
                .filter(r -> r.get(validation.column("Chosen")).equals("yes")).count());
        CsvTable test = CsvTable.read(dir.resolve(ExperimentResultsDAO.HOLDOUT_TEST_FILE));
        assertEquals(EXPERIMENTS, test.rows().size());
        assertEquals(3, test.rows().stream().filter(r -> r.get(test.column("Chosen")).equals("yes")).count());
        assertEquals("5-5", test.rows().getFirst().get(test.column("TestReleases")));
        assertEquals(3 * 120, CsvTable.read(dir.resolve(ExperimentResultsDAO.HOLDOUT_PREDICTIONS_FILE)).rows().size());
    }

    @Test
    void crossValidationIsDeterministicAndMeasuresTheChoiceOnTheTest() throws Exception {
        ClassDataset d = dataset();
        List<FoldOutcome> folds = new CrossValidationExperiment(d, SETTINGS).run();
        assertEquals(6, folds.size());
        for (FoldOutcome f : folds) {
            assertEquals(600, f.trainRows() + f.testRows());
            assertEquals(EXPERIMENTS, f.selection().validationResults().size());
            assertEquals(EXPERIMENTS, f.testResults().size());
            assertChosenOncePerClassifier(f.selection());
            for (ClassifierType c : ClassifierType.values()) {
                assertEquals(f.selection().chosen(c), f.chosenResult(c).recipe());
            }
        }
        // stessa esecuzione con un solo thread: stessi risultati (non dipendono dal parallelismo)
        ExperimentSettings single = new ExperimentSettings(2, 3, 0.8, 0.2, List.of(1, 3), 1, 1);
        List<FoldOutcome> again = new CrossValidationExperiment(d, single).run();
        List<Recipe> recipes = Recipe.all(SETTINGS.kValues());
        for (int i = 0; i < folds.size(); i++) {
            for (Recipe recipe : recipes) {
                assertEquals(folds.get(i).validationResult(recipe).metrics(),
                        again.get(i).validationResult(recipe).metrics());
            }
            assertEquals(folds.get(i).selection().chosen(), again.get(i).selection().chosen());
            for (ClassifierType c : ClassifierType.values()) {
                assertEquals(folds.get(i).chosenResult(c).metrics(), again.get(i).chosenResult(c).metrics());
            }
        }

        Path dir = Files.createTempDirectory("ml-cv");
        ExperimentResultsDAO.writeCrossValidation(folds, recipes, dir);
        CsvTable t = CsvTable.read(dir.resolve(ExperimentResultsDAO.CV_VALIDATION_FILE));
        assertEquals(6 * EXPERIMENTS, t.rows().size());                      // una riga per fold e ricetta
        assertEquals(folds.getFirst().validationResult(recipes.getFirst()).metrics().kappa(),
                Double.parseDouble(t.rows().getFirst().get(t.column("Kappa"))), 1e-6);
        // ogni fold sceglie una ricetta per classificatore
        assertEquals(6 * ClassifierType.values().length,
                t.rows().stream().filter(r -> r.get(t.column("Chosen")).equals("yes")).count());
        CsvTable test = CsvTable.read(dir.resolve(ExperimentResultsDAO.CV_TEST_FILE));
        assertEquals(6 * EXPERIMENTS, test.rows().size());
        assertEquals(folds.getFirst().testResult(recipes.getFirst()).metrics().kappa(),
                Double.parseDouble(test.rows().getFirst().get(test.column("Kappa"))), 1e-6);
        // la colonna Chosen e' la stessa nei due file: la scelta viene dal validation
        for (int i = 0; i < t.rows().size(); i++) {
            assertEquals(t.rows().get(i).get(t.column("Chosen")), test.rows().get(i).get(test.column("Chosen")));
        }
    }

    private static void assertChosenOncePerClassifier(Selection selection) {
        for (ClassifierType c : ClassifierType.values()) {
            Recipe chosen = selection.chosen(c);
            assertEquals(c, chosen.classifier());
            assertTrue(selection.isChosen(chosen));
        }
        assertEquals(3, Recipe.all(SETTINGS.kValues()).stream().filter(selection::isChosen).count());
    }
}