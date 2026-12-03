#!/usr/bin/env python3
"""Selezione delle due classi della Milestone 4: classifica per NSmells (SonarCloud), filtro e scelta.

Uso (dalla radice del progetto):
    python3 analysis/select_classes.py <checkout_openjpa> [cartella_output] [--reanalyze] [--bytecode]

<checkout_openjpa> e' un checkout del fork https://github.com/gretaancora/openjpa (branch master), fuori da questo
progetto. La cartella di output di default e' `output`. Le impostazioni vengono da config.properties, cercato come
fa il programma Java (cartella di esecuzione, poi src/main/resources):
  classes.include.regex / classes.exclude.regex   quali file .java sono classi di produzione
  sonar.host.url, sonar.organization, sonar.project.prefix   progetto SonarCloud <org>_<prefisso>-master
  sonar.scanner.mode, sonar.scanner.command, sonar.scanner.docker.image, sonar.source.encoding,
  sonar.task.timeout.minutes                      come viene lanciato SonarScanner
  sonar.token.file                                token (sonar.token=...) se manca la variabile d'ambiente SONAR_TOKEN;
                                                  il file e' cercato nella cartella di esecuzione e poi in
                                                  src/main/resources
La variabile d'ambiente SONAR_SCANNER_HOME, se impostata, indica l'installazione di sonar-scanner (come in Java).

Passi:
  1. elenca le classi del checkout (una per file .java, come nel dataset delle milestone precedenti);
  2. crea su SonarCloud, se manca, il progetto pubblico <org>_<prefisso>-master. Poi lancia SonarScanner con le
     stesse proprieta' di SonarMetricsController e attende l'elaborazione. Se il progetto ha gia' un'analisi la
     riusa; con --reanalyze la rifa;
  3. legge code_smells (= NSmells) per file con api/measures/component_tree;
  4. calcola per ogni classe le metriche del filtro (vedi sotto), ordina, filtra e sceglie le due classi.

Due analisi SonarCloud, scelte con --bytecode e tenute in progetti e file separati:
  senza --bytecode  analisi dei soli sorgenti (default). E' la stessa configurazione delle milestone 1-3
                    (sonar.java.binaries = cartella vuota), progetto <org>_<prefisso>-master, file selection*;
  con --bytecode    Sonar riceve anche le classi compilate del fork (target/classes di ogni modulo del
                    checkout) e i jar delle dipendenze esterne, quindi risolve i tipi e applica in modo completo
                    le regole che ne hanno bisogno. Il bytecode di OpenJPA viene solo dal fork: gli artefatti
                    org.apache.openjpa sono esclusi dalle librerie, e ogni classe deve avere in target/classes
                    un .class non piu' vecchio del sorgente (altrimenti l'analisi si ferma).
                    Progetto <org>_<prefisso>-master-bytecode, file selection_bytecode*. Prima va compilato il fork
                    (mvn clean install -DskipTests nel checkout). I jar delle dipendenze sono letti con
                    mvn dependency:build-classpath (serve mvn nel PATH).
  Le due analisi non si sovrascrivono. Il programma Java delle milestone 1-3 e config.properties non cambiano.

File scritti in <cartella_output>/ (con --bytecode il prefisso e' selection_bytecode):
  selection.txt                    commit analizzato, esito del filtro e le due classi scelte
  selection_sonar.csv              Class, NSmells, SonarNcloc: le misure lette da SonarCloud
  selection_metrics.csv            metriche del filtro per classe
  selection_ranking_all.csv        tutte le classi in ordine; Excluded = criteri del filtro non superati
  selection_ranking_filtered.csv   le classi che superano il filtro, in ordine (RankFiltered)
Nel checkout di OpenJPA restano .scannerwork/, .sonar-empty-binaries/ e .sonar-scanner.log (da non committare).

Ordinamento: NSmells decrescente. A parita' viene prima la classe con meno NCLOC, cioe' quella con densita' di
smell maggiore. Come ultimo criterio si usa il percorso del file, cosi' l'ordine e' deterministico.

Filtro (moduli in ENGINE_MODULES, soglie nelle costanti MIN_*): una classe resta se supera tutti i criteri.
  F0  modulo: solo i moduli del motore di persistenza, cioe' openjpa-kernel (runtime: broker, state manager,
      metadati, query, cache), openjpa-jdbc (mapping e SQL verso i database), openjpa-persistence (implementazione
      dell'API JPA) e openjpa-persistence-jdbc (JPA sul livello JDBC). La campagna di test riguarda la logica di
      persistenza, quindi restano fuori:
        - openjpa-lib, libreria di supporto generica (logging, configurazione, utility). Contiene anche il package
          lib.util.collections, che e' una copia di Apache Commons Collections 4, cioe' codice di terze parti;
        - le estensioni opzionali: openjpa-slice (database distribuiti), openjpa-xmlstore (store su file XML),
          openjpa-jest (interfaccia REST), openjpa-kubernetes;
        - gli strumenti e il supporto: openjpa-tools (plugin Maven, statistiche) e openjpa-junit-jupiter (supporto
          ai test);
  F1  tipo: esclusi interface e @interface, che non contengono logica da testare (classi astratte ed enum restano);
  F2  NCLOC >= 100: sotto, la classe offre troppo poco materiale per test e refactoring;
  F3a almeno 5 metodi non banali. Banale = nessun punto di decisione e al piu' un'istruzione, cioe' getter,
      setter, deleghe e metodi vuoti. La gestione delle eccezioni non conta come logica: un metodo che chiama un
      altro metodo dentro un try e nel catch traduce o rilancia l'eccezione resta una delega;
  F3b almeno 2 metodi con complessita' ciclomatica (CC) >= 3, contata senza i catch: hanno piu' punti di decisione
      veri, su cui applicare category partition e boundary value analysis. Elimina le classi grandi ma banali,
      come i wrapper di delega;
  F3c almeno il 20% dei metodi non banali (NOM_NonTrivial / NOM): sotto, meno di un metodo su cinque contiene
      logica e la classe e' una facciata o un wrapper di deleghe, qualunque sia la sua dimensione (es.
      DelegatingBroker: 185 metodi, 5 non banali);
  Nota: la prima versione contava i catch come punti di decisione. Cosi' passava il filtro OpenJPAPersistence, una
  facciata in cui 3 dei 6 metodi "non banali" erano solo deleghe in un try/catch. La regola e' stata corretta e
  riapplicata a tutte le classi.
  F4a almeno 3 metodi public/protected non banali: la superficie per i test black-box;
  F4b Javadoc proprio su almeno meta' di quei metodi, cioe' una specifica da cui ricavare gli oracoli.
Selezione: caso X = (iniziale del nome) mod 5 -> classe in posizione X dall'alto e X dal basso della lista
filtrata (G = 7, X = 2: terza e terzultima).

Metriche (dall'AST di tree-sitter-java):
  Kind                  tipo del top-level principale (class, abstract class, interface, enum, annotation, record)
  NCLOC                 righe con almeno un token di codice (senza commenti e righe vuote)
  NOM                   metodi e costruttori con corpo (anche dei tipi annidati)
  NOM_NonTrivial        metodi non banali (gestione delle eccezioni esclusa, vedi F3a)
  NOM_CC3               metodi con CC >= 3 contata senza i catch (vedi F3b)
  LogicDecisions        punti di decisione di tutta la classe, catch esclusi (solo informativo)
  WMC, MaxCC            somma e massimo della CC dei metodi (CC standard, catch compresi)
  PubMethods            metodi/costruttori public o protected (esclusi quelli delle classi anonime)
  PubJavadoc            quanti di questi hanno un proprio Javadoc
  PubOverride           quanti, senza Javadoc proprio, sono @Override (la specifica e' nel supertipo)
  PubNonTrivial         metodi public/protected non banali
  PubNonTrivialJavadoc  quanti di questi hanno un proprio Javadoc
  ClassJavadoc          1 se il top-level ha un Javadoc di classe
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd
import tree_sitter_java as tsj
from tree_sitter import Language, Parser

CONFIG = "config.properties"
CASE = 2                     # G = 7 -> 7 mod 5 = 2: classi prima+2 e ultima-2
SONAR_NAME = "master"        # progetto SonarCloud <org>_<prefisso>-master (analisi dei soli sorgenti)
SONAR_NAME_BYTECODE = "master-bytecode"   # progetto dell'analisi con le classi compilate (--bytecode)
LIBRARIES_FILE = "target/sonar-libraries.txt"   # classpath scritto da mvn dependency:build-classpath
OPENJPA_GROUP = "org.apache.openjpa"            # escluso dalle librerie: il bytecode di OpenJPA e' solo quello del fork

ENGINE_MODULES = ("openjpa-kernel", "openjpa-jdbc", "openjpa-persistence", "openjpa-persistence-jdbc")  # F0
EXCLUDED_KINDS = {"interface", "annotation", "none"}
MIN_NCLOC = 100              # F2
MIN_NONTRIVIAL = 5           # F3a
MIN_CC3 = 2                  # F3b
MIN_LOGIC_RATIO = 0.2        # F3c
MIN_PUB_NONTRIVIAL = 3       # F4a
MIN_DOC_RATIO = 0.5          # F4b

PAGE_SIZE = 500
EMPTY_BINARIES = ".sonar-empty-binaries"
POLL_SECONDS = 5


# ---------------------------------------------------------------- configurazione

RESOURCES = Path("src/main/resources")


def find_properties(name: str) -> Path | None:
    """Come AppConfig.readProperties: prima il percorso indicato (relativo alla cartella di esecuzione), poi il
    file con lo stesso nome in src/main/resources (la risorsa del classpath). None se non c'e' nessuno dei due."""
    path = Path(name)
    if path.is_file():
        return path
    resource = RESOURCES / path.name
    return resource if resource.is_file() else None


def read_properties(path: Path) -> dict[str, str]:
    """Lettura di un file .properties con le regole di java.util.Properties: separatore '=', ':' o spazio,
    commenti '#' e '!', righe continuate con '\\' finale, escape con backslash."""
    text = path.read_bytes().decode("latin-1")  # Properties.load(InputStream) legge in ISO-8859-1
    logical, buf = [], ""
    for raw in text.splitlines():
        line = raw.lstrip()
        if not buf and (not line or line[0] in "#!"):
            continue
        trailing = len(line) - len(line.rstrip("\\"))
        if trailing % 2 == 1:
            buf += line[:-1]
            continue
        logical.append(buf + line)
        buf = ""
    if buf:
        logical.append(buf)
    props = {}
    for line in logical:
        key, i = "", 0
        while i < len(line) and line[i] not in "=: \t\f":
            if line[i] == "\\" and i + 1 < len(line):
                i += 1
            key += line[i]
            i += 1
        rest = line[i:].lstrip(" \t\f")
        if rest[:1] in ("=", ":"):
            rest = rest[1:].lstrip(" \t\f")
        value = re.sub(r"\\(u[0-9a-fA-F]{4}|.)", _unescape, rest)
        props[key] = value
    return props


def _unescape(m) -> str:
    e = m.group(1)
    if e.startswith("u") and len(e) == 5:
        return chr(int(e[1:], 16))
    return {"t": "\t", "n": "\n", "r": "\r", "f": "\f"}.get(e, e)


def unquote(raw: str) -> str:
    """Come AppConfig.unquote: toglie spazi e virgolette attorno al valore."""
    v = raw.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        v = v[1:-1].strip()
    return v


def load_config() -> dict[str, str]:
    path = find_properties(CONFIG)
    if path is None:
        sys.exit(f"Configurazione non trovata: ne' {Path(CONFIG).resolve()} ne' {RESOURCES / CONFIG} "
                 "(lanciare dalla radice del progetto)")
    return read_properties(path)


def read_token(config: dict[str, str]) -> str:
    """Come AppConfig.sonarSecret(): SONAR_TOKEN, altrimenti sonar.token nel file sonar.token.file, cercato nella
    cartella di esecuzione e poi in src/main/resources."""
    env = os.environ.get("SONAR_TOKEN", "")
    if env.strip():
        print("Token SonarCloud letto dalla variabile d'ambiente SONAR_TOKEN", flush=True)
        return unquote(env)
    name = config.get("sonar.token.file", "").strip() or "secrets.properties"
    path = find_properties(name)
    if path is not None:
        token = unquote(read_properties(path).get("sonar.token", ""))
        if token:
            print(f"Token SonarCloud letto da {path.resolve()} ({token[:4]}..., {len(token)} caratteri)", flush=True)
            return token
        sys.exit(f"{path.resolve()} non contiene la proprieta' sonar.token (chiavi trovate: "
                 f"{', '.join(read_properties(path)) or 'nessuna'})")
    sys.exit(f"Token SonarCloud mancante: imposta SONAR_TOKEN oppure scrivi sonar.token=<token> in {name} "
             f"(cercato in {Path(name).resolve()} e in {(RESOURCES / Path(name).name).resolve()})")


def scanner_command(config: dict[str, str]) -> str:
    """Come AppConfig.sonarScannerCommand(): SONAR_SCANNER_HOME/bin/sonar-scanner se la variabile e' impostata,
    altrimenti sonar.scanner.command (cercato nel PATH)."""
    home = os.environ.get("SONAR_SCANNER_HOME", "").strip()
    if home:
        command = Path(home) / "bin" / ("sonar-scanner.bat" if os.name == "nt" else "sonar-scanner")
        if not command.is_file():
            sys.exit(f"SONAR_SCANNER_HOME vale \"{home}\", ma {command} non esiste: deve indicare la cartella di "
                     "installazione di sonar-scanner (quella che contiene bin/)")
        return str(command)
    command = config.get("sonar.scanner.command", "").strip() or "sonar-scanner"
    if os.name == "nt" and "." not in Path(command).name:
        command += ".bat"
    return command


def list_classes(root: Path, config: dict[str, str]) -> list[str]:
    include = re.compile(config["classes.include.regex"])
    exclude = re.compile(config["classes.exclude.regex"])
    out = []
    for p in root.rglob("*.java"):
        rel = p.relative_to(root).as_posix()
        if include.fullmatch(rel) and not exclude.fullmatch(rel):
            out.append(rel)
    return sorted(out)


def git_commit(root: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%H %cd"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "sconosciuto (non e' un repository git)"


# ---------------------------------------------------------------- SonarCloud (come SonarCloudClient)

class SonarCloud:
    def __init__(self, host: str, organization: str, token: str):
        self.host = host.rstrip("/")
        self.organization = organization
        self.token = token

    def _request(self, path, params=None, form=None):
        url = self.host + path + ("?" + urllib.parse.urlencode(params) if params else "")
        data = urllib.parse.urlencode(form).encode() if form is not None else None
        req = urllib.request.Request(url, data=data, headers={"Authorization": f"Bearer {self.token}",
                                                              "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")
        except urllib.error.URLError as e:
            sys.exit(f"Errore di rete verso SonarCloud: {e.reason}")

    @staticmethod
    def _ok(status, body, what):
        if status // 100 != 2:
            hint = " (controlla il token e i permessi sull'organizzazione)" if status in (401, 403) else ""
            sys.exit(f"SonarCloud, {what}: HTTP {status}{hint} {body[:300]}")
        return json.loads(body) if body else {}

    def token_is_valid(self) -> bool:
        status, body = self._request("/api/authentication/validate")
        return status != 401 and bool(self._ok(status, body, "verifica del token").get("valid", False))

    def ensure_project(self, key: str, name: str) -> bool:
        """Crea il progetto pubblico se non esiste; True se l'ha creato."""
        status, body = self._request("/api/components/show", {"component": key})
        if status != 404:
            self._ok(status, body, f"ricerca del progetto {key}")
            return False
        status, body = self._request("/api/projects/create", form={
            "organization": self.organization, "project": key, "name": name, "visibility": "public"})
        if status == 400 and "already exists" in body:
            return False
        self._ok(status, body, f"creazione del progetto {key}")
        return True

    def has_analysis(self, key: str) -> bool:
        status, body = self._request("/api/project_analyses/search", {"project": key, "ps": 1})
        return status != 404 and bool(self._ok(status, body, f"analisi del progetto {key}").get("analyses"))

    def wait_for(self, task_id: str, timeout_minutes: int):
        deadline = time.time() + timeout_minutes * 60
        while time.time() < deadline:
            status, body = self._request("/api/ce/task", {"id": task_id})
            state = self._ok(status, body, f"stato dell'elaborazione {task_id}")["task"]["status"]
            if state == "SUCCESS":
                return
            if state in ("FAILED", "CANCELED"):
                sys.exit(f"Elaborazione SonarCloud {task_id} terminata con stato {state}")
            time.sleep(POLL_SECONDS)
        sys.exit(f"Elaborazione SonarCloud {task_id} non terminata entro {timeout_minutes} minuti")

    def file_measures(self, key: str, metrics: list[str]) -> dict[str, dict[str, str]]:
        out, page = {}, 1
        while True:
            status, body = self._request("/api/measures/component_tree", {
                "component": key, "metricKeys": ",".join(metrics), "qualifiers": "FIL", "ps": PAGE_SIZE, "p": page})
            data = self._ok(status, body, f"misure del progetto {key}")
            for c in data.get("components", []):
                if "path" in c:
                    out[c["path"]] = {m["metric"]: m["value"] for m in c.get("measures", []) if "value" in m}
            if page * PAGE_SIZE >= data["paging"]["total"]:
                return out
            page += 1


