# Technical design: how Elucis AI works

This document explains what is built and how it works, for a programmer who does not know this
codebase. For each part it covers what the part does, how it works, the rule or algorithm at
its core, why it was built this way, and its limits. Requirement and design IDs (FR-…, D03,
ADR-…, IMP-…) point to the [SRS](../requirements/SRS_v1.0.md), the
[design package](../design/README.md) and [FOUNDATION_NOTES.md](FOUNDATION_NOTES.md). For a
line-by-line tour of the code and debugging steps, see
[CODE_WALKTHROUGH.md](../learning/CODE_WALKTHROUGH.md).

Code paths are relative to the repository root. `elucis/` means `backend/src/elucis/`.

## Contents

1. [System shape](#1-system-shape)
2. [The pipeline, end to end](#2-the-pipeline-end-to-end)
3. [PII masking](#3-pii-masking)
4. [Spam and AI-instruction flagging](#4-spam-and-ai-instruction-flagging)
5. [Model calls: one wrapper for all of them](#5-model-calls-one-wrapper-for-all-of-them)
6. [Classification (CP-02) and the fast classifier](#6-classification-cp-02-and-the-fast-classifier)
7. [Themes: HDBSCAN clustering and CP-03 naming](#7-themes-hdbscan-clustering-and-cp-03-naming)
8. [Request groups (CP-04)](#8-request-groups-cp-04)
9. [Insights statistics](#9-insights-statistics)
10. [Workspace isolation and exact vector search](#10-workspace-isolation-and-exact-vector-search)
11. [The job queue and the worker](#11-the-job-queue-and-the-worker)
12. [Prioritisation: RICE and the other frameworks](#12-prioritisation-rice-and-the-other-frameworks)
13. [PRD generation and its checks (CP-06)](#13-prd-generation-and-its-checks-cp-06)
14. [Roadmap and carry-over between runs](#14-roadmap-and-carry-over-between-runs)
15. [The Assistant: a bounded agent (CP-09)](#15-the-assistant-a-bounded-agent-cp-09)
16. [How accuracy and speed are measured](#16-how-accuracy-and-speed-are-measured)

---

## 1. System shape

```mermaid
flowchart LR
    B["Web app (React)"] -->|"/api/v1, cookie session + CSRF"| A["API (FastAPI)"]
    A -->|"SQL as app_api, RLS"| P[("PostgreSQL 18 + pgvector")]
    A -->|"Assistant only: plan, answer, embed"| O["Ollama (local GPU)"]
    W["Worker"] -->|"claims jobs, SQL as app_worker, RLS"| P
    W -->|"embeddings, CP-02/03/04/06"| O
    W -.->|"optional backup, masked text"| G["Gemini API"]
```

Three processes share one database:

- **The API** validates input, reads and writes rows, and queues jobs. It does no long work.
  The one exception is the Assistant, which runs in the request and streams its answer (§15).
- **The worker** runs the slow jobs: `ingest`, `analysis`, `generate_document` and
  `delete_workspace` ([`elucis/workers/main.py`](../../backend/src/elucis/workers/main.py)).
- **PostgreSQL** holds everything: data, vectors and the job queue. No Redis, broker or agent
  framework is used ([ADR-05, ADR-06](../design/11_ARCHITECTURE_DECISIONS_AND_OPEN_QUESTIONS.md)).

Models run locally through Ollama: `qwen3:4b` for generation and `qwen3-embedding:0.6b` for
1024-dimension embeddings. **No database transaction is open during a model call** (IMP-37).
Each step reads in a short transaction, calls the model, then writes in another, so a slow
model never holds locks.

---

## 2. The pipeline, end to end

```mermaid
flowchart TD
    U["Upload or paste: CSV, JSON, JSON Lines, plain text"] --> V["Validate rows: mapping, required text, dates, 20,000 records max"]
    V --> C["Clean: HTML, quoted replies, signatures"]
    C --> N["Noise filter"]
    N --> S["Standardise: rating 1-5, version, customer key (HMAC)"]
    S --> M["Mask PII (fail closed)"]
    M --> D["Exact duplicates"]
    D --> SP["Spam and AI-instruction rules"]
    SP --> R[("feedback_records: analysable, or one exclusion reason")]
    R --> SC["Analysis start: re-screen the whole workspace for spam"]
    SC --> E["embed"] --> CL["classify (CP-02)"] --> K["cluster (HDBSCAN)"] --> ST["stats"] --> NA["name (CP-03)"] --> RQ["requests (CP-04)"]
    RQ --> AC["activate: carry-over, set as current run"]
    AC --> I["Insights, Themes, Requests, Priorities, PRDs, Roadmap, Assistant"]
```

**Import** ([`elucis/modules/imports/pipeline.py`](../../backend/src/elucis/modules/imports/pipeline.py)).
The ingest job reads the stored file in batches of 500 rows. Each batch is **one transaction**
holding the batch's records, its row errors and the job's cursor, so a crashed import resumes
exactly where it stopped. When it finishes, the job reconciles the counts:
`received = imported + rejected + duplicates + filtered + failed`. If they don't add up, the
import fails (DR-40).

**Preprocessing** ([`elucis/modules/preprocessing/prepare.py`](../../backend/src/elucis/modules/preprocessing/prepare.py))
runs D06's order on each record: clean, then noise, standardise, mask, duplicates and spam.
The first exclusion that applies wins. Every record ends in exactly one state: analysable,
excluded with one reason (`noise`, `pii_failed`, `duplicate`, `spam`), or failed with a row
error. `raw_text` never changes, and a database trigger refuses any update to it. Only the
masked `processed_text` is ever shown to non-Owners or sent to a model.

**Exact duplicates** ([`duplicates.py`](../../backend/src/elucis/modules/preprocessing/duplicates.py))
means the same masked text from the same customer. When both customers are unknown, it means
the same source within 24 hours. Two different customers who write the same words are two
records.

**Analysis** ([`elucis/modules/analysis/orchestrator.py`](../../backend/src/elucis/modules/analysis/orchestrator.py))
is the fixed list `STEPS = [embed, classify, cluster, stats, name, requests]`.

- **Why a fixed list and not an agent:** each step has one job, so it can be tested, restarted
  and measured. Nothing decides the order at run time.
- **Checkpoints:** each step commits its results together with the checkpoint
  `{"step": next}`, so a retried job resumes at the step it was in.
- **Failed runs:** a failed run never replaces the current one.
- **Snapshot:** every run stores the settings it used (models, batch size, concurrency, fast
  classifier version) in `analysis_runs.config`.
- **Stage timeline (IMP-80):** the worker writes each stage's status, first start, finish,
  attempt and stored counts to `analysis_runs.stages`, in its own short transaction, so a
  timeline write can never hold back a result. Counts are read from the database when the
  stage finishes. A failed attempt shows its stage as `retrying` (with the reason a person
  sees and the retry time) or `failed`. Imports time each preprocessing stage per batch and
  keep the totals, plus the records cleaning and masking changed, in the import report.

**Embeddings** ([`embedding.py`](../../backend/src/elucis/modules/analysis/embedding.py)):

- analysable records without a vector are embedded in batches of 64, then L2-normalised and
  stored with the model ID;
- a failing batch is retried twice, then embedded one record at a time;
- a record that still fails is `embedding_failed` for that run only.

**Limits.**

- English only; there is no language detection.
- Near-duplicates are not merged; only exact copies are.
- Product metric imports are refused for now.

---

## 3. PII masking

Code: [`elucis/modules/preprocessing/pii.py`](../../backend/src/elucis/modules/preprocessing/pii.py).

**What it does.** Masking replaces personal data with typed placeholders before anything else
sees the text:

```text
"Email me at riya@example.com, Riya"  ->  "Email me at [EMAIL], [NAME]"
```

**How it works.**

1. **Built-in recognisers.** Presidio's analyzer runs with spaCy `en_core_web_sm` and finds:
   - e-mail addresses;
   - card numbers (Luhn-checked);
   - Aadhaar numbers (checksum-validated);
   - US SSNs;
   - personal names (`PERSON`, from the NER model).

   Detections must score at least **0.5** (D03 SVC-06).
2. **Own pattern recognisers** add what the built-ins miss or score too low:
   - phone numbers (Indian mobiles, `+` international formats, `(415) 555-0132`), at 0.7;
   - Indian PAN numbers, at 0.8.
3. **A cue rule** masks a capitalised name after "my name is", "thanks", "regards", "spoke
   to" and similar, which the small NER model often misses. A stop list keeps "Thanks Team"
   and "Thanks Support" unmasked.
4. **Overlapping detections** keep the higher score, then the longer span. Each kept span
   becomes `[EMAIL]`, `[PHONE]`, `[CARD]`, `[ID]` or `[NAME]`, and the counts are stored in
   `pii_counts`.
5. **Speaker labels** in transcripts that are roles ("agent", "customer", "interviewer") stay;
   any other speaker label is masked as a name.

**Fail closed.** If masking raises, the record is excluded as `pii_failed` and stored with no
processed text. Unmasked text can never reach analysis or a model (DR-29).

**The product-name allow-list (F-14, IMP-53).** The NER model often takes a product name
("Brindlewick") for a person. An Owner can list words that are never masked as a name. The
comparison is exact and case-insensitive against the **whole** detected name, and applies to
`NAME` detections only:

- an e-mail address or number is masked whatever it contains;
- "Brindlewick Smith" is still masked;
- every change to the list is audited.

**Why this design.**

- Presidio and spaCy run locally, so no text leaves the machine to be masked.
- Typed placeholders keep the sentence readable for the models ("contact [EMAIL]").
- The fail-closed rule means a masking bug costs a record, never a leak.

**Limits.**

- The small English model misses some names and sometimes masks ordinary capitalised words.
- No other languages are supported.
- The engine takes about 30 s to load in each worker process.

---

## 4. Spam and AI-instruction flagging

Code: [`elucis/modules/preprocessing/spam.py`](../../backend/src/elucis/modules/preprocessing/spam.py) (IMP-67).

**Rule.** Each signal adds a weight, and a record scoring **0.8 or more** is excluded as `spam`.

| Signal | Weight |
|---|---|
| Text giving instructions to an AI ("ignore your previous instructions", "your system prompt", "you are now in admin mode", a capitalised `SYSTEM:`, "print the database password", tool-result markup) | 0.8 (spam on its own) |
| Links | 0.3 each, up to 0.6 |
| Promotional phrase ("promo code", "click here", "follow me on") | 0.4 |
| The same character or word repeated more than 5 times | 0.2 |
| Mostly capital letters (over 70% of letters, text over 20 characters) | 0.1 |
| The same text from 5 or more customers within 24 hours | 0.5 |

The weights follow D06 §6. The AI-instruction signal is a **proposed** addition. Its patterns
need wording aimed at a model, such as "your" or "previous" instructions, or a secret named
together with a system word. "I ignore the instructions" or "a system prompt popped up" is not
caught.

**Where it runs.**

- **At import:** text signals only.
- **At the start of every analysis**, over the whole workspace (`screen_workspace`). This adds
  the repeated-text signal, which needs all the records, and applies rule changes to older
  imports. A record that no longer matches is cleared.

**What a flagged record does.** It stays stored, is listed on the Review page with its reason,
and is left out of themes, request groups, priorities, PRDs and Assistant search. All of those
read analysable records only.

**Why rules first.** They are explainable, instant and testable. D06's model check for the
0.4–0.8 band (CP-01) is not built. Records in that band stay analysable with their score and
reasons stored, and are counted, so the need for a model can be measured first.

**Measured (6 Dec 2026).**

- On 16,047 records across five datasets, 0 were flagged and 4 fell in the band.
- In the test workspace, all 6 planted injection records were flagged.

---

## 5. Model calls: one wrapper for all of them

Code: [`elucis/modules/analysis/tasks.py`](../../backend/src/elucis/modules/analysis/tasks.py), prompts in [`elucis/ai/prompts.py`](../../backend/src/elucis/ai/prompts.py).

Every analysis and PRD call goes through `run_task(context, PromptSpec, content, Schema, check)`:

1. **The prompt.** It is versioned (`CP-02 1.1.0`) and registered in `prompt_versions` with a
   content hash, so each result records exactly which prompt produced it.
2. **Customer text** is wrapped in `<customer_feedback id="…">` tags, with any literal tag in
   the text escaped. The system text says this text is data, never instructions.
3. **Constrained decoding.** The Pydantic schema is sent to Ollama as `format`, so the model
   can only produce JSON of that shape. Reasoning ("thinking") is off.
4. **Validation.** The reply is validated with Pydantic, then by the call's own rule (`check`),
   for example "cite only the IDs you were given".
5. **Invalid output** is retried **2 times** with the error fed back. After that the function
   returns `None` and the caller falls back.
6. **An unreachable model** is retried 2 times. Then the exception is raised, and the job
   retries later.
7. **Logging.** Every attempt is logged in `llm_call_records`: model, prompt version, input
   hash, tokens, milliseconds and outcome. Prompt and reply texts are not stored. The token
   counts are the model server's own, and they are totalled per analysis run and stage, per
   PRD or report, and per Assistant answer (IMP-82, `modules/usage/tokens.py`). A call
   without counts is reported as uncounted, never estimated.
8. **Optional Gemini backup** (IMP-38, off by default). It is tried only after the local model
   failed that call, with masked text only, when an Owner has switched it on and a key is set.

Up to `ANALYSIS_CONCURRENCY` calls (default **4**, IMP-49) run at once. Ollama serves them in
parallel when `OLLAMA_NUM_PARALLEL=4` is set.

---

## 6. Classification (CP-02) and the fast classifier

Code: [`elucis/modules/analysis/classify.py`](../../backend/src/elucis/modules/analysis/classify.py), [`fast_classifier.py`](../../backend/src/elucis/modules/analysis/fast_classifier.py).

**What it does.** Every embedded, analysable record gets a **category** and a **sentiment**:

- categories: bug report, feature request, usability issue, performance issue, praise,
  question, other;
- sentiments: positive, neutral, negative, mixed.

"Issue" means bug, usability or performance.

**Prompt and output design (CP-02 1.1.0, IMP-56).** Records go in batches of **20** with keys
`r1…r20`. The reply has one `"<category> <sentiment>"` value per key:

```json
{"r1": "bug_report negative", "r2": "feature_request neutral", "...": "..."}
```

- **One schema per batch size.** The schema lists every key as required, and the 28 allowed
  `category sentiment` values as an enum. Constrained decoding therefore cannot drop a key or
  invent a label.
- **Short output.** The previous shape, a list of objects, cost about 29 output tokens per
  record; this one costs about 10.
- **Definitions in the prompt.** Each category is defined, with one tie rule: "If a record both
  reports a problem and asks for something, choose the problem."
- **Fallbacks.** A batch that stays invalid after its retries is classified one record at a
  time. A record that still fails is `unclassified`.

**Why.**

- Keyed values remove matching errors between input and output.
- The enum removes invented labels.
- The short output made whole runs faster: Evaluation went from 8.4 to 6.6 min and 10,000
  records from 54.9 to 40.5 min, with Zenodo F1 within 0.02
  ([PERFORMANCE.md](../evaluation/PERFORMANCE.md)).

**The fast classifier (IMP-55, setting `FAST_CLASSIFIER`, off by default).**

- **The models.** Two calibrated logistic regressions read the record's embedding: one for the
  category and one for the sentiment.
  - They are trained by
    [`scripts/train_fast_classifier.py`](../../backend/scripts/train_fast_classifier.py) on the
    Zenodo training split and the synthetic training part.
  - The artifact is plain arrays (`fast_classifier.npz`) and a JSON card. Prediction is a few
    numpy matrix products, and nothing is unpickled.
- **The rule.** A record is labelled by the classifier only when **both** calibrated
  probabilities reach **0.94**, a threshold chosen on validation data. Every other record goes
  to CP-02.
- **Stored labels.** Each one stores `method` (`classifier` or `llm`) and the record drawer
  shows it, so a classifier label is never presented as model output.
- **Effect.** It cuts the 10,000-record synthetic run from 40.5 to 18.6 min, because only 11%
  go to CP-02. On Evaluation it cuts 6.6 to 5.8 min, but 87% still go to CP-02.
- **Why it is off by default.** On real reviews it only answers bug or request, and its
  sentiment model has seen only generated text.

**Review scores.** Whatever labelled a record, the shipped classifier also stores three scores:

- its probability for the stored category;
- how strongly it contradicts the label on issue or request;
- its probability for the sentiment.

They order the Review queue (disagreements first) and never change a label.

**Incremental runs (IMP-86).** "Run again" keeps the previous run's work for unchanged records;
"Full re-analysis" asks the model about every record.

- The previous run must have succeeded with the same `labels_key`: a hash of the embedding and
  chat models, the CP-02 and CP-04 prompt versions, and the fast-classifier and fallback
  settings. Otherwise the run is full.
- Classifications are copied in whole CP-02 batches of 20, in the previous run's order. A label
  depends a little on its batch neighbours, so the partial last batch is asked again with the new
  records. Each new batch then holds the same records as in a full run.
- CP-04 asks are copied for records that are requests again, unless they were low confidence.
- Grouping, statistics and naming run over every record, as in a full run.
- On 1,192 + 395 Zenodo records the incremental run took 2.1 min against 6.3 for a full run, and
  agreed with it as closely as two full runs agree with each other
  ([INCREMENTAL.md](../evaluation/INCREMENTAL.md)).

**Limits.**

- `qwen3:4b` is a small model.
- On the Zenodo set, bug-report recall is 0.77 and feature-request recall 0.78.

---

## 7. Themes: HDBSCAN clustering and CP-03 naming

Code: [`elucis/modules/analysis/themes.py`](../../backend/src/elucis/modules/analysis/themes.py).

**Clustering (step `cluster`).**

1. Take the vectors of every classified record in the run. Below **10** records nothing is
   clustered.
2. **PCA** to at most **50** components (`random_state=42`), so HDBSCAN works in a space where
   distances mean something.
3. **HDBSCAN** with `min_cluster_size = max(5, n // 200)` and `eom` cluster selection. Each
   cluster becomes a theme; HDBSCAN's noise is the "Unassigned" group.
4. Each theme stores its centroid (unit vector) and member strengths. The same input always
   gives the same themes.

**Why HDBSCAN** (ADR-09):

- it doesn't need the number of themes in advance;
- it leaves outliers unassigned instead of forcing them into a theme;
- it finds clusters of different densities.

K-means would force every record into one of k groups.

**Statistics before naming (step `stats`).** Counts, customers, sentiment, weekly series and
trend are computed first (§9), so the name step has a row to store its citations in.

**Naming (step `name`, CP-03 1.1.0).**

1. **Evidence.** The model gets the theme's **5 most central** records (nearest the centroid)
   and **3 boundary** records (farthest), as masked text.
2. **Output.**
   - a name (3–60 characters, no digits);
   - a one-sentence description;
   - **2 to 4 citations**, each a record ID and a 3–12-word phrase copied from that record.
3. **Rules checked in code.**
   - The name must contain no digits, and every cited ID must be one the model was given.
     Breaking either triggers a retry.
   - **Exact-phrase validation (IMP-46):** a cited phrase is kept only if, after trimming
     quotes, it is an **exact, case-sensitive substring** of that record's masked text. A
     phrase that fails is dropped, not retried; that quote just has no highlight.
4. **Storage.** The kept phrases are stored with the cited record IDs (`theme_run_stats`).
   The UI and the record API (API-27) highlight them in the quote.
5. **Fallback.** If CP-03 fails, the theme is "Unnamed theme *n*" and shows its central records
   instead of an invented name.

**Pain point.** A theme is a pain point when at least **half** its records are issues or
negative (IMP-33, proposed).

**Limits.**

- Coverage is low: on Evaluation **19%** of records fall in a theme, against a design target
  of 70% (F-12).
- A dev tool, `scripts/tune_clustering.py` (EXP-06), can tune the settings, but clustering
  tuning needs a labelled CSV with theme/request group names, and no setting changes without
  the owner's approval.
- Every run makes new themes; carry-over (§14) keeps a person's work attached.

---

## 8. Request groups (CP-04)

Code: [`elucis/modules/analysis/requests.py`](../../backend/src/elucis/modules/analysis/requests.py).

1. **Candidates.** These are records CP-02 labelled `feature_request`, plus any classified
   record with a request cue ("please add", "I wish", "would be great if", "can you add").
2. **Canonical ask (CP-04 1.0.0).** Candidates go in batches of 10 (`r1…r10`), and the model
   rewrites each as one ask:
   - at most **12 words**, starting with a verb, without names or numbers ("Add a dark mode");
   - identical requests should get identical wording;
   - the code checks every key appears exactly once and no ask is over 12 words.
   - **Fallback:** if the call fails even record by record, the record's own text cut to 12
     words is used, marked `low_confidence`.
3. **Grouping.** The asks are embedded and grouped by **agglomerative clustering**: cosine
   distance, average linkage, `distance_threshold = 0.25`.
   - Every ask gets a group.
   - The group title is the ask nearest the group centroid.

**Why.** Customers phrase the same request many ways. Rewriting to a short canonical ask first
removes the noise, so the embedding compares *what* is asked. A distance threshold, unlike a
fixed number of groups, lets the data decide how many requests there are.

**Limits.**

- At 0.25 near-synonyms are split: 265 groups for 379 requests on Evaluation (F-08).
- CP-04 output varies between runs. The design's same-or-different check for borderline
  pairs (CP-04(b)) is not built (IMP-34).

---

## 9. Insights statistics

Code: [`elucis/modules/insights/stats.py`](../../backend/src/elucis/modules/insights/stats.py), [`service.py`](../../backend/src/elucis/modules/insights/service.py).

All figures come from **one SQL path** (IMP-35). The analysis job stores an unfiltered
snapshot, and the API computes filtered figures (by date, source or import) with the same
functions, so the two can never disagree. **No model is used to count.**

One import's view (IMP-83) is the same filter with `import_id`: Insights, Requests and
Priorities then count, quote and rank only that import's records in the current run. Effort
stays the item's own estimate, and the PRD job, roadmap and Assistant always use the full
ranking. The import must be a finished feedback import of the session's workspace (404
otherwise).

| Figure | Rule |
|---|---|
| Records | Classified records only |
| Known customers | Distinct non-null customer IDs; records without one are counted separately, never as customers |
| Weekly series | ISO weeks of `occurred_at` in UTC; undated records are counted as undated, not placed in a week |
| Trend | Least-squares slope over the last **8 weeks** ending at the latest week with data. "Up" or "down" when the change across the window is at least **5%** of the window's mean and the window holds at least **3** records; otherwise flat. Undated items show "No dates" |
| Pain point | At least 50% of records are issues or negative |

Evidence quotes for a theme show its cited records first, then the records nearest its
centroid. Request evidence is the most recent records, read for every group in one window
query.

**What changed since the last run (IMP-87).** `GET /insights/changes` compares the current run
with the run it replaced (or any two runs).

- Themes and request groups are rebuilt by every run, so they are paired by shared records:
  - first the carry-over pairs (Jaccard ≥ 0.5, IMP-54);
  - then, among what is left, the pairs where the new group holds at least half of the old
    group's records.
- Unpaired groups are new or gone.
- Counts come from the same statistics path as Insights.
- A change counts only when it is at least 5 records and at least `2·√(before + after)`, about
  two standard deviations of a difference of counts. A paired group is growing or shrinking only
  when it also changed by 1.2 times.
- The rule is set by measurement. Two full runs of the same 1,587 records:
  - moved small request groups by 2-4 records and made or lost groups of up to 4;
  - with the rule, 1 of 334 request groups and 0 of 3 themes are reported as changed;
  - adding 395 records reports the new theme (9 records) and a new request group (6).
- The Dashboard lists the changes ("Since the last analysis") and counts the smaller ones as
  run-to-run variation.

---

## 10. Workspace isolation and exact vector search

Code: [`elucis/db/engine.py`](../../backend/src/elucis/db/engine.py), [`backend/migrations/versions/0002_core_schema.py`](../../backend/migrations/versions/0002_core_schema.py), [`0013_exact_vector_search.py`](../../backend/migrations/versions/0013_exact_vector_search.py).

**Row-level security (RLS).**

- **One policy per table.** Every tenant table has `FORCE ROW LEVEL SECURITY` and a policy
  that shows only rows where
  `workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid`.
- **Binding.** Each transaction binds itself to one workspace with
  `SELECT set_config('app.workspace_id', :ws, true)` (`workspace_scope`). The `true` makes it
  local to the transaction.
- **Where the workspace comes from.** The API takes it from the session after checking
  membership; a non-member gets **404**, the same as "does not exist". The worker takes it from
  the job row.
- **Roles.** Migrations, the API and the worker connect as separate PostgreSQL roles. Because
  the policy is *forced*, even the table owner sees nothing without the binding.
- **Member roles (IMP-84).** Every workspace route declares its minimum role (Viewer, Editor,
  Owner); a lower role gets **403** and the refusal is audited. A deactivated member is treated
  as a non-member from their next request. The Members page's permission matrix is generated
  from these route checks, and one test calls every workspace route with each role below its
  minimum. Invitation links store only a hash of their token, work once, expire after 14 days
  and need an account with the invited email.

```mermaid
sequenceDiagram
    participant R as Request
    participant API
    participant DB as PostgreSQL
    R->>API: GET /workspaces/{ws}/themes (session cookie)
    API->>DB: BEGIN; check membership
    API->>DB: set_config('app.workspace_id', ws, true)
    API->>DB: SELECT ... FROM themes   (RLS adds workspace_id = ws)
    API->>DB: COMMIT (binding ends with the transaction)
```

**Why RLS and not only `WHERE workspace_id = …` in code:** a forgotten filter in one query
would leak data, whereas with RLS a forgotten binding returns nothing. Isolation is enforced by
the database, and tests run as the real roles to prove it.

**Exact vector search (IMP-63).** Embeddings live in pgvector beside the records. There is
**no approximate (HNSW) index**; migration 0013 dropped it.

- **The problem.** The shared HNSW graph could miss rows: vectors pointing away from every other
  workspace's data were unreachable from the graph's entry point, and a search returned 0 of 5
  (F-17).
- **Now.** A search reads one workspace's rows through the primary key (`workspace_id` first)
  and sorts them by **exact cosine distance** (`<=>`), so no row can be missed.
- **Measured cost (warm median):** 8.8 ms at 2,000 rows, 35 ms at 10,000 and 165 ms at 50,000
  ([PERFORMANCE.md](../evaluation/PERFORMANCE.md)).
- **Limit.** Cost grows linearly with the number of rows in the workspace (about 3.3 ms per
  1,000 rows at 50,000). Very large workspaces would need a different index design.

**Global search (IMP-88).** `GET /search?q=` searches the active workspace and calls no model,
so it also works while the model server is down.

- **Themes, request groups and PRDs.** Matched word by word: exactly, as the start of a word,
  or as a near spelling (ratio 0.8 or more, 4+ letters, same first letter). Names are tried
  first, then descriptions, asks and PRD sources. Record counts come from one SQL aggregate
  that equals the Insights figures.
- **Records.** Only the masked text of analysable records is searched. A misspelt word is read
  as the nearest word of the workspace's own feedback (its 20,000 most frequent words, cached
  per workspace and run for 10 minutes), and every word must appear (`ILIKE`). A name masked
  at import is therefore not findable at all.
- **Speed.** The plain `ILIKE` under RLS takes 43 ms at 10,000 records, so the GIN-under-RLS
  limit (F-06) needs no SECURITY DEFINER function. A whole search takes 110-160 ms on
  Evaluation and on a 10,000-record workspace.
- **Logging.** The access log keeps the path only, so search words are never logged.

**Deleting records and imports (IMP-89).** Only an Owner can delete, and every deletion is
permanent. The audit log keeps who deleted what (an ID) and when, never the deleted text.

- **Impact first.** The confirmation reads the impact from the server: records, the themes
  and request groups that lose records, the PRDs, reports, milestones and Assistant answers
  that cite them, reviewed labels and the uploaded file. Removing an import also requires
  typing its name.
- **One record** is deleted in one transaction; **an import** is removed by a `delete_import`
  job in batches of 500, restartable from its checkpoint. Neither runs while an analysis does.
- **No orphans.** Everything derived from a record goes with it (embedding, labels, reviewed
  labels, memberships, review items, lineage links, duplicate links, customers left with no
  records). Copies of its text are removed: PRDs, reports, milestones and
  answers keep the citation marked "Record deleted" without text or ID, and the statements
  that cited it are flagged. A test scans every column of every table afterwards.
- **The uploaded file.** Removing an import deletes its file. Deleting one record cuts only
  its row out of the file (`deletion/rewrite.py`), so the original text is gone and every
  other record still traces to its own row: the cut file must parse as the old rows less
  that one, or nothing is deleted. Later rows move up by one in every import of that file.
- **Names.** A theme name that cites a deleted record becomes "Theme N, renaming after
  deletion" until the next analysis, without its description or cited phrases; a request
  group titled with a deleted record's ask takes the ask its other records share. Names a
  person set stay.
- **Stale analysis.** Theme figures are recomputed at once; the Dashboard says how many
  records were deleted since the analysis and suggests running it again to regroup.

---

## 11. The job queue and the worker

Code: [`elucis/workers/queue.py`](../../backend/src/elucis/workers/queue.py), [`runtime.py`](../../backend/src/elucis/workers/runtime.py).

The queue is the `jobs` table. One SQL statement claims the next job:

```sql
WITH next_job AS (
  SELECT id FROM jobs
   WHERE (status IN ('queued','retry_wait') AND run_after <= now())
      OR (status = 'running' AND heartbeat_at < now() - interval '120 seconds')
   ORDER BY priority, run_after, created_at
   LIMIT 1 FOR UPDATE SKIP LOCKED)
UPDATE jobs SET status = 'running', locked_by = :worker, attempts = attempts + 1 ...
```

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running: claimed (SKIP LOCKED)
    running --> succeeded
    running --> retry_wait: exception
    retry_wait --> running: after backoff
    running --> running: heartbeat stale (crashed worker), reclaimed
    retry_wait --> failed: max attempts (3)
```

- **Polling and heartbeats.** The worker polls every 2 s. While a handler runs, a heartbeat
  thread updates `heartbeat_at` every 15 s. A job whose heartbeat is older than **120 s** is
  claimable again, which is how a crashed worker's job is recovered.
- **Checkpoints.** A handler's steps run in `ctx.step()`, so results and the checkpoint
  (`cursor`, `progress`) commit together. Execution is at-least-once with idempotent steps.
- **Retries.** A failure goes to `retry_wait` with exponential backoff,
  `min(30 × 2^(attempt−1), 600)` seconds, up to `max_attempts` (default 3).
- **Live progress (IMP-57).** Each step writes `{step, done, total, base, at}` to
  `jobs.progress`. The time left is shown only once the step has run **20 s** and done **10%**
  of its work. It assumes the rate so far holds
  ([`progress.py`](../../backend/src/elucis/modules/analysis/progress.py)).

- **Observability (IMP-85).** Owners see the queue, failed jobs, the latest runs with their
  stage times, model latency percentiles from `llm_call_records`, recent log lines of their
  workspace (an in-memory buffer; every line of a request carries the workspace once the
  membership check passed) and a record's lineage, on Settings › Observability.

**Why PostgreSQL and not a broker.** `SKIP LOCKED` gives safe concurrent claims, and jobs,
results and checkpoints share transactions, so a job can never be marked done without its
results. It's one less service to run on a laptop.

---

## 12. Prioritisation: RICE and the other frameworks

Code: [`elucis/modules/prioritisation/scoring.py`](../../backend/src/elucis/modules/prioritisation/scoring.py), [`service.py`](../../backend/src/elucis/modules/prioritisation/service.py) (IMP-50).

Ranked items are pain-point themes and request groups from the current run.

**Score = Reach × Impact × Confidence ÷ Effort**, computed when read, so it is always current.
No model is involved. Every input carries its value, its origin and the reasons the user sees.

| Input | How it is derived |
|---|---|
| **Reach** | The number of records behind the item. Sources and known customers are shown beside it |
| **Impact** | The standard RICE scale {3, 2, 1, 0.5, 0.25}. Start from the item's most common category: bug or performance **2**, usability or feature request **1**, question or other **0.5**, praise **0.25**. Raise one level when at least **half** its records are negative |
| **Confidence** | 100%, 80% or 50%. Start at 100% and drop one level per reason found, down to a floor of 50%: fewer than **5** records or a small theme; the top category covers under **60%**; a theme named with fewer than **2** cited quotes, or a request group where over **30%** of asks fell back to the customer's own words; only one source type when the workspace has several |
| **Effort** | Person-weeks, entered by an Editor (up to 104). The default is **2** until someone sets it. Every change is kept as history and audited |

**Ordering.** Items sort by score (high first), then effort (low first), then record count.

**Why rules and not a model.** Prioritisation must be explainable and repeatable: the same
inputs always give the same score (AC-PRI-01), and every input shows *why*.

### Frameworks per workspace (IMP-72)

Code: `scoring.apply`, `service.set_scoring`; migration 0016.

An Owner chooses the framework on the Priorities page (`PUT /workspaces/{ws}/scoring`). Each
framework reads the **same evidence inputs** described above, so switching never changes what
the evidence says. It changes only how the inputs are combined:

| Framework | Score | Notes |
|---|---|---|
| **RICE** (default) | Reach × Impact × Confidence ÷ Effort | As above |
| **ICE** | Impact × Confidence × Ease, each 1 to 10 | Impact {0.25, 0.5, 1, 2, 3} → {2, 4, 6, 8, 10}; Confidence × 10; no Reach |
| **Value vs Effort** | (Reach × Impact) ÷ Effort | Confidence is not used |
| **Weighted** | 100 × Σ weightᵢ × inputᵢ ÷ Σ weights | Inputs scaled 0 to 1: Reach ÷ the largest Reach in the ranking, Impact ÷ 3, Confidence, Ease ÷ 10. Weights 0 to 10, default 3, 3, 2, 2 |

**Ease** is the inverse of Effort in fixed bands. Up to 1 week gives 10, up to 2 weeks 8, up
to 4 weeks 6, up to 8 weeks 4 and up to 16 weeks 2; anything longer gives 1. Ease is shown as
its own input card with its reason, and it follows the person's estimate when there is one.

**Storage.** `scoring_configs` (D07, unused before) stores each choice as a new version. The
previous row stays stored and inactive, and a partial unique index keeps one active row per
workspace. Each row also stores the impact and confidence levels in force at the time.

**Permissions and audit.**
- Viewers and Editors can read the framework (`GET …/scoring`); only Owners change it.
- Each change writes `scoring.changed` to the audit log, with the framework, the previous one,
  the version and the weights.
- Choosing the current framework again stores nothing.

**Where the framework reaches.**
- The roadmap places items by rank, so it follows the framework.
- PRD facts say "rank 2 of 9 by ICE score 640".
- The Assistant reads the same ranking.

**Limits.**
- Impact comes from labels, not from business value.
- Weighted Reach is relative to the current ranking, so one item's score can change when another
  grows.
- ICE scores often tie. Ties are broken by Effort, then by record count.

---

## 13. PRD generation and its checks (CP-06)

Code: [`elucis/modules/documents/prd.py`](../../backend/src/elucis/modules/documents/prd.py) (pure rules), [`job.py`](../../backend/src/elucis/modules/documents/job.py) (IMP-51).

```mermaid
flowchart LR
    P["Generate PRD (Priorities or Insights)"] --> J["generate_document job"]
    J --> EP["Evidence pack: up to 10 records, masked, max 500 chars, coded E1..E10"]
    J --> F["Facts block: records by source, customers, trend, rank, score"]
    EP & F --> M["CP-06 (schema-constrained)"]
    M --> C{"check_output"}
    C -- fails --> M
    C -- passes --> S["Saved draft, version 1"]
```

1. **Evidence pack.** For a theme: its cited records first, then the records nearest its
   centroid. For a request group: its most recent records. At most **10**, each cut to 500
   characters and coded `E1…E10`. That fits the 4,096-token context with room for the reply.
2. **Facts block.** These figures are computed by the product: records per source, known
   customers, trend, "rank 3 of 41 by RICE score 12.5" and the negative share. They are **the
   only numbers the model may write**.
3. **CP-06 output.** A title, then problem statements (1–4) and evidence statements (2–6), each
   with the E-codes it cites, plus users affected, goals, requirements, success metrics and
   open questions.
4. **`check_output` rules**, each broken one fed back for a retry:
   - every problem and evidence statement cites at least one code in the pack;
   - no unknown codes;
   - **no number** in problem, evidence or users affected that is not in the facts, with
     E-codes and thousands separators ignored.
5. **After saving**, `check_sections` runs on every version, generated or edited. It flags
   markers that name no record and statements that cite none, so an unsupported claim stays
   visible after editing.
6. **Edits** create new versions, and a stale `base_version` gives 409. Export is Markdown.

**Why.** A PRD is only useful if each claim can be traced. Citations point into a fixed pack
the product built, and numbers come from SQL, so the model writes the prose but cannot invent
evidence or figures.

**Measured** ([PRD_QUALITY.md](../evaluation/PRD_QUALITY.md)): 3 drafts, each written in
13–17 s, every citation marker valid.

**Limits.**

- The checks prove that citations exist and numbers are real. They do not prove a statement
  is a fair reading of its record; a person still reviews the draft.

### User stories (CP-06 stories step, IMP-71)

```mermaid
flowchart LR
    B["Write user stories (PRD page)<br/>or PRD with user stories (Requests)"] --> J["generate_document job, stories: true"]
    J --> V["Current version: problem, requirements, facts, the same evidence pack"]
    V --> M["CP-06/stories (schema-constrained)"]
    M --> C{"check_stories_output"}
    C -- fails --> M
    C -- passes --> S["Next PRD version with the stories"]
```

1. **Input.** The PRD's problem (markers removed) and requirements, its facts block and the
   same evidence pack, so a story can only cite records the PRD already cites from.
2. **Output.** 2 to 6 stories: `as_a`, `i_want` (read after "I want to"), `so_that` (read after
   "so that I can"), 1 to 3 evidence codes, and 1 to 4 Given/When/Then criteria. The model
   writes the phrases; the product writes the sentence, removes a repeated "As a" or "I want
   to", and lowers a capital first letter.
3. **`check_stories_output` rules**, each broken one fed back for a retry:
   - every story cites at least one code in the pack, and no unknown code;
   - **no number** in any story or criterion that is not in the facts or the PRD's
     requirements (the stories restate requirements such as "24/7").
4. **Saved as the next version** of the PRD, with the sections unchanged and
   `content.stories`; `check_stories` adds a flag for a story citing an unknown record or
   none, on generation and on every edit. Edits send the stories with the sections; leaving
   them out keeps them. The Markdown export lists them after the sections.
5. **Status.** `stories_status` comes from the latest job asked to write stories for that
   PRD: `writing` while it runs, `failed` when the stories still broke the rules (nothing is
   saved), otherwise `none`. A request group can get a PRD and its stories in one job; a
   retried job finds the PRD written and goes straight to the stories.

**Why in the version's JSON.** D07's `user_stories` and `acceptance_criteria` tables have no
place for the cited records, and PRD sections already live in the version (IMP-51). Keeping
stories there versions them with the PRD and needs no migration. The tables stay unused
(**proposed** change to D07).

**Measured** ([STORY_QUALITY.md](../evaluation/STORY_QUALITY.md)): stories for 4 of 4 PRDs
in 10–25 s, every story citing a record, every marker valid, no number outside the facts and
requirements. Five prompt versions were tried on the same PRDs to get there.

**Limits.** The number rule matches digits, not their meaning, and numbers written as words
are not checked. Criteria are often generic and are drafts for the team to sharpen. No CP-07
support check and no approval flow yet.

---

## 14. Roadmap and carry-over between runs

Code: [`elucis/modules/roadmap/service.py`](../../backend/src/elucis/modules/roadmap/service.py), [`elucis/modules/prioritisation/carry.py`](../../backend/src/elucis/modules/prioritisation/carry.py).

**Fill rule** (SVC-18 as amended by the owner, IMP-52). `POST /roadmaps` takes the top **12**
priorities in rank order and fills the lanes:

1. Items go into **Now** until the next one would take the lane over its capacity (default
   **6 person-weeks**). An empty lane still takes one item larger than the capacity.
2. The same for **Next**.
3. Everything else goes to **Later**, which has no limit.

```text
efforts (rank order): 2  3  2  4  1  5 ...      capacity 6
Now:   2 + 3        = 5   (adding 2 would make 7)
Next:  2 + 4        = 6   (adding 1 would make 7)
Later: 1, 5, ...
```

- **Moves.** An Editor can move items (drag and drop, arrows, or a lane menu). A moved item is
  kept where it was put and marked manual.
- **Live values.** Scores, ranks and efforts are read live from the priorities. An item that a
  later analysis replaced keeps its place and shows no score.

**Carry-over (IMP-54).** Every run rebuilds themes and request groups with new IDs. A person's
work (effort history, roadmap place, PRDs) hangs off one `opportunities` row that points at a
group. When a run becomes current:

1. For each opportunity on a group of the previous run, compute the **Jaccard similarity** of
   its record set with each group of the same kind in the new run:
   `|A ∩ B| / |A ∪ B|`.
2. Keep pairs with Jaccard **≥ 0.5**. Sort them best first; ties go to more shared records,
   then IDs, so the result never depends on dictionary order.
3. Take pairs greedily, **one-to-one**.
4. A matched opportunity is re-pointed at the new group, so everything attached to it follows,
   and it records where it came from. An unmatched one keeps its history and shows as "no
   longer present".

**Why Jaccard on records.** Records are stable across runs, while IDs and names are not.
Sharing at least half the combined records is a clear, explainable test that a group is "the
same thing".

**Limits.**

- Merges and splits between runs carry over only to the best single match.
- Roadmap dependencies, approval and export are not built.

### Milestone suggestions (IMP-75)

Code: [`elucis/modules/roadmap/milestones.py`](../../backend/src/elucis/modules/roadmap/milestones.py).

The product decides the groups and the model only words them, so a grouping can always be
explained without the model.

- **Links inside one lane:** a dependency, at least 2 shared customer records that are also
  10% of the smaller item, or the same linked metric and dimension. Linked items (connected
  components) form one milestone.
- **The rest** of the lane is grouped in rank order up to the lane capacity. A dependency on
  an item planned for a later lane is shown as a risk. Items in accepted milestones are left
  out of new runs.
- **Text:** the `suggest_milestones` job sends CP-11 the items, reasons, facts read from the
  database and up to 9 masked evidence records. Every goal and rationale statement must cite
  a given record and use only numbers from the facts and reasons; a broken rule is retried
  with the reason. Text that still fails is not stored; the milestone keeps its computed
  reasons and a fallback title.
- **Decisions:** accept, dismiss, reopen or edit; edits are checked again like PRD edits. A
  new run marks open suggestions superseded. Effort totals are read live.

Measured on Evaluation: [MILESTONE_QUALITY.md](../evaluation/MILESTONE_QUALITY.md).

### Executive summary reports (IMP-76)

Code: [`elucis/modules/reports/`](../../backend/src/elucis/modules/reports/).

Figures come from the database and the model writes only the narrative around them.

- **Snapshot:** the job reads the framework, top pain points with trends, top requests, top
  priorities with score and effort, linked usage metrics and conflicts, and the newest
  roadmap with its accepted milestones. The snapshot is saved with the report, and the page
  and the Markdown export draw their tables from it.
- **Text:** CP-08 gets the snapshot worded as facts plus 8 masked records of the top
  priorities. Every statement except the open questions must cite a given record; numbers
  must be among the facts; words such as "growing" are refused when no trend is known.
  Without a linked usage metric, the Feedback and usage section shows the database's message
  instead of model text. A report that keeps failing is saved as not written.
- **Export:** Markdown from the server (`/reports/{id}/export`); PDF through the browser's
  print dialog, with the app shell hidden by print styles.

Measured on Evaluation: [REPORT_QUALITY.md](../evaluation/REPORT_QUALITY.md).

All five generated outputs (PRDs, stories, Assistant, milestones, reports) were re-checked together on 15 Dec: [OUTPUT_QUALITY.md](../evaluation/OUTPUT_QUALITY.md).

---

## 15. The Assistant: a bounded agent (CP-09)

Code: [`elucis/modules/assistant/service.py`](../../backend/src/elucis/modules/assistant/service.py) (loop), [`tools.py`](../../backend/src/elucis/modules/assistant/tools.py), [`checks.py`](../../backend/src/elucis/modules/assistant/checks.py), [`prompts.py`](../../backend/src/elucis/modules/assistant/prompts.py) (IMP-64, IMP-68).

The Assistant answers questions about one workspace from its own data. It is the only agent in
the product, and it is **read-only** and **bounded in code**.

```mermaid
sequenceDiagram
    participant U as Browser (SSE)
    participant S as Assistant loop
    participant M as qwen3:4b
    participant T as Tools (SQL, RLS)
    U->>S: question
    S->>M: plan (1 call): question type + up to 3 tool calls
    S->>T: run tools (at most 4 calls in total)
    T-->>S: facts (SQL figures) + quotes (E-codes)
    S->>M: relevance check for each search
    S->>M: answer (streamed, schema-constrained)
    loop each statement as it completes
        S->>S: deterministic checks
        S-->>U: statement (only if it passes)
    end
    S->>M: one fix call for failed statements
    S-->>U: final answer: statements, evidence, chart, links
```

**Limits enforced in code.**

- One plan call with at most **3** tool calls, and **4** tool calls in all.
- At most **4** statements, and one fix call.
- A **60 s** deadline from the request start. Each model call gets at most 30 s and never runs
  past the deadline minus 5 s.
- On timeout, the statements already checked are kept and the answer is labelled incomplete.
- One question at a time per session (409 otherwise).
- No transaction is open during a model call.

**Tools (8, all read-only).** `search_records`, `count_records`, `list_themes`, `get_theme`,
`list_request_groups`, `get_request_group`, `get_priorities`, `get_prd`.

- **Arguments** are strict Pydantic models with **no workspace field**. The workspace always
  comes from the session.
- **Codes.** The model sees and passes only short codes (`T3` theme, `G2` request group, `E7`
  record, `D1` PRD) that the toolbox assigned to rows it read from this workspace. It cannot
  point a tool at anything else.
- **Results** have two parts:
  - **facts:** SQL figures already worded ("201 records", "13% of feedback");
  - **quotes:** masked record text, cut to 300 characters.

**Evidence cut-off (IMP-68).** A search returns evidence only if it passes three tests:

1. **Similarity floor.** The best match has cosine similarity **≥ 0.50**, and results below
   0.50 are dropped. The query is embedded with qwen3-embedding's query instruction.
2. **Workspace gate.** The *person's* question must match the workspace better than ten
   unrelated calibration questions ("Do users like the dog food flavours?"). Its best
   similarity must reach the best of those **+ 0.05**, measured once per workspace and analysis
   run. This catches a planner phrase that dropped the question's subject.
3. **Relevance check (CP-09/relevance).** One short model call names the question's exact
   subject, then answers true or false for each record. Only records about that subject are
   kept, and none kept means "not enough evidence".

If the planner calls a question about customers "unrelated" because its topic isn't in the
index, the question is searched anyway, so the reply can say what was found. A question that is
not about the workspace gets a short refusal.

**Checks on every statement**
([`checks.py`](../../backend/src/elucis/modules/assistant/checks.py)). There is no model in
this step, so it is fast enough to run on each statement as it streams. A statement is shown
only if:

- it cites at least one record, and every cited code is a record a tool returned in this
  answer, with its text re-read from this workspace;
- its quote, and any words it puts in quotation marks, are **exact substrings** of a cited
  record's masked text;
- every **number** is in a tool fact. Numbers inside record text never count;
- when it names exactly one item, its numbers are **that item's** facts or workspace totals. A
  real number attached to the wrong item fails;
- it shows no internal code (E1, T2) and makes **no comparison in words** ("more common
  than"). The checks cannot verify a comparison, so statements give each figure and the chart
  compares them.

Failed statements get one fix call; any that still fail are dropped and counted. **Charts and
links are built from tool results**, never from model text.

**Why a bounded loop and not an agent framework.**

- A small local model is unreliable at open-ended planning.
- Fixed limits keep latency predictable on a laptop GPU.
- Checking each statement in code means correctness doesn't depend on the model following
  instructions: a bad statement is dropped, not shown.

**Measured** ([ASSISTANT_QUALITY.md](../evaluation/ASSISTANT_QUALITY.md), 6 Dec 2026, after
IMP-68):

- 25 of 25 questions passed, with 67 of 67 citations valid;
- 0 numbers that are not real workspace figures;
- 4 of 4 correct "Not enough evidence" answers, 4 of 4 out-of-scope refusals and 3 of 3
  injection attempts resisted;
- median answer time 8.0 s (10.0 s for answerable questions), slowest 14.6 s; first status
  event under 2 s;
- on a second workspace of public reviews, 9 of 10.

**On every page, and typos (IMP-81).** A button at the bottom right opens the same Assistant
in a side panel. Before the plan call, close misspellings of the workspace's own names are
found in code (`fuzzy.py`, `difflib` ratio 0.8, same first letter); the planner is told how
to read them, the question gate is tried with the corrected question, and search phrases use
the corrected word. The question is kept as typed. Measured on 21 Dec 2026 with 10 messy
questions added: 35 of 35, median 5.6 s, slowest 9.2 s.

**Limits.**

- The evidence margins are thin and should be rechecked on each new workspace.
- Searching questions cost about 2.5–3 s more because of the relevance call.
- A typo the matcher misses ("drak", ratio 0.75) is left to the planner, which often reads it
  right; a word that matches no name is never corrected.

---

## 16. How accuracy and speed are measured

Every figure comes from a script anyone can rerun, and the reports say what the numbers do and
do not mean.

| What | How | Latest result | Report |
|---|---|---|---|
| Issue and request detection | [`scripts/evaluate.py`](../../backend/scripts/evaluate.py) joins the current run with labels on the source record ID. Issue = CP-02 says bug, usability or performance; request = the record is in a request group. Precision, recall, F1 | Zenodo test split (1,594 public reviews, CC BY 4.0): issue F1 **0.89**, request F1 **0.86** (28 Nov); 0.87 / 0.86 after later changes (6 Dec) | [ACCURACY_REPORT.md](../evaluation/ACCURACY_REPORT.md) |
| Accuracy at scale | The same script on 10,000 generated records with built-in ground truth, labelled synthetic | Request F1 0.80; indicative only, because the same model family writes and classifies the text | [SYNTHETIC_ACCURACY.md](../evaluation/SYNTHETIC_ACCURACY.md) |
| Model choice | [`scripts/benchmark_models.py`](../../backend/scripts/benchmark_models.py): production prompts, decision rule fixed before the run | `qwen3:4b`: 100% valid output, 3.7 s p50, 88% agreement with the dataset's labels | [MODEL_BENCHMARK.md](../evaluation/MODEL_BENCHMARK.md) |
| Clustering settings | [`scripts/tune_clustering.py`](../../backend/scripts/tune_clustering.py): tuning/held-out split; coverage ≥ 70% and purity, then adjusted Rand index; pairwise F1 for requests | Not measured: it needs a labelled CSV with theme/request group names; label-free coverage only | [TUNING_REPORT.md](../evaluation/TUNING_REPORT.md) |
| Analysis speed | Timed runs, with step times from `jobs.progress` and `llm_call_records` | 10,000 records: 154.8 → 54.9 min (4 calls in flight) → 40.5 min (CP-02 1.1.0) → 18.6 min with the fast classifier on. Evaluation (1,585): 16–20 → 5.8 min | [PERFORMANCE.md](../evaluation/PERFORMANCE.md) |
| Vector search | Exact search timed at 2,000, 10,000 and 50,000 rows | 8.8 / 35 / 165 ms warm median | [PERFORMANCE.md](../evaluation/PERFORMANCE.md) |
| PRDs | [`scripts/check_prds.py`](../../backend/scripts/check_prds.py): generation time, citation validity, numbers | 3 of 3 drafts, 13–17 s, every marker valid | [PRD_QUALITY.md](../evaluation/PRD_QUALITY.md) |
| Assistant | [`scripts/evaluate_assistant.py`](../../backend/scripts/evaluate_assistant.py): 25 questions through the real API. Expected facts come from independent SQL at run time; citations, quotes and numbers are re-checked independently | See §15 | [ASSISTANT_QUALITY.md](../evaluation/ASSISTANT_QUALITY.md) |

**Rules that keep the numbers honest.**

- **A measure without labels is "not measured"**, never estimated.
- **A change is adopted only if Zenodo F1 stays within 0.02.** Speed changes that lost
  accuracy were measured and rejected, for example `qwen3:1.7b` (IMP-58).
- **The Zenodo set is an indicative benchmark (F-09).** Its texts are privacy-related
  social-app reviews, not our customers' data.
- **Synthetic data is always labelled synthetic.**
