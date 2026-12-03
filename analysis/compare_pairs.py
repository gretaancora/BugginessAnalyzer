#!/usr/bin/env python3
"""Confronto delle coppie di classi candidate per la Milestone 4 in base alla storia dei difetti.

Uso (dalla radice del progetto, dopo select_classes.py):
    python3 analysis/compare_pairs.py <checkout_openjpa> [cartella_output] [--pair CLASSE_A CLASSE_B]...

<checkout_openjpa> deve avere la storia git completa (un clone normale, non --depth 1).

Coppie confrontate:
  - quella scelta da ogni analisi presente in <cartella_output>: selection_ranking_filtered.csv (soli sorgenti) e
    selection_bytecode_ranking_filtered.csv (con classi compilate), posizioni prima+X e ultima-X come in
    select_classes.py;
  - le coppie indicate con --pair (nome semplice della classe, es. DataCachePCDataImpl, o percorso del file).

Per ogni classe ricostruisce dalla storia git, seguendo i rinomini (git log --follow, merge esclusi come in
GitRepository):
  Commits / Commits5y        commit che hanno modificato la classe (in tutta la storia / negli ultimi 5 anni)
  BugTickets / BugTickets5y  ticket di bug distinti corretti modificando la classe
  BugFixCommits              commit di fix che hanno modificato la classe
  LastBugFix                 data dell'ultimo commit di fix
I ticket sono quelli dello snapshot Jira delle milestone precedenti (jira.tickets.snapshot: bug chiusi o risolti
con resolution Fixed). Un commit e' di fix se il messaggio cita la chiave di uno di quei ticket, con la stessa
regola di FixCommitLinker (OPENJPA-12 non combacia con OPENJPA-123). "Ultimi 5 anni" e' contato a ritroso dalla
data dell'ultimo commit del checkout.

Perche' la storia dei difetti: le classi che hanno avuto piu' difetti tendono ad averne ancora. E' l'indicatore
piu' diretto della probabilita' di trovare bug con i test. Il modello della milestone 3 non e' applicabile cosi'
com'e': e' addestrato sulle release piu' vecchie e richiederebbe di ricalcolare tutte le feature sul master.

Ogni valore e' affiancato dal suo percentile tra le classi che superano il filtro nella stessa analisi
(P90 = piu' alto del 90% delle classi candidate).

File scritti in <cartella_output>/:
  pairs_bug_history.csv    indicatori per ogni classe candidata (tutte le classi filtrate delle analisi presenti)
  pairs_comparison.txt     confronto delle coppie
"""

import argparse
import json
import re
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from select_classes import CASE, load_config  # noqa: E402

RECENT_YEARS = 5
ANALYSES = (("soli sorgenti", "selection"), ("con classi compilate", "selection_bytecode"))
SEP_FIELD, SEP_RECORD = "\x1f", "\x1e"


def bug_keys(config: dict[str, str]) -> set[str]:
    path = Path(config.get("jira.tickets.snapshot", "data/openjpa_bugs.json"))
    if not path.is_file():
        sys.exit(f"Snapshot dei ticket Jira non trovato: {path}")
    return {t["key"].upper() for t in json.loads(path.read_text(encoding="utf-8"))}


def history(root: Path, rel: str, key_re: re.Pattern, project: str, bugs: set[str], since: str) -> dict:
    out = subprocess.run(
        ["git", "-C", str(root), "log", "--no-merges", "--follow", "-M", "--date=short",
         f"--format=%H{SEP_FIELD}%ad{SEP_FIELD}%B{SEP_RECORD}", "--", rel],
        capture_output=True, text=True, check=True).stdout
    commits = commits5 = fixes = 0
    tickets, tickets5, last_fix = set(), set(), ""
    for record in out.split(SEP_RECORD):
        record = record.strip()
        if not record:
            continue
        _, day, message = record.split(SEP_FIELD, 2)
        recent = day >= since
        commits += 1
        commits5 += recent
        keys = {f"{project}-{int(n)}" for n in key_re.findall(message)} & bugs
        if keys:
            fixes += 1
            tickets |= keys
            if recent:
                tickets5 |= keys
            last_fix = max(last_fix, day)
    return {"Commits": commits, "Commits5y": commits5, "BugFixCommits": fixes, "BugTickets": len(tickets),
            "BugTickets5y": len(tickets5), "LastBugFix": last_fix}