def source_dirs(classes: list[str]) -> list[str]:
    """Come SonarMetricsController.sourceDirs: es. openjpa-kernel/src/main/java."""
    return sorted({c[:c.find("src/main/java/") + len("src/main/java")] for c in classes if "src/main/java/" in c})


def run_scanner(base_dir: Path, props: dict[str, str], token: str, config: dict[str, str]) -> str:
    """Come SonarScanner.run: CLI o Docker, token in SONAR_TOKEN; restituisce il ceTaskId."""
    report = base_dir / ".scannerwork" / "report-task.txt"
    log = base_dir / ".sonar-scanner.log"
    report.unlink(missing_ok=True)
    if config.get("sonar.scanner.mode", "cli").strip().lower() == "docker":
        cmd = ["docker", "run", "--rm", "-e", "SONAR_TOKEN", "-v", f"{base_dir}:/usr/src",
               config.get("sonar.scanner.docker.image", "sonarsource/sonar-scanner-cli")]
    else:
        cmd = [scanner_command(config)]
    cmd += [f"-D{k}={v}" for k, v in props.items()]
    print(f"SonarScanner su {base_dir} (log in {log})...", flush=True)
    try:
        with log.open("w", encoding="utf-8") as out:
            code = subprocess.run(cmd, cwd=base_dir, env=dict(os.environ, SONAR_TOKEN=token), stdout=out,
                                  stderr=subprocess.STDOUT).returncode
    except FileNotFoundError as e:
        sys.exit(f"Impossibile avviare {cmd[0]} (e' installato e nel PATH?): {e}")
    if code != 0:
        tail = "\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-25:])
        sys.exit(f"SonarScanner terminato con codice {code}. Ultime righe di {log}:\n{tail}")
    for line in report.read_text(encoding="utf-8").splitlines():
        if line.startswith("ceTaskId="):
            return line.split("=", 1)[1].strip()
    sys.exit(f"ceTaskId mancante in {report}")


