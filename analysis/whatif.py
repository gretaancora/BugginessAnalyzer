#!/usr/bin/env python3
"""Tabelle della Milestone 3 (analisi what-if) a partire dai file del passo `whatif`.

Uso:
    python3 analysis/whatif.py [cartella_output] [progetto]

Default: cartella `output`, progetto `OPENJPA`. File letti da <cartella_output>/:
  <progetto>_dataset.csv      dataset A (passo labeling)
  <progetto>_dataset_B.csv    dataset B: le classi di B+ (NSmells > 0) con NSmells forzato a 0 (passo whatif)
  <progetto>_dataset_C.csv    dataset C: le classi con NSmells = 0 in A (passo whatif)
  whatif_table.csv            classi buggy reali (Actual) e predette (Estimated) in A, B+, B e C (passo whatif)
  whatif_prevented.csv        classi buggy evitate azzerando gli smell (passo whatif)
  whatif_predictions.csv      predizioni per riga di B+ con e senza smell (passo whatif)

File scritti in <cartella_output>/:
  whatif_correlations.csv     per ogni metrica la media in A, B e C e, su A, la correlazione di Spearman con NSmells e
                              con la difettosita' (Buggy = 1/0), con p-value e numero di righe usate
  whatif_correlations.tex     la stessa tabella in LaTeX; * = correlazione significativa (p < 0,05)
  whatif_table.tex            tabella Actual (A) / Estimated (E) per i dataset A, B+, B e C
  whatif_metrics.tex          metriche del BClassifierA su A, B+ e C rispetto alle etichette vere
  whatif_prevented.tex        le tre misure delle classi buggy evitate (in totale, in proporzione, tra le prevenibili)
  whatif_partial_correlation.csv  Spearman parziale tra NSmells e difettosita' a parita' di Size
  whatif_size_bins.csv / .tex quota di righe buggy per fascia di Size, con smell (B+) e senza (C)
  whatif_flips.csv / .tex     righe buggy di B+ per numero di smell e quante sono evitate azzerando gli smell
  whatif_flip_groups.csv      righe di B+ divise per cambio di predizione (yes->no, no->yes, invariata)
  whatif_probability_shift.csv  variazione della probabilita' predetta (B - B+) per righe buggy e non buggy

Scelte:
  - correlazione di Spearman: le metriche sono molto asimmetriche e Spearman dipende solo dall'ordine dei valori;
  - le correlazioni si calcolano su A (tutte le righe classe-release); per ogni coppia si usano le righe in cui
    entrambi i valori ci sono (CBO e FanIn mancano per le annotazioni);
  - le medie ignorano i valori mancanti; in B la media di NSmells e' 0 per costruzione e le altre medie sono quelle
    di B+.
Le tabelle LaTeX usano booktabs e la virgola decimale.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

NOT_FEATURES = ["Project", "Class", "ReleaseID", "Buggy"]
NSMELLS = "NSmells"
ALPHA = 0.05
SIZE_BINS = [0, 20, 50, 100, 200, 500, np.inf]
SIZE_LABELS = ["0-20", "21-50", "51-100", "101-200", "201-500", ">500"]
NSMELLS_BINS = [0, 1, 2, 5, 10, 20, np.inf]
NSMELLS_LABELS = ["1", "2", "3-5", "6-10", "11-20", ">20"]


# ---------------------------------------------------------------- lettura

def read_dataset(path: Path) -> pd.DataFrame:
    if not path.exists():
        sys.exit(f"File mancante: {path} (eseguire prima il passo whatif)")
    return pd.read_csv(path, na_values="?", keep_default_na=False)


def features(df: pd.DataFrame) -> list:
    """Le metriche nell'ordine del dataset, con NSmells in fondo."""
    cols = [c for c in df.columns if c not in NOT_FEATURES and c != NSMELLS]
    return cols + [NSMELLS]


# ---------------------------------------------------------------- correlazioni

