#!/usr/bin/env python3
"""Grafici della Milestone 2 a partire dai file ml_*.csv del passo `ml`.

Uso:
    python3 analysis/plots.py [cartella_output]

La cartella di default e' `output`. I grafici (PNG) vengono scritti in `<cartella_output>/plots/`; la tabella per release
in `<cartella_output>/`, accanto agli altri CSV.

Ogni esperimento (classificatore, feature selection, balancing e, per IBk, valore di k) ha un solo risultato per
validazione: nella 10x10 CV la media delle metriche sui 100 fold di test, nell'ordered holdout il valore sul test.

Figure prodotte (per <validazione> = cv, holdout):
  risultati_<validazione>.png         Kappa, AUC e NPofB20 delle 18 configurazioni; per IBk un punto per ogni k
  risultati_<validazione>_altre.png   Accuracy, Precision, Recall e NPofB10 (appendice)
  ibk_k.png                           IBk: metriche al variare di k, per ogni coppia di tecniche
  effetto_tecniche.png                differenza di ogni configurazione rispetto alla baseline del classificatore
  cv_vs_holdout.png                   Kappa e NPofB20 dei 60 esperimenti: CV contro holdout
  holdout_per_release.png             metriche sul test separate per release (le baseline dei classificatori)

Tabella prodotta in <cartella_output>/:
  holdout_per_release.csv             le stesse metriche per tutti gli esperimenti e il riferimento senza modello
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

# ---------------------------------------------------------------- stile

CLASSIFIERS = ["RandomForest", "NaiveBayes", "IBk"]
COLORS = {"RandomForest": "#257de0", "NaiveBayes": "#f47230", "IBk": "#00b894"}
BALANCING_COLORS = {"NONE": "#008a17", "UNDERSAMPLING": "#6a4ce2", "SMOTE": "#ec4647"}
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"
REFERENCE = "#8c8c8c"

METRICS = ["Accuracy", "Precision", "Recall", "AUC", "Kappa", "NPofB10", "NPofB20"]
MAIN_METRICS = ["Kappa", "AUC", "NPofB20"]
OTHER_METRICS = ["Accuracy", "Precision", "Recall", "NPofB10"]
FEATURE_SELECTION = ["NONE", "CFS"]
BALANCING = ["NONE", "UNDERSAMPLING", "SMOTE"]
VALIDATIONS = {"cv": "10×10 CV (media sui 100 fold di test)", "holdout": "Ordered holdout (test: release 10–11)"}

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


def k_values(df):
    return sorted(int(k) for k in df[df.Classifier == "IBk"].K.unique())


def legend_handles():
    return [Line2D([0], [0], marker="o", linestyle="", markersize=7, markerfacecolor=COLORS[c],
                   markeredgecolor=COLORS[c], label=c) for c in CLASSIFIERS]


# ---------------------------------------------------------------- lettura

def read(out, name):
    path = out / name
    if not path.exists():
        sys.exit(f"File mancante: {path} (eseguire prima il passo ml)")
    # round_trip: legge i double esattamente come li ha scritti Java (serve ai pareggi di AUC e NPofBX)
    return pd.read_csv(path, na_values="?", dtype={"K": str}, keep_default_na=False, float_precision="round_trip")


def results(out):
    """Risultati delle due validazioni con le stesse colonne: una per metrica e i riferimenti di NPofBX."""
    cv = read(out, "ml_cv_results.csv")
    for m in METRICS:
        cv[m] = cv[f"{m}_Mean"]
    return {"cv": cv, "holdout": read(out, "ml_holdout_results.csv")}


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
    """Le metriche ricalcolate dalle predizioni devono coincidere con ml_holdout_results.csv."""
    for row in holdout.itertuples():
        g = select(pred, row.Classifier, row.FeatureSelection, row.Balancing, row.K)
        m = PredictionMetrics(g).compute()
        for metric in METRICS:
            expected = getattr(row, metric)
            if not np.isclose(m[metric], expected, atol=1e-5, equal_nan=True):
                sys.exit(f"Valore diverso da ml_holdout_results.csv: {row.Classifier}/{row.FeatureSelection}/"
                         f"{row.Balancing}/k={row.K} {metric}: {m[metric]} != {expected}")


# ---------------------------------------------------------------- figure

def fig_results(res, metrics, name, title, out):
    """Una riga per configurazione; per IBk un punto per ogni k, uniti da una linea."""
    fig, axes = plt.subplots(1, len(metrics), figsize=(3.4 * len(metrics) + 1.8, 6.0), sharey=True)
    axes = np.atleast_1d(axes)
    ys, labels = [], []
    y = 0
    for c in CLASSIFIERS:
        for fs in FEATURE_SELECTION:
            for b in BALANCING:
                ys.append(y)
                labels.append(config_label(fs, b))
                y -= 1
        y -= 0.7
    for ax, metric in zip(axes, metrics):
        for yy, (c, fs, b) in zip(ys, configurations()):
            rows = select(res, c, fs, b)
            values = rows[metric].to_numpy(dtype=float)
            if c == "IBk":
                ax.plot([values.min(), values.max()], [yy, yy], color=COLORS[c], linewidth=1, alpha=0.6)
                ax.plot(values, [yy] * len(values), "o", markersize=4.5, markerfacecolor="white",
                        markeredgecolor=COLORS[c], markeredgewidth=1.2)
            else:
                ax.plot(values, [yy], "o", markersize=7, markerfacecolor=COLORS[c], markeredgecolor="white",
                        markeredgewidth=1)
        if metric.startswith("NPofB"):
            x = metric[5:]
            ax.axvline(res[f"SmallestFirstNPofB{x}"].iloc[0], color=REFERENCE, linestyle="--", linewidth=1)
            ax.axvline(res[f"OptimalNPofB{x}"].iloc[0], color=REFERENCE, linestyle=":", linewidth=1.2)
        ax.set_title(metric)
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(ys, labels)
    for c, start in zip(CLASSIFIERS, ys[::6]):
        axes[0].annotate(c, xy=(0, start + 0.75), xycoords=("axes fraction", "data"), xytext=(-6, 0),
                         textcoords="offset points", ha="right", va="center", fontweight="bold", color=TEXT,
                         annotation_clip=False)
    handles = legend_handles() + [
        Line2D([0], [0], marker="o", linestyle="-", markersize=4.5, markerfacecolor="white",
               markeredgecolor=COLORS["IBk"], color=COLORS["IBk"], linewidth=1,
               label="IBk: un punto per ogni k (dettaglio in ibk_k.png)")]
    if any(m.startswith("NPofB") for m in metrics):
        handles += [Line2D([0], [0], color=REFERENCE, linestyle="--", label="Prima le classi più piccole"),
                    Line2D([0], [0], color=REFERENCE, linestyle=":", label="Ottimo")]
    fig.legend(handles=handles, loc="lower center", ncol=3, bbox_to_anchor=(0.5, -0.08), fontsize=8.5)
    fig.suptitle(title, fontsize=11, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(out / name)
    plt.close(fig)


def fig_ibk(res, out):
    ks = k_values(res["holdout"])
    fig, axes = plt.subplots(2, 3, figsize=(12, 6.6), sharex=True)
    for row, (key, title) in enumerate(VALIDATIONS.items()):
        for col, metric in enumerate(MAIN_METRICS):
            ax = axes[row, col]
            for fs in FEATURE_SELECTION:
                for b in BALANCING:
                    rows = select(res[key], "IBk", fs, b)
                    rows = rows.assign(k=rows.K.astype(int)).sort_values("k")
                    ax.plot(rows.k, rows[metric], linestyle="--" if fs == "CFS" else "-",
                            marker="s" if fs == "CFS" else "o", markersize=4, linewidth=1.6,
                            color=BALANCING_COLORS[b])
            if metric.startswith("NPofB"):
                ax.axhline(res[key][f"SmallestFirstNPofB{metric[5:]}"].iloc[0], color=REFERENCE, linestyle=":",
                           linewidth=1)
            ax.set_title(f"{metric} · {'CV' if key == 'cv' else 'holdout'}", loc="left")
            ax.set_xticks(ks)
            if row == 1:
                ax.set_xlabel("k")
    handles = [Line2D([0], [0], color=BALANCING_COLORS[b], linewidth=2, label=config_label("NONE", b)
                      .replace("Baseline", "Nessun balancing")) for b in BALANCING]
    handles += [Line2D([0], [0], color=TEXT_2, linestyle="-", marker="o", markersize=4, label="Senza feature selection"),
                Line2D([0], [0], color=TEXT_2, linestyle="--", marker="s", markersize=4, label="CFS"),
                Line2D([0], [0], color=REFERENCE, linestyle=":", label="Prima le classi più piccole (NPofB20)")]
    fig.legend(handles=handles, loc="lower center", ncol=3, bbox_to_anchor=(0.5, -0.06), fontsize=8.5)
    fig.suptitle("IBk: effetto di k per ogni coppia di tecniche (riga in alto: 10×10 CV; in basso: ordered holdout)",
                 fontsize=11, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(out / "ibk_k.png")
    plt.close(fig)


def technique_effects(res):
    """Differenza configurazione - baseline dello stesso classificatore (per IBk a parita' di k, poi media sui k)."""
    rows = []
    for c in CLASSIFIERS:
        for fs in FEATURE_SELECTION:
            for b in BALANCING:
                if fs == "NONE" and b == "NONE":
                    continue
                diffs = []
                for metric in METRICS:
                    conf = select(res, c, fs, b).set_index("K")[metric]
                    base = select(res, c, "NONE", "NONE").set_index("K")[metric]
                    diffs.append((conf - base.reindex(conf.index)).mean())
                rows.append(((c, fs, b), diffs))
    return rows


def fig_techniques(res, out):
    cmap = LinearSegmentedColormap.from_list("div", ["#a32a2b", "#ec4647", "#efefef", "#257de0", "#0f4a96"])
    norm = TwoSlopeNorm(vmin=-0.3, vcenter=0, vmax=0.3)
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.4), sharey=True)
    labels = []
    for ax, (key, title) in zip(axes, VALIDATIONS.items()):
        effects = technique_effects(res[key])
        grid = np.array([d for _, d in effects])
        labels = [f"{c}{' (media sui k)' if c == 'IBk' else ''} · {config_label(fs, b)}" for (c, fs, b), _ in effects]
        ax.imshow(grid, cmap=cmap, norm=norm, aspect="auto")
        for i in range(grid.shape[0]):
            for j in range(grid.shape[1]):
                v = grid[i, j]
                ax.text(j, i, "0.000" if round(v, 3) == 0 else f"{v:+.3f}", ha="center", va="center", fontsize=8,
                        color="white" if abs(v) > 0.12 else TEXT)
        for k in (5, 10):
            ax.axhline(k - 0.5, color="white", linewidth=3)
        ax.set_xticks(range(len(METRICS)), METRICS, rotation=30, ha="right")
        ax.set_title(title, loc="left")
        ax.grid(False)
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0)
    axes[0].set_yticks(range(len(labels)), labels)
    sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
    cb = fig.colorbar(sm, ax=axes, fraction=0.025, pad=0.02)
    cb.set_label("Differenza rispetto alla baseline dello stesso classificatore")
    cb.outline.set_visible(False)
    fig.suptitle("Effetto di feature selection e balancing (configurazione − baseline; per IBk a parità di k, "
                 "media sugli 8 valori)", fontsize=11, x=0.01, ha="left")
    fig.savefig(out / "effetto_tecniche.png")
    plt.close(fig)


