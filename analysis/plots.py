#!/usr/bin/env python3
"""Grafici della Milestone 2 a partire dai file ml_*.csv del passo `ml`.

Uso:
    python3 analysis/plots.py [cartella_output]

La cartella di default e' `output`. I grafici (PNG) vengono scritti in `<cartella_output>/plots/`; la tabella per release
in `<cartella_output>/`, accanto agli altri CSV.

Il validation serve a scegliere, il test a misurare le ricette scelte. I valori sul test delle altre ricette non
entrano nella scelta: servono solo a verificare quanto la scelta e' robusta. Ogni grafico ha un pannello per metrica e
una riga per ricetta:
  validazione_cv.png        le 18 configurazioni sulle 100 validation interne della CV (un box per configurazione);
                            per IBk i valori del k migliore di ogni configurazione; tra parentesi i fold in cui la
                            configurazione e' scelta (per IBk con qualunque k)
  validazione_holdout.png   le 18 configurazioni sul validation dell'holdout (release 8-9, un valore ciascuna); per
                            IBk i valori del k migliore; cerchiata la configurazione scelta
  test.png                  la ricetta scelta per ogni classificatore sul test: box sui 100 fold di test della CV
                            (la ricetta puo' cambiare da un fold all'altro) e rombo per il test dell'holdout
  robustezza_cv.png         come validazione_cv.png, ma sui fold di test: tutte le configurazioni (per IBk con lo
                            stesso k mostrato sul validation), per vedere se la scelta regge sul test
  robustezza_holdout.png    come validazione_holdout.png, ma sul test dell'holdout (release 10-11)

Il k migliore di una configurazione di IBk e' quello con la Kappa piu' alta sul validation (nella CV in media sui
fold); a parita' AUC piu' alta, poi il k piu' piccolo. Il valore di k non compare nei grafici: nella CV la scelta
avviene fold per fold e il k scelto puo' essere diverso da quello mostrato.

Tabella prodotta in <cartella_output>/:
  holdout_per_release.csv   le metriche delle ricette scelte su ogni release di test dell'holdout e il riferimento
                            senza modello
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

# ---------------------------------------------------------------- stile

CLASSIFIERS = ["RandomForest", "NaiveBayes", "IBk"]
COLORS = {"RandomForest": "#257de0", "NaiveBayes": "#f47230", "IBk": "#00b894"}
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"
REFERENCE = "#8c8c8c"

METRICS = ["Accuracy", "Precision", "Recall", "AUC", "Kappa", "NPofB10", "NPofB20"]
MAIN_METRICS = ["Kappa", "AUC", "NPofB20"]
OTHER_METRICS = ["Accuracy", "Precision", "Recall", "NPofB10"]
FEATURE_SELECTION = ["NONE", "CFS"]
BALANCING = ["NONE", "UNDERSAMPLING", "SMOTE"]
PANEL_METRICS = MAIN_METRICS + OTHER_METRICS
# box orizzontali: "orientation" da matplotlib 3.10, prima "vert" (deprecato dalla 3.11)
HORIZONTAL = ({"orientation": "horizontal"}
              if tuple(int(x) for x in matplotlib.__version__.split(".")[:2]) >= (3, 10) else {"vert": False})

plt.rcParams.update({
    "figure.dpi": 110,
    "savefig.dpi": 200,
    "savefig.bbox": "tight",
    "savefig.facecolor": "white",
    "font.family": "DejaVu Sans",   # il default di matplotlib: stesso aspetto su ogni sistema
    "font.size": 9,
    "axes.titlesize": 10,
    "axes.titleweight": "bold",
    "axes.labelcolor": TEXT_2,
    "axes.edgecolor": "#bdbdbd",
    "axes.linewidth": 0.8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": GRID,
    "grid.linewidth": 0.6,
    "xtick.color": TEXT_2,
    "ytick.color": TEXT_2,
    "text.color": TEXT,
    "legend.frameon": False,
})


def config_label(fs, balancing):
    """Nome breve di una coppia di tecniche, es. "CFS + SMOTE"; senza tecniche "Baseline"."""
    parts = []
    if fs == "CFS":
        parts.append("CFS")
    if balancing == "UNDERSAMPLING":
        parts.append("Undersampling")
    elif balancing == "SMOTE":
        parts.append("SMOTE")
    return " + ".join(parts) if parts else "Baseline"


def configurations():
    """Le 18 configurazioni nell'ordine del passo ml: (classificatore, feature selection, balancing)."""
    return [(c, fs, b) for c in CLASSIFIERS for fs in FEATURE_SELECTION for b in BALANCING]


