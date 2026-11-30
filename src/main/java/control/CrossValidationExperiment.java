package control;

import config.ExperimentSettings;
import entity.ClassDataset;
import entity.FoldOutcome;
import entity.Recipe;
import entity.RecipeResult;
import entity.Selection;
import exception.ClassificationException;
import weka.core.Instances;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Random;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.logging.Logger;

/**
 * 10x10 cross-validation stratificata e annidata. Per ogni ripetizione r le righe vengono rimescolate con il seme
 * (seed + r) e divise in 10 fold stratificati (ognuno con la stessa quota di classi buggy), come fa
 * Evaluation.crossValidateModel di Weka; a turno un fold fa da test e gli altri nove da training. Dentro ogni fold:
 * <ol>
 *   <li>i nove fold di training vengono divisi in modo stratificato in training interno (80%) e validation (20%),
 *   con un seme fisso per fold; ogni ricetta si addestra sul training interno e si valuta sul validation, e per
 *   ogni classificatore si sceglie la ricetta migliore ({@link RecipeSelector});</li>
 *   <li>le ricette si riaddestrano sui nove fold (feature selection e balancing calcolati solo li') e si valutano
 *   sul fold di test. Contano le ricette scelte; i risultati delle altre servono solo a verificare quanto la scelta
 *   e' robusta.</li>
 * </ol>
 * Tutte le ricette vedono gli stessi fold e la stessa validation. I fold sono indipendenti e vengono eseguiti in parallelo; il
 * risultato non dipende dall'ordine di esecuzione.
 */
public final class CrossValidationExperiment {

    private static final Logger LOG = Logger.getLogger(CrossValidationExperiment.class.getName());

    private final ClassDataset dataset;
    private final ExperimentSettings settings;

    public CrossValidationExperiment(ClassDataset dataset, ExperimentSettings settings) {
        this.dataset = dataset;
        this.settings = settings;
    }

    /** Un fold: ripetizione, indice e righe gia' rimescolate e stratificate della ripetizione. */
    record FoldData(int repetition, int fold, Instances stratified) {

        Instances train(int folds, int seed) {
            return stratified.trainCV(folds, fold, new Random(seed));
        }

        Instances test(int folds) {
            return stratified.testCV(folds, fold);
        }
    }

    /**
     * I fold di tutte le ripetizioni. Per ogni ripetizione si tiene una sola copia rimescolata e stratificata
     * (in sola lettura, condivisa tra i thread); training e test del fold vengono estratti dentro il task.
     */
    List<FoldData> folds() {
        List<FoldData> folds = new ArrayList<>();
        int k = settings.folds();
        for (int r = 0; r < settings.repetitions(); r++) {
            Instances data = new Instances(dataset.instances());
            data.randomize(new Random(settings.seed() + r));
            data.stratify(k);
            for (int f = 0; f < k; f++) {
                folds.add(new FoldData(r, f, data));
            }
        }
        return folds;
    }

    private int foldSeed(int repetition, int fold) {
        return settings.seed() * 1_000_003 + repetition * 1_000 + fold;
    }

    public List<FoldOutcome> run() throws ClassificationException {
        List<FoldData> folds = folds();
        long start = System.nanoTime();
        AtomicInteger done = new AtomicInteger();
        List<Future<FoldOutcome>> futures = new ArrayList<>();
        ExecutorService pool = Executors.newFixedThreadPool(settings.threads());
        try {
            for (FoldData fd : folds) {
                Callable<FoldOutcome> task = () -> {
                    FoldOutcome outcome = runFold(fd);
                    int n = done.incrementAndGet();
                    double elapsed = (System.nanoTime() - start) / 1e9;
                    double eta = elapsed / n * (folds.size() - n);
                    LOG.info(() -> String.format(Locale.ROOT, "CV: fold %d/%d completati (r=%d, f=%d), "
                                    + "trascorsi %.0f s, stima al termine %.0f s", n, folds.size(),
                            fd.repetition() + 1, fd.fold() + 1, elapsed, eta));
                    return outcome;
                };
                futures.add(pool.submit(task));
            }
            List<FoldOutcome> outcomes = new ArrayList<>();
            for (Future<FoldOutcome> f : futures) {
                outcomes.add(f.get());
            }
            return outcomes;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new ClassificationException("Cross-validation interrotta", e);
        } catch (ExecutionException e) {
            Throwable cause = e.getCause();
            throw new ClassificationException("Cross-validation non riuscita: " + cause.getMessage(), cause);
        } finally {
            pool.shutdownNow();
        }
    }

    FoldOutcome runFold(FoldData fd) throws ClassificationException {
        int seed = foldSeed(fd.repetition(), fd.fold());
        Instances train = fd.train(settings.folds(), seed);
        Instances test = fd.test(settings.folds());
        List<Recipe> recipes = Recipe.all(settings.kValues());

        // 1. scelta sulla validation interna (split stratificato 80/20 dei nove fold di training)
        Instances shuffled = new Instances(train);
        shuffled.randomize(new Random(seed));
        shuffled.stratify(settings.innerFolds());
        Instances innerTrain = shuffled.trainCV(settings.innerFolds(), 0);
        Instances validation = shuffled.testCV(settings.innerFolds(), 0);
        Selection selection = RecipeSelector.select(new RecipeEvaluator(
                new EvaluationSplit(innerTrain, validation, settings.seed()), settings.seed())
                .evaluateAll(recipes, false));

        // 2. riaddestramento sui nove fold e misura sul fold di test (la scelta e' gia' fatta)
        List<RecipeResult> results = new RecipeEvaluator(new EvaluationSplit(train, test, settings.seed()),
                settings.seed()).evaluateAll(recipes, false);
        return new FoldOutcome(fd.repetition(), fd.fold(), train.numInstances(), test.numInstances(), selection,
                results);
    }
}