def compiled_classes(root: Path, sources: list[str], classes: list[str]) -> list[str]:
    """Le cartelle <modulo>/target/classes del checkout del fork, una per <modulo>/src/main/java.

    Il bytecode deve essere quello compilato dai sorgenti analizzati: per ogni classe (tranne package-info) il
    .class corrispondente deve esistere in target/classes e non essere piu' vecchio del sorgente. Altrimenti il
    fork e' stato modificato dopo la compilazione, o compilato altrove, e l'analisi si ferma."""
    binaries = [src[: -len("src/main/java")] + "target/classes" for src in sources]
    fix = f"Compila il fork: cd {root} && mvn clean install -DskipTests"
    empty = [b for b in binaries if not (root / b).is_dir()]
    if empty:
        sys.exit("Classi compilate mancanti per --bytecode:\n  " + "\n  ".join(empty) + "\n" + fix)
    missing, stale = [], []
    for c in classes:
        if c.endswith(("package-info.java", "module-info.java")):
            continue
        i = c.find("src/main/java/")
        compiled = root / (c[:i] + "target/classes/" + c[i + len("src/main/java/"):-len(".java")] + ".class")
        if not compiled.is_file():
            missing.append(c)
        elif compiled.stat().st_mtime < (root / c).stat().st_mtime:
            stale.append(c)
    if missing or stale:
        detail = [f"  manca il .class: {c}" for c in missing[:10]] + [f"  .class piu' vecchio del sorgente: {c}"
                                                                    for c in stale[:10]]
        sys.exit(f"Il bytecode in target/classes non corrisponde ai sorgenti del fork ({len(missing)} classi senza "
                 f".class, {len(stale)} con .class piu' vecchio):\n" + "\n".join(detail) + "\n" + fix)
    return binaries


