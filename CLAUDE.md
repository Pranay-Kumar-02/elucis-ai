# Elucis AI: working notes for Claude

Elucis AI (**E**vidence-**L**ed **U**nified **C**ustomer **I**ntelligence **S**ystem) turns customer feedback (reviews, tickets, transcripts, usage metrics) into evidence-backed product decisions, PRDs and roadmaps. Local-first: models run through Ollama on this machine. The SRS and design documents call the project "AI Product Manager Copilot"; that title stays in those documents only.

## Sources of truth

- Requirements: `docs/requirements/SRS_v1.0.md` (IDs like FR-ING-01, DR-07, NFR-07, A-05).
- Design: `docs/design/00`–`12` (D01–D12). D07 = database schema, D09 = API contracts, D12 = UI.
- Implementation decisions and open findings: `docs/architecture/FOUNDATION_NOTES.md` (IMP-01…IMP-40, F-01…F-12). Record every new decision the design does not make here, and mark additions to the design as **proposed**.
- Pinned versions: `docs/VERSIONS.md`. Windows setup: `docs/setup/WINDOWS_SETUP.md`.

Follow the SRS and design. Do not silently change a design decision or the stack; explain the trade-off and ask first.

## Product standards (non-negotiable)

- A premium, enterprise-grade product, not a student demo. Public-facing files (README, LICENSE, the UI) never mention the internship programme, its group, batch or project codes, the SRS working title, or any person's name (team or owner); "development build" labels never appear in the UI. A frontend test enforces the UI part; the licence holder is "Elucis AI contributors". The product name lives only in `frontend/src/config/product.ts` and `backend/src/elucis/core/config.py` (`app_name`).
- Real loading, empty and error states. No mock data presented as real, no fake success, no fabricated AI output.
- Report feature status as: implemented and verified / partial / designed only / blocked. "Complete" means frontend + backend + database + validation + error handling + tests, all run.
- Never claim something works without running it. Never claim PostgreSQL or Ollama is configured without checking.
- No overengineering. No Redis, Celery or other brokers, and no LangChain, LangGraph, CrewAI or agent frameworks, without explicit approval.

## Safety rules