def spearman(x: pd.Series, y: pd.Series):
    """Rho di Spearman, p-value e righe usate, sulle sole righe in cui entrambi i valori ci sono."""
    pair = pd.concat([x, y], axis=1).dropna()
    n = len(pair)
    if n < 3 or pair.iloc[:, 0].nunique() < 2 or pair.iloc[:, 1].nunique() < 2:
        return np.nan, np.nan, n
    rho, p = spearmanr(pair.iloc[:, 0], pair.iloc[:, 1])
    return float(rho), float(p), n


def correlation_table(a: pd.DataFrame, b: pd.DataFrame, c: pd.DataFrame) -> pd.DataFrame:
    buggy = (a["Buggy"] == "yes").astype(int)
    rows = []
    for f in features(a):
        if f == NSMELLS:
            rho_s, p_s, n_s = np.nan, np.nan, int(a[f].notna().sum())
        else:
            rho_s, p_s, n_s = spearman(a[f], a[NSMELLS])
        rho_d, p_d, n_d = spearman(a[f], buggy)
        rows.append({
            "Variable": f,
            "MeanA": a[f].mean(), "MeanB": b[f].mean(), "MeanC": c[f].mean(),
            "RhoNSmells": rho_s, "PNSmells": p_s, "NNSmells": n_s,
            "RhoDefectiveness": rho_d, "PDefectiveness": p_d, "NDefectiveness": n_d,
        })
    return pd.DataFrame(rows)


def partial_spearman(x: pd.Series, y: pd.Series, control: pd.Series) -> float:
    """Spearman parziale: correlazione tra i residui dei ranghi di x e y dopo la regressione sui ranghi di control."""
    pair = pd.concat([x, y, control], axis=1).dropna()
    ranks = pair.rank().to_numpy()
    design = np.column_stack([np.ones(len(ranks)), ranks[:, 2]])

    def residual(v):
        return v - design @ np.linalg.lstsq(design, v, rcond=None)[0]

    return float(np.corrcoef(residual(ranks[:, 0]), residual(ranks[:, 1]))[0, 1])


def size_bins_table(a: pd.DataFrame) -> pd.DataFrame:
    """Quota di righe buggy per fascia di Size, separando le righe con smell (B+) da quelle senza (C)."""
    d = pd.DataFrame({"Size": a["Size"], "Smelly": a[NSMELLS] > 0, "Buggy": (a["Buggy"] == "yes").astype(int)})
    d = d[a[NSMELLS].notna()]
    d["Bin"] = pd.cut(d["Size"], SIZE_BINS, labels=SIZE_LABELS, right=True, include_lowest=True)
    rows = []
    for label in SIZE_LABELS:
        g = d[d["Bin"] == label]
        row = {"SizeBin": label}
        for name, smelly in [("C", False), ("Bplus", True)]:
            s = g[g["Smelly"] == smelly]
            row[f"Rows{name}"] = len(s)
            row[f"Buggy{name}"] = int(s["Buggy"].sum())
            row[f"BuggyRate{name}"] = s["Buggy"].mean() if len(s) else np.nan
        rows.append(row)
    return pd.DataFrame(rows)


def flips_table(pred: pd.DataFrame) -> pd.DataFrame:
    """Righe buggy di B+ per numero di smell: quante sono evitate (predette buggy in B+ e non in B)."""
    buggy = pred[pred["Actual"] == "yes"].copy()
    buggy["Avoided"] = (buggy["PredictedBplus"] == "yes") & (buggy["PredictedB"] == "no")
    buggy["Bin"] = pd.cut(buggy[NSMELLS], NSMELLS_BINS, labels=NSMELLS_LABELS, right=True)
    rows = []
    for label in NSMELLS_LABELS:
        g = buggy[buggy["Bin"] == label]
        rows.append({"NSmellsBin": label, "Buggy": len(g), "Avoided": int(g["Avoided"].sum()),
                     "AvoidedRate": g["Avoided"].mean() if len(g) else np.nan,
                     "MedianSize": g["Size"].median() if len(g) else np.nan})
    return pd.DataFrame(rows)


