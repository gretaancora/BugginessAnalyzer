package control;

import entity.BalancingType;
import entity.ClassDataset;
import entity.ClassifierType;
import entity.FeatureSelectionType;
import entity.ModelConfiguration;
import entity.Predictions;
import entity.Recipe;
import entity.WhatIfOutcome;
import entity.WhatIfOutcome.DatasetPrediction;
import exception.ClassificationException;
import weka.classifiers.Classifier;
import weka.classifiers.trees.RandomForest;
import weka.core.Instances;
import weka.core.Utils;

/**
 * Analisi what-if della Milestone 3. Il BClassifierA e' la ricetta scelta nella Milestone 2 (RandomForest con
 * SMOTE, senza feature selection, parametri di default di Weka), addestrata su tutto il dataset A con lo stesso
 * preprocessing della Milestone 2 (log10 con segno; SMOTE fino a 1:1 calcolato su A; seme {@code ml.seed}). Lo
 * stesso modello predice poi A, B+, B e C con soglia 0,5.
 */
public final class WhatIfAnalysis {

    /** Il modello campione scelto nella Milestone 2. */
    public static final Recipe RECIPE = Recipe.of(new ModelConfiguration(ClassifierType.RANDOM_FOREST,
            FeatureSelectionType.NONE, BalancingType.SMOTE));

    private final int seed;

    public WhatIfAnalysis(int seed) {
        this.seed = seed;
    }

    /**
     * @param a     dataset completo, su cui si addestra il modello
     * @param bPlus righe di A con NSmells &gt; 0
     * @param b     le righe di B+, nello stesso ordine, con NSmells = 0
     * @param c     righe di A con NSmells = 0
     */
    public WhatIfOutcome run(ClassDataset a, ClassDataset bPlus, ClassDataset b, ClassDataset c)
            throws ClassificationException {
        checkSameRows(bPlus, b);
        // EvaluationSplit garantisce lo stesso preprocessing e lo stesso SMOTE della Milestone 2; l'insieme di
        // valutazione non serve (le predizioni si fanno sotto, dataset per dataset)
        EvaluationSplit split = new EvaluationSplit(a.instances(), a.instances(), seed);
        Instances train = split.prepared(RECIPE.configuration().featureSelection(),
                RECIPE.configuration().balancing()).train();
        Classifier model = train(train);
        int yes = train.classAttribute().indexOfValue(ClassDataset.YES);

        Predictions pA = predict(model, a, yes);
        Predictions pBPlus = predict(model, bPlus, yes);
        Predictions pB = predict(model, b, yes);
        Predictions pC = predict(model, c, yes);

        int yesToNo = 0;
        int noToYes = 0;
        int buggyYesToNo = 0;
        for (int i = 0; i < pBPlus.size(); i++) {
            if (pBPlus.predicted(i) && !pB.predicted(i)) {
                yesToNo++;
                buggyYesToNo += pBPlus.actual(i) ? 1 : 0;
            } else if (!pBPlus.predicted(i) && pB.predicted(i)) {
                noToYes++;
            }
        }
        int trainBuggy = train.attributeStats(train.classIndex()).nominalCounts[yes];
        return new WhatIfOutcome(RECIPE, train.numInstances(), trainBuggy, summary("A", pA, true),
                summary("B+", pBPlus, true), summary("B", pB, false), summary("C", pC, true), yesToNo, noToYes,
                buggyYesToNo, pBPlus, pB);
    }

    /** Predizioni per riga di un dataset; l'ordine e' quello delle righe del dataset. */
    public static Predictions predict(Classifier model, ClassDataset d, int yes) throws ClassificationException {
        Instances data = DatasetPreprocessor.prepare(d.instances());
        int[] rowIds = DatasetPreprocessor.rowIds(d.instances());
        int sizeIndex = d.instances().attribute(ClassDataset.SIZE).index();
        int n = data.numInstances();
        boolean[] actual = new boolean[n];
        boolean[] predicted = new boolean[n];
        double[] probability = new double[n];
        double[] size = new double[n];
        try {
            for (int i = 0; i < n; i++) {
                double[] dist = model.distributionForInstance(data.instance(i));
                actual[i] = (int) data.instance(i).classValue() == yes;
                predicted[i] = Utils.maxIndex(dist) == yes;   // come Weka: a parita' vince la prima classe (no)
                probability[i] = dist[yes];
                size[i] = d.instances().instance(i).value(sizeIndex);
            }
        } catch (Exception e) {
            throw new ClassificationException("Predizione su " + d.instances().relationName() + " non riuscita: "
                    + e.getMessage(), e);
        }
        return new Predictions(rowIds, actual, predicted, probability, size);
    }

    private Classifier train(Instances train) throws ClassificationException {
        RandomForest rf = new RandomForest();
        rf.setSeed(seed);
        try {
            rf.buildClassifier(train);
        } catch (Exception e) {
            throw new ClassificationException("Addestramento di " + RECIPE.label() + " non riuscito: "
                    + e.getMessage(), e);
        }
        return rf;
    }

    private static DatasetPrediction summary(String name, Predictions p, boolean labelled) {
        int actual = 0;
        int estimated = 0;
        for (int i = 0; i < p.size(); i++) {
            actual += p.actual(i) ? 1 : 0;
            estimated += p.predicted(i) ? 1 : 0;
        }
        return new DatasetPrediction(name, p.size(), actual, estimated, labelled, MetricsCalculator.compute(p));
    }

    private static void checkSameRows(ClassDataset bPlus, ClassDataset b) {
        if (bPlus.size() != b.size()) {
            throw new IllegalArgumentException("B+ e B hanno un numero di righe diverso: " + bPlus.size() + " e "
                    + b.size());
        }
        for (int i = 0; i < bPlus.size(); i++) {
            if (!bPlus.className(i).equals(b.className(i)) || bPlus.releaseId(i) != b.releaseId(i)) {
                throw new IllegalArgumentException("B+ e B non hanno le stesse righe nello stesso ordine (riga " + i
                        + ")");
            }
        }
    }
}