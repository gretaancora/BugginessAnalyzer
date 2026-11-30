package control;

import config.ExperimentSettings;
import entity.ClassDataset;
import entity.HoldoutOutcome;
import entity.Recipe;
import entity.RecipeResult;
import entity.ReleaseSplit;
import exception.ClassificationException;
import weka.core.Instances;

import java.util.ArrayList;
import java.util.List;

/**
 * Ordered holdout 80-20 per release: il training contiene le release piu' vecchie, il test le successive, con il
 * taglio al confine tra release piu' vicino all'80%. Ogni esperimento (configurazione e, per IBk, valore di k) si
 * addestra sul training (feature selection e balancing calcolati solo li') e si valuta una volta sul test.
 */
public final class HoldoutExperiment {

    private final ClassDataset dataset;
    private final ExperimentSettings settings;

    public HoldoutExperiment(ClassDataset dataset, ExperimentSettings settings) {
        this.dataset = dataset;
        this.settings = settings;
    }

    public ReleaseSplit split() {
        return ReleaseSplit.closestTo(dataset.countsPerRelease(), settings.holdoutTrainFraction());
    }

    public HoldoutOutcome run() throws ClassificationException {
        ReleaseSplit split = split();
        Instances train = dataset.releases(r -> r <= split.lastTrainRelease());
        Instances test = dataset.releases(r -> r > split.lastTrainRelease());
        RecipeEvaluator evaluator = new RecipeEvaluator(new EvaluationSplit(train, test, settings.seed()),
                settings.seed());
        List<RecipeResult> results = new ArrayList<>();
        for (Recipe recipe : Recipe.all(settings.kValues())) {
            results.add(evaluator.evaluate(recipe, true));
        }
        return new HoldoutOutcome(split, results);
    }
}