def dependency_jars(root: Path, sources: list[str]) -> list[str]:
    """I jar delle dipendenze dei moduli analizzati, letti con mvn dependency:build-classpath.

    Esclusi tutti gli artefatti org.apache.openjpa: un modulo che dipende da un altro modulo di OpenJPA lo
    risolverebbe come jar da ~/.m2 (o da un repository di snapshot Apache), cioe' bytecode che potrebbe non essere
    quello del fork. Cosi' i tipi di OpenJPA si risolvono solo dalle classi compilate del fork (sonar.java.binaries)."""
    modules = sorted({src[: -len("/src/main/java")] or "." for src in sources})
    cmd = ["mvn.cmd" if os.name == "nt" else "mvn", "-q", "-B", "-pl", ",".join(modules),
           "dependency:build-classpath", f"-Dmdep.outputFile={LIBRARIES_FILE}",
           f"-Dmdep.excludeGroupIds={OPENJPA_GROUP}"]
    print(f"Lettura delle dipendenze con Maven ({len(modules)} moduli)...", flush=True)
    try:
        done = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
    except FileNotFoundError:
        sys.exit("mvn non trovato nel PATH: serve per leggere i jar delle dipendenze (--bytecode)")
    if done.returncode != 0:
        tail = "\n".join((done.stdout + done.stderr).splitlines()[-25:])
        sys.exit(f"mvn dependency:build-classpath terminato con codice {done.returncode}. "
                 f"Hai eseguito mvn clean install -DskipTests nel fork?\n{tail}")
    jars = set()
    for m in modules:
        f = root / m / LIBRARIES_FILE
        if f.is_file():
            for entry in f.read_text(encoding="utf-8").strip().split(os.pathsep):
                in_repo_openjpa = "/" + OPENJPA_GROUP.replace(".", "/") + "/" in Path(entry).as_posix()
                if entry.endswith(".jar") and Path(entry).is_file() and not in_repo_openjpa:
                    jars.add(str(Path(entry).resolve()))
    if not jars:
        sys.exit("Nessun jar di dipendenza trovato: controlla l'output di mvn dependency:build-classpath")
    return sorted(jars)