def flip_groups(pred: pd.DataFrame) -> pd.DataFrame:
    """Le righe di B+ divise per cambio di predizione azzerando gli smell, con NSmells e Size tipici."""
    change = np.select([(pred["PredictedBplus"] == "yes") & (pred["PredictedB"] == "no"),
                        (pred["PredictedBplus"] == "no") & (pred["PredictedB"] == "yes")],
                       ["yes->no", "no->yes"], "invariata")
    rows = []
    for name in ["yes->no", "no->yes", "invariata"]:
        g = pred[change == name]
        rows.append({"Change": name, "Rows": len(g), "ActuallyBuggy": int((g["Actual"] == "yes").sum()),
                     "MedianNSmells": g[NSMELLS].median(), "MedianSize": g["Size"].median(),
                     "MeanProbabilityBplus": g["ProbabilityBplus"].mean(),
                     "MeanProbabilityB": g["ProbabilityB"].mean()})
    return pd.DataFrame(rows)


def probability_shift(pred: pd.DataFrame) -> pd.DataFrame:
    """Variazione media della probabilita' predetta (B - B+) per le righe davvero buggy e non buggy di B+."""
    d = pred["ProbabilityB"] - pred["ProbabilityBplus"]
    rows = []
    for actual in ["yes", "no"]:
        s = d[pred["Actual"] == actual]
        rows.append({"Actual": actual, "Rows": len(s), "MeanShift": s.mean(), "MedianShift": s.median(),
                     "Increased": int((s > 0).sum()), "Decreased": int((s < 0).sum()),
                     "Unchanged": int((s == 0).sum())})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- formato LaTeX

def it(x: float, decimals: int) -> str:
    """Numero con la virgola decimale."""
    return f"{x:.{decimals}f}".replace(".", ",")


def mean_cell(x: float) -> str:
    if np.isnan(x):
        return "--"
    if abs(x) >= 100:
        return it(x, 0)
    if abs(x) >= 10:
        return it(x, 1)
    return it(x, 2)


def rho_cell(rho: float, p: float) -> str:
    if np.isnan(rho):
        return "--"
    text = it(abs(rho), 2)
    if round(rho, 2) < 0:
        text = "$-$" + text
    return text + ("*" if p < ALPHA else "")


def tex_name(name: str) -> str:
    return name.replace("_", r"\_")


def correlations_tex(t: pd.DataFrame) -> str:
    lines = [
        r"\begin{tabular}{lrrrrr}",
        r"\toprule",
        r" & \multicolumn{3}{c}{Media} & \multicolumn{2}{c}{Correlazione ($\rho$)} \\",
        r"\cmidrule(lr){2-4}\cmidrule(lr){5-6}",
        r"Metrica & A & B & C & NSmells & Difettosit\`a \\",
        r"\midrule",
    ]
    for _, r in t.iterrows():
        lines.append(f"{tex_name(r['Variable'])} & {mean_cell(r['MeanA'])} & {mean_cell(r['MeanB'])} & "
                     f"{mean_cell(r['MeanC'])} & {rho_cell(r['RhoNSmells'], r['PNSmells'])} & "
                     f"{rho_cell(r['RhoDefectiveness'], r['PDefectiveness'])} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", ""]
    return "\n".join(lines)


def ae_tex(table: pd.DataFrame) -> str:
    d = table.set_index("Dataset")

    def v(name, col):
        x = d.loc[name, col]
        return "--" if pd.isna(x) else str(int(x))

    lines = [
        r"\begin{tabular}{ccccccc}",
        r"\toprule",
        r"\multicolumn{2}{c}{Dataset A} & \multicolumn{2}{c}{Dataset B+} & Dataset B & "
        r"\multicolumn{2}{c}{Dataset C} \\",
        r"\cmidrule(lr){1-2}\cmidrule(lr){3-4}\cmidrule(lr){5-5}\cmidrule(lr){6-7}",
        r"A & E & A & E & E & A & E \\",
        r"\midrule",
        f"{v('A', 'Actual')} & {v('A', 'Estimated')} & {v('B+', 'Actual')} & {v('B+', 'Estimated')} & "
        f"{v('B', 'Estimated')} & {v('C', 'Actual')} & {v('C', 'Estimated')} \\\\",
        r"\bottomrule",
        r"\end{tabular}",
        "",
    ]
    return "\n".join(lines)


