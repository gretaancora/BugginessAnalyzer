package entity;

import java.util.List;
import java.util.Map;

/**
 * Esito della scelta su un validation set: la ricetta scelta per ogni classificatore (feature selection,
 * balancing e, per IBk, k) e i risultati di validazione di tutte le ricette da cui deriva.
 */
public record Selection(Map<ClassifierType, Recipe> chosen, List<RecipeResult> validationResults) {

    public Selection {
        chosen = Map.copyOf(chosen);
        validationResults = List.copyOf(validationResults);
    }

    public Recipe chosen(ClassifierType classifier) {
        Recipe r = chosen.get(classifier);
        if (r == null) {
            throw new IllegalArgumentException("Nessuna ricetta scelta per " + classifier);
        }
        return r;
    }

    public boolean isChosen(Recipe recipe) {
        return recipe.equals(chosen.get(recipe.classifier()));
    }
}