- Never print, commit or expose secrets, `.env`, credentials, `.setup-reports/`, `data/` or database files. Never hardcode credentials.
- The repository is published at `origin` (GitHub, branch `main`). Never force-push, rewrite or delete existing commits, or run destructive resets; on a remote conflict or security issue, stop and report.
- **Git rule (standing, owner's instruction):** small, focused commits, one logical working change each, with a clear message. After each finished change, run the relevant checks; if all pass, commit and push to `origin/main` straight away, and never leave verified work unpushed. Never commit broken code, failing tests, secrets or `.env`. Many commits a day is normal, but no empty, trivial or artificially split commits. Stage specific files only (never `git add -A`, `git add .` or a whole folder), check `git status` before every commit, and write scratch or cache outputs under `data/` or `tmp/` (both git-ignored).
- Do not delete the owner's files. Do not run destructive database commands.
- Ask before installing system-level software. Do not assume Docker exists.
- Keep approved package versions. Dependency cooldown: releases at least 14 days old (`exclude-newer` in uv, `minimumReleaseAge` in pnpm).

## Stack

Backend: Python 3.12 (uv-managed), FastAPI 0.162.2, Pydantic 2.14, SQLAlchemy 2.1 (sync) + psycopg 3, Alembic, cryptography (Fernet, IMP-29), Presidio + spaCy en_core_web_sm (PII, IMP-31), scikit-learn (PCA, HDBSCAN, agglomerative), PostgreSQL 18.7 + pgvector 0.8.7 (in WSL2 Ubuntu, IMP-01), PostgreSQL job queue for the worker. Frontend: React 19, TypeScript 6.0.3, Vite 8, Tailwind 4, shadcn-style components, TanStack Query, React Router 8, pnpm 12.16.1, Node 22.22 or newer. AI: Ollama, `qwen3:4b` (generation, kept after the benchmark), `qwen3-embedding:0.6b` (embeddings, `vector(1024)`); optional Gemini backup over plain HTTP (IMP-38).

## Commands (Windows, from the project root)

```powershell
.\scripts\windows\run-local.ps1      # install from lockfiles, start API (:8000) and web app (:5173)
.\scripts\windows\90-verify.ps1      # all checks plus a live API check
```

Backend (in `backend/`): `uv run ruff format --check .` · `uv run ruff check .` · `uv run mypy` · `uv run pytest`
Frontend (in `frontend/`): `pnpm verify` (typecheck, lint, format check, tests, build)

Database tests need `TEST_DATABASE_URL`; without it they are skipped.

## Layout

- `backend/src/elucis/`: `core/`, `db/` (models, engines, RLS), `ai/` (Ollama and Gemini clients, versioned prompts), `api/v1/`, `workers/` (queue, runtime, handlers), `modules/`: `identity`, `ingestion` (reading, mapping, validation), `imports` (API-14 to 18, ingest job), `preprocessing` (clean, noise, standardise, PII, duplicates), `analysis` (run API, orchestrator `STEPS`: embed, classify, cluster, stats, name, requests), `insights` (SQL statistics, trends, dashboard API), `evaluation` (metrics, split, sweep), `audit`. Error envelope `{error: {code, message, details, request_id}}`; routes under `/api/v1`.
- `backend/scripts/`: `evaluate.py`, `benchmark_models.py`, `tune_clustering.py`, `prepare_zenodo.py`, `check_gemini.py`. Migrations 0001–0006 in `backend/migrations/`.
- `frontend/src/features/`: `auth`, `workspaces`, `sources` (Imports), `imports` (report page), `analysis` (run panel), `insights` (dashboard), `dashboard`, `system`.
- `docs/evaluation/` (benchmark, accuracy, tuning, labelling), `docs/learning/CODE_WALKTHROUGH.md`. `database/`, `scripts/windows/`.

## Status (28 Nov 2026)

Milestone 2 is complete and verified: `90-verify.ps1` 13/13, 448 backend tests (0 skipped), 56 frontend tests, live end-to-end test 12/12, all run from `C:\dev\elucis-ai`. Built: accounts and workspaces (SVC-01); stored imports with reconciliation; preprocessing with PII masking; analysis runs (embeddings, CP-02 labels, HDBSCAN themes, CP-03 names with checked citations, CP-04 request groups, SQL statistics and weekly trends); Insights dashboard; model benchmark; accuracy evaluation on the approved Zenodo set (issue F1 0.89, request F1 0.86); optional Gemini backup; EXP-06 tuning tools (waiting for labels).

Decisions in this milestone (details in FOUNDATION_NOTES; **proposed** = needs design sign-off):
- IMP-30 stored imports: files under `data/uploads/<ws>/<uuid>`, DR-10 as a warning, file-check endpoint (**proposed**), metrics import refused for now.
- IMP-31 preprocessing stored in final state; Presidio + spaCy with own phone/PAN/name-cue recognisers; fail closed.
- IMP-32 analysis runs as a fixed list of restartable steps; `/analysis` status endpoint (**proposed**).
- IMP-33 cold-start CP-02 (no calibration until labels), new themes per run, stats before naming, `theme_run_stats.cited_record_ids` (**proposed**), pain-point rule (**proposed**).
- IMP-34 request grouping without CP-04(b); request stats computed when read.
- IMP-35 one SQL path for filtered and stored statistics; `/insights` endpoint (**proposed**).
- IMP-36 one Insights page as the milestone form of UI-11 (**proposed**).
- IMP-37 no database transaction is open during a model call.
- IMP-38 Gemini backup: off by default, Owner switch, only after a local failure, masked text only, free tier allowed with its terms shown (**proposed** for D04/D07).
- IMP-39 project moved to `C:\dev\elucis-ai`; `.gitattributes` pins LF; scripts use `UV_LINK_MODE=copy`. IMP-40 EXP-06 tuning method.

Open findings:
- F-08 request grouping at 0.25 splits near-synonyms → tune with labels.
- F-09 the Zenodo set is an indicative privacy-domain benchmark, not our data.
- F-10 Gemini free tier: Google may use the data and humans may read it.
- F-11 (resolved) Windows "Best power efficiency" capped the GPU at 210 MHz: keep Best performance.
- F-12 themes cover 19% of records (target 70%), 265 request groups for 379 requests → tune with labels.
- Still open from before: F-01 (`qwen3:4b` leaks reasoning in free text; schema calls are fine), F-06 (keyword search under RLS).

Not built yet: CP-01 and CP-05 to CP-10 (spam, prioritisation, PRDs, summaries, assistant) and their screens. Deferred: spam, sarcasm, language detection, metric imports, a second local fallback model.

This laptop: project at `C:\dev\elucis-ai` (the old OneDrive copy is kept until the owner confirms); PostgreSQL 18.7 + pgvector 0.8.7 in WSL Ubuntu 24.04 (`dev-db.ps1 start`), `elucis_dev` at migration 0006, `elucis_test`; Ollama 0.40.4 with `qwen3:4b`, `qwen3:4b-instruct`, `qwen3-embedding:0.6b`; Node 22.23.5; power mode Best performance. `GEMINI_API_KEY` not set yet.

## Next tasks, in order

1. Team labelling with `docs/evaluation/LABELLING_GUIDE.md`: about 300 theme-sample records and 150–300 request records, two labellers.
2. Run `scripts/tune_clustering.py` on those labels (IMP-40); propose settings from TUNING_REPORT.md; change the job only after the owner approves.
3. When `GEMINI_API_KEY` is set: run `scripts/check_gemini.py` and record the result in IMP-38.
4. The deferred stages (spam, language detection), then prioritisation (SVC-15).

Decided follow-ups: when building SVC-14, measure keyword-search latency on realistic volume; if it misses the NFR target, add a SECURITY DEFINER search function with leak tests (F-06). Before the first free-text CP call, re-check F-01 (reasoning leakage in free text).

## Housekeeping

- "Elucis" is also the name of an FDA-cleared surgical-planning product and has a US trademark record (IMP-21). Fine for the internship; check before any commercial release.
