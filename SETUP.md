# Setup and daily use

## Assisted setup (macOS, Linux, Windows)

Clone `cobol-rag-platform` first, then run its setup helper. It needs **Python
3.9+ on the host** in addition to Git, Docker Compose and Ollama. Shell wrappers
use `python3`; PowerShell wrappers use `py` or `python`. The actual analysis still
runs inside Docker. Keep the four repositories as sibling directories; the helper
clones missing siblings and fast-forwards clean checkouts to the branches in
`scripts/rag_machine.py`. It stops on local Git changes or unexpected branches
instead of overwriting them. Use `--skip-repo-update` when intentionally keeping
an existing compatible checkout.

Input layout (the folder names must match program names):

```text
my-programs/
  PDCBVC/
    PDCBVC.CBL
    PDCBVC_result.txt
    PDCBVC_controlflow.json
  PDB305/
    PDB305.CBL
    PDB305_result.txt
    PDB305_controlflow.json
all-copybooks/
  ...copybook files...
```

Each complete program gets the shared copybook tree copied into its own analysis
input folder. Incomplete or empty program folders are **reported and skipped**;
setup fails if no complete program remains. It cannot synthesize missing MAPA or
control-flow files. Files are never silently overwritten: if an existing input
or manifest differs, setup stops before importing and asks for `--replace-inputs`.
Use that flag only when you intend to replace those specific imported files and
rerun the affected programs. Existing `.runs` data is not deleted.

For a second, heterogeneous source collection, add `--supplemental-dir`. Setup
recursively inventories its `.CBL`/`.COB` files, compares same-name source by
SHA-256, and locates one `jcl-main` or `jcl` library automatically. The organized
program folder remains authoritative: a different supplemental copy is reported
but never silently substituted. A new supplemental program is analyzed only
when its source, matching `_result.txt`, and `_controlflow.json` are together in
one directory. Other COBOL files are reported as missing analysis inputs. If
several JCL folders exist, select one explicitly with `--jcl-dir`.

Run the input audit first; it writes readable HTML/Markdown and structured JSON
under `.runs/reports/` without importing files, rebuilding, or starting Docker:

```sh
./setup.sh --programs-dir /path/files_organized --copybooks-dir /path/copybooks \
  --supplemental-dir /path/ted --preflight-only
```

After reviewing the report, rerun without `--preflight-only` to analyze and
index the complete programs. JCL from the selected library and any compatible
program-specific JCL is supplied to the analyzer. Duplicate JCL basenames with
different contents are rejected. JCL `EXEC PGM`/resolved procedure evidence can
link jobs and steps to programs; merely sharing the JCL library does not prove
that every program runs in every job. Dataset access marked uncertain remains
uncertain in answers. This import does not yet ingest CICS transaction resource
definitions from the supplemental tree, and category folder names alone do not
prove a program's execution mode.
If an existing imported JCL file differs from the selected library, inspect
the two versions and use `--replace-jcl` only when the selected library should
win. This option updates JCL files and JCL manifest paths while continuing to
reject different COBOL, MAPA, CFG, and copybook inputs; `--replace-inputs` is
the broader replacement option.

Each successful program publish also refreshes
`.runs/_corpus/rag/final_scripts/corpus.relationships.json`. This directed,
source-backed corpus graph connects analyzed program calls, COPY inclusions,
linked JCL job steps, and classified DD dataset access. Its coverage section
identifies missing or invalid per-program artifacts; a missing edge must not
be treated as proof of absence when coverage is incomplete. The large-model
investigation branch exposes this graph through the `connections` tool. The
setup report lists programs skipped because their input triplet is incomplete
and programs whose doctor or analysis stage failed.

```sh
./setup.sh --programs-dir /absolute/path/my-programs --copybooks-dir /absolute/path/all-copybooks --dry-run
./setup.sh --programs-dir /absolute/path/my-programs --copybooks-dir /absolute/path/all-copybooks
./start_rag.sh
```

