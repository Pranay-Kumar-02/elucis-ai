# Elucis AI: working notes for Claude

Elucis AI (**E**vidence-**L**ed **U**nified **C**ustomer **I**ntelligence **S**ystem) turns customer feedback (reviews, tickets, transcripts, usage metrics) into evidence-backed product decisions, PRDs and roadmaps. Local-first: models run through Ollama on this machine. The SRS and design documents call the project "AI Product Manager Copilot"; that title stays in those documents only.

## Sources of truth

- Requirements: `docs/requirements/SRS_v1.0.md` (IDs like FR-ING-01, DR-07, NFR-07, A-05).
- Design: `docs/design/00`–`12` (D01–D12). D07 = database schema, D09 = API contracts, D12 = UI.
- Implementation decisions and open findings: `docs/architecture/FOUNDATION_NOTES.md` (IMP-01…IMP-21, F-01…F-05). Record every new decision the design does not make here, and mark additions to the design as **proposed**.
- Pinned versions: `docs/VERSIONS.md`. Windows setup: `docs/setup/WINDOWS_SETUP.md`.

Follow the SRS and design. Do not silently change a design decision or the stack; explain the trade-off and ask first.

## Product standards (non-negotiable)

- A premium, enterprise-grade product, not a student demo. Internship labels (programme name, group, batch, project code, "development build") never appear in the UI; a frontend test enforces it. The product name lives only in `frontend/src/config/product.ts` and `backend/src/elucis/core/config.py` (`app_name`).
- Real loading, empty and error states. No mock data presented as real, no fake success, no fabricated AI output.
- Report feature status as: implemented and verified / partial / designed only / blocked. "Complete" means frontend + backend + database + validation + error handling + tests, all run.
- Never claim something works without running it. Never claim PostgreSQL or Ollama is configured without checking.
- No overengineering. No Redis, Celery or other brokers, and no LangChain, LangGraph, CrewAI or agent frameworks, without explicit approval.

## Safety rules

- Never print, commit or expose secrets, `.env`, credentials, `.setup-reports/`, `data/` or database files. Never hardcode credentials.
- The repository is published at `origin` (GitHub, branch `main`). Commit and push only when the owner asks. Never force-push, rewrite or delete existing commits, or run destructive resets; on a remote conflict or security issue, stop and report.
- Do not delete the owner's files. Do not run destructive database commands.
- Ask before installing system-level software. Do not assume Docker exists.
- Keep approved package versions. Dependency cooldown: releases at least 14 days old (`exclude-newer` in uv, `minimumReleaseAge` in pnpm).

## Stack

Backend: Python 3.12 (uv-managed), FastAPI 0.162.2, Pydantic 2.14, SQLAlchemy 2.1 (sync) + psycopg 3, Alembic, cryptography (Fernet, IMP-29), Presidio + spaCy en_core_web_sm (PII, IMP-31), PostgreSQL 18.7 + pgvector 0.8.7 (in WSL2 Ubuntu, IMP-01), PostgreSQL job queue for the worker. Frontend: React 19, TypeScript 6.0.3, Vite 8, Tailwind 4, shadcn-style components, TanStack Query, React Router 8, pnpm 12.16.1, Node 22.22 or newer. AI: Ollama, `qwen3:4b` (generation), `qwen3-embedding:0.6b` (embeddings, `vector(1024)`).

## Commands (Windows, from the project root)

```powershell
.\scripts\windows\run-local.ps1      # install from lockfiles, start API (:8000) and web app (:5173)
.\scripts\windows\90-verify.ps1      # all checks plus a live API check
```

Backend (in `backend/`): `uv run ruff format --check .` · `uv run ruff check .` · `uv run mypy` · `uv run pytest`
Frontend (in `frontend/`): `pnpm verify` (typecheck, lint, format check, tests, build)

Database tests need `TEST_DATABASE_URL`; without it they are skipped.

## Layout

- `backend/src/elucis/`: `core/` (config, errors, logging, middleware), `db/`, `ai/` (Ollama gateway), `api/v1/`, `modules/ingestion/` (adapters, mapping, parsing, validation, service, router), `workers/`. Error envelope `{error: {code, message, details, request_id}}`; routes under `/api/v1`.
- `frontend/src/`: `app/` (routes, tests), `components/` (layout, brand, ui), `features/` (dashboard, sources, system), `lib/api/` (client, endpoints, types), `config/product.ts`.
- `database/`: role and database bootstrap, WSL install script. `scripts/windows/`: setup and run scripts.

## Status (28 Nov 2026)