def select(df, classifier, fs, balancing, k=None):
    rows = df[(df.Classifier == classifier) & (df.FeatureSelection == fs) & (df.Balancing == balancing)]
    if k is not None:
        rows = rows[rows.K == str(k)]
    return rows


# ---------------------------------------------------------------- lettura

def read(out, name):
    path = out / name
    if not path.exists():
        sys.exit(f"File mancante: {path} (eseguire prima il passo ml)")
    # round_trip: legge i double esattamente come li ha scritti Java (serve ai pareggi di AUC e NPofBX)
    return pd.read_csv(path, na_values="?", dtype={"K": str}, keep_default_na=False, float_precision="round_trip")


def release_names(out):
    """ReleaseID -> versione, da releases_dataset.csv se presente (passo 1)."""
    path = out / "releases_dataset.csv"
    if not path.exists():
        return {}
    r = pd.read_csv(path, dtype=str)
    index = r["Index"].astype(int)
    offset = 1 if index.min() == 0 else 0      # ReleaseID parte da 1
    return dict(zip(index + offset, r["Version"]))


# ---------------------------------------------------------------- metriche dalle predizioni (holdout per release)

class PredictionMetrics:
    """Metriche di un modello su un insieme di righe di test, con le stesse definizioni del codice Java
    (MetricsCalculator): Kappa di Cohen, AUC con i pareggi contati a meta', NPofBX ordinando per probabilita' /
    max(Size, 1) decrescente, poi probabilita' decrescente, poi ordine del file; la classe che farebbe superare
    l'X% delle righe non viene ispezionata e l'ispezione si ferma."""

    def __init__(self, g):
        g = g.reset_index(drop=True)
        self.actual = (g.Actual == "yes").to_numpy()
        self.predicted = (g.Predicted == "yes").to_numpy()
        self.prob = g.ProbabilityYes.to_numpy(dtype=float)
        self.size = g.Size.to_numpy(dtype=float)
        idx = np.arange(len(g))
        density = self.prob / np.maximum(self.size, 1)
        self.effort_order = np.lexsort((idx, -self.prob, -density))

    def compute(self):
        a, p = self.actual, self.predicted
        tp, fp, fn, tn = (a & p).sum(), (~a & p).sum(), (a & ~p).sum(), (~a & ~p).sum()
        total = tp + fp + fn + tn
        observed = (tp + tn) / total
        chance = ((tp + fn) * (tp + fp) + (tn + fp) * (tn + fn)) / (total * total)
        out = {
            "Accuracy": observed,
            "Precision": tp / (tp + fp) if tp + fp else np.nan,
            "Recall": tp / (tp + fn),
            "Kappa": (observed - chance) / (1 - chance) if chance < 1 else 1.0,
            "AUC": self._auc(),
        }
        for x in (10, 20):
            out[f"NPofB{x}"] = npofb(self.size[self.effort_order], a[self.effort_order], x)
        return out

    def _auc(self):
        ranks = pd.Series(self.prob).rank().to_numpy()      # pareggi: rango medio = contati a meta'
        pos = self.actual.sum()
        neg = len(self.actual) - pos
        return (ranks[self.actual].sum() - pos * (pos + 1) / 2) / (pos * neg)


def npofb(size, actual, percent):
    """Classi buggy trovate / classi buggy, ispezionando nell'ordine dato entro l'X% delle righe."""
    cum = np.cumsum(size)
    inspected = cum * 100 <= cum[-1] * percent
    return actual[inspected].sum() / actual.sum()


def smallest_first(g, percent):
    """Riferimento senza modello: classi dalla piu' piccola, a parita' ordine del file."""
    g = g.reset_index(drop=True)
    order = np.lexsort((np.arange(len(g)), g.Size.to_numpy()))
    return npofb(g.Size.to_numpy(dtype=float)[order], (g.Actual == "yes").to_numpy()[order], percent)


