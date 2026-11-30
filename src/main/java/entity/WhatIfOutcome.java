package entity;

/**
 * Risultato dell'analisi what-if (Milestone 3): il BClassifierA, addestrato su tutto A, predice A, B+, B e C.
 *
 * @param recipe        la ricetta del modello (RandomForest, nessuna feature selection, SMOTE)
 * @param trainRows     righe di addestramento dopo SMOTE
 * @param trainBuggy    righe buggy di addestramento dopo SMOTE
 * @param a             predizione su A (sui dati di addestramento: serve a dire se il modello e' accurato)
 * @param bPlus         predizione su B+ (classi con smell)
 * @param b             predizione su B (le classi di B+ con NSmells = 0)
 * @param c             predizione su C (classi senza smell)
 * @param yesToNo       righe di B+ predette buggy in B+ e non buggy in B (azzerare gli smell le "salva")
 * @param noToYes       righe di B+ predette non buggy in B+ e buggy in B
 * @param buggyYesToNo  di {@code yesToNo}, quelle davvero buggy
 * @param bPlusRows     predizioni per riga su B+
 * @param bRows         predizioni per riga su B, nello stesso ordine di {@code bPlusRows}
 */
public record WhatIfOutcome(Recipe recipe, int trainRows, int trainBuggy, DatasetPrediction a,
                            DatasetPrediction bPlus, DatasetPrediction b, DatasetPrediction c, int yesToNo,
                            int noToYes, int buggyYesToNo, Predictions bPlusRows,
                            Predictions bRows) {

    /**
     * Predizione su un dataset.
     *
     * @param name      A, B+, B o C
     * @param rows      righe del dataset
     * @param actual    righe davvero buggy (per B sono quelle di B+, ma non hanno senso: B e' un dataset fittizio)
     * @param estimated righe predette buggy
     * @param labelled  falso per B: le etichette non esistono, quindi Actual e metriche non si riportano
     * @param metrics   metriche rispetto alle etichette vere
     */
    public record DatasetPrediction(String name, int rows, int actual, int estimated, boolean labelled,
                                    Metrics metrics) {
    }

    /** Classi buggy evitate azzerando gli smell, in totale: Actual(B+) - Estimated(B). */
    public int prevented() {
        return bPlus.actual() - b.estimated();
    }

    /** In proporzione: evitate / Actual(A). */
    public double preventedOverA() {
        return (double) prevented() / a.actual();
    }

    /** Tra quelle prevenibili: evitate / Actual(B+). */
    public double preventedOverBPlus() {
        return (double) prevented() / bPlus.actual();
    }

    /** Variante con solo predizioni: Estimated(B+) - Estimated(B) = yesToNo - noToYes. */
    public int preventedEstimated() {
        return bPlus.estimated() - b.estimated();
    }
}