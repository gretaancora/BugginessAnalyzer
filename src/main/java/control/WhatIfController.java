package control;

import config.AppConfig;
import dao.CsvTable;
import dao.WekaDatasetDAO;
import dao.WhatIfResultsDAO;
import entity.ClassDataset;
import entity.WhatIfOutcome;
import entity.WhatIfOutcome.DatasetPrediction;
import exception.ClassificationException;
import exception.ConfigException;
import exception.PersistenceException;

import java.nio.file.Path;
import java.util.List;
import java.util.Locale;
import java.util.logging.Logger;

/**
 * Passo whatif (Milestone 3): quante classi buggy si sarebbero evitate se le classi con smell non ne avessero.
 * <ol>
 *   <li>dal dataset A ({@code <progetto>_dataset.csv}) ricava B+, B e C (vedi {@link SmellDatasetSplitter}) e li
 *   scrive accanto ad A, in CSV e in ARFF;</li>
 *   <li>addestra il BClassifierA su tutto A e predice A, B+, B e C (vedi {@link WhatIfAnalysis});</li>
 *   <li>scrive la tabella Actual/Estimated, le misure delle classi evitate e le predizioni per riga di B+ e B.</li>
 * </ol>
 * La tabella delle medie e delle correlazioni delle metriche si calcola in Python ({@code analysis/whatif.py}) a
 * partire dai file di A, B e C scritti qui.
 */
public final class WhatIfController {

    public static final String BPLUS_SUFFIX = "_Bplus";
    public static final String B_SUFFIX = "_B";
    public static final String C_SUFFIX = "_C";

    private static final Logger LOG = Logger.getLogger(WhatIfController.class.getName());

    private final AppConfig config;

    public WhatIfController(AppConfig config) {
        this.config = config;
    }

    public void run() throws ConfigException, PersistenceException, ClassificationException {
        int seed = config.experimentSettings().seed();
        Path out = config.outputDir();
        String fileA = new LabelingController(config).datasetFileName();
        String base = fileA.replaceFirst("\\.csv$", "");
        CsvTable a = CsvTable.read(out.resolve(fileA));
        SmellDatasetSplitter.Subsets s = SmellDatasetSplitter.split(a);

        ClassDataset dA = WekaDatasetDAO.fromTable(a, base);
        ClassDataset dBPlus = save(s.bPlus(), out, base + BPLUS_SUFFIX);
        ClassDataset dB = save(s.b(), out, base + B_SUFFIX);
        ClassDataset dC = save(s.c(), out, base + C_SUFFIX);
        LOG.info(() -> String.format(Locale.ROOT, "Dataset: A %d righe, B+ %d, B %d, C %d; righe senza NSmells "
                + "(escluse da B+ e C): %d", dA.size(), dBPlus.size(), dB.size(), dC.size(), s.missingNSmells()));

        long start = System.nanoTime();
        WhatIfOutcome outcome = new WhatIfAnalysis(seed).run(dA, dBPlus, dB, dC);
        WhatIfResultsDAO.write(outcome, dBPlus, out);
        double seconds = (System.nanoTime() - start) / 1e9;
        LOG.info(report(outcome, seconds));
        LOG.info(() -> "Risultati scritti in " + out.toAbsolutePath() + " (file " + base + BPLUS_SUFFIX + ", "
                + base + B_SUFFIX + ", " + base + C_SUFFIX + " e whatif_*.csv)");
    }

    private static ClassDataset save(CsvTable table, Path out, String name) throws PersistenceException {
        table.write(out.resolve(name + ".csv"));
        ClassDataset d = WekaDatasetDAO.fromTable(table, name);
        WekaDatasetDAO.writeArff(d, out.resolve(name + ".arff"));
        return d;
    }

    static String report(WhatIfOutcome o, double seconds) {
        StringBuilder sb = new StringBuilder();
        sb.append(String.format(Locale.ROOT, "=== What-if (%.0f s): %s addestrato su A (%d righe dopo SMOTE, %d "
                + "buggy) ===%n", seconds, o.recipe().label(), o.trainRows(), o.trainBuggy()));
        sb.append(String.format(Locale.ROOT, "  %-8s %6s %7s %9s %7s %7s %7s %7s %7s%n", "Dataset", "Righe", "Actual",
                "Estimated", "Kappa", "AUC", "Prec", "Recall", "Acc"));
        for (DatasetPrediction d : List.of(o.a(), o.bPlus(), o.b(), o.c())) {
            if (d.labelled()) {
                sb.append(String.format(Locale.ROOT, "  %-8s %6d %7d %9d %7.3f %7.3f %7.3f %7.3f %7.3f%n", d.name(),
                        d.rows(), d.actual(), d.estimated(), d.metrics().kappa(), d.metrics().auc(),
                        d.metrics().precision(), d.metrics().recall(), d.metrics().accuracy()));
            } else {
                sb.append(String.format(Locale.ROOT, "  %-8s %6d %7s %9d%n", d.name(), d.rows(), "-",
                        d.estimated()));
            }
        }
        sb.append(String.format(Locale.ROOT, "Classi buggy evitate azzerando gli smell: Actual(B+) - Estimated(B) = "
                + "%d - %d = %d%n", o.bPlus().actual(), o.b().estimated(), o.prevented()));
        sb.append(String.format(Locale.ROOT, "  in proporzione (su Actual(A) = %d): %.2f%%%n", o.a().actual(),
                100 * o.preventedOverA()));
        sb.append(String.format(Locale.ROOT, "  tra quelle prevenibili (su Actual(B+) = %d): %.2f%%%n",
                o.bPlus().actual(), 100 * o.preventedOverBPlus()));
        sb.append(String.format(Locale.ROOT, "  solo predizioni, Estimated(B+) - Estimated(B) = %d (righe di B+ da "
                        + "buggy a non buggy: %d, di cui davvero buggy %d; da non buggy a buggy: %d)", o.preventedEstimated(),
                o.yesToNo(), o.buggyYesToNo(), o.noToYes()));
        return sb.toString();
    }
}