def resolve(name: str, candidates: list[str]) -> str:
    if "/" in name:
        return name
    hits = [c for c in candidates if c.endswith(f"/{name}.java") or c.endswith(f"/{name}")]
    if len(hits) != 1:
        sys.exit(f"Classe '{name}': {'nessuna corrispondenza' if not hits else 'ambigua: ' + ', '.join(hits)}")
    return hits[0]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("openjpa", type=Path, help="checkout del fork di OpenJPA con la storia completa")
    ap.add_argument("out", type=Path, nargs="?", default=Path("output"), help="cartella di output (default output)")
    ap.add_argument("--pair", nargs=2, action="append", default=[], metavar=("CLASSE_A", "CLASSE_B"),
                    help="coppia aggiuntiva da confrontare (ripetibile)")
    a = ap.parse_args()

    config = load_config()
    root = a.openjpa.resolve()
    shallow = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-shallow-repository"],
                             capture_output=True, text=True).stdout.strip()
    if shallow == "true":
        sys.exit(f"{root} e' un clone parziale (--depth): serve la storia completa, es. git -C {root} fetch --unshallow")

    # classi candidate e coppie scelte da ogni analisi
    filtered, pairs = {}, []
    x = CASE % 5
    for label, prefix in ANALYSES:
        f = a.out / f"{prefix}_ranking_filtered.csv"
        if f.is_file():
            kept = pd.read_csv(f)
            filtered[label] = kept
            pairs.append((f"analisi {label}", kept.Class.iloc[x], kept.Class.iloc[len(kept) - 1 - x]))
    if not filtered:
        sys.exit(f"Nessuna classifica in {a.out}: lancia prima select_classes.py")
    candidates = sorted(set().union(*(set(k.Class) for k in filtered.values())))
    for i, (ca, cb) in enumerate(a.pair, 1):
        pairs.append((f"coppia indicata {i}", resolve(ca, candidates), resolve(cb, candidates)))
    wanted = sorted(set(candidates) | {c for _, ca, cb in pairs for c in (ca, cb)})

    project = config.get("jira.project.key", "OPENJPA").upper()
    key_re = re.compile(r"(?<![A-Za-z0-9])" + re.escape(project) + r"-(\d+)(?!\d)", re.IGNORECASE)
    bugs = bug_keys(config)
    head = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%ad", "--date=short"],
                          capture_output=True, text=True, check=True).stdout.strip()
    since = (date.fromisoformat(head) - timedelta(days=365 * RECENT_YEARS)).isoformat()
    print(f"Storia dei difetti di {len(wanted)} classi ({len(bugs)} ticket di bug, ultimi {RECENT_YEARS} anni "
          f"= dal {since})...", flush=True)
    rows = []
    for i, c in enumerate(wanted, 1):
        if not (root / c).is_file():
            sys.exit(f"{c} non esiste nel checkout {root}")
        rows.append({"Class": c, **history(root, c, key_re, project, bugs, since)})
        if i % 25 == 0:
            print(f"  {i}/{len(wanted)}", flush=True)
    hist = pd.DataFrame(rows)
    hist.to_csv(a.out / "pairs_bug_history.csv", index=False)

    # percentili tra le classi filtrate (unione delle analisi presenti)
    base = hist[hist.Class.isin(candidates)]
    cols = ["BugTickets", "BugTickets5y", "BugFixCommits", "Commits", "Commits5y"]

    def pct(col, value):
        return int(round(100 * (base[col] < value).mean()))

    lines = [f"Checkout: {root} (ultimo commit {head})",
             f"Percentili calcolati sulle {len(base)} classi che superano il filtro nelle analisi presenti", ""]
    table = []
    for label, ca, cb in pairs:
        lines.append(f"== Coppia: {label}")
        tot = {}
        for c in (ca, cb):
            r = hist[hist.Class == c].iloc[0]
            lines.append(f"  {c.split('/java/')[-1]}")
            lines.append("    " + "  ".join(f"{col}={r[col]} (P{pct(col, r[col])})" for col in cols)
                         + f"  LastBugFix={r.LastBugFix or '-'}")
            for col in cols:
                tot[col] = tot.get(col, 0) + int(r[col])
        lines.append("  Totale coppia: " + "  ".join(f"{col}={v}" for col, v in tot.items()))
        lines.append("")
        table.append({"Coppia": label, "ClasseA": ca, "ClasseB": cb, **tot})
    text = "\n".join(lines)
    (a.out / "pairs_comparison.txt").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
