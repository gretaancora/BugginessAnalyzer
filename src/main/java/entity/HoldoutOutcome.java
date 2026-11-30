package entity;

import java.util.List;

/** Risultato dell'ordered holdout: il taglio per release e i risultati sul test di tutti gli esperimenti. */
public record HoldoutOutcome(ReleaseSplit split, List<RecipeResult> results) {

    public HoldoutOutcome {
        results = List.copyOf(results);
    }

    public RecipeResult result(Recipe recipe) {
        return results.stream().filter(r -> r.recipe().equals(recipe)).findFirst()
                .orElseThrow(() -> new IllegalArgumentException("Esperimento senza risultato: " + recipe.label()));
    }
}