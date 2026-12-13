# Code walkthrough: how Elucis AI works, and how to debug it yourself

For contributors. Read it with the code open. Every section follows one request or job from start to finish: which function calls which, what goes in and out, which errors can happen, and how to find the cause **with SQL and logs, without asking an AI**.

Paths are relative to `backend/src/elucis/` (backend) and `frontend/src/` (frontend).

## Folder map

Top level:

- `backend/`: the Python API and worker (FastAPI, SQLAlchemy, uv). One package, `elucis`, starts as two processes: the API (`uvicorn`) and the worker (`elucis-worker`).
- `frontend/`: the React web app (Vite, TypeScript, pnpm). In development it proxies `/api` to the API on port 8000.
- `database/`: one-time PostgreSQL setup, run before any migration. `bootstrap/` creates the roles (`app_owner`, `app_api`, `app_worker`), the databases and the pgvector extension. `wsl/` installs PostgreSQL in WSL.
- `scripts/windows/`: PowerShell scripts for setup (`00`–`40`), daily use (`dev-db`, `dev-api`, `dev-worker`, `dev-web`, `run-local`) and checks (`90-verify`).
- `docs/`: requirements (`requirements/`), design D00–D12 (`design/`), decisions and the technical design (`architecture/`), measurements (`evaluation/`), setup (`setup/`), this guide (`learning/`) and README screenshots (`images/`).
- `.github/`: CI (`workflows/ci.yml`: Backend and Frontend jobs on every pull request) and the PR template.
- `data/`, `tmp/`: git-ignored. `data/` holds uploaded files and local evaluation inputs; `tmp/` holds scratch output. Never commit either.

Backend (`backend/`):

- `src/elucis/main.py`: builds the FastAPI app and mounts every module router under `/api/v1`.
- `src/elucis/core/`: settings from the environment (`config.py`), the error envelope, logging and middleware. Everything else imports from here.
- `src/elucis/db/`: SQLAlchemy models (`models/`, one file per area, matching D07), engines per role and the RLS helper `workspace_scope` that binds a transaction to a workspace (`engine.py`).
- `src/elucis/api/`: shared route plumbing: one database transaction per request, the session cookie, CSRF, workspace access and role checks (`auth.py`), pagination.
- `src/elucis/modules/`: the features, one folder each (`router.py` for HTTP, `service.py` for logic, `schemas.py` for Pydantic types). Sections 2–14 below follow them.
- `src/elucis/ai/`: the Ollama and Gemini clients and the versioned prompts with their output schemas (`prompts.py`). Modules call models only through these.
- `src/elucis/workers/`: the worker process. `queue.py` is the PostgreSQL job queue, `runtime.py` claims jobs and runs the heartbeat, and `main.py` maps job types to handlers in `modules/`.
- `src/elucis/security/`: password hashing, encryption of workspace secrets (Fernet), session tokens.
- `migrations/`: Alembic migrations, `versions/0001`–`0015`. A migration is a numbered Python file that changes the database schema one step (tables, columns, RLS policies, grants), with an `upgrade` and a `downgrade`. `uv run alembic upgrade head` applies the missing ones in order, connected as `app_owner` (`DATABASE_MIGRATION_URL`). The API and worker roles cannot change the schema.
- `tests/`: pytest. Database tests run as the real roles on `elucis_test`, in a throwaway schema per session. `fakes.py` replaces the models so no GPU is needed.
- `scripts/`: dev and evaluation tools run by hand (`evaluate.py`, `benchmark_models.py`, `tune_clustering.py`, `evaluate_assistant.py` and others). The app never imports them.

**How the worker reaches the database.** It reads the same settings as the API and connects as the `app_worker` role (`DATABASE_WORKER_URL`, falling back to `DATABASE_URL`) through `db/engine.get_engine("worker")`. It talks to the API only through the database. The API inserts a row in `jobs`. The worker polls `jobs` every 2 s and claims one row with `FOR UPDATE SKIP LOCKED`. It binds each transaction to the job's workspace, so RLS applies to it as it does to the API, then writes results and progress back to the same tables the API reads (§3).

Frontend (`frontend/src/`):

- `app/`: the route table (`routes.tsx`), providers and the TanStack Query client.
- `features/`: one folder per screen or area (`priorities`, `documents`, `roadmap`, `assistant`, …), each with its page components and `queries.ts`.
- `lib/api/`: the only way to call the backend: `client.ts` (CSRF header, error envelope → `ApiError`), `endpoints.ts`, and `types.ts`, which mirror the backend schemas.
- `components/`: shared UI: `ui/` (buttons, inputs, tables), `layout/` (app shell, navigation, empty and error states), `evidence/` (quote cards, highlighting), `brand/`.
- `config/product.ts`: the product name, the only place it is set on the frontend.
- `test/`: test setup and helpers, including the guard that keeps internal labels out of the UI.

For the design reasons behind each part (why HDBSCAN, why RLS, why a bounded Assistant), read [TECHNICAL_DESIGN.md](../architecture/TECHNICAL_DESIGN.md) first.

---

## 0. The big picture