def check_against_java(pred, holdout):
    """Le metriche ricalcolate dalle predizioni devono coincidere con ml_holdout_test.csv."""
    for row in holdout.itertuples():
        g = select(pred, row.Classifier, row.FeatureSelection, row.Balancing, row.K)
        m = PredictionMetrics(g).compute()
        for metric in METRICS:
            expected = getattr(row, metric)
            if not np.isclose(m[metric], expected, atol=1e-5, equal_nan=True):
                sys.exit(f"Valore diverso da ml_holdout_test.csv: {row.Classifier}/{row.FeatureSelection}/"
                         f"{row.Balancing}/k={row.K} {metric}: {m[metric]} != {expected}")


# ---------------------------------------------------------------- scelta del k da mostrare per IBk

def best_k(validation):
    """Per ogni configurazione di IBk, il k con la Kappa media piu' alta sul validation (a parita' AUC, poi k piu'
    piccolo). Restituisce {(feature selection, balancing): k}."""
    ibk = validation[validation.Classifier == "IBk"]
    means = ibk.groupby(["FeatureSelection", "Balancing", "K"])[["Kappa", "AUC"]].mean().reset_index()
    means["k"] = means.K.astype(int)
    best = {}
    for (fs, b), g in means.groupby(["FeatureSelection", "Balancing"]):
        g = g.sort_values(["Kappa", "AUC", "k"], ascending=[False, False, True])
        best[(fs, b)] = g.K.iloc[0]
    return best


def shown_recipes(ks):
    """Le 18 righe del grafico: (classificatore, feature selection, balancing, K), con il k migliore per IBk."""
    return [(c, fs, b, ks[(fs, b)] if c == "IBk" else "-") for c, fs, b in configurations()]


# ---------------------------------------------------------------- figure

def row_positions(groups):
    """Posizioni verticali: una riga per elemento, con uno spazio tra i classificatori."""
    ys, y, starts = [], 0.0, {}
    for c, n in groups:
        starts[c] = y
        for _ in range(n):
            ys.append(y)
            y -= 1
        y -= 0.8
    return ys, starts


def label_axes(ax, ys, labels, starts):
    ax.set_yticks(ys, labels)
    for c, start in starts.items():
        ax.annotate(c, xy=(0, start + 0.8), xycoords=("axes fraction", "data"), xytext=(-6, 0),
                    textcoords="offset points", ha="right", va="center", fontweight="bold", color=TEXT,
                    annotation_clip=False)


def draw_box(ax, values, y, color, height=0.6):
    values = values[~np.isnan(values)]
    if len(values) == 0:
        return
    bp = ax.boxplot(values, positions=[y], widths=height, patch_artist=True, **HORIZONTAL,
                    medianprops=dict(color=TEXT, linewidth=1.2), whiskerprops=dict(color=color),
                    capprops=dict(color=color),
                    flierprops=dict(marker="o", markersize=2.5, markerfacecolor=color, markeredgecolor="none",
                                    alpha=0.6))
    for box in bp["boxes"]:
        box.set(facecolor=color, alpha=0.35, edgecolor=color)
    ax.plot(values.mean(), y, "o", markersize=4, markerfacecolor="white", markeredgecolor=TEXT, zorder=3)


def reference_lines(ax, df, metric):
    if metric.startswith("NPofB"):
        level = metric[5:]
        ax.axvline(df[f"SmallestFirstNPofB{level}"].mean(), color=REFERENCE, linestyle="--", linewidth=1)