Implemented and verified (438 backend tests with 0 skipped, 56 frontend tests, build; real PostgreSQL 18.7 + pgvector 0.8.7 on this laptop):
- Foundation: settings, errors, logging, middleware, health endpoints, database engines and RLS helper, Alembic baseline, job queue worker, Ollama gateway, Argon2id hashing, app shell with D12 navigation and themes.
- Source fetching (SVC-02 + SVC-04, IMP-17 to IMP-20): CSV/JSON/TXT/pasted-text reading with encoding, delimiter and malformed-row handling; column-mapping suggestions and rules; row validation and normalisation to D07 names; development endpoints `POST /api/v1/dev/sources/{preview,validate,fetch}` (need `ENABLE_DEV_ENDPOINTS=true`); Imports screen (upload or paste → preview → match columns → check records).
- Database schema (migration 0002, IMP-22 to IMP-26): the 54 D07 tables, composite tenant keys, CHECKs, B-tree/GIN/HNSW indexes, `raw_text` trigger, forced RLS on 48 tenant tables, per-role grants (audit append-only), ORM models in `backend/src/elucis/db/models/` proven identical to the live schema. Applied to `elucis_dev`.
- Optional Gemini backup (IMP-38, migration 0004): Owner switch per workspace, off by default, needs GEMINI_API_KEY; only after a local failure; masked text only; provider in llm_call_records. Not verified against Google (no key): scripts/check_gemini.py.
- Evaluation (docs/evaluation/): MODEL_BENCHMARK.md (qwen3:4b kept), ACCURACY_REPORT.md (scripts/evaluate.py on the approved Zenodo set), labelling sheet and guide.
- Insights dashboard (IMP-36): the Dashboard shows filters, tiles, pain points and themes with trends and evidence, and request groups once a run has succeeded.
- Trends and insights API (IMP-35): weekly series and trend per theme and request group in SQL, period and source filters, API-33/34/37/38 and `/insights`.
- Feature requests (IMP-34): candidates, CP-04 canonical asks, agglomerative grouping (threshold to tune, F-08).
- Classification and themes (IMP-33): CP-02 labels, PCA + HDBSCAN themes, CP-03 names with checked citations, theme statistics and trends (migration 0003, applied to `elucis_dev`).
- Preprocessing (IMP-31): cleaning, noise, standardisation, customer keys, PII masking (Presidio + spaCy sm, fail closed), exact duplicates per customer. Analysis runs (IMP-32): API-31/32, `analysis` job with the `embed` step (qwen3-embedding:0.6b), Dashboard "Run analysis" panel.
- Stored imports (SVC-03, IMP-30): API-14 to API-18 under `/workspaces/{ws}`, the `ingest` job (batches of 500, checkpoints, DR-40 reconciliation), "Start import" on, import history and report page.
- Authentication and workspaces (SVC-01, IMP-28, IMP-29): API-01 to API-13, server-side sessions, CSRF, throttling, `WorkspaceAccess` (404 non-members, 403 + audit), workspace deletion job with the IMP-24 audit rule, worker retention purges; UI-01 screens (sign-in, registration, workspaces, settings, members, danger zone, switcher).

Not built yet: CP-01 and CP-05 to CP-10 (spam check, prioritisation, PRDs, summaries, assistant), the other production screens. Deferred for milestone 2: spam, sarcasm, language detection, metric imports.

This laptop: project at `C:\dev\elucis-ai` (moved out of OneDrive on 28 Nov 2026, IMP-39; the old OneDrive copy is kept until the owner confirms); Windows power mode must be Best performance for model work (F-11); PostgreSQL 18.7 + pgvector 0.8.7 running in WSL Ubuntu 24.04 (`dev-db.ps1 start`), databases `elucis_dev` and `elucis_test`, `.env` created; Ollama 0.40.4 with `qwen3:4b` and `qwen3-embedding:0.6b` (measured dimension 1024, F-02 closed; `qwen3:4b` leaks reasoning into free-text replies, F-01 open); Node 22.23.5 (IMP-05 closed).

## Next tasks, in order

Milestone 2 (due 4 Dec 2026): steps 1–8, the Gemini backup and CODE_WALKTHROUGH.md are done (commits 200d16b to the Gemini commit). Next, in order:
1. Team labelling (docs/evaluation/LABELLING_GUIDE.md): request groups and a theme sample, two labellers.
2. EXP-06 tuning with those labels (F-08, F-12): HDBSCAN settings and the request threshold, by adjusted Rand index / pairwise F1 with ≥ 70% theme coverage.
3. The deferred stages (spam, language detection), then prioritisation (SVC-15).

Decided follow-ups: when building SVC-14, measure keyword-search latency on realistic volume; if it misses the NFR target, add a SECURITY DEFINER search function with leak tests (F-06, never mark pg_catalog functions LEAKPROOF). Before the first free-text CP call, benchmark `qwen3:4b-instruct` against `qwen3:4b` (F-01).

## Housekeeping

- "Elucis" is also the name of an FDA-cleared surgical-planning product and has a US trademark record (IMP-21). Fine for the internship; check before any commercial release.