```text
Browser (React, Vite dev server :5173)
   │  /api/...  (Vite proxies to :8000)
   ▼
API process (FastAPI, uvicorn :8000)          Worker process (elucis-worker)
   │  one DB transaction per request              │  polls the jobs table every 2 s
   │  writes rows + queues jobs                   │  runs one job at a time, step by step
   ▼                                              ▼
PostgreSQL 18 + pgvector (WSL)  ◄─────────────────┘
                                                  │
                                       Ollama (:11434): qwen3:4b, qwen3-embedding:0.6b
```

- The **API never runs long work.** It validates, writes rows and puts a row in `jobs`. Two exceptions: `POST /analysis-runs` and `POST …/prd` ask Ollama "is the model installed?" (a quick GET), and the Assistant answers inside the API request (§14).
- The **worker** does the slow work: imports (`ingest`), analysis (`analysis`), PRD drafts (`generate_document`), workspace deletion (`delete_workspace`).
- **Row-level security (RLS):** every tenant table only shows rows whose `workspace_id` matches `SET LOCAL app.workspace_id`. If a query "returns nothing" although the data is there, the transaction is probably not bound to the workspace (see §17).

Start everything: `.\scripts\windows\dev-db.ps1 start`, then `dev-api.ps1`, `dev-worker.ps1`, `dev-web.ps1` (or `run-local.ps1`). **The worker does not reload code:** restart it after changing backend code.

---

## 1. A request through the API

`main.py: create_app(settings)` builds the app → `api/v1/router.py: build_router` mounts the module routers under `/api/v1`.

For a typical workspace route, e.g. `GET /api/v1/workspaces/{ws}/imports`:

1. `core/middleware.py` adds a request ID (`X-Request-ID`), enforces body limits (1 MB; 20 MB on upload paths, see `is_upload_path`).
2. `api/auth.py: get_db` opens **one** transaction as `app_api` (`DbDep`).
3. `api/auth.py: current_principal` reads the `session` cookie, loads the session, checks idle/absolute expiry, checks `X-CSRF-Token` on POST/PATCH/DELETE.
4. `api/auth.py: WorkspaceAccess(min_role)` (`ViewerDep` / `EditorDep` / `OwnerDep`): membership or **404**, binds RLS (`workspace_scope`), role check or **403** + `authz.refused` audit row.
5. The route calls the module's `service` function.
6. Any `AppError` (`core/errors.py`) becomes `{"error": {"code", "message", "details", "request_id"}}`.

| Status | Code | Usual cause |
|---|---|---|
| 401 | `not_authenticated` / `session_expired` | No cookie, or the session expired (30 min idle, 12 h max) |
| 400 / 403 | `csrf_missing` / `csrf_invalid` | Write without the `X-CSRF-Token` header (the frontend adds it from `/auth/me`) |
| 403 | `forbidden_role` | e.g. a Viewer starting an import |
| 404 | `not_found` | Not a member of that workspace (deliberately the same as "does not exist") |
| 409 | `run_in_progress` | An analysis run is queued or running |
| 422 | `validation_failed` / `no_analysable_records` | Bad input; `details` says which field |
| 503 | `model_unavailable` / `database_unavailable` | Ollama or PostgreSQL not reachable |

**Debug:** every log line has the request ID. The UI shows it as "Reference: …" under errors. Search the API terminal for that ID.

---

## 2. Imports: upload → check → start (API-14, check, API-15)

Code: `modules/imports/` (new), reusing `modules/ingestion/` (reading files, mapping, row validation).

```text
POST /workspaces/{ws}/files           router.upload_file
  ingestion.service.read_source_input(file | pasted_text, max_bytes) -> SourceInput(kind, data, filename, sha256)
  imports.service.store_upload(db, settings, ctx, src, source_type)
     ingestion.service.preview_source(...)  -> FilePreviewOut (format, encoding, columns, 20 rows, suggested mapping)
     earlier file with the same sha256?      -> duplicate_of_file (DR-10: a warning, never a refusal)
     storage.write_file(upload_dir, "<ws>/<uuid>", bytes)   (atomic: .partial then rename)
     INSERT source_files (+ data_sources "File uploads" on first use)
  -> 201 SourceFileOut

POST /workspaces/{ws}/files/{id}/check   -> ingestion.service.validate_source(...) on the stored file
POST /workspaces/{ws}/imports            imports.service.start_import(db, settings, ctx, ImportIn, Idempotency-Key)
     metrics? -> 422 not_supported_yet
     ingestion.service.open_for_rows(...)    -> 422 if the mapping does not fit or > 20,000 records
     identity.repository.enqueue_job(job_type="ingest", payload={"import_job_id"})
     INSERT import_jobs (status queued) + audit "import.started"
  -> 202 JobRef {job_id, resource_id = import id}
```

Errors: 413 `file_too_large`, 415 `unsupported_format`, 422 for bad JSON/CSV with a line number, 404 for an unknown file ID.

**Debug an upload:**

```sql
-- as app_owner (psql in WSL), always bind the workspace first:
SELECT set_config('app.workspace_id', '<workspace uuid>', false);
SELECT id, original_filename, size_bytes, detected_format, created_at FROM source_files ORDER BY created_at DESC LIMIT 5;
```

The bytes are in `data/uploads/<workspace>/<file id>`.

---

