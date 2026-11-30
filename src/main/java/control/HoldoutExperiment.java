package control;

import config.ExperimentSettings;
import entity.ClassDataset;
import entity.HoldoutOutcome;
import entity.Recipe;
import entity.RecipeResult;
import entity.ReleaseSplit;
import entity.Selection;
import exception.ClassificationException;
import weka.core.Instances;

import java.util.ArrayList;
import java.util.List;
import java.util.SortedMap;
import java.util.TreeMap;

/**
 * Ordered holdout 80-20 per release, in due fasi.
 * <ol>
 *   <li>Scelta: dentro il training si ripete il taglio per release (circa 80-20); ogni ricetta si addestra sulle
 *   release piu' vecchie e si valuta sulle successive (validation set); per ogni classificatore si sceglie la
 *   ricetta migliore ({@link RecipeSelector}).</li>
 *   <li>Test: le ricette si riaddestrano sull'intero training (feature selection e balancing ricalcolati) e si
 *   valutano una sola volta sulle release di test. Contano le ricette scelte; i risultati delle altre servono solo a
 *   verificare quanto la scelta e' robusta e non entrano nella scelta, che e' gia' fatta.</li>
 * </ol>
 */
public final class HoldoutExperiment {

    private final ClassDataset dataset;
    private final ExperimentSettings settings;

    public HoldoutExperiment(ClassDataset dataset, ExperimentSettings settings) {
        this.dataset = dataset;
        this.settings = settings;
    }

    /** Taglio training/test. */
    public ReleaseSplit split() {
        return ReleaseSplit.closestTo(dataset.countsPerRelease(), settings.holdoutTrainFraction());
    }

    /** Taglio training/validation dentro il training del taglio {@code test}. */
    public ReleaseSplit validationSplit(ReleaseSplit test) {
        SortedMap<Integer, int[]> trainCounts = new TreeMap<>(dataset.countsPerRelease()
                .headMap(test.lastTrainRelease() + 1));
        return ReleaseSplit.closestTo(trainCounts, 1 - settings.validationFraction());
    }

    public HoldoutOutcome run() throws ClassificationException {
        ReleaseSplit split = split();
        ReleaseSplit validation = validationSplit(split);
        List<Recipe> recipes = Recipe.all(settings.kValues());

        // 1. scelta sul validation
        Instances selectionTrain = dataset.releases(r -> r <= validation.lastTrainRelease());
        Instances validationSet = dataset.releases(r -> r > validation.lastTrainRelease()
                && r <= split.lastTrainRelease());
        Selection selection = RecipeSelector.select(new RecipeEvaluator(
                new EvaluationSplit(selectionTrain, validationSet, settings.seed()), settings.seed())
                .evaluateAll(recipes, false));

        // 2. riaddestramento sull'intero training e misura sul test (predizioni per riga solo delle ricette scelte)
        Instances train = dataset.releases(r -> r <= split.lastTrainRelease());
        Instances test = dataset.releases(r -> r > split.lastTrainRelease());
        RecipeEvaluator evaluator = new RecipeEvaluator(new EvaluationSplit(train, test, settings.seed()),
                settings.seed());
        List<RecipeResult> results = new ArrayList<>();
        for (Recipe recipe : recipes) {
            results.add(evaluator.evaluate(recipe, selection.isChosen(recipe)));
        }
        return new HoldoutOutcome(split, validation, selection, results);
    }
}