def metrics_tex(table: pd.DataFrame) -> str:
    lines = [
        r"\begin{tabular}{lrrrrrrr}",
        r"\toprule",
        r"Dataset & Righe & Actual & Estimated & Precision & Recall & Kappa & AUC \\",
        r"\midrule",
    ]
    for _, r in table[table["Dataset"] != "B"].iterrows():
        lines.append(f"{r['Dataset']} & {int(r['Rows'])} & {int(r['Actual'])} & {int(r['Estimated'])} & "
                     f"{it(r['Precision'], 3)} & {it(r['Recall'], 3)} & {it(r['Kappa'], 3)} & "
                     f"{it(r['AUC'], 3)} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", ""]
    return "\n".join(lines)


def prevented_tex(p: dict) -> str:
    prevented = int(p["Prevented"])
    lines = [
        r"\begin{tabular}{lrl}",
        r"\toprule",
        r"Misura & Valore & Calcolo \\",
        r"\midrule",
        f"In totale & {prevented} & Actual(B+) $-$ Estimated(B) = {int(p['ActualBplus'])} $-$ "
        f"{int(p['EstimatedB'])} \\\\",
        f"In proporzione & {it(100 * p['PreventedOverA'], 1)}\\% & {prevented} / Actual(A) = {prevented} / "
        f"{int(p['ActualA'])} \\\\",
        f"Tra le prevenibili & {it(100 * p['PreventedOverBplus'], 1)}\\% & {prevented} / Actual(B+) = "
        f"{prevented} / {int(p['ActualBplus'])} \\\\",
        r"\bottomrule",
        r"\end{tabular}",
        "",
    ]
    return "\n".join(lines)


def label_tex(label: str) -> str:
    return label.replace(">", "$>$")


def rate_cell(rows: int, rate: float) -> str:
    return "--" if rows == 0 else it(100 * rate, 1) + r"\%"


def size_bins_tex(t: pd.DataFrame) -> str:
    lines = [
        r"\begin{tabular}{lrrrr}",
        r"\toprule",
        r" & \multicolumn{2}{c}{Senza smell (C)} & \multicolumn{2}{c}{Con smell (B+)} \\",
        r"\cmidrule(lr){2-3}\cmidrule(lr){4-5}",
        r"Size & Righe & Buggy & Righe & Buggy \\",
        r"\midrule",
    ]
    for _, r in t.iterrows():
        lines.append(f"{label_tex(r['SizeBin'])} & {int(r['RowsC'])} & {rate_cell(r['RowsC'], r['BuggyRateC'])} & "
                     f"{int(r['RowsBplus'])} & {rate_cell(r['RowsBplus'], r['BuggyRateBplus'])} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", ""]
    return "\n".join(lines)