## 3. The ingest job (worker)

Code: `modules/imports/pipeline.py: run_ingest(ctx, settings)`, registered in `workers/main.py: build_handlers`.

```text
Worker.run_once (workers/runtime.py) claims a job (FOR UPDATE SKIP LOCKED), starts a heartbeat thread
run_ingest
  _start           -> import row 'processing'; load the file; FileAdapter + RowValidator;
                      decrypt the workspace's customer-key secret; detect the rating scale
  while position < total:
    _ingest_batch  (ONE transaction per 500 rows)
       RowValidator.validate(item) -> NormalizedRecord | RowError
       preprocessing.prepare.prepare_batch(db, BatchContext, records)   (§4)
       INSERT feedback_records ... ON CONFLICT (workspace, import, row, segment) DO NOTHING
       INSERT import_row_errors (rejected rows, failed records)
       queue.checkpoint(job, {"position": stop, "flags": {...}}, {"processed", "total"})
  _finish          -> build_report (counts FROM THE DATABASE), reconcile (DR-40), final status
```

- **Restart safety:** results and the cursor commit in the same transaction. After a crash the job is reclaimed (heartbeat older than 120 s) and resumes at `jobs.cursor.position`. Re-running a finished import does nothing.
- **Reconciliation:** `received = imported + rejected + duplicates + filtered + failed`. A mismatch sets the import to `failed` with "Reconciliation error".
- Job statuses: `queued → running → succeeded | succeeded_with_errors | retry_wait | failed`. Import statuses mirror them (`processing`, `completed`, `completed_with_errors`, `failed`).

**Debug a stuck or failed import:**

```sql
SELECT id, job_type, status, attempts, error, cursor, progress, heartbeat_at, run_after
  FROM jobs ORDER BY created_at DESC LIMIT 5;
```

- `status = queued` forever → the worker is not running. Start `dev-worker.ps1`.
- `retry_wait` → it failed and will retry at `run_after`; `error` holds the exception type; the worker terminal has the traceback.
- `failed` with "no handler for job type" → an old worker without that handler is running. Restart it.

```sql
SELECT status, report FROM import_jobs ORDER BY created_at DESC LIMIT 1;
SELECT row_number, kind, stage, code, message FROM import_row_errors WHERE import_job_id = '<id>' ORDER BY row_number;
```

---

## 4. Preprocessing (inside each ingest batch)

Code: `modules/preprocessing/`. Pure functions, each one tested on its own. The order is D06's:

| Step | Function | In → out | Excludes as |
|---|---|---|---|
| Clean | `clean.clean_text(raw)` | raw → text without HTML, quoted replies, signatures, control characters; NFC | – |
| Noise | `noise.is_noise(text)` | bool (no letters; boilerplate; < 3 words without a signal term) | `noise` |
| Standardise | `standardise.rating_1_to_5`, `product_version`, `customer_key(secret, id)` | 1–5 rating, "3.2.1", HMAC-SHA256 key | – |
| PII | `pii.mask(text)` → `Masked(text, counts)` | `[EMAIL] [PHONE] [CARD] [ID] [NAME]` | `pii_failed` (fail closed) |
| Duplicates | `duplicates.content_hash`, `find_primary` | same masked text **and** same customer (or both unknown, same source, within 24 h) | `duplicate` + `duplicate_of` |

`prepare.prepare_batch` runs them per record. It upserts `customers` for the keys and stores each record **in its final state**: `stage = prepared` and `analysable = true`, or one `exclusion_reason`, or `stage = failed` with a row error.

- **Masking engine:** Presidio + spaCy `en_core_web_sm`, loaded once per worker process (about 30 s the first time). If imports are slow at the start, that is the load.
- **The raw text never changes** (a database trigger refuses it). Only `processed_text` is masked, and only `processed_text` is ever shown or sent to a model.

**Debug "why was this record excluded?":**

```sql
SELECT row_number, stage, analysable, exclusion_reason, duplicate_of, pii_counts, left(processed_text, 80)
  FROM feedback_records WHERE import_job_id = '<id>' ORDER BY row_number LIMIT 50;
```

Test one function quickly without the app:

```powershell
cd backend
uv run python -c "from elucis.modules.preprocessing.pii import mask; print(mask('Mail riya@example.com, thanks Priya'))"
uv run python -c "from elucis.modules.preprocessing.noise import is_noise; print(is_noise('app crashes'))"
```

---

## 5. Analysis runs (API-31, API-32, the analysis job)

Start: `POST /workspaces/{ws}/analysis-runs` → `modules/analysis/service.start_run`:

1. Idempotency-Key repeat → same run.
2. A run queued or running → **409**.
3. No analysable records → **422**.
4. `check_models`: are `qwen3-embedding:0.6b` and the chat model installed in Ollama? If not → **503**.
5. Then it inserts `analysis_runs` (with a config snapshot) and a `jobs` row `analysis`.

The job: `modules/analysis/orchestrator.run_analysis(ctx, settings, gateway_factory)`. First `_screen` re-checks every record with the spam rules (§7). Then **the workflow is the list `STEPS`**, run in order; nothing decides the order at run time (ADR-06, no agent framework).

