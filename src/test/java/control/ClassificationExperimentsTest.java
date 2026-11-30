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
import entity.Metrics;
import entity.ModelConfiguration;
import entity.Recipe;
import entity.RecipeResult;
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

    private static final ExperimentSettings SETTINGS = new ExperimentSettings(2, 3, 0.8, List.of(1, 3), 1, 2);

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
    void holdoutTrainsOnOldReleasesAndMeasuresEveryExperimentOnTheNewOnes() throws Exception {
        ClassDataset d = dataset();
        HoldoutOutcome h = new HoldoutExperiment(d, SETTINGS).run();
        assertEquals(4, h.split().lastTrainRelease());        // 480/600 = 80%
        assertEquals(EXPERIMENTS, h.results().size());
        int size = d.instances().attribute(ClassDataset.SIZE).index();
        for (RecipeResult r : h.results()) {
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
        h.results().stream().filter(r -> r.recipe().configuration().featureSelection() == FeatureSelectionType.CFS
                && r.recipe().configuration().balancing() == BalancingType.NONE).forEach(r -> cfs.add(r.features()));
        assertEquals(1, cfs.size());

        Path dir = Files.createTempDirectory("ml-holdout");
        ExperimentResultsDAO.writeHoldout(h, d, dir);
        assertEquals(EXPERIMENTS, CsvTable.read(dir.resolve(ExperimentResultsDAO.HOLDOUT_RESULTS_FILE)).rows().size());
        assertEquals(EXPERIMENTS * 120,
                CsvTable.read(dir.resolve(ExperimentResultsDAO.HOLDOUT_PREDICTIONS_FILE)).rows().size());
    }

    @Test
    void crossValidationIsDeterministicAndGivesOneRowPerExperiment() throws Exception {
        ClassDataset d = dataset();
        List<FoldOutcome> folds = new CrossValidationExperiment(d, SETTINGS).run();
        assertEquals(6, folds.size());
        for (FoldOutcome f : folds) {
            assertEquals(600, f.trainRows() + f.testRows());
            assertEquals(EXPERIMENTS, f.results().size());
        }
        // stessa esecuzione con un solo thread: stessi risultati (non dipendono dal parallelismo)
        ExperimentSettings single = new ExperimentSettings(2, 3, 0.8, List.of(1, 3), 1, 1);
        List<FoldOutcome> again = new CrossValidationExperiment(d, single).run();
        List<Recipe> recipes = Recipe.all(SETTINGS.kValues());
        for (int i = 0; i < folds.size(); i++) {
            for (Recipe recipe : recipes) {
                assertEquals(folds.get(i).result(recipe).metrics(), again.get(i).result(recipe).metrics());
            }
        }

        Path dir = Files.createTempDirectory("ml-cv");
        ExperimentResultsDAO.writeCrossValidation(folds, recipes, dir);
        CsvTable t = CsvTable.read(dir.resolve(ExperimentResultsDAO.CV_RESULTS_FILE));
        assertEquals(EXPERIMENTS, t.rows().size());
        // la colonna Kappa_Mean e' la media dei valori sui fold
        Recipe first = recipes.getFirst();
        double expected = folds.stream().mapToDouble(f -> f.result(first).metrics().kappa()).average().orElseThrow();
        assertEquals(expected, Double.parseDouble(t.rows().getFirst().get(t.column("Kappa_Mean"))), 1e-6);
        assertEquals("6", t.rows().getFirst().get(t.column("Folds")));
        assertEquals(Metrics.NAMES.length * 2 + 4 + 7, t.header().size());
    }
}