On Windows PowerShell:

```powershell
.\setup.ps1 --programs-dir 'D:\data\my-programs' --copybooks-dir 'D:\data\all-copybooks' --dry-run
.\setup.ps1 --programs-dir 'D:\data\my-programs' --copybooks-dir 'D:\data\all-copybooks'
.\start_rag.ps1
```

To include JCL, add the optional `--jcl-dir` argument (also supported by
`setup.ps1`):

```sh
./setup.sh --programs-dir /path/my-programs --copybooks-dir /path/all-copybooks --jcl-dir /path/jobs
```

The shared JCL folder may contain `.jcl` or `.txt` jobs and `.proc` or `.prc`
procedure members in subfolders; filenames
must be unique, ignoring case. Setup copies them into each complete program's
`input/PROGRAM/jcl/` directory and adds `jcl` to its manifest. The analyzer
resolves SET symbols, supplied PROC definitions and invocation overrides before
matching EXEC programs. Include any referenced procedure members in the folder.
Missing procedures, unresolved symbols and unsupported INCLUDE statements are
reported as limitations; remote mainframe libraries are not fetched. IF/ELSE
and COND predicates are preserved, not evaluated. DISP alone does not establish
whether an application reads or writes a dataset.
Only put JCL input text in this folder. An empty or missing JCL folder is reported
as an error when explicitly supplied. Without `--jcl-dir`, existing JCL settings
are preserved. Adding the setting to a compatible manifest preserves its other
settings and comments; changing an existing JCL path requires `--replace-inputs`.
Existing destination files absent from the supplied folder are retained.

After adding JCL or updating the analyzer, rerun `pipeline run PROGRAM` for
each affected program, then restart `rag-api`; restarting the API alone does
not regenerate the analysis or index.

### Automatic input and run reports

Every real `setup.sh` / `setup.ps1` run produces a timestamped report under
`.runs/reports/<run-id>/`. `start_rag.sh` / `start_rag.ps1` produces a startup
report in the same location (it does not reanalyze input files). Each
`docker compose run --rm pipeline run PROGRAM` also writes its own report under
`.runs/PROGRAM/reports/<run-id>/`. The terminal prints the exact report path.

- `report.html`: standalone browser report (no internet connection required).
- `report.md`: readable findings, input inventory, dependencies, stage outcomes,
  command-log locations, and available analysis diagnostics.
- `report.json`: the same structured information for later investigation.
- `command-*.log`: stdout/stderr for executed commands, also streamed live.