def fig_cv_vs_holdout(res, out):
    cv = res["cv"].set_index(["Classifier", "FeatureSelection", "Balancing", "K"])
    ho = res["holdout"].set_index(["Classifier", "FeatureSelection", "Balancing", "K"])
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.8))
    for ax, metric in zip(axes, ("Kappa", "NPofB20")):
        x = cv[metric]
        y = ho[metric].reindex(x.index)
        for c in CLASSIFIERS:
            sel = x.index.get_level_values(0) == c
            ax.plot(x[sel], y[sel], "o", markersize=6 if c != "IBk" else 4.5,
                    markerfacecolor=COLORS[c], markeredgecolor="white", markeredgewidth=0.8)
        lo = min(x.min(), y.min()) - 0.03
        hi = max(x.max(), y.max()) + 0.03
        ax.plot([lo, hi], [lo, hi], color=REFERENCE, linestyle="--", linewidth=1)
        ax.annotate("CV = holdout", xy=(lo + 0.62 * (hi - lo), lo + 0.62 * (hi - lo)), xytext=(6, -6),
                    textcoords="offset points", ha="left", va="top", rotation=45, rotation_mode="anchor",
                    color=TEXT_2, fontsize=8)
        rho = x.corr(y, method="spearman")
        ax.set_title(f"{metric}   (Spearman ρ = {rho:.2f})", loc="left")
        ax.set_xlabel("Media sui 100 fold della CV")
        ax.set_ylabel("Test dell'holdout (release 10–11)")
        ax.set_xlim(lo, hi)
        ax.set_ylim(lo, hi)
        ax.set_aspect("equal")
    axes[1].legend(handles=legend_handles(), loc="lower right")
    fig.suptitle(f"I {len(x)} esperimenti: CV contro ordered holdout", fontsize=11, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(out / "cv_vs_holdout.png")
    plt.close(fig)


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


def fig_per_release(table, out):
    releases = sorted(table.ReleaseID.unique())
    names = {r: (table[table.ReleaseID == r].Version.iloc[0] or f"Release {r}") for r in releases}
    baselines = [("RandomForest", "-"), ("NaiveBayes", "-"), ("IBk", "1")]
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 4.2))
    for ax, metric in zip(axes, ("Kappa", "NPofB20")):
        for c, k in baselines:
            sel = (table.Classifier == c) & (table.FeatureSelection == "NONE") & (table.Balancing == "NONE") \
                  & (table.K == k)
            v = [table[sel & (table.ReleaseID == r)][metric].iloc[0] for r in releases]
            ax.plot(range(len(releases)), v, "-o", color=COLORS[c], linewidth=2, markersize=7,
                    markeredgecolor="white", markeredgewidth=1)
            ax.annotate(f"{c} baseline" + (" (k=1)" if c == "IBk" else ""), xy=(len(releases) - 1, v[-1]),
                        xytext=(8, 0), textcoords="offset points", va="center", fontsize=8, color=TEXT)
        if metric == "NPofB20":
            v = [table[(table.ReleaseID == r) & (table.Classifier == "SmallestFirst")][metric].iloc[0]
                 for r in releases]
            ax.plot(range(len(releases)), v, "--", color=REFERENCE, linewidth=1.2)
            ax.annotate("Prima le classi più piccole", xy=(len(releases) - 1, v[-1]), xytext=(8, 0),
                        textcoords="offset points", va="center", fontsize=8, color=TEXT_2)
        ax.set_xticks(range(len(releases)), [f"{names[r]}\n(ReleaseID {r})" for r in releases])
        ax.set_xlim(-0.3, len(releases) - 1 + 1.4)
        ax.set_title(metric, loc="left")
        ax.grid(axis="x", visible=False)
    fig.suptitle("Holdout: baseline dei classificatori su ciascuna release di test", fontsize=11, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(out / "holdout_per_release.png")
    plt.close(fig)


# ---------------------------------------------------------------- main

def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("output")
    plots = out / "plots"
    plots.mkdir(parents=True, exist_ok=True)

    res = results(out)
    pred = read(out, "ml_holdout_predictions.csv")
    check_against_java(pred, res["holdout"])

    for key, title in VALIDATIONS.items():
        fig_results(res[key], MAIN_METRICS, f"risultati_{key}.png", title, plots)
        fig_results(res[key], OTHER_METRICS, f"risultati_{key}_altre.png", f"{title}: altre metriche", plots)
    fig_ibk(res, plots)
    fig_techniques(res, plots)
    fig_cv_vs_holdout(res, plots)

    table = per_release(pred, release_names(out))
    table.to_csv(out / "holdout_per_release.csv", index=False, float_format="%.6f")
    fig_per_release(table, plots)
    print(f"Grafici scritti in {plots.resolve()}, tabella per release in {out.resolve()}")


if __name__ == "__main__":
    main()