| Step | Function | What it does | Output tables |
|---|---|---|---|
| `embed` | `embedding.embed_step` | vectors for analysable records without one; batches of 64; 2 retries, then one by one | `record_embeddings` (+ `record_classifications` `embedding_failed`) |
| `classify` | `classify.classify_step` | CP-02 1.1.0 in batches of 20 (keys `r1..r20`, one `"<category> <sentiment>"` value each); with `FAST_CLASSIFIER` on, records the fast classifier is sure about skip CP-02 (`method = 'classifier'`) | `record_classifications` (`classified` / `unclassified`) |
| `cluster` | `themes.cluster_step` | PCA (≤ 50 components, seed 42) + HDBSCAN | `themes`, `theme_memberships` |
| `stats` | `themes.stats_step` | counts, customers, coverage, sentiment, weekly, trend | `theme_run_stats` |
| `name` | `themes.name_step` | CP-03 names each theme from 5 central + 3 boundary records; checks cited IDs | `themes.name`, `theme_run_stats.cited_record_ids` |
| `requests` | `requests.requests_step` | candidates → CP-04 asks → embed asks → agglomerative grouping | `aggregated_requests`, `request_memberships` |
| (activate) | `orchestrator.activate` | carry-over (§11), report, `succeeded`, archive older themes/requests, set `workspaces.current_analysis_run_id` | `analysis_runs`, `workspaces` |

After each step the job's cursor becomes `{"step": "<next step>"}`, so a retry resumes there. Steps report progress as they go (§8). A failed run never replaces the current one.

**Every model call** goes through `tasks.run_task(TaskContext, PromptSpec, content, Schema, check)`:

- It sends the prompt from `ai/prompts.py` with the JSON schema as Ollama `format`, then validates with Pydantic and the call's rule (`check`).
- Invalid output is retried 2 times with the error fed back, then it returns `None` and the caller falls back.
- An unreachable Ollama is retried 2 times, then the exception is raised, so the job retries later.
- Every attempt is logged in `llm_call_records`: model, prompt version, input hash, tokens, milliseconds, outcome. Prompt and reply texts are **not** stored.

**Optional Gemini backup (IMP-38):**
- `ai/gemini.py: GeminiClient` speaks Gemini's REST API (`generateContent`) and offers the same `chat_json` as the Ollama client.
- In `run_task`, it is used only when `TaskContext.fallback` is set: the workspace switch is on (Settings › General › AI backup) **and** `GEMINI_API_KEY` is set. Then it is tried after the local model failed that call.
- Its attempts are logged with `provider = 'gemini'`.
- Debug: `SELECT provider, call_id, outcome, count(*) FROM llm_call_records WHERE job_id = '<job>' GROUP BY 1, 2, 3;`.
- Check the key works: `uv run python scripts/check_gemini.py`.

Fallbacks:
- CP-02 batch invalid → one record at a time → `unclassified`.
- CP-03 invalid → "Unnamed theme n".
- CP-04 invalid → the record's own text cut to 12 words, `low_confidence = true`.

**Debug a run:**

```sql
SELECT id, status, report, started_at, finished_at FROM analysis_runs ORDER BY created_at DESC LIMIT 3;
SELECT cursor, progress, attempts, error FROM jobs WHERE id = (SELECT job_id FROM analysis_runs ORDER BY created_at DESC LIMIT 1);
-- What did the model do, and how fast?
SELECT call_id, outcome, count(*), round(avg(total_ms)) AS avg_ms
  FROM llm_call_records WHERE job_id = '<job id>' GROUP BY 1, 2 ORDER BY 1, 2;
-- Labels and themes:
SELECT category, count(*) FROM record_classifications WHERE analysis_run_id = '<run>' AND status = 'classified' GROUP BY 1;
SELECT t.name, s.record_count, s.trend FROM themes t JOIN theme_run_stats s ON s.theme_id = t.id
  WHERE t.first_run_id = '<run>' ORDER BY s.record_count DESC;
```

- Many `invalid_output` rows for CP-02 → the model is not following the schema (check the model tag, F-01).
- `error` rows → Ollama was down. `ollama ps` shows what is loaded; `ollama list` shows what is installed.
- "No themes" with few records is expected: fewer than 10 classified records are not clustered.

Run the job's steps in a test without a GPU: `tests/fakes.py: FakeGateway` (deterministic embeddings and answers), as `tests/test_themes.py` does.

---

## 6. Insights (what the dashboard shows)

`GET /workspaces/{ws}/insights?from=&to=&source_type=&pain_points_only=` → `modules/insights/service.insights`:

```text
_run(db, ws, run_id)                    current succeeded run, or None (-> empty response, not an error)
theme_list(db, ws, run, Filters)
   stats.theme_stats -> stats.group_stats(db, ws, run, ThemeMembership, theme_id, filters)
        one SQL query: members × feedback_records × record_classifications, filtered
        -> GroupStats(record_count, known_customers, unknown_identity_records, coverage,
                      share, sentiment, categories, weekly, trend, vocal_flag, pain_point)
   _evidence(...)  cited records first, then nearest to the centroid (pgvector <=>, the
                   centroid read inside the same SQL query)
request_list(...)  same, via RequestMembership; asks counted per group; evidence is the most
                   recent members, for all groups in one window query (_recent_evidence)
```

