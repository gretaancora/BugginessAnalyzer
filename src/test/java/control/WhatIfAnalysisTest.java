package control;

import dao.CsvTable;
import dao.WekaDatasetDAO;
import entity.BalancingType;
import entity.ClassDataset;
import entity.ClassifierType;
import entity.FeatureSelectionType;
import entity.WhatIfOutcome;
import exception.PersistenceException;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.Random;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** Sotto-dataset B+, B, C e analisi what-if su un dataset sintetico con la colonna NSmells. */
class WhatIfAnalysisTest {

    /** Dataset sintetico con NSmells: le classi buggy hanno smell piu' spesso; qualche NSmells mancante. */
    private static CsvTable withSmells(boolean missing) {
        CsvTable base = SyntheticDataset.table(4, 100, 3);
        List<String> header = new ArrayList<>(base.header());
        header.add(header.size() - 1, SmellDatasetSplitter.NSMELLS);
        CsvTable t = new CsvTable(header);
        Random rnd = new Random(11);
        int buggy = base.column("Buggy");
        for (List<String> row : base.rows()) {
            boolean isBuggy = "yes".equals(row.get(buggy));
            String smells;
            if (missing && rnd.nextDouble() < 0.03) {
                smells = CsvTable.MISSING;
            } else if (rnd.nextDouble() < (isBuggy ? 0.7 : 0.3)) {
                smells = Integer.toString(1 + rnd.nextInt(isBuggy ? 8 : 3));
            } else {
                smells = "0";
            }
            List<String> r = new ArrayList<>(row);
            r.add(r.size() - 1, smells);
            t.add(r);
        }
        return t;
    }

    @Test
    void subsetsPartitionTheDatasetAndBIsBPlusWithoutSmells() throws Exception {
        CsvTable a = withSmells(true);
        SmellDatasetSplitter.Subsets s = SmellDatasetSplitter.split(a);
        int col = a.column(SmellDatasetSplitter.NSMELLS);
        assertTrue(s.missingNSmells() > 0);
        assertEquals(a.rows().size(), s.bPlus().rows().size() + s.c().rows().size() + s.missingNSmells());
        assertEquals(s.bPlus().rows().size(), s.b().rows().size());
        assertEquals(a.header(), s.b().header());
        for (List<String> row : s.bPlus().rows()) {
            assertTrue(Double.parseDouble(row.get(col)) > 0);
        }
        for (List<String> row : s.c().rows()) {
            assertEquals(0, Double.parseDouble(row.get(col)));
        }
        for (int i = 0; i < s.b().rows().size(); i++) {
            List<String> plus = s.bPlus().rows().get(i);
            List<String> clean = s.b().rows().get(i);
            assertEquals("0", clean.get(col));
            for (int c = 0; c < plus.size(); c++) {
                if (c != col) {
                    assertEquals(plus.get(c), clean.get(c));   // etichetta Buggy compresa
                }
            }
        }
    }

    @Test
    void datasetWithoutNSmellsIsRejected() {
        CsvTable a = SyntheticDataset.table(2, 10, 1);
        assertThrows(PersistenceException.class, () -> SmellDatasetSplitter.split(a));
    }

    @Test
    void whatIfCountsAreConsistent() throws Exception {
        CsvTable a = withSmells(false);
        SmellDatasetSplitter.Subsets s = SmellDatasetSplitter.split(a);
        ClassDataset dA = WekaDatasetDAO.fromTable(a, "A");
        ClassDataset dBPlus = WekaDatasetDAO.fromTable(s.bPlus(), "B+");
        ClassDataset dB = WekaDatasetDAO.fromTable(s.b(), "B");
        ClassDataset dC = WekaDatasetDAO.fromTable(s.c(), "C");
        WhatIfOutcome o = new WhatIfAnalysis(1).run(dA, dBPlus, dB, dC);

        assertEquals(ClassifierType.RANDOM_FOREST, o.recipe().classifier());
        assertEquals(FeatureSelectionType.NONE, o.recipe().configuration().featureSelection());
        assertEquals(BalancingType.SMOTE, o.recipe().configuration().balancing());
        assertEquals(o.trainRows(), 2 * o.trainBuggy(), 2.0);          // SMOTE fino a 1:1 su A

        assertEquals(400, o.a().rows());
        assertEquals(o.a().rows(), o.bPlus().rows() + o.c().rows());
        assertEquals(o.bPlus().rows(), o.b().rows());
        // A e' l'unione di B+ e C e il modello e' lo stesso: conteggi reali e predetti si sommano
        assertEquals(o.a().actual(), o.bPlus().actual() + o.c().actual());
        assertEquals(o.a().estimated(), o.bPlus().estimated() + o.c().estimated());
        assertEquals(o.bPlus().actual(), o.b().actual());                // B ha le etichette di B+, non riportate
        assertFalse(o.b().labelled());

        assertEquals(o.bPlus().actual() - o.b().estimated(), o.prevented());
        assertEquals((double) o.prevented() / o.a().actual(), o.preventedOverA(), 1e-12);
        assertEquals((double) o.prevented() / o.bPlus().actual(), o.preventedOverBPlus(), 1e-12);
        assertEquals(o.yesToNo() - o.noToYes(), o.preventedEstimated());
        assertTrue(o.buggyYesToNo() <= o.yesToNo());

        assertEquals(o.bPlus().rows(), o.bPlusRows().size());
        for (int i = 0; i < o.bPlusRows().size(); i++) {
            assertEquals(o.bPlusRows().rowId(i), o.bRows().rowId(i));
            assertEquals(o.bPlusRows().actual(i), o.bRows().actual(i));
        }
        // stesso seme, stesso risultato
        WhatIfOutcome again = new WhatIfAnalysis(1).run(dA, dBPlus, dB, dC);
        assertEquals(o.b().estimated(), again.b().estimated());
        assertEquals(o.a().estimated(), again.a().estimated());
    }

    @Test
    void bMustHaveTheRowsOfBPlus() throws Exception {
        CsvTable a = withSmells(false);
        SmellDatasetSplitter.Subsets s = SmellDatasetSplitter.split(a);
        ClassDataset dA = WekaDatasetDAO.fromTable(a, "A");
        ClassDataset dBPlus = WekaDatasetDAO.fromTable(s.bPlus(), "B+");
        ClassDataset dC = WekaDatasetDAO.fromTable(s.c(), "C");
        WhatIfAnalysis analysis = new WhatIfAnalysis(1);
        assertThrows(IllegalArgumentException.class, () -> analysis.run(dA, dBPlus, dC, dC));
    }
}