def sonar_smells(root: Path, classes: list[str], config: dict[str, str], reanalyze: bool,
                 bytecode: bool = False) -> pd.DataFrame:
    token = read_token(config)
    org = config["sonar.organization"]
    sonar = SonarCloud(config["sonar.host.url"], org, token)
    if not sonar.token_is_valid():
        sys.exit("SonarCloud non riconosce il token")
    sonar_name = SONAR_NAME_BYTECODE if bytecode else SONAR_NAME
    key = f"{org}_{config['sonar.project.prefix']}-{sonar_name}"
    name = f"OpenJPA {sonar_name} (BugginessAnalyzer)"
    print(f"Progetto SonarCloud: {key} ({'sorgenti + classi compilate' if bytecode else 'soli sorgenti'})",
          flush=True)
    created = sonar.ensure_project(key, name)
    if created or reanalyze or not sonar.has_analysis(key):
        sources = source_dirs(classes)
        props = {
            "sonar.host.url": sonar.host, "sonar.organization": org, "sonar.projectKey": key,
            "sonar.projectName": name, "sonar.sources": ",".join(sources),
            "sonar.inclusions": "**/*.java",
            "sonar.sourceEncoding": config.get("sonar.source.encoding", "UTF-8"), "sonar.scm.disabled": "true",
        }
        if bytecode:
            binaries = compiled_classes(root, sources, classes)
            jars = dependency_jars(root, sources)
            print(f"Classi compilate: {len(binaries)} cartelle; dipendenze: {len(jars)} jar", flush=True)
            props["sonar.java.binaries"] = ",".join(binaries)
            props["sonar.java.libraries"] = ",".join(jars)
        else:
            (root / EMPTY_BINARIES).mkdir(exist_ok=True)
            props["sonar.java.binaries"] = EMPTY_BINARIES
        task = run_scanner(root, props, token, config)
        print(f"Analisi inviata (task {task}), attendo l'elaborazione su SonarCloud...", flush=True)
        sonar.wait_for(task, int(config.get("sonar.task.timeout.minutes", "30")))
    else:
        print(f"Il progetto {key} ha gia' un'analisi: la riuso (--reanalyze per rifarla)", flush=True)
        if bytecode:
            print("  Attenzione: se nel frattempo hai modificato il codice, rilancia con --reanalyze", flush=True)
    measures = sonar.file_measures(key, ["code_smells", "ncloc"])
    return pd.DataFrame({
        "Class": classes,
        "NSmells": [pd.to_numeric(measures.get(c, {}).get("code_smells"), errors="coerce") for c in classes],
        "SonarNcloc": [pd.to_numeric(measures.get(c, {}).get("ncloc"), errors="coerce") for c in classes],
    })


