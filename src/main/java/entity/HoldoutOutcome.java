package entity;

import java.util.List;

/**
 * Risultato dell'ordered holdout: il taglio training/test, il taglio training/validation dentro il training, le
 * ricette scelte sul validation (con i risultati di validazione di tutte le ricette) e i risultati sul test di tutte
 * le ricette. I risultati sul test non entrano nella scelta: servono a misurare le ricette scelte (che hanno anche
 * le predizioni per riga) e a verificare quanto la scelta e' robusta.
 */
public record HoldoutOutcome(ReleaseSplit split, ReleaseSplit validationSplit, Selection selection,
                             List<RecipeResult> testResults) {

    public HoldoutOutcome {
        testResults = List.copyOf(testResults);
    }

    public RecipeResult testResult(Recipe recipe) {
        return testResults.stream().filter(r -> r.recipe().equals(recipe)).findFirst()
                .orElseThrow(() -> new IllegalArgumentException("Ricetta senza risultato: " + recipe.label()));
    }

    /** Risultato sul test della ricetta scelta per il classificatore. */
    public RecipeResult chosenResult(ClassifierType classifier) {
        return testResult(selection.chosen(classifier));
    }
}