Rules, all in `insights/stats.py`:
- **Known customers** = distinct non-null customer IDs; unknown identities are never counted as customers.
- **Trend**: least-squares slope over the last 8 ISO weeks with data; "up" or "down" at ≥ 5% change and ≥ 3 records.
- **Pain point**: at least half of the theme's records are issues or negative.

The model is never used to count.

`themes/{id}` and `requests/{id}` return the same object with up to 10 quotes.

**Debug "the numbers look wrong":** call the API directly. In the browser, open `/api/v1/workspaces/<ws>/insights` while signed in. Compare with:

```sql
SELECT t.name, count(*) FROM theme_memberships m JOIN themes t ON t.id = m.theme_id
  WHERE m.analysis_run_id = '<run>' GROUP BY t.name;
```

If they differ only with a filter, check the dates: undated records drop out of a period filter, and weeks start on Monday (UTC).

---

## 6b. Tuning the clustering (EXP-06)

```text
scripts/tune_clustering.py
  load_run(engine, workspace)        vectors of classified records, request asks (current run)
  load_labels(csv)                   theme_group / request_group from a labels CSV
  split.split_records(labels)        tuning 60% / held-out 40%, fixed hash
  sweep.sweep_themes(...)            every ThemeParams in the grid -> themes.cluster_with
       score(...) on the tuning part: coverage, ARI, purity, pairwise P/R/F1
       rule: coverage >= 70% and purity >= current, then max ARI; held-out read once
  sweep.sweep_requests(...)          thresholds x linkage -> requests.group_asks
  build_report(...) -> docs/evaluation/TUNING_REPORT.md
```

The production job still calls `cluster_vectors` (the default `ThemeParams()`) and `group_asks` with 0.25. Changing them is a decision recorded after the report.

---

## 7. Spam and AI-instruction flagging (IMP-67)

Code: `modules/preprocessing/spam.py`. Rules only, no model.

```text
at import:   prepare.prepare_batch -> _mark_spam -> spam.check(masked text)
                score >= 0.8 -> exclusion_reason 'spam', spam_status 'spam'
at analysis: orchestrator._screen -> spam.screen_workspace(db, ws)
                re-checks every analysable or rule-flagged record with the current rules,
                adds the "same text from 5+ customers within 24 h" signal (_repeated),
                flags new matches and clears records that no longer match
```

`check(text)` adds up signals and caps the score at 1.0. An instruction aimed at an AI scores 0.8, so it is spam on its own. Links add 0.3 each, up to 0.6. A promotional phrase adds 0.4, a character or word repeated more than 5 times adds 0.2, and mostly capital letters add 0.1. The repeat signal adds 0.5. Every signal adds a readable reason, kept in `spam_reason`.

