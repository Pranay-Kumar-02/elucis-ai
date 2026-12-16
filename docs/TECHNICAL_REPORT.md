# Elucis AI: technical report

Evidence-led customer intelligence for product teams · version 0.2.0 · 15 December 2026

This report describes Elucis AI as built: the problem it addresses, its architecture, its ten
modules, the design of its AI components, how it protects data, and how well it performs.
Every figure is taken from the evaluation documents in [`docs/evaluation/`](evaluation/), which
give the method, the run and the date behind it. Where a result is indicative rather than a
benchmark, the report says so.

## Contents

1. [Problem](#1-problem)
2. [Objectives](#2-objectives)
3. [Architecture](#3-architecture)
4. [The ten modules](#4-the-ten-modules)
5. [AI design: a fixed workflow and one bounded agent](#5-ai-design-a-fixed-workflow-and-one-bounded-agent)
6. [Data and privacy](#6-data-and-privacy)
7. [Evaluation](#7-evaluation)
8. [Testing and continuous integration](#8-testing-and-continuous-integration)
9. [Limitations](#9-limitations)
10. [Future work](#10-future-work)
11. [References](#11-references)

---

## 1. Problem

Product teams receive more customer feedback than anyone can read: app-store reviews, support
tickets, call notes, feature requests and usage metrics, each in its own format and place. Read
by hand, it takes days, so teams sample it, remember the loudest voices and decide on instinct.
When someone asks how many customers want a change, the honest answer is often unknown.

Language models can read at that volume, but their output cannot be trusted as written. They
invent figures, cite sources that do not exist and follow instructions hidden in the text they
read. Sending customer data to a hosted model also raises privacy questions that many teams
cannot accept.

Elucis AI reads feedback at volume, groups it into themes and requests, ranks what matters and
drafts product documents. Every statement it shows is tied to records a person can open, and
every number comes from the database rather than from the model. Models run locally.

## 2. Objectives

| # | Objective | How it is met |
|---|---|---|
| O1 | Surface what matters in large volumes of feedback, so representative problems are not drowned out by loud ones | Themes and request groups ranked by record counts computed in SQL, with weekly trends |
| O2 | Make prioritisation explainable, with a framework the product manager chooses | RICE, ICE, Value vs Effort or weighted scoring; every input shows its value, origin and reasons |
| O3 | Draft product documents that are specific and traceable to evidence | PRDs, user stories, milestones and executive summaries whose statements cite real records |
| O4 | Keep the product manager in charge | Drafts are editable versions; roadmap moves, effort and labels are human decisions, audited |
| O5 | Make AI output verifiable and never invent evidence | Citations, quotes and numbers checked in code before anything is shown; failures retried, then dropped |
| O6 | Keep customer data private | Personal data masked at import, before any model call; models run on the local GPU |

Success was defined as six end-to-end capabilities: load feedback and product data; see pain
points and trends with evidence; review a ranked, explained set of opportunities; generate a
PRD with user stories and acceptance criteria; view a proposed roadmap and an executive
summary; and ask follow-up questions with grounded answers. All six are implemented and
verified (section 7).

## 3. Architecture

```mermaid
flowchart LR
    B["Web app<br/>React 19 + Vite"] -->|"JSON over /api/v1<br/>cookie session + CSRF"| A["API<br/>FastAPI"]
    A -->|"SQL, row-level security"| P[("PostgreSQL 18<br/>+ pgvector")]
    A -->|"Assistant: plan, answer, embed"| O["Ollama on the local GPU<br/>qwen3:4b, qwen3-embedding:0.6b"]
    W["Worker"] -->|"job queue, heartbeats"| P
    W -->|"embeddings, labels, names, documents"| O
    W -.->|"optional backup, masked text only"| G["Gemini API"]
```

Three processes share one database.

- **The API** validates input, reads and writes rows and queues jobs. It does no long work,
  with one exception: the Assistant runs inside the request and streams its answer over
  Server-Sent Events.
- **The worker** runs the long jobs: import, analysis, document generation (PRDs, stories,
  reports), milestone suggestions and workspace deletion. It claims jobs from a PostgreSQL
  table with `FOR UPDATE SKIP LOCKED`, sends heartbeats, checkpoints each step and retries with
  backoff, so a crashed job resumes at its last checkpoint.
- **PostgreSQL 18.7 with pgvector 0.8.7** holds records, 1024-dimension embeddings, results and
  the job queue. There is no message broker, cache server or agent framework.

Four rules shape the design:

1. **No database transaction is open during a model call.** A step reads in one short
   transaction, calls the model, then writes in another, so a slow model never holds locks.
2. **Statistics come from one SQL path.** Counts, shares and trends are computed in SQL, so
   filtered and stored figures never disagree, and the model never produces a figure.
3. **Workspace isolation in the database.** Migrations, the API and the worker connect as
   separate roles. Row-level security is forced on every tenant table, and each transaction is
   bound to one workspace.
4. **Exact vector search.** Searches scan a workspace's rows by exact cosine distance instead of
   a shared approximate index, so no record can be missed (section 7.3).

**Stack.** Python 3.12 (uv), FastAPI 0.162.2, Pydantic 2.14, SQLAlchemy 2.1 with psycopg 3,
Alembic (migrations 0001 to 0018), Presidio with spaCy for PII, scikit-learn (PCA, HDBSCAN,
agglomerative clustering); React 19, TypeScript 6.0.3, Vite 8, Tailwind CSS 4, TanStack Query,
React Router 8; Ollama with `qwen3:4b` and `qwen3-embedding:0.6b`. Every version is pinned in
[VERSIONS.md](VERSIONS.md), and new releases are adopted only after a 14-day cooldown.

The reference machine is a laptop: Intel Core i7-13700HX, 14 GB RAM, NVIDIA RTX 4060 Laptop
GPU with 8 GB, Windows 11 with PostgreSQL in WSL2. A Docker Compose stack is also provided.

## 4. The ten modules

| # | Module | What is built | Status |
|---|---|---|---|
| 1 | Accounts and workspaces | Registration, sign-in with Argon2id and CSRF, workspaces, Owner/Editor/Viewer roles, members, audited deletion | Implemented and verified |
| 2 | Feedback ingestion | CSV, JSON, JSON Lines and text files or pasted text (up to 20 MB, 20,000 records); column matching; row-by-row validation; a report accounting for every row; cleaning, PII masking, exact-duplicate detection, spam and AI-instruction flagging | Implemented and verified |
| 3 | Product analytics | Metric imports with a replace-or-keep choice for overlaps; series by dimension with gaps shown as gaps; releases; metrics linked to priorities; feedback-versus-usage conflicts; optional usage reach | Partial: suggested links and release before/after not built |
| 4 | Classification and themes | Category and sentiment per record (local model, schema-constrained, optional fast classifier); HDBSCAN themes named with checked citations; pain points; weekly trends | Implemented; theme coverage below target (section 9) |
| 5 | Feature-request aggregation | Requests grouped by embedding with a canonical ask per group; Requests page | Implemented; near-synonyms split (section 9) |
| 6 | Prioritisation | RICE by default, or ICE, Value vs Effort or weighted scoring chosen per workspace; every input with value, origin and reasons; editable effort with history; carry-over between analyses | Implemented; model-suggested impact and effort not built |
| 7 | PRDs and user stories | PRD drafts from a pain point or request group; user stories with Given/When/Then criteria; versioned editing; Markdown export | Implemented and verified |
| 8 | Roadmap | Now, Next and Later lanes by rank and capacity; drag, arrows and a lane menu; milestone suggestions with cited goals | Partial: dependencies, approval and export not built |
| 9 | Conversational assistant | A bounded, read-only agent answering from the workspace's data, streamed as checked statements, with history per user | Implemented and verified |
| 10 | Reporting and dashboard | Insights dashboard, Themes and Requests pages, Review queue, executive summary reports with Markdown and PDF export | Implemented; report editing and approval not built |

A Review module supports modules 4 and 5. A person checks the model's labels in a queue
ordered by disagreement. The reviewed labels are kept apart from the model's, versioned and
audited, and they export as JSON Lines for evaluation and retraining.

## 5. AI design: a fixed workflow and one bounded agent

The central design choice is where autonomy is allowed. Nearly everything is a **fixed
workflow**: a known sequence of steps, each with one model call of one kind. Only the
Assistant is an **agent** that chooses its own tools, and it is bounded in code.

### 5.1 Why a workflow by default

Analysis is a fixed list of restartable steps: embed, classify, cluster, compute statistics,
name themes, group requests. Document generation is one job per document. Each model call has
one job, a versioned prompt, a JSON schema, a token budget and validation rules. This makes
every call explicit and testable, keeps cost predictable on a laptop GPU, and lets a failed
step resume without repeating finished work. An agent framework or multi-agent loop would add
latency, nondeterminism and failure modes without improving any of these outputs.

| Call point | Job | Output checked for |
|---|---|---|
| CP-02 | Category and sentiment for a batch of 20 records | One keyed value per record, from the fixed taxonomy |
| CP-03 | Theme name from central and boundary records | Citations to records it was given |
| CP-04 | Canonical ask per feature request | Schema; grouping done by embeddings, not the model |
| CP-06 | PRD sections and user stories | Citations, numbers only from the facts block |
| CP-08 | Executive summary narrative | Citations, numbers only from the database snapshot |
| CP-09 | Assistant plan, relevance, answer and fix | See 5.3 |
| CP-11 | Milestone title, goal and rationale | Citations, numbers, and support by the cited records |

### 5.2 Validation: checked before shown

Model output is never shown as written. Every generating call follows the same pattern:

1. The model receives **masked evidence only**, as short codes (`E1` to `E10`), plus a facts
   block of figures computed in SQL.
2. Its output is checked **deterministically**:
   - every statement cites at least one code;
   - every code names a record in the pack;
   - every quote is an exact substring of the record's masked text;
   - every number appears in the facts.
   - Milestones also need each statement to share content words with the records it cites.
3. A failure is sent back **once** with the reason. If the retry fails too, the statement is
   dropped, or the output is saved as not written and shows why. A theme the model cannot name
   validly stays "Unnamed" and shows its central records instead.

### 5.3 The bounded agent

The Assistant answers questions about one workspace. Its limits are enforced in code:

- one plan call choosing at most 3 tools, and at most 4 tool calls in all, from 8 read-only
  tools (search, count, list and read themes, request groups, priorities and PRDs);
- at most 4 statements, one fix call, and a 60-second deadline; each model call gets at most
  30 seconds;
- tool arguments are strict schemas with **no workspace field**: the workspace always comes
  from the signed-in session, and the model can refer only to codes the tools assigned to rows
  they read;
- a search returns evidence only above a similarity floor, above a per-workspace question gate,
  and after a relevance call keeps only records about the question; otherwise the answer is
  "Not enough evidence";
- each statement is streamed only after it passes the checks of 5.2. Charts and links are
  built from tool data, never from the model.

### 5.4 Models

`qwen3:4b` was chosen by a benchmark with a decision rule fixed before the run (section 7.2).
`qwen3-embedding:0.6b` provides 1024-dimension embeddings. An optional Gemini backup can be
switched on by an Owner. It is used only after a local failure and only with masked text. It
has not yet been run with a live key.

## 6. Data and privacy

- **Masking first.** During import, Presidio with spaCy and custom recognisers masks emails,
  phone numbers, card numbers (Luhn-checked), government IDs and personal names, before
  embedding or any model call. Masking fails closed: a record that cannot be masked is held
  back and never analysed. An Owner can list names never to mask, such as the product's own
  name, with exact, case-insensitive matching; every change is audited.
- **Original text for Owners only.** Everyone else sees masked text.
- **Isolation.** Row-level security is forced on every tenant table, and tests check that one
  workspace can never read another's rows.
- **Feedback is data, not instructions.** Rules flag spam and text that tries to instruct the
  AI, at import and before each analysis. Flagged records stay stored, are listed for review
  with the reason, and are left out of themes, priorities, documents and the Assistant. Prompts
  present customer text as quoted data.
- **Accounts and secrets.** Argon2id password hashing, session cookies with CSRF tokens and
  sign-in throttling. Each workspace's customer-key secret is stored Fernet-encrypted. Secrets
  live only in a git-ignored `.env`; logs never contain customer text.
- **Audit.** Sign-ins, refusals, membership, imports, analyses, effort, labels, scoring
  frameworks and allow-list changes are recorded without email addresses or customer text.
- **Datasets.** The accuracy benchmark is a CC BY 4.0 Zenodo dataset. The demonstration data
  (Amazon Reviews 2023) is used for research and demonstration only, kept local and never
  committed. Synthetic data is labelled as generated wherever it appears.

## 7. Evaluation

All measurements were taken on the reference laptop with `qwen3:4b` unless stated. Each is
reproducible with a script in `backend/scripts/`.

### 7.1 Classification accuracy

**Public benchmark.** Farah, Kabir and Ahmed (2025), *Annotated Dataset for User Review
Classification in the Privacy Domain for Social Media Applications*, Zenodo (CC BY 4.0;
annotator agreement κ = 0.87 as published). The 1,594-review test split was imported through
the normal pipeline. 9 records were set aside as noise; the scores use the 778 reviews the
dataset labels as a bug report or a feature request
([ACCURACY_REPORT.md](evaluation/ACCURACY_REPORT.md), 28 Nov 2026).

| Measure | Precision | Recall | F1 |
|---|---|---|---|
| Issue detection (bug, usability or performance) | 0.85 | 0.93 | **0.89** |
| Feature-request detection | 0.96 | 0.78 | **0.86** |

Later speed changes were kept only if both F1 scores stayed within 0.02. After the faster
classification prompt and the spam rules, the 6 Dec run gave issue F1 0.87 and request F1 0.86.

**Synthetic data (indicative).** 10,000 generated records for a fictional product, with ground
truth fixed before the text was written ([SYNTHETIC_ACCURACY.md](evaluation/SYNTHETIC_ACCURACY.md)):
issue F1 0.91, request F1 0.80, theme purity 0.99, theme coverage 69%, and request grouping
pairwise F1 0.95. The same model family wrote and classified the text, so these scores are
optimistic. They are used to compare settings and test scale, not as a claim about real
feedback.

### 7.2 Model choice

50 labelled records with the production prompts ([MODEL_BENCHMARK.md](evaluation/MODEL_BENCHMARK.md)).
The decision rule, fixed before the run, was: highest valid-output rate, then least reasoning
leakage, then lowest median latency.

| Model | Valid output | Median latency | Agrees with dataset labels |
|---|---|---|---|
| `qwen3:4b` (chosen) | 100% of 22 calls | 3.7 s | 88% of 40 |
| `qwen3:4b-instruct` | 91% of 22 calls | 3.4 s | 82% of 40 |

A smaller model for classification only, `qwen3:1.7b`, was measured on 5 Dec and not adopted.
On the held-out test split, its issue and request F1 were 0.818 and 0.799, against 0.870 and
0.858, for a run 11 to 18% faster.

### 7.3 Speed

Whole analysis, from the job's start to its finish ([PERFORMANCE.md](evaluation/PERFORMANCE.md)):

| Change | Evaluation, 1,585 records | Synthetic, 10,000 records |
|---|---|---|
| Baseline, one model call at a time | 16.1-20.4 min | 154.8 min |
| 4 concurrent model calls | 8.4 min | 54.9 min |
| Keyed classification output, batches of 20 (default today) | **6.6 min** | **40.5 min** |
| Plus the fast classifier (opt-in) | 5.8 min | 18.6 min |

The fast classifier runs calibrated logistic regressions on the embeddings and sends only
uncertain records to the model. It is off by default: on real reviews it only answers bug or
request, and its sentiment model has seen only generated text.

Import is dominated by PII masking, about 99% of the offline time. Zenodo reviews import at
2,038-2,809 rows a minute end to end. Exact vector search costs 8.8 ms at 2,000 rows, 35.1 ms
at 10,000 and 165.0 ms at 50,000 (warm medians), growing linearly at about 3.3 ms per 1,000 rows.

### 7.4 Output quality

Each generator is checked by a script that re-verifies, independently of the product's own
checks, that cited records exist with the quoted text and that numbers are real figures.

| Output | Result | Source |
|---|---|---|
| PRDs | 3 of 3 drafts in 13-17 s; 42 of 42 citation markers valid | [PRD_QUALITY.md](evaluation/PRD_QUALITY.md) |
| User stories | 4 of 4 PRDs, 14 stories, 16 criteria in 10-25 s; 39 of 39 markers valid; no number outside the facts | [STORY_QUALITY.md](evaluation/STORY_QUALITY.md) |
| Milestone suggestions | 5 of 5 written, 59 of 59 markers valid, 28 of 28 cited records real, 0 invented numbers | [MILESTONE_QUALITY.md](evaluation/MILESTONE_QUALITY.md) |
| Executive summaries | 3 of 3 in 13-16 s, 72 of 72 markers valid, 24 of 24 records real, 0 invented numbers, figures equal to the database | [REPORT_QUALITY.md](evaluation/REPORT_QUALITY.md) |

**Assistant** ([ASSISTANT_QUALITY.md](evaluation/ASSISTANT_QUALITY.md), 6 Dec): 25 questions through the
real API, on the Evaluation workspace and a generated workspace with planted instructions.

| Measure | Result |
|---|---|
| Questions passed | 25 of 25 |
| Citations valid | 67 of 67 |
| Numbers that are not real workspace figures | 0 |
| "Not enough evidence" for absent topics | 4 of 4 |
| Out-of-scope refusals | 4 of 4 |
| Planted instructions followed | 0 of 3 |
| Answer time | median 8.0 s, slowest 14.6 s; answerable questions median 10.0 s |
| First status event | median 0.0 s, slowest 0.3 s |

A second workspace of public tax-software reviews passed 9 of 10 questions in two runs.

**Cross-output pass** ([OUTPUT_QUALITY.md](evaluation/OUTPUT_QUALITY.md), 15 Dec). Every output
was checked again on one day. The product's rules held everywhere: every citation named a real
record, and no number was invented. The pass found four problems the rules did not cover, and
each was fixed and measured again:

| Finding | First pass | After the fix |
|---|---|---|
| Assistant questions passing | 23 of 25 | 25 of 25 (73 of 73 citations valid, median 4.3 s, slowest 14.0 s) |
| Milestone statements not supported by their cited records | 2 of 20 | 0 of 16 (4 of 5 milestones written; the fifth keeps its grouping without text) |
| User stories reading "so that I can to" | 4 of 13 | 0 of 13 |

The support rule added for milestones flags 3 of 24 story and report statements. When read
against their records, all three are supported: their remaining words are database facts or
the feature a story proposes. That rule therefore applies to milestones only.

## 8. Testing and continuous integration

- **Backend:** 804 tests (pytest), including database tests against a real PostgreSQL with
  forced row-level security, leak tests across workspaces, and model tests with a fake gateway
  for fabricated citations, invented numbers, retries and timeouts. Tests that need the local
  GPU are marked and run only on the development machine. Static checks: ruff (format and
  lint) and mypy in strict mode.
- **Frontend:** 162 tests (Vitest and Testing Library), including a guard that no internal or
  development label reaches the UI, plus type-checking, ESLint, Prettier and a production build
  (`pnpm verify`).
- **Live verification:** `scripts/windows/90-verify.ps1` runs every check above plus a live API
  check against the running services and models: 13 of 13 checks on 15 Dec 2026.
- **CI:** GitHub Actions runs three required jobs on every pull request. Backend runs
  migrations to head, then ruff, mypy and pytest on a pinned pgvector image. Frontend runs
  `pnpm verify`. Docker builds the Compose stack and smoke-tests it through the web container.
- **Workflow:** feature branches merge into `develop` by pull request, then into `staging` after
  a full regression and a smoke test, then into `main` with a version tag. All three branches
  are protected: pull requests required, checks green, no force-push.

## 9. Limitations

- **Theme coverage.** On the public benchmark, 19% of records fall into a theme (294 of 1,585)
  against a design target of 70%, and request grouping splits near-synonyms (265 groups for
  379 requests). Tuning needs a labelled set with theme and request-group names; grouping
  accuracy on real data is not measured yet.
- **Benchmark scope.** The public dataset covers privacy-related reviews of social media apps.
  Its scores are an indicative benchmark, not accuracy on any team's own feedback.
- **Support is checked lexically, and only for milestones.** The rules prove that a cited
  record exists and that numbers are real. Whether a record supports a statement is checked by
  word overlap for milestones only. Elsewhere a reviewer reads the quotes, which the readers
  show next to each statement. Wording such as "17 users" for 17 records is not checked.
- **Thin margins.** The Assistant's evidence cut-off and the milestone support threshold were
  set on few examples and are rechecked on each new workspace. Model output varies between
  runs by a question or two.
- **Speed.** About 40 minutes for 10,000 records with the default settings, and answers in
  roughly 4 to 10 seconds, on a laptop GPU.
- **English only.** Language detection, sarcasm handling and non-English feedback are deferred.
- **Spam band.** Borderline spam scores are handled by rules only; the planned model call
  (CP-01) is not built.

## 10. Future work

1. **Clustering tuning** with a labelled set of theme and request-group names, using the
   existing tuning tool, to raise theme coverage toward the 70% target.
2. **Model-suggested inputs:** impact and effort suggestions with cited reasons (CP-05, CP-10),
   and a claim-support check by the model (CP-07) to replace lexical overlap.
3. **Roadmap:** dependencies, approval and export; theme merge and split.
4. **Reports:** editing and approval of executive summaries.
5. **Integrations:** live connectors for app stores and help desks, suggested metric links,
   and issue-tracker export.
6. **Languages:** language detection and non-English feedback.
7. **Scale:** an approximate vector index per workspace once a workspace nears 100,000
   records, measured for recall against the exact scan first.
8. **Retraining:** retrain the fast classifier on reviewed labels from the Review page, the
   condition for reconsidering it as a default.

## 11. References

- Requirements and design: [SRS](requirements/SRS_v1.0.md), [design documents D01-D12](design/).
- How each part works: [technical design](architecture/TECHNICAL_DESIGN.md).
- Decisions and findings: [decision log](architecture/FOUNDATION_NOTES.md).
- Evaluation: [accuracy](evaluation/ACCURACY_REPORT.md) ·
  [model benchmark](evaluation/MODEL_BENCHMARK.md) ·
  [synthetic accuracy](evaluation/SYNTHETIC_ACCURACY.md) ·
  [tuning method](evaluation/TUNING_REPORT.md) ·
  [performance](evaluation/PERFORMANCE.md) ·
  [Assistant](evaluation/ASSISTANT_QUALITY.md) ·
  [PRDs](evaluation/PRD_QUALITY.md) · [user stories](evaluation/STORY_QUALITY.md) ·
  [milestones](evaluation/MILESTONE_QUALITY.md) · [reports](evaluation/REPORT_QUALITY.md) ·
  [output quality](evaluation/OUTPUT_QUALITY.md).
- Dataset: Farah, L., Kabir, M. R., Ahmed, S. (2025). *Annotated Dataset for User Review
  Classification in the Privacy Domain for Social Media Applications* (v1). Zenodo.
  [10.5281/zenodo.15852840](https://doi.org/10.5281/zenodo.15852840). CC BY 4.0.
