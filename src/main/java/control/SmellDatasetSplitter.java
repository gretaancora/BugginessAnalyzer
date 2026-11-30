package control;

import dao.CsvTable;
import exception.PersistenceException;

import java.util.ArrayList;
import java.util.List;

/**
 * Milestone 3: ricava dal dataset A i tre sotto-dataset dell'analisi what-if.
 * <ul>
 *   <li><b>B+</b>: le righe di A con NSmells &gt; 0;</li>
 *   <li><b>C</b>: le righe di A con NSmells = 0 (nativamente, cioe' gia' nel dataset A);</li>
 *   <li><b>B</b>: le stesse righe di B+, nello stesso ordine, con NSmells forzato a 0. Tutte le altre colonne,
 *   compresa l'etichetta Buggy, restano quelle di B+: B e' il dataset "fittizio" delle stesse classi senza smell.</li>
 * </ul>
 * Le righe con NSmells mancante ("?") non finiscono ne' in B+ ne' in C e vengono contate a parte.
 */
public final class SmellDatasetSplitter {

    public static final String NSMELLS = "NSmells";

    /** I tre sotto-dataset, con le stesse colonne di A, e le righe di A escluse perche' NSmells manca. */
    public record Subsets(CsvTable bPlus, CsvTable b, CsvTable c, int missingNSmells) {
    }

    private SmellDatasetSplitter() {
    }

    public static Subsets split(CsvTable a) throws PersistenceException {
        int col = a.column(NSMELLS);
        if (col < 0) {
            throw new PersistenceException("Colonna mancante nel dataset: " + NSMELLS);
        }
        CsvTable bPlus = new CsvTable(a.header());
        CsvTable b = new CsvTable(a.header());
        CsvTable c = new CsvTable(a.header());
        int missing = 0;
        int line = 0;
        for (List<String> row : a.rows()) {
            String raw = row.get(col);
            line++;
            if (CsvTable.MISSING.equals(raw)) {
                missing++;
                continue;
            }
            double smells;
            try {
                smells = Double.parseDouble(raw);
            } catch (NumberFormatException e) {
                throw new PersistenceException("Valore di " + NSMELLS + " non numerico alla riga " + line + ": " + raw,
                        e);
            }
            if (smells < 0) {
                throw new PersistenceException("Valore di " + NSMELLS + " negativo alla riga " + line + ": " + raw);
            }
            if (smells > 0) {
                bPlus.add(row);
                List<String> clean = new ArrayList<>(row);
                clean.set(col, "0");
                b.add(clean);
            } else {
                c.add(row);
            }
        }
        return new Subsets(bPlus, b, c, missing);
    }
}