- A flagged record stays stored. It is left out of embeddings, themes, groups, priorities, PRDs and Assistant search, because they all read `analysable = true`.
- A score from 0.4 to below 0.8 (D06's model band) stays analysable and is counted as `uncertain` in the screen's log line. No CP-01 model exists yet.
- The Review page lists flagged records through `GET /review/flagged` (`review.service.flagged`), highest score first.

**Debug "why was this record left out?":**

```sql
SELECT spam_status, spam_score, spam_reason, left(processed_text, 80)
  FROM feedback_records WHERE exclusion_reason IN ('spam', 'spam_review') ORDER BY spam_score DESC;
```

The worker log line `spam screen` has `checked`, `spam`, `uncertain`, `flagged` and `cleared` for each run.

---

## 8. Live analysis progress (IMP-57)

Code: `modules/analysis/progress.py`.

```text
step (embed, classify, name, requests)
  StepClock(step, total, base).at(done)   -> {"step", "started_at", "done", "total", "base", "at"}
  queue.checkpoint(job, cursor, progress) -> jobs.progress
GET /workspaces/{ws}/analysis -> analysis.service: progress + remaining_seconds(progress)
```

- `base` is what was already done when this attempt started the step, so a resumed run does not count old work as speed.
- `cluster` and `stats` have no natural count and report only the step and its start.
- `remaining_seconds` returns `None` until the step has run 20 s **and** done 10% of its work. After that it assumes the rate so far holds. The UI hides the estimate while it is `None`.

**Debug "progress is stuck":** `SELECT progress, heartbeat_at FROM jobs WHERE job_type = 'analysis' ORDER BY created_at DESC LIMIT 1;`. If `heartbeat_at` is fresh but `done` does not move, the step is waiting on Ollama (`ollama ps`). If the heartbeat is old, the worker died and the job is reclaimed after 120 s.

---

## 9. Priorities (IMP-50)

Code: `modules/prioritisation/` (`scoring.py` the RICE rules, `service.py` the ranking).

```text
GET /workspaces/{ws}/priorities                      (Viewer)
  service.priorities -> ranking(db, ws)
     insights._run                       current run (none -> empty list, not an error)
     stats.theme_stats / request_stats   counts, categories, sentiment, the same SQL as Insights
     _sources, _workspace_sources        reach inputs
     _efforts                            the current person-set effort per opportunity
     _item(...)                          scoring.impact / confidence / rice + every reason
     sort: score desc, effort asc, records desc, title, id   -> rank
PUT /workspaces/{ws}/priorities/{kind}/{item_id}/effort    (Editor)
  service.set_effort -> opportunity_for (creates the opportunities row on first use)
     old score_inputs row: is_current = false, superseded_at = now()
     new row with origin 'person' (or none, to clear) + audit opportunity.effort_set
```

- **Only effort is stored.** Reach, Impact and Confidence are computed on every read, so they always match the current run.
- `kind` is `theme` or `request`. Only pain-point themes are ranked.
- An unknown item, or one from an older run, gives **404** (`find`).

**Debug a score:** the response carries each input's `value`, `origin` and `reasons`, so read it first (`/api/v1/workspaces/<ws>/priorities`). Effort history:

```sql
SELECT o.title, s.value, s.origin, s.is_current, s.created_at, s.superseded_at
  FROM score_inputs s JOIN opportunities o ON o.id = s.opportunity_id
 WHERE s.input_name = 'effort' ORDER BY o.title, s.created_at;
```

---

## 10. PRDs (IMP-51)

Code: `modules/documents/` (`service.py` for the API, `job.py` the worker job, `prd.py` the pack, facts and checks).

```text
POST /workspaces/{ws}/priorities/{kind}/{item_id}/prd      (Editor)
  service.start_prd
     prioritisation.find(ranking(...))     the item must be in the current ranking
     a document of this item 'generating'? -> 409 generation_in_progress
     analysis.check_models                 -> 503 if the chat model is missing
     enqueue_job("generate_document") + documents row 'generating' + audit
  -> 202 JobRef

worker: job.run_generate_document
  _prepare   one transaction: item, prd.facts(...), prd.pack_items(...) (E1..E10, masked text)
  run_task(CP-06, check = prd.check_output)   no transaction open (IMP-37)
  _save      version 1 + its citation check + llm_call_records, or 'generation_failed'

GET  /documents, /documents/{id}          list and read (Viewer)
PATCH /documents/{id}                     service.save_edit (Editor): a new version
GET  /documents/{id}/export               Markdown (Viewer)
```

- `prd.check_output` rejects a draft where a problem or evidence statement cites no record in the pack, cites an unknown E-code, or uses a number missing from the facts. `run_task` then retries with the reason, as in §5.
- `save_edit` needs `base_version` equal to the current version, or it gives **409** `version_conflict`. It must send every section once, in template order, or it gives 422. The citations are checked again (`prd.check_sections`), and problems are saved as `issues` and shown, not refused.
- Other errors: **409** `not_editable` and `not_exportable` while the draft is not finished.
- The page polls a generating document every 3 s (`features/documents/queries.ts`).

**Debug a failed draft:**

```sql
SELECT d.status, d.current_version, j.status, j.error FROM documents d JOIN jobs j ON j.id = d.job_id
 ORDER BY d.created_at DESC LIMIT 3;
SELECT outcome, count(*) FROM llm_call_records WHERE job_id = '<job id>' GROUP BY 1;
```

Several `invalid_output` rows followed by `generation_failed` mean CP-06 kept breaking the citation or number rules. The worker log says which rule.

---

## 11. Roadmap and carry-over (IMP-52, IMP-54)

Code: `modules/roadmap/service.py`, `modules/prioritisation/carry.py`.

```text
POST /workspaces/{ws}/roadmaps   (Editor)  service.propose
  prioritisation.ranking(...).items[:limit]   default 12; none -> 422 no_priorities
  sequence(efforts, capacity)                 default 6 person-weeks per lane
  one roadmap_items row per item (via opportunity_for) + audit roadmap.proposed
PATCH /workspaces/{ws}/roadmaps/{id}/items/{item_id}   (Editor)  service.move_item
  locks the roadmap row (one move at a time), inserts the item at the lane position,
  renumbers both lanes, sets manual_position = true + audit roadmap.item_moved
GET /roadmaps, /roadmaps/{id}   (Viewer)    scores, ranks and efforts read live
```

**`sequence`:** items in rank order fill Now until the next one would take the lane over capacity, then Next, then Later. Later has no limit. An empty lane still takes one item larger than the capacity.

**Carry-over (`carry.carry_over`)** runs inside `orchestrator.activate`, in the same transaction, before the workspace switches to the new run.
- Each theme or request group that has an `opportunities` row is matched to a new group of the same kind by Jaccard similarity of their record sets, at least 0.5.
- Pairs are taken best first, and each side is used once (`match`).
- The opportunity is re-pointed to the new group, so its effort history, roadmap place and PRDs follow. `carried_from_id`, `carried_into_run_id` and `carry_overlap` record the match.
- An unmatched opportunity keeps pointing at the old group and shows as no longer present.

**Debug "my effort or roadmap card disappeared after a new run":**

```sql
SELECT title, theme_id, request_id, carried_from_id, carry_overlap, carried_into_run_id
  FROM opportunities ORDER BY created_at DESC LIMIT 20;
SELECT report->'carried_over' FROM analysis_runs ORDER BY created_at DESC LIMIT 1;
```

No `carried_into_run_id` for the latest run means the overlap stayed below 0.5. The old group's records were split differently.

---

## 12. Themes and Requests pages (IMP-61, IMP-62)

There is no new backend module. The pages reuse the Insights routes and the record list:

```text
GET /workspaces/{ws}/themes, /themes/{id}       insights.service.theme_list / theme_detail
GET /workspaces/{ws}/requests, /requests/{id}   insights.service.request_list / request_detail
GET /workspaces/{ws}/feedback?theme_id=&request_id=   the linked records (API-26), masked text
insights/links.py: item_links                   each item's rank, PRDs and roadmap lane
```

- Frontend: `features/themes/ThemesPage.tsx` and `features/requests/RequestsPage.tsx` wrap `insights/ThemeExplorer` and `insights/RequestTable` with search and sort.
- `/themes?theme=<id>` and `/requests?group=<id>` open one item. The Assistant and the roadmap link to them.
- Evidence is cited records first, then the members nearest the theme's centroid, or for requests the most recent members (`insights.service._evidence`, `_recent_evidence`). The centroid is read inside the same SQL query.

Debug as in §6. The figures are the same function calls.

---

## 13. Review (IMP-59)

Code: `modules/review/service.py`.

```text
GET /workspaces/{ws}/review?status=&category=&sentiment=   (Viewer)  service.queue
  current run's record_classifications, newest human label per record (_newest_labels)
  order (_order): issue/request disagreement with the shipped classifier first, strongest
       first; then the classifier's category probability, lowest first. Sentiment only filters.
GET  /review/{record_id}    service.detail: model label, how it came about (_why), label history
PUT  /review/{record_id}    service.save_label (Editor)
       base_version must equal the newest version -> else 409 version_conflict
       INSERT human_labels version n+1, decision 'accepted' or 'corrected' + audit label.reviewed
GET  /review/export         service.export_jsonl: newest label per record, JSON Lines
GET  /review/flagged        records the spam rules excluded (§7)
```

- A review never changes `record_classifications`, and no analysis run reads `human_labels`, so a person's label survives every new run.
- The export rows match the input of `scripts/train_fast_classifier.py` and the labels file of `scripts/evaluate.py`.
- Two saves at the same moment: the unique version constraint makes the second one fail as `version_conflict`, not as a 500.

**Debug:**

```sql
SELECT record_id, version, category, sentiment, is_issue, is_request, decision, created_at
  FROM human_labels ORDER BY created_at DESC LIMIT 10;
```

---

## 14. The Assistant (IMP-64 to IMP-66, IMP-68)

Code: `modules/assistant/` (`router.py` SSE, `service.py` the loop, `tools.py` the 8 read-only tools, `checks.py` the statement checks, `stream.py` the incremental JSON parser, `prompts.py` CP-09).

This is the one place where the API process calls the chat model. The answer runs in a thread, and the HTTP response streams its events.

```text
POST /workspaces/{ws}/chat/sessions/{id}/messages   (Viewer)  router.ask_question
  no current run                 -> 409 no_analysis
  this session already answering -> 409 (in-process lock: one API process)
  thread: service.ask(ctx, session_id, question, gateway, sessions)
     Toolbox(ctx, run_id)          workspace from ctx, never from the model
     _plan        CP-09 plan: question type + at most 3 tool calls (unrelated -> refusal)
     _run_tools   at most 4 calls, each in a short workspace-bound session
        search_records: embed the query -> exact scan -> similarity floor 0.50
                        -> question gate (best of 10 calibration questions + 0.05)
                        -> _relevant: CP-09 relevance call keeps records about the question
     _answer      streamed CP-09 answer; StatementStream yields each finished statement
                  checks.problems(...) -> shown at once ('statement' event) or held back
     _fix         one fix call for failed statements; still failing -> dropped and counted
     _store       chat_messages.answer (json), tool_call_records, llm_call_records, audit
  events: status, tool, statement, then answer | error; ": keep-alive" every 15 s
```

- **Checks per statement** (`checks.problems`):
  - every cited E-code was read in this answer;
  - a quote is an exact substring of the masked text;
  - every number comes from a tool fact and belongs to the item named;
  - no comparison in words ("than");
  - no internal codes left in the text.
- **Limits** (`service.py`): 60 s deadline from the start of the request. Each model call gets at most 30 s and the time left minus 5 s. At most 4 statements. History is the last 3 turns of this session. On timeout only checked statements are kept, and the answer is marked incomplete.
- No database transaction is open during a model call (IMP-37).
- Ollama down → an `error` event `model_unavailable`. The question is still stored.

**Debug an answer:** open "How this answer was built" in the UI (tools, arguments, outcomes, times, removed statements). Then:

```sql
SELECT tool_name, outcome, duration_ms, arguments FROM tool_call_records
 WHERE message_id = '<message id>' ORDER BY created_at;
SELECT answer->'removed', answer->'insufficient', answer->'timings' FROM chat_messages WHERE id = '<message id>';
```

- "Not enough evidence" on a question you expected to work → the gate or the relevance call removed the records. Check the `search_records` outcome, and run `scripts/evaluate_assistant.py` on that workspace (IMP-68 margins are thin).
- Many removed statements → the model cited badly. They are dropped by design, and the evidence cards are still shown.
- Test without a GPU: `tests/test_assistant*.py` use a fake gateway.

---

## 15. Frontend

- `app/routes.tsx`: the route table. `features/auth/RequireAuth` guards the shell.
- `lib/api/client.ts: apiRequest`: every call. It adds the CSRF header on writes and turns the error envelope into `ApiError` (`code`, `message`, `details`, `requestId`).
- `lib/api/endpoints.ts`: one function per API call. `lib/api/types.ts`: their types, kept identical to the backend schemas.
- Data fetching is TanStack Query (`features/*/queries.ts`). Polling: imports and runs refetch every 2 s while not final, a PRD being written every 3 s.
- Screens:
  - `features/sources/ImportsPage.tsx`: upload, preview, mapping, check, Start import.
  - `features/imports/ImportDetailPage.tsx`: progress, reconciliation, PII counts, row errors.
  - `features/analysis/AnalysisPanel.tsx`: Run analysis, live progress, last run.
  - `features/insights/InsightsView.tsx`: filters, tiles, themes, requests; `RecordDrawer.tsx` shows one record.
  - `features/dashboard/DashboardPage.tsx`: shows Insights once a run has succeeded.
  - `features/themes/ThemesPage.tsx`, `features/requests/RequestsPage.tsx`: §12.
  - `features/priorities/PrioritiesPage.tsx` with `PriorityDossier.tsx`: ranking, inputs, effort.
  - `features/documents/PrdsPage.tsx`, `PrdPage.tsx`, `GeneratePrdButton.tsx`: PRDs.
  - `features/roadmap/RoadmapPage.tsx`: lanes, drag and drop, moves.
  - `features/review/ReviewPage.tsx` with `Flagged.tsx`: the queue and flagged records.
  - `features/assistant/AssistantPage.tsx`, `AnswerCard.tsx`: chat; `queries.ts: useAsk` reads the SSE stream with `fetch`.

**Debug in the browser:** DevTools → Network → the failing `/api/...` call → Response shows the error envelope with `request_id`. Then search the API terminal for it.

Tests: `pnpm verify` in `frontend/`. A single file: `pnpm exec vitest run src/features/insights`.

---

## 16. Tests and checks

| Command | What it proves |
|---|---|
| `uv run pytest` (backend) | Unit tests, plus real-database tests (`db`) as the real roles `app_api`/`app_worker` on `elucis_test`, each session in a throwaway schema. Plus live model tests (`ollama`), skipped with a reason if Ollama is off |
| `uv run pytest tests/test_imports.py -k resume -s` | One test, with prints |
| `uv run ruff check . ; uv run mypy` | Lint and strict types |
| `pnpm verify` (frontend) | Types, lint, format, Vitest, production build |
| `.\scripts\windows\90-verify.ps1` | All of the above plus a live API check (13 checks) |
| `uv run python scripts/benchmark_models.py` | F-01 model benchmark → `docs/evaluation/MODEL_BENCHMARK.md` |
| `uv run python scripts/evaluate.py --workspace Evaluation --labels … --source zenodo` | Accuracy report → `docs/evaluation/ACCURACY_REPORT.md` |

---

## 17. Common failures and how to find the cause

| Symptom | Where to look | Usual cause and fix |
|---|---|---|
| A query returns 0 rows although data exists | Your SQL session | RLS: run `SELECT set_config('app.workspace_id', '<ws>', false);` first (as app_owner too: RLS is forced) |
| Import stays "Queued" | `SELECT status FROM jobs …` | The worker is not running → `dev-worker.ps1` |
| New backend code has no effect in jobs | Worker terminal | The worker does not reload → restart it |
| A route returns 404 but works in tests | `GET /api/v1/openapi.json` | An old API process still holds port 8000 → stop the old uvicorn process |
| "Run analysis" says the model is unavailable (503) | `ollama list` | Model not pulled, or Ollama not started |
| Run fails with `ProgrammingError … column does not exist` | `uv run alembic current` | A migration is missing on `elucis_dev` → `uv run alembic upgrade head` |
| `uv sync` / `uv add` fails: "elucis-worker.exe … used by another process" | – | Stop the worker first, then sync |
| Import "Reconciliation error" | `import_jobs.report` | A count does not add up: compare `received` with the rows in `feedback_records` + `import_row_errors` |
| A record is `pii_failed` | Worker log: "PII masking failed" with the traceback | The masking engine raised; the record is excluded on purpose (fail closed) |
| Themes are all "Unnamed theme n" | `llm_call_records` for CP-03 | CP-03 kept failing its rules (e.g. digits in the name, unknown cited IDs) or Ollama was down |
| Tests fail with "connection timeout" | `dev-db.ps1 status` | PostgreSQL in WSL stopped (for example after sleep) → `dev-db.ps1 start` |
| Assistant says "The previous question … is still running" (409) | API terminal | An answer is still streaming in that session; wait up to 60 s, or restart the API if a thread hung |
| PRD stays "Writing…" | `SELECT status, error FROM jobs WHERE job_type = 'generate_document' …` | The worker is not running, or Ollama is down (§10) |
| A queue test fails once in a while | F-07 | The WSL clock is corrected about every 30 s; tests use times an hour in the past for that reason |
