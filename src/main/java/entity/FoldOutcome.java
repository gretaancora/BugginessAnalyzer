package entity;

import java.util.List;

/**
 * Risultato di un fold della 10x10 CV: i risultati di tutte le ricette sulla validation interna, la ricetta scelta
 * per ogni classificatore e i risultati di tutte le ricette sul fold di test (che non entrano nella scelta).
 *
 * @param repetition  ripetizione, da 0
 * @param fold        fold, da 0
 * @param trainRows   righe del training (gli altri nove fold)
 * @param testRows    righe del fold di test
 * @param selection   ricette scelte, con i risultati di validazione di tutte le ricette
 * @param testResults risultati sul fold di test di tutte le ricette
 */
public record FoldOutcome(int repetition, int fold, int trainRows, int testRows, Selection selection,
                          List<RecipeResult> testResults) {

    public FoldOutcome {
        testResults = List.copyOf(testResults);
    }

    /** Risultato sulla validation interna di una ricetta. */
    public RecipeResult validationResult(Recipe recipe) {
        return selection.validationResults().stream().filter(r -> r.recipe().equals(recipe)).findFirst()
                .orElseThrow(() -> new IllegalArgumentException("Ricetta senza risultato: " + recipe.label()));
    }

    /** Risultato sul fold di test di una ricetta. */
    public RecipeResult testResult(Recipe recipe) {
        return testResults.stream().filter(r -> r.recipe().equals(recipe)).findFirst()
                .orElseThrow(() -> new IllegalArgumentException("Ricetta senza risultato: " + recipe.label()));
    }

    /** Risultato sul fold di test della ricetta scelta per il classificatore in questo fold. */
    public RecipeResult chosenResult(ClassifierType classifier) {
        return testResult(selection.chosen(classifier));
    }
}