# ---------------------------------------------------------------- metriche del filtro

PARSER = Parser(Language(tsj.language()))
TYPE_NODES = {"class_declaration": "class", "interface_declaration": "interface", "enum_declaration": "enum",
              "annotation_type_declaration": "annotation", "record_declaration": "record"}
METHOD_NODES = {"method_declaration", "constructor_declaration", "compact_constructor_declaration"}
DECISION_NODES = {"if_statement", "for_statement", "enhanced_for_statement", "while_statement", "do_statement",
                  "catch_clause", "ternary_expression"}
STATEMENT_NODES = {"expression_statement", "return_statement", "local_variable_declaration", "if_statement",
                   "for_statement", "enhanced_for_statement", "while_statement", "do_statement", "try_statement",
                   "try_with_resources_statement", "switch_expression", "throw_statement", "synchronized_statement",
                   "break_statement", "continue_statement", "yield_statement", "assert_statement",
                   "explicit_constructor_invocation", "labeled_statement"}


def walk(node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


def ancestors(n):
    p = n.parent
    while p is not None:
        yield p
        p = p.parent


def modifiers_text(node) -> str:
    for c in node.children:
        if c.type == "modifiers":
            return c.text.decode("utf-8", "replace")
    return ""


def javadoc_before(node) -> bool:
    prev = node.prev_sibling
    while prev is not None and prev.type == "line_comment":
        prev = prev.prev_sibling
    return prev is not None and prev.type == "block_comment" and prev.text.startswith(b"/**")


def own_descendants(method):
    """Nodi del corpo del metodo, senza scendere in classi anonime/locali e lambda."""
    body = method.child_by_field_name("body")
    if body is None:
        return []
    out, stack = [], list(body.children)
    while stack:
        n = stack.pop()
        if n.type in ("class_body", "lambda_expression") or n.type in TYPE_NODES:
            continue
        out.append(n)
        stack.extend(n.children)
    return out


EXCEPTION_NODES = {"catch_clause", "finally_clause", "try_statement", "try_with_resources_statement"}


def logic_nodes(nodes):
    """I nodi del metodo senza la gestione delle eccezioni: via i blocchi catch/finally (con il loro contenuto) e i
    nodi try. Cosi' una delega avvolta in try { return x(); } catch (E e) { throw translate(e); } resta una delega."""
    out = []
    for n in nodes:
        if n.type in EXCEPTION_NODES:
            continue
        if any(a.type in ("catch_clause", "finally_clause") for a in ancestors(n)):
            continue
        out.append(n)
    return out


def cyclomatic(nodes) -> int:
    cc = 1
    for n in nodes:
        if n.type in DECISION_NODES:
            cc += 1
        elif n.type == "switch_label" and not n.text.strip().startswith(b"default"):
            cc += 1
        elif n.type == "binary_expression":
            op = n.child_by_field_name("operator")
            if op is not None and op.type in ("&&", "||"):
                cc += 1
    return cc


def ncloc(tree) -> int:
    rows = set()
    for n in walk(tree.root_node):
        if n.child_count == 0 and n.type not in ("block_comment", "line_comment") and n.end_byte > n.start_byte:
            rows.update(range(n.start_point[0], n.end_point[0] + 1))
    return len(rows)


def class_metrics(path: Path) -> dict:
    tree = PARSER.parse(path.read_bytes())
    root = tree.root_node
    tops = [c for c in root.children if c.type in TYPE_NODES]
    main = next((t for t in tops if t.child_by_field_name("name") is not None
                 and t.child_by_field_name("name").text.decode() == path.stem), tops[0] if tops else None)
    kind = TYPE_NODES[main.type] if main is not None else "none"
    if kind == "class" and "abstract" in modifiers_text(main).split():
        kind = "abstract class"

    nom = nontrivial = cc3 = wmc = maxcc = pub = pubdoc = pubover = pubnt = pubntdoc = decisions = 0
    for n in walk(root):
        if n.type not in METHOD_NODES:
            continue
        mods = modifiers_text(n)
        words = mods.split()
        in_interface = n.parent is not None and n.parent.type == "interface_body"
        is_public = "public" in words or "protected" in words or (in_interface and "private" not in words)
        public = is_public and not any(a.type == "object_creation_expression" for a in ancestors(n))
        has_doc = javadoc_before(n)
        if public:
            pub += 1
            if has_doc:
                pubdoc += 1
            elif "@Override" in mods:
                pubover += 1
        if n.child_by_field_name("body") is None:
            continue  # astratto, nativo o di interfaccia senza default
        nom += 1
        own = own_descendants(n)
        cc = cyclomatic(own)
        wmc += cc
        maxcc = max(maxcc, cc)
        # per il filtro conta solo la logica: senza i catch e senza le istruzioni che gestiscono le eccezioni
        logic = logic_nodes(own)
        cc_logic = cyclomatic(logic)
        decisions += cc_logic - 1
        stmts = sum(1 for x in logic if x.type in STATEMENT_NODES)
        if not (cc_logic == 1 and stmts <= 1):
            nontrivial += 1
            if public:
                pubnt += 1
                pubntdoc += int(has_doc)
        if cc_logic >= 3:
            cc3 += 1
    return {"Kind": kind, "NCLOC": ncloc(tree), "NOM": nom, "NOM_NonTrivial": nontrivial, "NOM_CC3": cc3,
            "LogicDecisions": decisions,
            "WMC": wmc, "MaxCC": maxcc, "PubMethods": pub, "PubJavadoc": pubdoc, "PubOverride": pubover,
            "PubNonTrivial": pubnt, "PubNonTrivialJavadoc": pubntdoc,
            "ClassJavadoc": int(main is not None and javadoc_before(main))}


# ---------------------------------------------------------------- classifica, filtro, selezione

def filter_reason(r) -> str:
    reasons = []
    module = r.Class.split("/", 1)[0]
    if module not in ENGINE_MODULES:
        reasons.append(f"F0 modulo={module}")
    if r.Kind in EXCLUDED_KINDS:
        reasons.append(f"F1 tipo={r.Kind}")
    if r.NCLOC < MIN_NCLOC:
        reasons.append(f"F2 NCLOC={r.NCLOC}<{MIN_NCLOC}")
    if r.NOM_NonTrivial < MIN_NONTRIVIAL:
        reasons.append(f"F3 metodi non banali={r.NOM_NonTrivial}<{MIN_NONTRIVIAL}")
    if r.NOM_CC3 < MIN_CC3:
        reasons.append(f"F3 metodi CC>=3={r.NOM_CC3}<{MIN_CC3}")
    if r.LogicRatio < MIN_LOGIC_RATIO:
        reasons.append(f"F3 quota metodi non banali={r.LogicRatio:.0%}<{MIN_LOGIC_RATIO:.0%}")
    if r.PubNonTrivial < MIN_PUB_NONTRIVIAL:
        reasons.append(f"F4 metodi pubblici non banali={r.PubNonTrivial}<{MIN_PUB_NONTRIVIAL}")
    elif r.DocRatio < MIN_DOC_RATIO:
        reasons.append(f"F4 Javadoc={r.DocRatio:.0%}<{MIN_DOC_RATIO:.0%}")
    return "; ".join(reasons)


def rank(metrics: pd.DataFrame, smells: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    d = metrics.merge(smells[["Class", "NSmells"]], on="Class", how="left")
    missing = d[d.NSmells.isna()]
    if len(missing):
        print(f"Attenzione: {len(missing)} classi senza NSmells su SonarCloud, escluse dalla classifica, es.:")
        for c in missing.Class.head(10):
            print("   ", c)
        d = d[d.NSmells.notna()].copy()
    d["NSmells"] = d.NSmells.astype(int)
    d["DocRatio"] = (d.PubNonTrivialJavadoc / d.PubNonTrivial).where(d.PubNonTrivial > 0, 0.0).round(3)
    d["LogicRatio"] = (d.NOM_NonTrivial / d.NOM).where(d.NOM > 0, 0.0).round(3)
    d = d.sort_values(["NSmells", "NCLOC", "Class"], ascending=[False, True, True]).reset_index(drop=True)
    d.insert(0, "RankAll", range(1, len(d) + 1))
    d["Excluded"] = d.apply(filter_reason, axis=1)
    kept = d[d.Excluded == ""].drop(columns=["Excluded"]).reset_index(drop=True)
    kept.insert(0, "RankFiltered", range(1, len(kept) + 1))
    d["RankFiltered"] = d.Class.map(dict(zip(kept.Class, kept.RankFiltered)))
    return d, kept


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("openjpa", type=Path, help="checkout del fork di OpenJPA (branch master)")
    ap.add_argument("out", type=Path, nargs="?", default=Path("output"), help="cartella di output (default output)")
    ap.add_argument("--reanalyze", action="store_true", help="rilancia SonarScanner anche se esiste un'analisi")
    ap.add_argument("--bytecode", action="store_true",
                    help="analisi con classi compilate e dipendenze (progetto e file separati, prefisso "
                         "selection_bytecode); richiede il fork compilato")
    a = ap.parse_args()
    prefix = "selection_bytecode" if a.bytecode else "selection"

    config = load_config()
    root = a.openjpa.resolve()
    if not (root / "pom.xml").is_file():
        sys.exit(f"{root} non sembra un checkout di OpenJPA (manca pom.xml)")
    a.out.mkdir(parents=True, exist_ok=True)

    commit = git_commit(root)
    classes = list_classes(root, config)
    print(f"Commit analizzato: {commit}\nClassi: {len(classes)}", flush=True)

    smells = sonar_smells(root, classes, config, a.reanalyze, a.bytecode)
    smells.to_csv(a.out / f"{prefix}_sonar.csv", index=False)

    print("Calcolo delle metriche del filtro...", flush=True)
    metrics = pd.DataFrame([{"Class": c, **class_metrics(root / c)} for c in classes])
    metrics.to_csv(a.out / f"{prefix}_metrics.csv", index=False)

    ranked, kept = rank(metrics, smells)
    ranked.to_csv(a.out / f"{prefix}_ranking_all.csv", index=False)
    kept.to_csv(a.out / f"{prefix}_ranking_filtered.csv", index=False)

    x = CASE % 5
    first = ranked.Excluded.str.extract(r"^(F\d)")[0].value_counts().sort_index()
    lines = [f"Commit: {commit}",
             "Analisi SonarCloud: " + ("sorgenti + classi compilate (--bytecode)" if a.bytecode else "soli sorgenti"),
             f"Classi in classifica: {len(ranked)}; escluse (primo criterio non superato): "
             + ", ".join(f"{k} {v}" for k, v in first.items()) + f"; rimaste: {len(kept)}"]
    for label, r in ((f"prima+{x}", kept.iloc[x]), (f"ultima-{x}", kept.iloc[len(kept) - 1 - x])):
        lines.append(f"{label}: posizione {r.RankFiltered}/{len(kept)}  {r.Class}  NSmells={r.NSmells} "
                     f"NCLOC={r.NCLOC} NOM={r.NOM} non banali={r.NOM_NonTrivial} CC>=3={r.NOM_CC3} WMC={r.WMC} "
                     f"Javadoc={r.PubNonTrivialJavadoc}/{r.PubNonTrivial}")
    lines.append("")
    lines.append("Inizio e fine della lista filtrata (per controllare le classi vicine a quelle selezionate):")
    edge = pd.concat([kept.head(x + 3), kept.tail(x + 3)]).drop_duplicates("Class")
    for r in edge.itertuples():
        mark = " <-" if r.RankFiltered in (x + 1, len(kept) - x) else ""
        lines.append(f"  {r.RankFiltered:4d}  NSmells={r.NSmells:<4d} NCLOC={r.NCLOC:<5d} non banali={r.NOM_NonTrivial:<4d} "
                     f"CC>=3={r.NOM_CC3:<4d} {r.Class}{mark}")
    text = "\n".join(lines)
    (a.out / f"{prefix}.txt").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