def flips_tex(t: pd.DataFrame) -> str:
    lines = [
        r"\begin{tabular}{lrrrr}",
        r"\toprule",
        r"NSmells & Buggy in B+ & Evitate & Quota evitata & Size mediana \\",
        r"\midrule",
    ]
    for _, r in t.iterrows():
        median = "--" if np.isnan(r["MedianSize"]) else it(r["MedianSize"], 0)
        lines.append(f"{label_tex(r['NSmellsBin'])} & {int(r['Buggy'])} & {int(r['Avoided'])} & "
                     f"{rate_cell(r['Buggy'], r['AvoidedRate'])} & {median} \\\\")
    lines.append(r"\midrule")
    lines.append(f"Totale & {int(t['Buggy'].sum())} & {int(t['Avoided'].sum())} & "
                 f"{rate_cell(t['Buggy'].sum(), t['Avoided'].sum() / t['Buggy'].sum())} & \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- main

def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("output")
    project = sys.argv[2] if len(sys.argv) > 2 else "OPENJPA"
    a = read_dataset(out / f"{project}_dataset.csv")
    b = read_dataset(out / f"{project}_dataset_B.csv")
    c = read_dataset(out / f"{project}_dataset_C.csv")

    corr = correlation_table(a, b, c)
    corr.to_csv(out / "whatif_correlations.csv", index=False, float_format="%.6f", na_rep="?")
    (out / "whatif_correlations.tex").write_text(correlations_tex(corr), encoding="utf-8")
    print(f"A: {len(a)} righe, B: {len(b)}, C: {len(c)}")
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(corr[["Variable", "MeanA", "MeanB", "MeanC", "RhoNSmells", "PNSmells", "RhoDefectiveness",
                    "PDefectiveness"]].round(3).to_string(index=False))

    partial = partial_spearman(a[NSMELLS], (a["Buggy"] == "yes").astype(int), a["Size"])
    pd.DataFrame([{"Variable": NSMELLS, "Target": "Defectiveness", "Control": "Size", "PartialRho": partial}]) \
        .to_csv(out / "whatif_partial_correlation.csv", index=False, float_format="%.6f")
    print(f"\nSpearman parziale NSmells-difettosita' a parita' di Size: {partial:.3f}")
    bins = size_bins_table(a)
    bins.to_csv(out / "whatif_size_bins.csv", index=False, float_format="%.6f", na_rep="?")
    (out / "whatif_size_bins.tex").write_text(size_bins_tex(bins), encoding="utf-8")
    print(bins.round(3).to_string(index=False))

    predictions_file = out / "whatif_predictions.csv"
    if predictions_file.exists():
        pred = pd.read_csv(predictions_file, na_values="?", keep_default_na=False)
        flips = flips_table(pred)
        flips.to_csv(out / "whatif_flips.csv", index=False, float_format="%.6f", na_rep="?")
        (out / "whatif_flips.tex").write_text(flips_tex(flips), encoding="utf-8")
        groups = flip_groups(pred)
        groups.to_csv(out / "whatif_flip_groups.csv", index=False, float_format="%.6f", na_rep="?")
        shift = probability_shift(pred)
        shift.to_csv(out / "whatif_probability_shift.csv", index=False, float_format="%.6f", na_rep="?")
        print()
        print(flips.round(3).to_string(index=False))
        print(groups.round(3).to_string(index=False))
        print(shift.round(3).to_string(index=False))

    table_file = out / "whatif_table.csv"
    prevented_file = out / "whatif_prevented.csv"
    if table_file.exists() and prevented_file.exists():
        table = pd.read_csv(table_file, na_values="?", keep_default_na=False)
        prevented = pd.read_csv(prevented_file).set_index("Measure")["Value"].astype(float).to_dict()
        (out / "whatif_table.tex").write_text(ae_tex(table), encoding="utf-8")
        (out / "whatif_metrics.tex").write_text(metrics_tex(table), encoding="utf-8")
        (out / "whatif_prevented.tex").write_text(prevented_tex(prevented), encoding="utf-8")
        print()
        print(table[["Dataset", "Rows", "Actual", "Estimated", "Precision", "Recall", "Kappa", "AUC"]]
              .to_string(index=False))
        print(f"Evitate in totale: {int(prevented['Prevented'])}; in proporzione: "
              f"{100 * prevented['PreventedOverA']:.1f}%; tra le prevenibili: "
              f"{100 * prevented['PreventedOverBplus']:.1f}%")
    else:
        print(f"{table_file.name} o {prevented_file.name} mancanti: tabelle what-if non scritte")
    print(f"Tabelle scritte in {out.resolve()} (whatif_*.csv e whatif_*.tex)")


if __name__ == "__main__":
    main()