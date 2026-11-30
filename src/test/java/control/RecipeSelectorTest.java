package control;

import entity.BalancingType;
import entity.ClassifierType;
import entity.FeatureSelectionType;
import entity.Metrics;
import entity.ModelConfiguration;
import entity.Recipe;
import entity.RecipeResult;
import entity.Selection;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;

class RecipeSelectorTest {

    private static RecipeResult result(Recipe r, double kappa, double auc) {
        return new RecipeResult(r, new Metrics(0, 0, 0, 0, 0, 0, 0, auc, kappa, 0, 0, 0, 0, 0, 0), List.of(), 0, 0,
                null);
    }

    private static ModelConfiguration conf(ClassifierType c, FeatureSelectionType fs, BalancingType b) {
        return new ModelConfiguration(c, fs, b);
    }

    @Test
    void kappaFirstThenAucThenSimplestConfigurationThenSmallestK() {
        ModelConfiguration base = conf(ClassifierType.NAIVE_BAYES, FeatureSelectionType.NONE, BalancingType.NONE);
        ModelConfiguration smote = conf(ClassifierType.NAIVE_BAYES, FeatureSelectionType.CFS, BalancingType.SMOTE);
        ModelConfiguration under = conf(ClassifierType.NAIVE_BAYES, FeatureSelectionType.NONE,
                BalancingType.UNDERSAMPLING);
        RecipeResult a = result(Recipe.of(base), 0.30, 0.70);
        RecipeResult b = result(Recipe.of(smote), 0.30, 0.75);   // stessa Kappa, AUC piu' alta: vince su a
        RecipeResult c = result(Recipe.of(under), 0.30, 0.75);   // pari a b ma piu' semplice: vince
        assertEquals(c, List.of(a, b, c).stream().min(RecipeSelector.BEST_FIRST).orElseThrow());
        RecipeResult d = result(Recipe.of(base), 0.31, 0.60);    // Kappa piu' alta: vince comunque
        assertEquals(d, List.of(a, b, c, d).stream().min(RecipeSelector.BEST_FIRST).orElseThrow());
        RecipeResult nan = result(Recipe.of(base), Double.NaN, 0.99);
        assertEquals(a, List.of(nan, a).stream().min(RecipeSelector.BEST_FIRST).orElseThrow());
        ModelConfiguration ibk = conf(ClassifierType.IBK, FeatureSelectionType.NONE, BalancingType.NONE);
        RecipeResult k5 = result(new Recipe(ibk, 5), 0.4, 0.8);
        RecipeResult k3 = result(new Recipe(ibk, 3), 0.4, 0.8);   // tutto pari: vince il k piu' piccolo
        assertEquals(k3, List.of(k5, k3).stream().min(RecipeSelector.BEST_FIRST).orElseThrow());
    }

    @Test
    void choosesOneRecipePerClassifierAmongAllItsTechniquesAndValuesOfK() {
        List<RecipeResult> all = new ArrayList<>();
        double kappa = 0.10;
        for (Recipe r : Recipe.all(List.of(1, 3))) {
            // la Kappa cresce con l'ordine, tranne IBk/CFS/UNDERSAMPLING/k=1 che e' il migliore di IBk
            boolean best = r.equals(new Recipe(conf(ClassifierType.IBK, FeatureSelectionType.CFS,
                    BalancingType.UNDERSAMPLING), 1));
            all.add(result(r, best ? 0.99 : kappa, 0.5));
            kappa += 0.01;
        }
        Selection s = RecipeSelector.select(all);
        assertEquals(Recipe.of(conf(ClassifierType.RANDOM_FOREST, FeatureSelectionType.CFS, BalancingType.SMOTE)),
                s.chosen(ClassifierType.RANDOM_FOREST));
        assertEquals(Recipe.of(conf(ClassifierType.NAIVE_BAYES, FeatureSelectionType.CFS, BalancingType.SMOTE)),
                s.chosen(ClassifierType.NAIVE_BAYES));
        assertEquals(new Recipe(conf(ClassifierType.IBK, FeatureSelectionType.CFS, BalancingType.UNDERSAMPLING), 1),
                s.chosen(ClassifierType.IBK));
        assertEquals(3, s.chosen().size());
        assertEquals(all.size(), s.validationResults().size());
    }
}