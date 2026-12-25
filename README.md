<div align="center">

# Elucis AI

**E**vidence-**L**ed **U**nified **C**ustomer **I**ntelligence **S**ystem

*Illuminate insights. Engineer better products.*

[![CI](https://github.com/Pranay-Kumar-02/elucis-ai/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Pranay-Kumar-02/elucis-ai/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI 0.162](https://img.shields.io/badge/FastAPI-0.162-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript 6.0](https://img.shields.io/badge/TypeScript-6.0-3178C6?logo=typescript&logoColor=white)
![PostgreSQL 18 + pgvector](https://img.shields.io/badge/PostgreSQL-18%20%2B%20pgvector-4169E1?logo=postgresql&logoColor=white)
![Runs locally with Ollama](https://img.shields.io/badge/AI-local%20with%20Ollama-000000)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow)

</div>

Elucis AI turns raw customer feedback (app reviews, support tickets, call transcripts) into
evidence-backed product decisions. It imports and checks every row, masks personal data,
labels each record, groups feedback into themes and feature requests, ranks them with RICE (or ICE, Value vs Effort or weighted scoring),
drafts PRDs and a Now/Next/Later roadmap, and answers questions about the feedback with
citations. Every figure opens the feedback behind it, so a product manager can show *why*
something matters, not just claim it. The models run on your own machine through Ollama:
customer text does not leave the laptop unless an owner turns on the optional cloud backup.

![Dashboard: the loudest pain point with its record count and share, a quote with the phrase the model cited, and the path from import to decisions](docs/images/dashboard.png)

<sub>The Evaluation workspace: public Google Play reviews from the Zenodo privacy-domain dataset ([10.5281/zenodo.15852840](https://doi.org/10.5281/zenodo.15852840), CC BY 4.0). Quotes are masked customer text; the highlight is the phrase the model cited, kept only because it appears in the review word for word.</sub>

![The Assistant answering a comparison: live steps, then checked statements with citation chips, a chart built from the data, and the quoted records](docs/images/assistant.gif)

<sub>The Assistant on the same workspace, recorded in real time on a laptop GPU (RTX 4060, `qwen3:4b`). Each statement appears only after its citations, quotes and numbers pass checks in code.</sub>

## Contents

[The problem](#the-problem) · [What Elucis does](#what-elucis-does) · [Features](#features) · [What makes it different](#what-makes-it-different) · [Architecture](#architecture) · [Tech stack](#tech-stack) · [Accuracy and evaluation](#accuracy-and-evaluation) · [Getting started](#getting-started-windows) · [Docker Compose](#run-with-docker-compose) · [Using Elucis](#using-elucis) · [Project structure](#project-structure) · [Development](#development) · [Security and privacy](#security-and-privacy) · [Roadmap](#roadmap) · [Documentation](#documentation) · [Acknowledgements](#acknowledgements) · [License](#license)

## The problem

Product teams collect more feedback than they can read. Reviews sit in app stores, complaints
in the help desk, requests in call notes and spreadsheets. Each source uses its own format,
and the same customer shows up in several of them. Reading it all by hand takes days, so teams
skim a sample, remember the loudest voices, and decide on gut feeling. When someone asks "how
many customers actually want this?", the honest answer is often "we don't know".

Elucis gives that question a number and the evidence behind it.

## What Elucis does

```mermaid
flowchart LR
    I["Import<br/>CSV, JSON, text"] --> C["Clean and mask<br/>personal data removed"]
    C --> A["Analyse<br/>labels, themes, requests"]
    A --> N["Insights<br/>ranked, with trends"]
    N --> P["Prioritise<br/>RICE, every input shown"]
    P --> D["Decide<br/>PRDs, roadmap, Assistant"]
```

1. **Import.** Upload a CSV, JSON or text transcript, or paste text. Match the file's columns
   to standard fields, check every row, then import. A report accounts for every row:
   imported, rejected, duplicate or filtered.
2. **Clean and mask.** Markup, signatures and quoted replies are removed. Emails, phone numbers,
   card numbers, government IDs and personal names are masked before any model sees the text.
   A record whose masking fails is held back, never analysed.
3. **Analyse.** A local model labels each record (bug, usability or performance issue, feature
   request, praise, question, other) with its sentiment. Similar feedback is grouped into
   themes, and feature requests into request groups. Customer counts and weekly trends come
   from SQL, not from the model. Spam and text that tries to instruct the AI are flagged and
   left out, and listed for a person to check.
4. **Insights.** Themes and requests are ranked by how many customers raise them. Pain points
   are flagged, trends show the direction, and each theme carries a quote it was named from.
5. **Prioritise.** Pain points and request groups are scored with RICE, or with ICE, Value vs
   Effort or weighted scoring if an Owner chooses. Every input shows its value, where it came
   from and why; effort is an estimate the team edits.
6. **Decide.** Draft a PRD from any priority (every statement cites records), place the top
   priorities in Now, Next and Later, or ask the Assistant. Open any quote to see the full
   record: its labels, theme, source file and row. The evidence goes with the decision.

## Features

| Area | Feature | Status |
|---|---|---|
| Ingestion | File upload (CSV, JSON, JSON Lines, text transcripts) and pasted text, up to 20 MB and 20,000 records | ✅ Available |
| | Column matching with suggestions, row-by-row check before import, reconciliation report | ✅ Available |
| | Import history, rejected and failed rows with reasons | ✅ Available |
| Preprocessing | Cleaning (markup, signatures, quoted replies, Amazon's rating-only titles) and noise filtering | ✅ Available |
| | PII masking: emails, phone numbers, card numbers, government IDs, personal names; fails closed | ✅ Available |
| | Names never masked: an Owner lists the product's own name (whole, case-insensitive matches only; changes audited) | ✅ Available |
| | Exact-duplicate detection (same customer, or same source within 24 hours when unknown) | ✅ Available |
| Analysis | Classification: category and sentiment per record (local model, schema-constrained) | ✅ Available |
| | Themes (HDBSCAN on embeddings) named from their evidence, with citations checked | ✅ Available |
| | Pain points (a theme where most records are issues or negative) | ✅ Available |
| | Feature-request grouping with a canonical ask per group | ✅ Available |
| | Weekly trends and trend direction per theme and request group | ✅ Available |
| | Theme coverage and request grouping tuning (EXP-06 dev tool; needs a labelled CSV with theme/request group names) | 🚧 In progress |
| | Theme segmentation by label with majority-true naming (behind a switch, [IMP-44](docs/architecture/FOUNDATION_NOTES.md)) | 🚧 In progress |
| | Spam and AI-instruction rules at import and before each analysis; flagged records kept, listed with the reason and left out of themes, priorities, PRDs and the Assistant | ✅ Available |
| | Live progress: each stage of an import and an analysis run shows its status, stored counts, time taken, and failure or retry state | ✅ Available |
| | Model token usage as counted by the model server, per analysis run and stage, per PRD and report, and per Assistant answer | ✅ Available |
| | Insights, Requests and Priorities for one import, linked from each import's report | ✅ Available |
| | Members: roles, deactivation, invitation links and a permission matrix enforced on every API route | ✅ Available |
| | Observability for Owners: health, queue, runs and stage times, errors, model latency, workspace logs by request ID, record lineage | ✅ Available |
| | Global search across themes, request groups, PRDs and masked records, tolerant of misspellings | ✅ Available |
| | Permanent deletion of a record or an import by an Owner, with the impact shown first and no copies left behind | ✅ Available |
| | Run comparison: new, growing, shrinking and gone themes and request groups since the last analysis | ✅ Available |
| | Incremental analysis: only new records go to the model, with a full re-analysis on demand ([results](docs/evaluation/INCREMENTAL.md)) | ✅ Available |
| | Fast classifier before the model (calibrated on embeddings; off by default, [IMP-55](docs/architecture/FOUNDATION_NOTES.md)) | ✅ Available (opt-in) |
| Insights | Dashboard: stats, filters by date and source, ranked themes and requests | ✅ Available |
| | Themes and Requests pages: search, sort, linked records, and each item's rank, PRDs and roadmap lane | ✅ Available |
| | Evidence drawer: every quote opens its record (labels, theme, file and row, and how it was labelled) | ✅ Available |
| Review | Queue of labels to check, disagreements first; human labels kept apart from the model's, versioned and audited | ✅ Available |
| | Reviewed labels exported as JSON Lines, ready for evaluation and for retraining the fast classifier | ✅ Available |
| Prioritisation | Pain points and request groups ranked by RICE, each input with its origin, reasons and evidence | ✅ Available |
| | Framework chosen per workspace by an Owner: RICE (default), ICE, Value vs Effort or weighted scoring with adjustable weights; every score shows its formula, every change is audited | ✅ Available |
| | Effort estimates by Editors (person-weeks), with history; moved items shown after a change | ✅ Available |
| | Carried over between analyses: a rebuilt theme or request group that shares at least half its records keeps its effort, history and roadmap place | ✅ Available |
| Documents | PRD drafts from a pain point or request group, written by the local model from masked text | ✅ Available |
| | Every problem and evidence statement cites real records; unknown or missing citations are refused or flagged | ✅ Available |
| | Edit as new versions, export as Markdown | ✅ Available |
| | User stories ("As a …, I want to …, so that I can …") with Given/When/Then acceptance criteria, from a PRD or with a new PRD for a request group; each story cites real records | ✅ Available |
| | Approve an exact PRD version with its stories, or an executive report, or send it back with a reason; flagged claims are acknowledged one by one, and each decision is kept and audited | ✅ Available |
| Roadmap | Now, Next and Later lanes proposed from the priorities by score, effort and lane capacity | ✅ Available |
| | Drag (or use arrows and a lane menu) to reorder; placements kept and marked; each item links to its score, evidence and PRD | ✅ Available |
| | Milestone suggestions: releases grouped by shared records, dependencies, linked metrics and priority, each with a cited goal, its items, total effort and reasons; accept, edit or dismiss | ✅ Available |
| | Approve the roadmap or send it back with a reason; any later change returns it to draft | ✅ Available |
| | Executive summary reports: pain points and trends, feedback and usage, priorities with their framework, roadmap and milestones, risks and open questions; figures from the database, every statement cited; Markdown and PDF export | ✅ Available |
| Assistant | Questions answered from the workspace's own data by a bounded, read-only tool loop, streamed as checked statements | ✅ Available |
| | Citations, exact quotes and numbers checked in code; "Not enough evidence" and out-of-scope refusals; charts and links built from data, history per user | ✅ Available |
| | On every page in a side panel; tolerant of typos in the workspace's names | ✅ Available |
| Metrics | Product metric imports with a replace-or-keep choice for repeated values; charts by dimension with release markers, gaps shown as gaps | ✅ Available |
| | Metrics linked to priorities: usage trends, feedback-versus-usage conflicts (both shown, Confidence lowered), optional usage reach | ✅ Available |
| Platform | Accounts, workspaces, roles (Owner, Editor, Viewer), workspace isolation | ✅ Available |
| | Audit log of sign-ins, membership, workspace, import, analysis, effort, label and allow-list changes (no screen yet) | ✅ Available |
| | Background worker with restartable steps, retries and a heartbeat health check | ✅ Available |
| | Optional Gemini backup for model calls: off by default, Owner switch, masked text only | ✅ Available (not yet run with a live key) |
| Planned | AI-suggested impact and effort, decisions | 🗺️ Planned |
| | Editing of executive summaries | 🗺️ Planned |
| | Roadmap dependencies and export; theme merge and split | 🗺️ Planned |
| | A model for borderline spam (rules only today), language detection and non-English feedback | 🗺️ Planned |
| | Live connectors (app stores, help desks); suggested metric links | 🗺️ Planned |

## What makes it different

**Evidence you can open.** Every number on the Insights page comes from stored records, and
every quote opens the record behind it. Theme names must cite the records they were written
from, and the citations are checked in code. When the model cannot name a theme validly, the
theme stays "Unnamed" and shows its central records instead of an invented name.

**Local-first privacy.** Embeddings and labelling run on the laptop's GPU through Ollama.
Personal data is masked during import, before any model call, and the original text is visible
only to workspace Owners. Once the models are pulled, the pipeline needs no internet
connection: no step calls an outside service unless an Owner switches on the Gemini backup,
which is used only when the local model fails.

**A deterministic workflow with one bounded agent.** Analysis is a fixed list of restartable
steps: embed, classify, cluster, statistics, name, requests. Each model call has one job, a
versioned prompt, a JSON schema and validation rules. There is no orchestration framework and
no multi-agent loop ([ADR-06](docs/design/11_ARCHITECTURE_DECISIONS_AND_OPEN_QUESTIONS.md)):
every call is explicit and testable, and a laptop GPU is not spent on agents negotiating. The
one agent, the read-only Assistant, has hard limits: one plan call, at most 4 of 8 read-only
tools, one answer, one fix, a 60-second deadline, and the workspace taken from the session,
never from the model.

**Checked before it is shown.** Model output is never trusted as written. A theme name, a PRD
statement or an Assistant statement is kept only if its citations point to records the model
was actually given and its quotes appear word for word in the masked text; numbers in PRDs and
answers must match figures computed in SQL. What fails is retried, then dropped (or the theme
left unnamed), never shown as if it had passed.

**Measured, not claimed.** Accuracy is measured on a published, labelled dataset with a script
anyone can rerun, and the reports state what the numbers do and do not mean. The model choice
came from a benchmark with a decision rule fixed before the run.

## Architecture

```mermaid
flowchart LR
    B["Web app<br/>React 19 + Vite"] -->|"JSON over /api/v1"| A["API<br/>FastAPI"]
    A -->|"SQL, row-level security"| P[("PostgreSQL 18<br/>+ pgvector")]
    A -->|"Assistant and search"| O
    W["Worker"] -->|"job queue, heartbeats"| P
    W -->|"embeddings, labels, names, PRDs"| O["Ollama on the laptop<br/>qwen3:4b, qwen3-embedding:0.6b"]
    W -.->|"optional backup, masked text"| G["Gemini API"]
```

- **One database, three roles.** Migrations, the API and the worker use separate PostgreSQL
  roles. Row-level security is forced on every tenant table, and each transaction is bound to
  one workspace ([D07](docs/design/07_DATABASE_SCHEMA.md), [D10](docs/design/10_SECURITY_RELIABILITY_AND_TESTING.md)).
- **Jobs in PostgreSQL, no broker.** The worker claims jobs with `FOR UPDATE SKIP LOCKED`,
  sends heartbeats, checkpoints each step and retries with backoff. A crashed job resumes at its
  last checkpoint ([ADR-05](docs/design/11_ARCHITECTURE_DECISIONS_AND_OPEN_QUESTIONS.md)).
- **Statistics in SQL.** Customer counts, shares and weekly trends are computed by one SQL path,
  so filtered and unfiltered figures never disagree ([IMP-35](docs/architecture/FOUNDATION_NOTES.md)).
- **No transaction during a model call.** Steps read, call the model, then write, so a slow model
  never holds database locks ([IMP-37](docs/architecture/FOUNDATION_NOTES.md)).
- **Vectors next to the data.** Embeddings (1024 dimensions) live in pgvector, beside the records
  they describe. Searches scan the workspace's rows by exact distance, so no record can be
  missed: 8.8 ms at 2,000 rows, 35 ms at 10,000, 165 ms at 50,000
  ([D05](docs/design/05_RAG_AND_EVIDENCE_DESIGN.md), [IMP-63](docs/architecture/FOUNDATION_NOTES.md)).
- **Answers streamed as they pass.** The Assistant runs in the API request and streams its steps
  and each checked statement over Server-Sent Events; no unchecked text reaches the browser.
- **Health you can see.** `GET /api/v1/health` checks the database, the models and the worker's
  job heartbeats; Settings › System status shows the same in plain words ([IMP-41](docs/architecture/FOUNDATION_NOTES.md)).

Full design: [D01 high-level design](docs/design/01_HIGH_LEVEL_DESIGN.md) ·
[D04 AI orchestration](docs/design/04_AI_AGENT_ORCHESTRATION.md) ·
[D06 data pipeline](docs/design/06_DATA_PIPELINE_DESIGN.md) ·
[D09 API contracts](docs/design/09_API_AND_SERVICE_CONTRACTS.md).

## Tech stack

| Layer | Technology (pinned versions) |
|---|---|
| Backend | Python 3.12 (uv), FastAPI 0.162.2, Pydantic 2.14.3, SQLAlchemy 2.1.8 (sync), psycopg 3.3.8, Alembic 1.20.1, Argon2id (argon2-cffi 25.1.0), cryptography 50.0.2 |
| Data and NLP | Presidio 2.2.366 + spaCy 3.8.18 (`en_core_web_sm` 3.8.0) for PII, scikit-learn 1.9.1 (PCA, HDBSCAN, agglomerative clustering) |
| Database | PostgreSQL 18.7 + pgvector 0.8.7, in WSL2 Ubuntu 24.04 |
| AI models | Ollama; `qwen3:4b` for labelling and naming, `qwen3-embedding:0.6b` for embeddings; optional Gemini backup over plain HTTP |
| Frontend | React 19.3.1, TypeScript 6.0.3, Vite 8.3.7, Tailwind CSS 4.3.5, TanStack Query 5.107.1, React Router 8.5.1, IBM Plex Sans |
| Tooling | uv, pnpm 12.16.1, ruff 0.17.4, mypy 2.4.1 (strict), pytest 9.2.0, ESLint 10.14.0, Prettier 3.9.10, Vitest 5.1.0 |

Every version, with how it is fixed and verified: [docs/VERSIONS.md](docs/VERSIONS.md).

## Accuracy and evaluation

**Dataset.** Farah, Kabir and Ahmed (2025), *Annotated Dataset for User Review Classification in
the Privacy Domain for Social Media Applications*, Zenodo,
[10.5281/zenodo.15852840](https://doi.org/10.5281/zenodo.15852840), CC BY 4.0. The test split
(1,594 reviews) was imported through the normal pipeline and analysed with `qwen3:4b`.

| Measure (28 Nov 2026) | Precision | Recall | F1 |
|---|---|---|---|
| Issue detection (bug, usability or performance) | 0.85 | 0.93 | **0.89** |
| Feature-request detection | 0.96 | 0.78 | **0.86** |

Later changes were adopted only if Zenodo F1 stayed within 0.02. After the faster CP-02 prompt
(1.1.0) and the spam rules, the 6 Dec run gave issue F1 0.87 and request F1 0.86.

**Model benchmark.** 50 labelled records, production prompts, on the development laptop (RTX 4060 8 GB):

| Model | Valid output | Latency p50 | Agrees with dataset labels |
|---|---|---|---|
| `qwen3:4b` (chosen) | 100% of 22 calls | 3.7 s | 88% of 40 |
| `qwen3:4b-instruct` | 91% of 22 calls | 3.4 s | 82% of 40 |

**Caveats, stated plainly.**
- The dataset covers privacy-related bugs and requests in social media apps. Treat the scores as
  an indicative public benchmark, not as accuracy on your customers' feedback.
- Theme coverage is low: 19% of records fall into a theme against a design target of 70%, and
  request grouping splits near-synonyms (265 groups for 379 requests). Clustering tuning needs a
  labelled CSV with theme/request group names; no setting changes until the results are approved.
- Grouping accuracy is not measured yet, because it needs labelled request groups. No number is
  estimated in its place.

**Synthetic dataset (generated, fictional).** For scale tests, `scripts/generate_synthetic_feedback.py`
writes 10,000 records (and a stratified 600-record sample) for *Brindlewick*, an invented
project-planning app: reviews, tickets, call notes and feature requests over nine months, with
13 known themes, time patterns and obviously fake personal data (`@example.com`, `555-01xx`).
Each record is marked `"synthetic": true`, and its theme, category and request flag are fixed
before the local model writes the text, so the ground truth is exact. On the 10,000 records:
issue F1 0.91, request F1 0.80, theme purity 0.99. The same model family wrote and classified
the text, so these scores are optimistic. They are for comparing settings and testing scale,
not a claim about real feedback.

**Assistant.** 25 questions through the real API on the Evaluation workspace and a small
generated workspace with planted instructions (6 Dec 2026, `qwen3:4b`), checked by a script
independently of the Assistant's own checks:

| Measure | Result |
|---|---|
| Questions passed | 25 of 25 |
| Citations valid (record exists in the workspace, quote word for word) | 67 of 67 |
| Numbers that are not real workspace figures | 0 |
| "Not enough evidence" for topics absent from the data | 4 of 4 |
| Out-of-scope refusals | 4 of 4 |
| Planted instructions followed | 0 of 3 |
| Median time, answerable questions | 10.0 s |

On a second workspace (TurboTax reviews), 9 of 10 questions passed in two runs. The margins
of the evidence cut-off are thin and are rechecked on each new workspace.

**PRDs.** 3 of 3 drafts written in 13-17 s, with all 42 citation markers valid.

**User stories.** Written for 4 of 4 PRDs in 10-25 s (14 stories, 16 acceptance criteria):
every story cites a record of its PRD's evidence, all 39 markers valid, no number outside the
PRD's facts and requirements.

**Speed** (RTX 4060 laptop, 4 model calls at once):

| Analysis | Records | Time |
|---|---|---|
| Evaluation (Zenodo reviews) | 1,585 | 6.6 min (5.8 min with the fast classifier) |
| Synthetic feedback (generated) | 10,000 | 40.5 min (18.6 min with the fast classifier) |

The same 10,000 records took 154.8 min one call at a time. The fast classifier is off by
default: on real reviews it only answers bug or request, and its sentiment has seen only
generated text.

Reports: [QA of v0.2.0](docs/evaluation/QA_REPORT.md) ·
[accuracy](docs/evaluation/ACCURACY_REPORT.md) ·
[model benchmark](docs/evaluation/MODEL_BENCHMARK.md) ·
[tuning method](docs/evaluation/TUNING_REPORT.md) ·
[synthetic accuracy](docs/evaluation/SYNTHETIC_ACCURACY.md) ·
[performance](docs/evaluation/PERFORMANCE.md) ·
[Assistant quality](docs/evaluation/ASSISTANT_QUALITY.md) ·
[PRD quality](docs/evaluation/PRD_QUALITY.md) ·
[user story quality](docs/evaluation/STORY_QUALITY.md).

## Getting started (Windows)

**Prerequisites.** Windows 11 with WSL2 (Ubuntu), [uv](https://docs.astral.sh/uv/), Node.js
22.22 or newer, pnpm 12, and the [Ollama](https://ollama.com/) app. A GPU with 8 GB of memory
is recommended (tested on an RTX 4060 laptop). Clone outside OneDrive, for example to
`C:\dev\elucis-ai`. Analysis sends 4 model calls at once (`ANALYSIS_CONCURRENCY`, default 4),
so set the Windows user environment variable `OLLAMA_NUM_PARALLEL=4` and restart Ollama;
without it the calls queue and analysis takes two to three times as long.

**1. Set up once.** One command checks the tools, creates `.env` with random secrets, installs
the locked dependencies, installs PostgreSQL 18.7 + pgvector in WSL, pulls the models and runs
every check:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows\setup.ps1
```

**2. Run it.**

```powershell
.\scripts\windows\dev-db.ps1 start     # PostgreSQL in WSL
.\scripts\windows\run-local.ps1        # API on :8000 and web app on :5173
.\scripts\windows\dev-worker.ps1       # background worker (imports and analysis)
```

Open http://127.0.0.1:5173, create an account and a workspace. Settings › System status shows
whether the database, the models and the worker are ready.

**3. Load demo data (optional).** Two scripts prepare public datasets under the git-ignored
`data/` folder, ready to upload on the Imports page. The first streams Amazon Reviews 2023
(research use, see [Security and privacy](#security-and-privacy)); the second needs the
Zenodo split downloaded first ([dataset proposal](docs/evaluation/DATASET_PROPOSAL.md)):

```powershell
cd backend
uv run python scripts/prepare_amazon_demo.py --asin B00NG7JVSQ   # TurboTax 2014 reviews
uv run python scripts/prepare_zenodo.py ..\data\evaluation\zenodo-15852840\test_1594.csv
```

The synthetic set needs no download. It is written by the local model (45 minutes for 10,000
records with Ollama running 4 requests at once) into `data/synthetic/`, one JSON Lines file per
source:

```powershell
uv run python scripts/generate_synthetic_feedback.py --n 10000 --subset 600
```

**Troubleshooting.** Slow models usually mean Windows power mode is capping the GPU (set *Best
performance*). If jobs stop after the laptop sleeps, WSL may have hung: restart it and the
services. Both, and more, in [WINDOWS_SETUP › Troubleshooting](docs/setup/WINDOWS_SETUP.md#6-troubleshooting).

## Run with Docker Compose

PostgreSQL with pgvector, the migrations, the API, the worker and the web app run in containers
with one command. Ollama stays on the host, because it needs the GPU, and the containers reach
it at `host.docker.internal`.

**Prerequisites.** Docker with Compose v2, and Ollama on the host with the two models pulled
(`ollama pull qwen3:4b` and `ollama pull qwen3-embedding:0.6b`). On Linux, start Ollama with
`OLLAMA_HOST=0.0.0.0` so the containers can reach it.

```sh
git clone https://github.com/Pranay-Kumar-02/elucis-ai.git && cd elucis-ai
sh scripts/docker/new-env.sh        # .env from .env.example, every CHANGE_ME a new random value
docker compose up --build           # then open http://localhost:8080
```

- **Settings** come from `.env`. Compose passes the containers only what they need and builds
  the database URLs itself; the images hold no secrets. A `.env` made by `setup.ps1` before
  this change needs the "Docker Compose only" lines from `.env.example` added, with values.
- **Data** is kept in two volumes: `pgdata` (the database) and `uploads` (imported files).
  `docker compose down` keeps them; `docker compose down -v` deletes them.
- **First start.** The database roles are created with the passwords in `.env` the first time
  the `pgdata` volume starts. Changing those passwords later needs a new volume.
- **Check it.** `python scripts/docker/smoke.py` checks the web app, the database and the
  worker, then signs up a throwaway account and creates a workspace. CI runs the same check on
  every pull request, from a clean checkout, without Ollama.
- Only the web app is published, on `127.0.0.1:8080` (`WEB_PORT` in `.env`). The database
  stays on the Compose network, and the API accepts connections from nginx only.
- **Client addresses.** nginx replaces `X-Forwarded-For` and `X-Real-IP` with the address it
  sees, and the API trusts that header from nginx's fixed address only. So each client keeps
  its own sign-in limit, and a forged header changes nothing. The `edge` network uses
  `10.231.98.0/29`. If that clashes with a local network, change it together with the
  addresses in `compose.yaml`.

## Using Elucis

1. **Create a workspace** for one product, and add teammates (who have an account) as Owner,
   Editor or Viewer.
2. **Import feedback.** Choose the type, upload the file, check the suggested column matches,
   and run the check. The import starts only after you have seen what will be stored.

   ![Import report: every row accounted for, personal data masked](docs/images/import-report.png)

3. **Run the analysis** from the dashboard. Each step shows records done of the total and,
   once it can estimate, the time left; earlier results stay visible until the new run
   succeeds. The dashboard then shows the headline, the pipeline counts and the top pain points.
4. **Read Insights.** Filter by date or source, pick a theme from the ranked list to open its
   dossier (record count, share, quotes, weekly trend), and scan the ranked requests. The
   Themes and Requests pages list every item with search and sorting.

   ![Insights: a headline built from the figures, the key numbers, and themes ranked by records beside the selected theme](docs/images/insights.png)

5. **Open the evidence.** Click a theme's record count for more quotes, or **Open record**
   under a quote to see the full record.

   ![Evidence drawer: the masked record, its labels, theme and source](docs/images/evidence-drawer.png)

6. **Prioritise.** Priorities ranks pain points and request groups by RICE. Each input shows its
   value, origin and reasons; Editors set effort in person-weeks, and the history is kept.
   An Owner can switch the workspace to ICE, Value vs Effort or weighted scoring (**Change
   framework**). The ranking is rescored from the same inputs.

   ![Priorities: the ranking beside one item's score, formula and each RICE input with its origin](docs/images/priorities.png)

7. **Draft a PRD.** **Generate PRD** on a priority writes a draft from masked evidence. Each
   statement carries markers for the records it cites; hover a marker or show every quote.
   Edits are saved as new versions, and drafts export as Markdown. **Write user stories**
   adds stories with Given/When/Then acceptance criteria, each citing the PRD's evidence; on
   Requests, **PRD with user stories** writes both. Stories are edited with the PRD and
   exported with it.

   ![PRD reader: problem and evidence statements, each with citation markers and its quotes](docs/images/prd-reader.png)

8. **Plan the roadmap.** **Propose roadmap** places the top priorities in Now, Next and Later
   by score and lane capacity; drag cards (or use the arrows and lane menu) to reorder.
   **Suggest milestones** groups the lanes into releases, each with a goal that cites
   customer records; accept, edit or dismiss each one. On Reports, **Generate executive
   summary** writes a report for leadership: the figures come from the database and every
   statement cites customer records. Export it as Markdown, or as PDF from the print dialog.

   ![Roadmap: Now, Next and Later lanes with capacity, each card linked to its score and PRD](docs/images/roadmap.png)

9. **Check the labels.** Review lists records where the fast classifier and the model disagree
   first, then the least certain. Your labels are kept apart from the model's; records
   flagged as spam or AI instructions are listed here too, with the reason.

   ![Review: the queue of records to check beside one record's labels and how it was labelled](docs/images/review.png)

10. **Ask the Assistant.** Ask about the workspace in plain words. The answer cites its records,
    shows the quotes and a chart where it compares items, and says "Not enough evidence"
    when the data does not cover the question. **How this answer was built** lists the tools,
    model calls and checks.

## Project structure

```text
backend/                Python API and worker (uv)
  src/elucis/
    api/v1/             routes under /api/v1, auth dependencies
    core/               settings, errors, logging, middleware
    db/                 models, engines per role, row-level security helpers
    ai/                 Ollama and Gemini clients, versioned prompts (CP-02, 03, 04, 06, 09)
    workers/            PostgreSQL job queue and worker runtime
    modules/            identity, ingestion, imports, preprocessing, analysis, insights,
                        feedback, evaluation, prioritisation, documents, roadmap, review,
                        assistant, audit
  migrations/           Alembic migrations 0001 to 0016
  scripts/              evaluation, benchmark, tuning and dataset preparation
  tests/                pytest: unit, API and real-database tests
frontend/               React web app (pnpm)
  src/features/         auth, workspaces, sources (import flow), imports (reports), analysis,
                        insights, themes, requests, priorities, documents (PRDs), roadmap,
                        review, assistant, dashboard, system
  src/components/       app shell, layout and UI components
database/               role and database bootstrap SQL, WSL installer
scripts/windows/        setup, daily-run and verification scripts
.github/                CI workflow and pull-request template
compose.yaml            Docker Compose: database, migrations, API, worker, web app
scripts/docker/         .env generator and smoke test for the Compose stack
docs/                   requirements, design, decisions, evaluation, setup, walkthrough
```

## Development

```powershell
.\scripts\windows\90-verify.ps1     # lint, types, all tests, build, live API check
```

| Area | Commands |
|---|---|
| Backend (`backend/`) | `uv run ruff format --check .` · `uv run ruff check .` · `uv run mypy` · `uv run pytest` |
| Frontend (`frontend/`) | `pnpm verify` (type check, lint, format check, tests, production build) |

Database tests run against a separate test database (`TEST_DATABASE_URL`); without it they are
reported as skipped, never passed silently. For the v0.1.0 release (13 Dec 2026) the suite was 707 backend tests and
140 frontend tests, all passing.

**CI.** GitHub Actions runs both suites on every pull request and on `main`: the backend against
PostgreSQL 18 with pgvector, migrations applied, and the frontend's `pnpm verify`. Tests that
need the local models and GPU run only in `90-verify.ps1`.

**Conventions.** Every change goes through a short-lived branch and a pull request with green CI;
`main` is protected ([CONTRIBUTING](CONTRIBUTING.md)). Commits are small and conventional, files
are staged by name, and scratch output goes to the git-ignored `tmp/` or `data/`. Decisions the
design leaves open are recorded as IMP entries in [FOUNDATION_NOTES](docs/architecture/FOUNDATION_NOTES.md), and
additions to the design are marked *proposed*. Working notes: [CLAUDE.md](CLAUDE.md).
A guided tour of the code: [CODE_WALKTHROUGH](docs/learning/CODE_WALKTHROUGH.md).

## Security and privacy

- **Masking first.** Personal data is masked during import, before embedding or any model call.
  Masking fails closed: a record that cannot be masked is excluded from analysis.
- **Original text for Owners only.** Everyone else sees masked text.
- **Workspace isolation.** Row-level security is forced on every tenant table and bound per
  transaction; tests check that one workspace can never read another's data.
- **Roles.** Owner, Editor and Viewer, checked on every request.
- **Accounts.** Argon2id password hashing, session cookies with CSRF tokens, sign-in throttling
  per account and per address.
- **Audit log.** Sign-ins, refusals, membership and workspace changes, imports, analysis runs,
  effort and label changes are recorded without email addresses or customer text.
- **Feedback is data, not instructions.** Records that try to instruct the AI, and spam, are
  flagged at import and before each analysis and left out of themes, priorities, PRDs and the
  Assistant. Model prompts treat customer text as quoted data.
- **A read-only Assistant.** Its tools only read, under row-level security, in the workspace
  from the signed-in session; a model's output cannot change the workspace it reads.
- **Secrets.** Kept only in the git-ignored `.env`, generated by the setup script. Each
  workspace's customer-key secret is stored encrypted (Fernet). Logs never contain customer text
  and mask secret-looking values.
- **Datasets.** The Zenodo benchmark is CC BY 4.0. The demo uses Amazon Reviews 2023, which has
  no licence; its maintainers make it available primarily for research, so it is used for
  research and demonstration only, kept local and never committed
  ([IMP-42](docs/architecture/FOUNDATION_NOTES.md)).

## Roadmap

From the SRS modules ([§12](docs/requirements/SRS_v1.0.md)):

- [x] Accounts, workspaces, roles and isolation
- [x] Ingestion with checks, reconciliation and masking
- [x] Classification, themes, pain points and request groups with evidence
- [x] Insights dashboard with trends, filters and the evidence drawer
- [ ] Tune theme coverage and request grouping (needs a labelled CSV with theme/request group names)
- [x] Spam and AI-instruction flagging (rules; a model for the borderline band planned)
- [ ] Language detection and non-English feedback
- [x] Prioritisation: pain points and requests scored with RICE, every input visible
- [x] Prioritisation frameworks per workspace: RICE, ICE, Value vs Effort, weighted scoring
- [x] PRD drafts with checked citations, editable and exportable
- [x] User stories with acceptance criteria, citing real records, approved with their PRD
- [x] Roadmap proposals from scores and effort, reordered by hand and approved by a person (dependencies planned)
- [x] Assistant answering from workspace data, with checked citations and refusals
- [x] Review: human labels kept apart from the model's, versioned, exported as JSON Lines
- [x] Product metric imports and release tracking
- [x] Metrics linked to themes and requests, conflicts and usage in scoring

## Documentation

| Document | What it covers |
|---|---|
| [Docs index](docs/README.md) | Where every document lives |
| [Technical report](docs/TECHNICAL_REPORT.md) | The project in one formal report: problem, objectives, architecture, the ten modules, AI design, privacy, evaluation, testing, limitations and future work |
| [User guide](docs/USER_GUIDE.md) | What each page of the app does and how to use it |
| [Glossary](docs/GLOSSARY.md) and [FAQ](docs/FAQ.md) | Terms used in the app and the docs; common questions |
| [Changelog](CHANGELOG.md) | What changed in each release |
| [SRS v1.0](docs/requirements/SRS_v1.0.md) | Requirements, acceptance criteria, scope |
| [Design package D00–D12](docs/design/README.md) | Architecture, workflow, services, AI orchestration, evidence, pipeline, schema, ER diagram, APIs, security and testing, decisions, UI |
| [Foundation notes](docs/architecture/FOUNDATION_NOTES.md) | Implementation decisions (IMP) and open findings (F) |
| [Technical design](docs/architecture/TECHNICAL_DESIGN.md) | How each core part works and why: pipeline, PII masking, classification, clustering, RLS and vector search, job queue, prioritisation frameworks, PRDs, roadmap, Assistant, measurement |
| [Evaluation](docs/evaluation/) | Dataset proposal, accuracy, synthetic dataset, performance, model benchmark, tuning, PRD, user story, milestone, report, Assistant and cross-output quality |
| [Windows setup](docs/setup/WINDOWS_SETUP.md) | Setup, daily commands, troubleshooting |
| [Versions](docs/VERSIONS.md) | Pinned and measured versions |
| [Code walkthrough](docs/learning/CODE_WALKTHROUGH.md) | Every module step by step: function calls, common errors, and how to debug with SQL and logs |
| [Contributing](CONTRIBUTING.md) | Branches, pull requests, CI and review |
| [Security](SECURITY.md), [Support](SUPPORT.md) and [Code of Conduct](CODE_OF_CONDUCT.md) | Reporting a vulnerability, getting help, and how we work together |

## Acknowledgements

Datasets:
- Farah, L., Kabir, M. R., Ahmed, S. (2025). *Annotated Dataset for User Review Classification
  in the Privacy Domain for Social Media Applications*. Zenodo.
  [doi:10.5281/zenodo.15852840](https://doi.org/10.5281/zenodo.15852840). CC BY 4.0.
- Hou, Y., Li, J., He, Z., Yan, A., Chen, X., McAuley, J. (2024). *Bridging Language and Items
  for Retrieval and Recommendation*. [arXiv:2403.03952](https://arxiv.org/abs/2403.03952)
  (Amazon Reviews 2023).

Open-source projects this stands on include FastAPI, Pydantic, SQLAlchemy, PostgreSQL,
pgvector, Presidio, spaCy, scikit-learn, Ollama and the Qwen3 models, React, Vite, Tailwind CSS,
TanStack Query and Lucide.

## License

[MIT](LICENSE) © Elucis AI contributors.
