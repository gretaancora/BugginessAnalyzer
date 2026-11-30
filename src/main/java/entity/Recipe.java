package entity;

import java.util.ArrayList;
import java.util.List;

/**
 * Esperimento: configurazione piu' il valore di k (solo per IBk; 0 per gli altri classificatori). E' la procedura
 * che si addestra su un training set e si valuta su un test set.
 */
public record Recipe(ModelConfiguration configuration, int k) {

    public Recipe {
        if (configuration.classifier().hasK() && k < 1) {
            throw new IllegalArgumentException("IBk richiede k >= 1: " + k);
        }
        if (!configuration.classifier().hasK() && k != 0) {
            throw new IllegalArgumentException(configuration.classifier() + " non ha k: " + k);
        }
    }

    /** Esperimento senza k, per RandomForest e NaiveBayes. */
    public static Recipe of(ModelConfiguration configuration) {
        return new Recipe(configuration, 0);
    }

    /**
     * Tutti gli esperimenti: le 6 configurazioni di RandomForest e di NaiveBayes e, per IBk, ognuna delle 6
     * configurazioni con ogni valore di k (con 8 valori di k: 6 + 6 + 48 = 60 esperimenti).
     */
    public static List<Recipe> all(List<Integer> kValues) {
        List<Recipe> list = new ArrayList<>();
        for (ModelConfiguration conf : ModelConfiguration.all()) {
            if (conf.classifier().hasK()) {
                for (int k : kValues) {
                    list.add(new Recipe(conf, k));
                }
            } else {
                list.add(of(conf));
            }
        }
        return list;
    }

    public ClassifierType classifier() {
        return configuration.classifier();
    }

    public String label() {
        return configuration.label() + (configuration.classifier().hasK() ? "/k=" + k : "");
    }
}