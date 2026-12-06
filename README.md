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
labels each record, groups feedback into themes and feature requests, and ranks what
customers raise most. Every figure on the dashboard opens the feedback behind it, so a
product manager can show *why* something matters, not just claim it. The models run on your
own machine through Ollama: customer text does not leave the laptop unless an owner turns on
the optional cloud backup.

![Insights: a headline built from the figures, the key numbers, and themes ranked by customers beside the selected theme's evidence](docs/images/insights.png)

<sub>Insights for the Evaluation workspace: public Google Play reviews from the Zenodo privacy-domain dataset ([10.5281/zenodo.15852840](https://doi.org/10.5281/zenodo.15852840), CC BY 4.0). Quotes are masked customer text; the highlight is the phrase the model cited, kept only because it appears in the review word for word.</sub>

## Contents

[The problem](#the-problem) · [What Elucis does](#what-elucis-does) · [Features](#features) · [What makes it different](#what-makes-it-different) · [Architecture](#architecture) · [Tech stack](#tech-stack) · [Accuracy and evaluation](#accuracy-and-evaluation) · [Getting started](#getting-started-windows) · [Using Elucis](#using-elucis) · [Project structure](#project-structure) · [Development](#development) · [Security and privacy](#security-and-privacy) · [Roadmap](#roadmap) · [Documentation](#documentation) · [Acknowledgements](#acknowledgements) · [License](#license)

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
    N --> D["Decide<br/>with the evidence"]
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
   from SQL, not from the model.
4. **Insights.** Themes and requests are ranked by how many customers raise them. Pain points
   are flagged, trends show the direction, and each theme carries a quote it was named from.
5. **Decide.** Open any quote to see the full record: its labels, theme, source file and row.
   The evidence goes with the decision.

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
| | Theme coverage and request grouping tuned on team-labelled data | 🚧 In progress |
| | Theme segmentation by label with majority-true naming (behind a switch, [IMP-44](docs/architecture/FOUNDATION_NOTES.md)) | 🚧 In progress |
| Insights | Dashboard: stats, filters by date and source, ranked themes and requests | ✅ Available |
| | Evidence drawer: every quote opens its record (labels, theme, file and row) | ✅ Available |
| Prioritisation | Pain points and request groups ranked by RICE, each input with its origin, reasons and evidence | ✅ Available |
| | Effort estimates by Editors (person-weeks), with history; moved items shown after a change | ✅ Available |
| | Carried over between analyses: a rebuilt theme or request group that shares at least half its records keeps its effort, history and roadmap place | ✅ Available |
| Documents | PRD drafts from a pain point or request group, written by the local model from masked text | ✅ Available |
| | Every problem and evidence statement cites real records; unknown or missing citations are refused or flagged | ✅ Available |
| | Edit as new versions, export as Markdown | ✅ Available |
| Roadmap | Now, Next and Later lanes proposed from the priorities by score, effort and lane capacity | ✅ Available |
| | Drag (or use arrows and a lane menu) to reorder; placements kept and marked; each item links to its score, evidence and PRD | ✅ Available |
| Platform | Accounts, workspaces, roles (Owner, Editor, Viewer), workspace isolation | ✅ Available |
| | Audit log of sign-ins, membership, workspace, import and analysis events (no screen yet) | ✅ Available |
| | Background worker with restartable steps, retries and a heartbeat health check | ✅ Available |
| | Optional Gemini backup for model calls: off by default, Owner switch, masked text only | ✅ Available (not yet run with a live key) |
| Planned | ICE scoring, AI-suggested impact and effort, decisions | 🗺️ Planned |
| | User stories, acceptance criteria, approvals and executive summaries | 🗺️ Planned |
| | Roadmap dependencies, approval and export | 🗺️ Planned |
| | Assistant: questions answered from workspace data, with citations | 🗺️ Planned |
| | Spam detection, language detection and non-English feedback | 🗺️ Planned |
| | Product metric imports and live connectors (app stores, help desks) | 🗺️ Planned |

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
one agent in the design, the read-only assistant, is planned with hard loop limits.

**Measured, not claimed.** Accuracy is measured on a published, labelled dataset with a script
anyone can rerun, and the reports state what the numbers do and do not mean. The model choice
came from a benchmark with a decision rule fixed before the run.

## Architecture

```mermaid
flowchart LR
    B["Web app<br/>React 19 + Vite"] -->|"JSON over /api/v1"| A["API<br/>FastAPI"]
    A -->|"SQL, row-level security"| P[("PostgreSQL 18<br/>+ pgvector")]
    W["Worker"] -->|"job queue, heartbeats"| P
    W -->|"embeddings and labels"| O["Ollama on the laptop<br/>qwen3:4b, qwen3-embedding:0.6b"]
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
  they describe ([D05](docs/design/05_RAG_AND_EVIDENCE_DESIGN.md)).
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

**Model benchmark.** 50 labelled records, production prompts, on the team laptop (RTX 4060 8 GB):

| Model | Valid output | Latency p50 | Agrees with dataset labels |
|---|---|---|---|
| `qwen3:4b` (chosen) | 100% of 22 calls | 3.7 s | 88% of 40 |
| `qwen3:4b-instruct` | 91% of 22 calls | 3.4 s | 82% of 40 |

**Caveats, stated plainly.**
- The dataset covers privacy-related bugs and requests in social media apps. Treat the scores as
  an indicative public benchmark, not as accuracy on your customers' feedback.
- Theme coverage is low: 19% of records fall into a theme against a design target of 70%, and
  request grouping splits near-synonyms (265 groups for 379 requests). Both are being tuned on
  team-labelled data; no setting changes until the results are approved.
- Grouping accuracy is not measured yet, because it needs the team's labels. No number is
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

Reports: [accuracy](docs/evaluation/ACCURACY_REPORT.md) ·
[model benchmark](docs/evaluation/MODEL_BENCHMARK.md) ·
[tuning method](docs/evaluation/TUNING_REPORT.md) ·
[labelling guide](docs/evaluation/LABELLING_GUIDE.md) ·
[synthetic accuracy](docs/evaluation/SYNTHETIC_ACCURACY.md) ·
[performance](docs/evaluation/PERFORMANCE.md).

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

## Using Elucis

1. **Create a workspace** for one product, and add teammates (who have an account) as Owner,
   Editor or Viewer.
2. **Import feedback.** Choose the type, upload the file, check the suggested column matches,
   and run the check. The import starts only after you have seen what will be stored.

   ![Import report: every row accounted for, personal data masked](docs/images/import-report.png)

3. **Run the analysis** from the dashboard. A step indicator shows progress; earlier results
   stay visible until the new run succeeds. The dashboard then shows the headline, the
   pipeline counts and the top pain points.
4. **Read Insights.** Filter by date or source, pick a theme from the ranked list to open its
   dossier (record count, share, quotes, weekly trend), and scan the ranked requests.
5. **Open the evidence.** Click a theme's record count for more quotes, or **Open record**
   under a quote to see the full record.

   ![Evidence drawer: the masked record, its labels, theme and source](docs/images/evidence-drawer.png)

## Project structure

```text
backend/                Python API and worker (uv)
  src/elucis/
    api/v1/             routes under /api/v1, auth dependencies
    core/               settings, errors, logging, middleware
    db/                 models, engines per role, row-level security helpers
    ai/                 Ollama and Gemini clients, versioned prompts (CP-02 to CP-04)
    workers/            PostgreSQL job queue and worker runtime
    modules/            identity, ingestion, imports, preprocessing, analysis,
                        insights, feedback, evaluation, audit
  migrations/           Alembic migrations 0001 to 0005
  scripts/              evaluation, benchmark, tuning and dataset preparation
  tests/                pytest: unit, API and real-database tests
frontend/               React web app (pnpm)
  src/features/         auth, workspaces, sources (import flow), imports (reports),
                        analysis, insights, dashboard, system
  src/components/       app shell, layout and UI components
database/               role and database bootstrap SQL, WSL installer
scripts/windows/        setup, daily-run and verification scripts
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
reported as skipped, never passed silently. On 30 Nov 2026 the suite was 489 backend tests and
64 frontend tests.

**Conventions.** Small, focused commits with checks run before each push; files are staged by
name; scratch output goes to the git-ignored `tmp/` or `data/`. Decisions the design leaves open
are recorded as IMP entries in [FOUNDATION_NOTES](docs/architecture/FOUNDATION_NOTES.md), and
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
- **Audit log.** Sign-ins, refusals, membership and workspace changes, imports and analysis runs
  are recorded without email addresses or customer text.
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
- [ ] Tune theme coverage and request grouping on team-labelled data
- [ ] Spam and language detection
- [x] Prioritisation: opportunities scored with RICE, every input visible (ICE planned)
- [x] PRD drafts with checked citations, editable and exportable
- [ ] User stories, acceptance criteria and approvals
- [x] Roadmap proposals from scores and effort, reordered by hand (dependencies and approval planned)
- [ ] Assistant answering from workspace data, with citations and refusals
- [ ] Product metric imports and release tracking

## Documentation

| Document | What it covers |
|---|---|
| [SRS v1.0](docs/requirements/SRS_v1.0.md) | Requirements, acceptance criteria, scope |
| [Design package D00–D12](docs/design/README.md) | Architecture, workflow, services, AI orchestration, evidence, pipeline, schema, ER diagram, APIs, security and testing, decisions, UI |
| [Foundation notes](docs/architecture/FOUNDATION_NOTES.md) | Implementation decisions (IMP) and open findings (F) |
| [Evaluation](docs/evaluation/) | Dataset proposal, accuracy, synthetic dataset, performance, model benchmark, tuning, labelling |
| [Windows setup](docs/setup/WINDOWS_SETUP.md) | Setup, daily commands, troubleshooting |
| [Versions](docs/VERSIONS.md) | Pinned and measured versions |
| [Code walkthrough](docs/learning/CODE_WALKTHROUGH.md) | How a request and a job move through the code |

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