def finish(fig, axes, legend_handles_, title, note, out, name):
    info = axes[-1]
    info.axis("off")
    info.legend(handles=legend_handles_, loc="upper left", fontsize=8.5, borderaxespad=0)
    if note:
        info.text(0, 0.42, note, transform=info.transAxes, va="top", fontsize=8.5, color=TEXT, linespacing=1.5)
    fig.suptitle(title, fontsize=11, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(out / name)
    plt.close(fig)


def fig_validation(validation, cv, title, out, name, ks, kind="validation"):
    """Un pannello per metrica, una riga per configurazione (IBk con il k migliore sul validation, ks): box sui fold
    della CV oppure il valore dell'holdout. Si usa anche per i valori sul test (kind = "test")."""
    recipes = shown_recipes(ks)
    ys, starts = row_positions([(c, 6) for c in CLASSIFIERS])
    labels = []
    for c, fs, b, k in recipes:
        label = config_label(fs, b)                           # senza k: il k mostrato non e' quello scelto
        chosen = int((select(validation, c, fs, b).Chosen == "yes").sum())   # per IBk con qualunque k
        labels.append(f"{label}  [{chosen}]" if cv else label)
    fig, axes = plt.subplots(2, 4, figsize=(15, 10.5), sharey=True)
    axes = axes.ravel()
    for ax, metric in zip(axes, PANEL_METRICS):
        for y, (c, fs, b, k) in zip(ys, recipes):
            rows = select(validation, c, fs, b, None if k == "-" else k)
            values = rows[metric].to_numpy(dtype=float)
            if cv:
                draw_box(ax, values, y, COLORS[c])
            else:
                ax.plot(values, [y] * len(values), "o", markersize=7, markerfacecolor=COLORS[c],
                        markeredgecolor="white", markeredgewidth=1)
                if (select(validation, c, fs, b).Chosen == "yes").any():
                    ax.plot(values, [y] * len(values), "o", markersize=13, markerfacecolor="none",
                            markeredgecolor=TEXT, markeredgewidth=1.2)
        reference_lines(ax, validation, metric)
        ax.set_title(metric)
        ax.grid(axis="y", visible=False)
    for ax in axes[::4]:
        label_axes(ax, ys, labels, starts)
    axes[-1].tick_params(labelleft=False)
    if cv:
        n = validation.groupby(["Repetition", "Fold"]).ngroups
        unit = "validation" if kind == "validation" else "fold di test"
        handles = [Patch(facecolor=COLORS[c], alpha=0.5, edgecolor=COLORS[c], label=f"{c}: {n} {unit}")
                   for c in CLASSIFIERS]
        handles.append(Line2D([0], [0], marker="o", linestyle="", markersize=5, markerfacecolor="white",
                              markeredgecolor=TEXT, label="Media sui fold"))
        note = (f"[n] = fold in cui la configurazione è scelta\nsul validation (su {n}; per IBk con qualunque k)\n"
                "IBk: per ogni configurazione i valori del k\ncon la Kappa media più alta sul validation")
    else:
        handles = [Line2D([0], [0], marker="o", linestyle="", markersize=7, markerfacecolor=COLORS[c],
                          markeredgecolor="white", label=c) for c in CLASSIFIERS]
        handles.append(Line2D([0], [0], marker="o", linestyle="", markersize=11, markerfacecolor="none",
                              markeredgecolor=TEXT, label="Configurazione scelta"))
        note = ("Cerchio: configurazione scelta sul validation\n(per IBk con qualunque k)\n"
                "IBk: per ogni configurazione i valori del k\ncon la Kappa più alta sul validation")
    handles.append(Line2D([0], [0], color=REFERENCE, linestyle="--", label="Prima le classi più piccole"))
    if kind == "test":
        note += "\n\nValori sul test: solo per verificare la\nrobustezza della scelta, non per scegliere"
    finish(fig, axes, handles, title, note, out, name)


def fig_test(test_cv, test_holdout, out):
    """Un pannello per metrica, una riga per classificatore: box sui fold di test della CV (ricetta scelta in ogni
    fold) e rombo per il test dell'holdout (ricetta scelta sul validation 8-9)."""
    ys, _ = row_positions([(c, 1) for c in CLASSIFIERS])
    fig, axes = plt.subplots(2, 4, figsize=(15, 7.2), sharey=True)
    axes = axes.ravel()
    for ax, metric in zip(axes, PANEL_METRICS):
        for y, c in zip(ys, CLASSIFIERS):
            draw_box(ax, test_cv[test_cv.Classifier == c][metric].to_numpy(dtype=float), y + 0.17, COLORS[c],
                     height=0.3)
            h = test_holdout[test_holdout.Classifier == c][metric].to_numpy(dtype=float)
            ax.plot(h, [y - 0.22] * len(h), "D", markersize=8, markerfacecolor=COLORS[c], markeredgecolor="white",
                    markeredgewidth=1, zorder=3)
        if metric.startswith("NPofB"):
            level = metric[5:]
            ax.axvline(test_cv[f"SmallestFirstNPofB{level}"].mean(), color=REFERENCE, linestyle="--", linewidth=1)
            ax.axvline(test_holdout[f"SmallestFirstNPofB{level}"].iloc[0], color=REFERENCE, linestyle=":",
                       linewidth=1.2)
        ax.set_title(metric)
        ax.grid(axis="y", visible=False)
        ax.set_ylim(ys[-1] - 0.6, ys[0] + 0.6)
    for ax in axes[::4]:
        ax.set_yticks(ys, CLASSIFIERS)
    n = test_cv.groupby(["Repetition", "Fold"]).ngroups
    handles = [Patch(facecolor=COLORS[c], alpha=0.5, edgecolor=COLORS[c], label=f"{c}: {n} fold di test della CV")
               for c in CLASSIFIERS]
    handles += [Line2D([0], [0], marker="o", linestyle="", markersize=5, markerfacecolor="white",
                       markeredgecolor=TEXT, label="Media sui fold della CV"),
                Line2D([0], [0], marker="D", linestyle="", markersize=7, markerfacecolor=TEXT_2,
                       markeredgecolor="white", label="Test dell'holdout"),
                Line2D([0], [0], color=REFERENCE, linestyle="--", label="Prima le classi più piccole (CV)"),
                Line2D([0], [0], color=REFERENCE, linestyle=":", label="Prima le classi più piccole (holdout)")]
    lines = ["Configurazioni scelte sul validation"]
    for c in CLASSIFIERS:
        h = test_holdout[test_holdout.Classifier == c].iloc[0]
        counts = test_cv[test_cv.Classifier == c].groupby(["FeatureSelection", "Balancing"]).size()
        (fs, b), m = counts.idxmax(), counts.max()
        lines += [c, f"   holdout: {config_label(h.FeatureSelection, h.Balancing)}",
                  f"   CV, la più scelta: {config_label(fs, b)} ({m}/{counts.sum()} fold)"]
    finish(fig, axes, handles, "Test: la ricetta scelta sul validation per ogni classificatore",
           "\n".join(lines), out, "test.png")


def per_release(pred, names):
    rows = []
    for rel, gr in pred.groupby("ReleaseID"):
        first = None
        for (c, fs, b, k), g in gr.groupby(["Classifier", "FeatureSelection", "Balancing", "K"], sort=False):
            m = PredictionMetrics(g).compute()
            rows.append(dict(ReleaseID=rel, Version=names.get(rel, ""), Classifier=c, FeatureSelection=fs,
                             Balancing=b, K=k, Rows=len(g), Buggy=int((g.Actual == "yes").sum()), **m))
            first = g if first is None else first
        rows.append(dict(ReleaseID=rel, Version=names.get(rel, ""), Classifier="SmallestFirst", FeatureSelection="-",
                         Balancing="-", K="-", Rows=len(first), Buggy=int((first.Actual == "yes").sum()),
                         NPofB10=smallest_first(first, 10), NPofB20=smallest_first(first, 20)))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- main

def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("output")
    plots = out / "plots"
    plots.mkdir(parents=True, exist_ok=True)

    validation_cv = read(out, "ml_cv_validation.csv")
    validation_holdout = read(out, "ml_holdout_validation.csv")
    test_cv = read(out, "ml_cv_test.csv")
    test_holdout = read(out, "ml_holdout_test.csv")
    pred = read(out, "ml_holdout_predictions.csv")
    chosen_cv = test_cv[test_cv.Chosen == "yes"]
    chosen_holdout = test_holdout[test_holdout.Chosen == "yes"]
    check_against_java(pred, chosen_holdout)

    # il k di IBk da mostrare si decide sul validation e vale anche per i grafici del test
    ks_cv, ks_holdout = best_k(validation_cv), best_k(validation_holdout)
    fig_validation(validation_cv, True, "10×10 CV: tutte le ricette sulle validation interne dei fold", plots,
                   "validazione_cv.png", ks_cv)
    fig_validation(validation_holdout, False, "Ordered holdout: tutte le ricette sul validation (training release "
                                              "1–7, validation 8–9)", plots, "validazione_holdout.png", ks_holdout)
    fig_test(chosen_cv, chosen_holdout, plots)
    fig_validation(test_cv, True, "10×10 CV: tutte le ricette sui fold di test (robustezza della scelta fatta sul "
                                  "validation)", plots, "robustezza_cv.png", ks_cv, kind="test")
    fig_validation(test_holdout, False, "Ordered holdout: tutte le ricette sul test, release 10–11 (robustezza della "
                                        "scelta fatta sul validation)", plots, "robustezza_holdout.png", ks_holdout, kind="test")

    per_release(pred, release_names(out)).to_csv(out / "holdout_per_release.csv", index=False,
                                                 float_format="%.6f")
    print(f"Grafici scritti in {plots.resolve()}, tabella per release in {out.resolve()}")


if __name__ == "__main__":
    main()