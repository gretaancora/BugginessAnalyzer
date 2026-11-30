package dao;

import entity.ClassDataset;
import entity.Metrics;
import entity.Predictions;
import entity.WhatIfOutcome;
import entity.WhatIfOutcome.DatasetPrediction;
import exception.PersistenceException;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

/**
 * Scrive i risultati dell'analisi what-if (Milestone 3):
 * <ul>
 *   <li>{@value #TABLE_FILE}: per A, B+, B e C le righe, le classi buggy reali (Actual) e predette (Estimated) e
 *   le metriche rispetto alle etichette vere; per B Actual e metriche sono "?" (dataset fittizio);</li>
 *   <li>{@value #PREVENTED_FILE}: le classi buggy evitabili azzerando gli smell, con la formula di ogni misura;</li>
 *   <li>{@value #PREDICTIONS_FILE}: per ogni riga di B+ la predizione con gli smell (B+) e senza (B).</li>
 * </ul>
 */
public final class WhatIfResultsDAO {

    public static final String TABLE_FILE = "whatif_table.csv";
    public static final String PREVENTED_FILE = "whatif_prevented.csv";
    public static final String PREDICTIONS_FILE = "whatif_predictions.csv";

    private WhatIfResultsDAO() {
    }

    /**
     * @param bPlus il dataset B+, per ritrovare classe, release, NSmells e Size delle righe predette
     */
    public static void write(WhatIfOutcome o, ClassDataset bPlus, Path dir) throws PersistenceException {
        table(o).write(dir.resolve(TABLE_FILE));
        prevented(o).write(dir.resolve(PREVENTED_FILE));
        predictions(o, bPlus).write(dir.resolve(PREDICTIONS_FILE));
    }

    static CsvTable table(WhatIfOutcome o) {
        CsvTable t = new CsvTable(List.of("Dataset", "Rows", "Actual", "Estimated", "TP", "FP", "TN", "FN",
                "Accuracy", "Precision", "Recall", "AUC", "Kappa"));
        for (DatasetPrediction d : List.of(o.a(), o.bPlus(), o.b(), o.c())) {
            List<String> row = new ArrayList<>(List.of(d.name(), Integer.toString(d.rows()),
                    d.labelled() ? Integer.toString(d.actual()) : CsvTable.MISSING, Integer.toString(d.estimated())));
            Metrics m = d.metrics();
            for (double v : new double[]{m.tp(), m.fp(), m.tn(), m.fn(), m.accuracy(), m.precision(), m.recall(),
                    m.auc(), m.kappa()}) {
                row.add(d.labelled() ? ExperimentResultsDAO.num(v) : CsvTable.MISSING);
            }
            t.add(row);
        }
        return t;
    }

    static CsvTable prevented(WhatIfOutcome o) {
        CsvTable t = new CsvTable(List.of("Measure", "Value", "Formula"));
        t.add(List.of("ActualA", Integer.toString(o.a().actual()), "classi buggy reali in A"));
        t.add(List.of("ActualBplus", Integer.toString(o.bPlus().actual()), "classi buggy reali in B+"));
        t.add(List.of("EstimatedBplus", Integer.toString(o.bPlus().estimated()), "classi predette buggy in B+"));
        t.add(List.of("EstimatedB", Integer.toString(o.b().estimated()), "classi predette buggy in B"));
        t.add(List.of("Prevented", Integer.toString(o.prevented()), "ActualBplus - EstimatedB"));
        t.add(List.of("PreventedOverA", ExperimentResultsDAO.num(o.preventedOverA()), "Prevented / ActualA"));
        t.add(List.of("PreventedOverBplus", ExperimentResultsDAO.num(o.preventedOverBPlus()),
                "Prevented / ActualBplus"));
        t.add(List.of("PreventedEstimated", Integer.toString(o.preventedEstimated()),
                "EstimatedBplus - EstimatedB (solo predizioni)"));
        t.add(List.of("YesToNo", Integer.toString(o.yesToNo()), "righe di B+ predette buggy in B+ e non in B"));
        t.add(List.of("NoToYes", Integer.toString(o.noToYes()), "righe di B+ predette buggy in B e non in B+"));
        t.add(List.of("BuggyYesToNo", Integer.toString(o.buggyYesToNo()), "di YesToNo quelle davvero buggy"));
        return t;
    }

    static CsvTable predictions(WhatIfOutcome o, ClassDataset bPlus) {
        CsvTable t = new CsvTable(List.of("Class", "ReleaseID", "NSmells", "Size", "Actual", "PredictedBplus",
                "ProbabilityBplus", "PredictedB", "ProbabilityB"));
        int nSmells = bPlus.instances().attribute("NSmells").index();
        Predictions withSmells = o.bPlusRows();
        Predictions without = o.bRows();
        for (int i = 0; i < withSmells.size(); i++) {
            int row = withSmells.rowId(i);
            t.add(List.of(bPlus.className(row), Integer.toString(bPlus.releaseId(row)),
                    ExperimentResultsDAO.num(bPlus.instances().instance(row).value(nSmells)),
                    ExperimentResultsDAO.num(withSmells.classSize(i)), yesNo(withSmells.actual(i)),
                    yesNo(withSmells.predicted(i)), ExperimentResultsDAO.num(withSmells.probabilityYes(i)),
                    yesNo(without.predicted(i)), ExperimentResultsDAO.num(without.probabilityYes(i))));
        }
        return t;
    }

    private static String yesNo(boolean b) {
        return b ? ClassDataset.YES : ClassDataset.NO;
    }
}