Reports are retained per run, including failed runs. Dry runs do not write them.
The setup audit includes incomplete/empty program folders, missing expected
files, ambiguous filenames, empty/unreadable files, invalid control-flow JSON
(with recognition of the analyzer's supported DOT input),
encoding warnings, PROGRAM-ID mismatches, and missing/ambiguous nested COPY
references. Each input file has a size, modification timestamp and SHA-256 hash.
JCL procedure/symbol warnings, reconciliation results and other diagnostics are
included once the analyzer produces them; on-disk artifacts may be cached or
from an earlier run, and their timestamps are shown explicitly.

These are diagnostic checks, not a compiler: COPY scanning is best-effort,
system libraries and SQL INCLUDE resolution are not verified, and a successful
command does not imply complete or correct analysis. Existing pipeline error
handling is preserved. Reports can contain internal paths, dataset names and
tool output; review them before sharing. They remain local inside `.runs/` and
are not committed to Git.

The default LLM tag is `qwen3.6:35b`, which needs substantial memory; the
embedding model is `mxbai-embed-large:latest`. Override them with `--llm-model`
and `--embedding-model`, or set `COBOL_RAG_LLM_MODEL` in `.env` (a machine's
`.env` always wins). Smaller machines should choose a smaller model, for example
`gemma4:e4b`. The model a running API really uses is the `llm` field of
`/api/health`, never a default written in a file. For remote Ollama, pass
`--ollama-url http://server:11434`; the helper pulls models on that server and
writes the reachable URL into `.env`. If Docker needs a different URL than the
host, also pass `--container-ollama-url`. `start_rag` reads the configured
Ollama URL from `.env` unless overridden. On local Linux, Compose configures
`host.docker.internal` using the Docker host gateway.

Setup updates `.env`, builds images, runs `doctor` and `run` for every complete
program, starts the API, and checks health, document count, and the program
registry. This can take substantial time on a first run. The API/UI remains
bound to `http://localhost:8000`; it has no authentication and should not be
exposed directly to the internet. Without `--rag-mode`, `start_rag` only
recreates the API; it does not rebuild artifacts or pull repositories/models.

### Choose the investigation profile and the RAG branch

The profile and the code branch are two separate choices. From the
`cobol-rag-platform` directory:

```sh
./start_rag.sh --rag-mode large
./start_rag.sh --rag-mode standard
./start_rag.sh --rag-branch feature/workspace-ui-outcomes
```

`--rag-mode` only sets the investigation profile in `.env` (and turns the
investigation system on), recreates `rag-api`, and checks health. It never
changes which branch the RAG checkout is on. The large profile allows more
bounded source and evidence per investigation, a larger context and tool
budget, and more self-directed multi-artifact analysis; evidence validation
still applies. It may use more time and model tokens.

`--rag-branch BRANCH` fetches and fast-forwards that branch of the RAG checkout
before starting; it stops rather than overwrite tracked local changes. It is the
only option that moves the checkout, so a running machine is never switched to
older code by accident. Neither option reruns the analyzers or reindexes data.

---

> **Current state:** read [HANDOFF_2026-12-02.md](HANDOFF_2026-12-02.md) first.
> It records the real branches, defaults and test baselines. Parts of this file
> below predate it (the Granite model, the old branch names in the clone
> commands, and the September testing handoffs, which are historical).

Four repositories run as one system. This file covers what to install on a new
machine, what to run on a machine that is already set up, and where to look when
you want to read the code or check a fact yourself.

---

## 1. What you need on a new machine

| Requirement | Why | Check it |
|---|---|---|
| **Docker Desktop** | runs the pipeline and the API | `docker info` |
| **Ollama, on the host** | the model runs outside Docker (see the note below) | `ollama --version` |
| **git** | cloning | `git --version` |
| ~15 GB free disk | image + two models + generated artifacts | |
| 16 GB RAM recommended | the 8B model is the constraint | |

**No Java or Python needed on the host.** JDK 21 is inside the Docker image, and
the Python that runs the pipeline is in the image too. You only need host Python
if you want to run the orchestrator outside Docker.

### The one thing that is easy to miss

Compose points the model at **`host.docker.internal:11434`**, which is Ollama
running on your machine, **not** the `ollama` container. On macOS, Docker cannot
reach the Apple GPU, so a model inside the container runs on CPU and is very
slow. Ollama on the host uses Metal.

So on a new machine you must install Ollama yourself and pull two models: the
LLM you configured (the default is `qwen3.6:35b`; choose a smaller one such as
`gemma4:e4b` on a smaller machine) and the embedding model:

```bash
ollama pull qwen3.6:35b
ollama pull mxbai-embed-large
```

`mxbai-embed-large` is ~669 MB; check the size of your LLM before pulling it.
Thinking is disabled for the RAG runtime because short routing calls require
compact JSON/content responses; it can be enabled explicitly with
`COBOL_RAG_LLM_THINKING=true` for experiments.

To watch the model think while a question runs, set `COBOL_RAG_STREAM_THINKING=true`
in `.env` and run `docker compose up -d rag-api` (a plain `restart` does not re-read
`.env`). The UI then shows a live "Model thinking" block, labelled unverified, above
the activity list. Only the investigation and answer steps think; rewriting the
question, reviews and tool repairs answer directly, and so does every step once less
than 150 s are left. A thinking step gets 4,096 extra output tokens, and thinking longer
than about 2,500 tokens is stopped and the step asked again without thinking. Two
optional `.env` settings change this: `COBOL_RAG_THINKING_PHASES=all` makes every step
think, and `COBOL_RAG_THINKING_TOKEN_CAP=4000` (for example) allows longer thinking.
Questions are still slower than with thinking off; switch it back to `false` for timed runs.

To use the container's Ollama instead (Linux, or a machine with no host Ollama),
set `COBOL_RAG_LLM_BASE_URL=http://ollama:11434` and the same for
`COBOL_RAG_EMBEDDING_BASE_URL` in `.env`.

---

## 2. Clone the repositories

They must be **siblings in one folder**. Compose mounts them by relative path,
so a different layout will fail at `doctor`.

```text
Camera/
  control_flow/          analysis: COBOL -> artifacts
  cobol-rag-pipeline/    RAG: retrieval, answering, API and UI
  cobol-rag-platform/    orchestration: this repo, the one you run
  cobol-rekt/            second analyzer and RAG evidence exporter
```

```bash
mkdir Camera && cd Camera
git clone --branch feature/program-capability-manifest \
  https://github.com/hamzaabedlkadr-b/legacy-program-analysis.git control_flow
git clone --branch feature/integration-research \
  https://github.com/erminlilaj/cobol-rekt.git cobol-rekt
git clone --branch feature/semantic-capability-routing \
  https://github.com/erminlilaj/cobol-rag-pipeline.git cobol-rag-pipeline
git clone --branch feature/map-entity-registry \
  https://github.com/hamzaabedlkadr-b/cobol-rag-platform.git cobol-rag-platform
```

If your folder layout differs, copy `.env.example` to `.env` and set
`ANALYSIS_REPO`, `RAG_REPO`, and `COBOL_REKT_REPO`.

---

## 3. Run it

From `cobol-rag-platform/`, in this order.

**Step 1 — start Docker Desktop.** Wait until `docker info` succeeds.

**Step 2 — start Ollama.** It usually runs on login. Confirm:

```bash
curl -s http://localhost:11434/api/tags | head -c 80
```

Anything other than JSON means Ollama is not running; start it with `ollama serve`
or by opening the Ollama app.

**Step 3 — check the setup before running anything:**

```bash
docker compose run --rm pipeline doctor PDCBVC
```

This validates mounts, inputs and models. Fix what it reports before continuing.

**Step 4 — build the artifacts and the index for a program:**

```bash
docker compose run --rm pipeline run PDCBVC
```

First run is slow: it builds the image and reads every stage. Later runs hash
their inputs and skip unchanged work. Run it once per program (`PDB305` too).

**Step 5 — start the API and UI:**

```bash
docker compose up -d rag-api
```

Open **http://localhost:8000** and ask questions there.

The API is intentionally bound to `127.0.0.1`. It has no authentication and is
designed for local development, so do not expose port 8000 directly to the
internet. Put an authenticated reverse proxy in front of it before any shared
or remote deployment.

### After you change code

| You changed | What to do |
|---|---|
| `cobol-rag-pipeline` (the RAG) | `docker compose restart rag-api` — it is mounted live |
| `control_flow` (the analyzer) | re-run `pipeline run <PROGRAM>`, then restart `rag-api` |
| `cobol-rag-platform` | rebuild: `docker compose build` |

The analyzer repo is mounted read-only into the container, so an edit is visible
immediately, but the **artifacts it produced are not** — they only change when
you re-run the pipeline.

---

## 4. Running the tests

**Use `pytest`, not `unittest`.** The repositories mix two test styles and
`unittest discover` silently collects only one of them — it reported 26 tests
where pytest ran 40, and said nothing about the difference.

Analysis repo:

```bash
docker run --rm --entrypoint python -v "$PWD/../control_flow":/cf -w /cf \
  cobol-rag-platform-rag-api -m pytest tests -q
```

RAG repo:

```bash
docker run --rm --entrypoint python -e PYTHONPATH=/rag/src \
  -v "$PWD/../cobol-rag-pipeline":/rag -w /rag \
  cobol-rag-platform-rag-api -m pytest tests -q
```

Run `pytest tests`, not bare `pytest` — from the analysis root, a bare run
descends into an archived vendored repository.

---

## 5. Where the answers come from

Everything the system says about a program is read from files under:

```text
cobol-rag-platform/.runs/_corpus/rag/final_scripts/<PROGRAM>/
```

You can open any of these and check a claim yourself.

| File | What it holds |
|---|---|
| `program.source_lines.jsonl` | **the program, line for line** — the source of truth |
| `controlflow.cfg.json` | paragraphs (`nodes`) and jumps between them (`edges`, with `condition` and `line`) |
| `dataflow.used_variables.json` | every variable, where it is written and read, and its declaring copybook |
| `dataflow.literal_assignments.json` | every hard-coded value moved into a field |
| `architecture.call_parameters.json` | outgoing calls and the fields passed to them |
| `architecture.cics_operations.json` | every `EXEC CICS` statement |
| `architecture.copybooks.json` | COPY members and the section each is included in |
| `screen_field_lineage.json` | BMS screen fields and what feeds them |
| `quality.reconciliation_report.json` | **whether the artifacts agree with the source** — read this first if a number looks wrong |

### Looking at one paragraph

A COBOL paragraph is a named block of statements — the unit the program jumps
between. To see one:

```bash
grep -n "PARAGRAPH-NAME" .runs/_corpus/rag/final_scripts/PDCBVC/controlflow.cfg.json
```

That gives its edges: what reaches it, what it reaches, and under what
condition. For the code itself, ask the UI *"show me lines N to M of PDCBVC"*,
or read `program.source_lines.jsonl`, where each line carries its division,
section and paragraph.

---

## 6. Reading the code

Honest state: **functions have docstrings, and comments explain the non-obvious
decisions, but two files are large.**

| File | Lines | What it does |
|---|---:|---|
| `cobol_rag/query.py` | ~5,200 | the request path: route, plan, execute, validate, answer |
| `cobol_rag/final_scripts_answers.py` | ~4,200 | the capabilities — one function per kind of question, each reading artifacts directly |
| `cobol_rag/query_plan.py` | ~2,200 | turns a question into a plan, and checks an answer against it |
| `cobol_rag/scope.py` | ~900 | which program and which entities a question is about |
| `cobol_rag/query_ir.py` | ~400 | typed queries: the shape of a question, separate from its wording |
| `cobol_rag/retrieve.py` | ~1,400 | vector retrieval, used when no capability applies |

**Start with `query_ir.py`.** It is the smallest, the newest, and its header
explains the central idea: a question is compiled into a typed shape rather than
matched against phrases.

Then read `final_scripts_answers.py` by searching for `def answer_`. Each of
those is one question type, and each reads named artifacts, so you can follow a
claim from the answer back to the file it came from.

Comments in this codebase explain **why**, not what — usually the failure that
motivated the code. If a comment describes a bug, that bug was real and the code
around it is the fix.

### Following a single answer end to end

1. Ask the question in the UI at `http://localhost:8000`
2. The reply names its source, e.g. ``Source: `controlflow.cfg.json` ``
3. Open that file under `.runs/_corpus/rag/final_scripts/<PROGRAM>/`
4. The function that produced it is in `final_scripts_answers.py`; search for
   the heading text from the answer

---

## 7. When something looks wrong

- **A number seems off** — check `quality.reconciliation_report.json`. It runs
  seven consistency checks on every pipeline run and lists anything that
  disagrees with the source.
- **An answer is stale** — you changed the analyzer but did not re-run
  `pipeline run <PROGRAM>`, or did not restart `rag-api`.
- **Everything is slow** — one model serves one request at a time. A long
  request blocks the next one.
- **The first request after idle is slow** — the model is loading; the next is
  normal.
