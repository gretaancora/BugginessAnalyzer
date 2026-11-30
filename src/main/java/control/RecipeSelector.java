package control;

import entity.ClassifierType;
import entity.ModelConfiguration;
import entity.Recipe;
import entity.RecipeResult;
import entity.Selection;

import java.util.Comparator;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;

/**
 * Sceglie su un validation set la ricetta di ogni classificatore, tra tutte le sue combinazioni di feature
 * selection, balancing e (per IBk) k. Non si sceglie un campione tra i classificatori.
 * Criterio: Kappa piu' alta; a parita' AUC piu' alta, poi la configurazione piu' semplice, poi il k piu' piccolo.
 */
public final class RecipeSelector {

    /** Dal risultato migliore al peggiore; NaN conta come il valore peggiore. */
    public static final Comparator<RecipeResult> BEST_FIRST = Comparator
            .comparingDouble((RecipeResult r) -> orWorst(r.metrics().kappa())).reversed()
            .thenComparing(Comparator.comparingDouble((RecipeResult r) -> orWorst(r.metrics().auc())).reversed())
            .thenComparing(r -> r.recipe().configuration(), ModelConfiguration.SIMPLEST_FIRST)
            .thenComparingInt(r -> r.recipe().k());

    private RecipeSelector() {
    }

    private static double orWorst(double v) {
        return Double.isNaN(v) ? Double.NEGATIVE_INFINITY : v;
    }

    /** @param validationResults i risultati sul validation set di tutte le ricette */
    public static Selection select(List<RecipeResult> validationResults) {
        Map<ClassifierType, Recipe> chosen = new EnumMap<>(ClassifierType.class);
        for (ClassifierType c : ClassifierType.values()) {
            validationResults.stream().filter(r -> r.recipe().classifier() == c).min(BEST_FIRST)
                    .ifPresent(best -> chosen.put(c, best.recipe()));
        }
        return new Selection(chosen, validationResults);
    }
}