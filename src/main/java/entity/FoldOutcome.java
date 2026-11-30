package entity;

import java.util.List;

/**
 * Risultato di un fold della 10x10 CV: i risultati sul fold di test di tutti gli esperimenti.
 *
 * @param repetition ripetizione, da 0
 * @param fold       fold, da 0
 * @param trainRows  righe del training (gli altri nove fold)
 * @param testRows   righe del fold di test
 */
public record FoldOutcome(int repetition, int fold, int trainRows, int testRows, List<RecipeResult> results) {

    public FoldOutcome {
        results = List.copyOf(results);
    }

    public RecipeResult result(Recipe recipe) {
        return results.stream().filter(r -> r.recipe().equals(recipe)).findFirst()
                .orElseThrow(() -> new IllegalArgumentException("Esperimento senza risultato: " + recipe.label()));
    }
}