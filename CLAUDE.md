# Elucis AI: working notes for Claude

Elucis AI (**E**vidence-**L**ed **U**nified **C**ustomer **I**ntelligence **S**ystem) turns customer feedback (reviews, tickets, transcripts, usage metrics) into evidence-backed product decisions, PRDs and roadmaps. Local-first: models run through Ollama on this machine. The SRS and design documents use a working title; it stays in those documents only.

## Sources of truth

- Requirements: `docs/requirements/SRS_v1.0.md` (IDs like FR-ING-01, DR-07, NFR-07, A-05).
- Design: `docs/design/00`–`12` (D01–D12). D07 = database schema, D09 = API contracts, D12 = UI.
- Implementation decisions and open findings: `docs/architecture/FOUNDATION_NOTES.md` (IMP-01…IMP-40, F-01…F-12). Record every new decision the design does not make here, and mark additions to the design as **proposed**.
- The SRS and design files are public copies with programme, codes and team names removed; the originals are in `docs/private/` (git-ignored, never commit). Earlier commits still hold the originals; history is not rewritten.
- Pinned versions: `docs/VERSIONS.md`. Windows setup: `docs/setup/WINDOWS_SETUP.md`.

Follow the SRS and design. Do not silently change a design decision or the stack; explain the trade-off and ask first.

## Product standards (non-negotiable)

- A premium, enterprise-grade product, not a demo. Public-facing files (README, LICENSE, CLAUDE.md, package metadata, the UI) never mention the organisation or course the project was started in, cohort or project codes, the SRS working title, or any person's name; "development build" labels never appear in the UI. A frontend test enforces the UI part; the licence holder is "Elucis AI contributors". The product name lives only in `frontend/src/config/product.ts` and `backend/src/elucis/core/config.py` (`app_name`).
- Real loading, empty and error states. No mock data presented as real, no fake success, no fabricated AI output.
- Report feature status as: implemented and verified / partial / designed only / blocked. "Complete" means frontend + backend + database + validation + error handling + tests, all run.
- Never claim something works without running it. Never claim PostgreSQL or Ollama is configured without checking.
- 3D (owner, 25 Dec 2026; replaces the note of 24 Dec): the sign-in hero intentionally uses Three.js through React Three Fiber and drei (`features/auth/sculpture/`, IMP-92 and IMP-93), loaded on the sign-in and registration pages only, with a rendered light and dark still for phones, reduced motion and no WebGL. The rest of the global web-stack rule (GSAP, Lenis, Poly Haven) does not apply: the app keeps its own Evidence Room design and CSS motion, and no other page loads 3D.
- No overengineering. No Redis, Celery or other brokers, and no LangChain, LangGraph, CrewAI or agent frameworks, without explicit approval.

## Safety rules

- Never print, commit or expose secrets, `.env`, credentials, `.setup-reports/`, `data/` or database files. Never hardcode credentials.
- The repository is published at `origin` (GitHub, branch `main`). Never force-push, rewrite or delete existing commits, or run destructive resets; on a remote conflict or security issue, stop and report.
- **Git rule (standing, owner's instruction):** small, focused commits, one logical working change each, with a clear conventional message. Never commit broken code, failing tests, secrets or `.env`. Many commits a day is normal, but no empty, trivial or artificially split commits. Stage specific files only (never `git add -A`, `git add .` or a whole folder), check `git status` before every commit, and write scratch or cache outputs under `data/` or `tmp/` (both git-ignored). Every change reaches `main` through a pull request (Workflow below).
- Do not delete the owner's files. Do not run destructive database commands.
- Ask before installing system-level software. Do not assume Docker exists.
- Keep approved package versions. Dependency cooldown: releases at least 14 days old (`exclude-newer` in uv, `minimumReleaseAge` in pnpm).

## Workflow (since 8 Dec 2026, owner's instruction)

Branch flow: feature branches → `develop` → `staging` → `main`. All three long-lived branches are protected (PR required, `Backend` and `Frontend` checks green, branch up to date, no force-push or deletion, admins included). `develop` is the default branch. Details in `CONTRIBUTING.md`.

```text
feature ──PR──▶ develop ──release PR──▶ staging ──release PR──▶ main ──tag v0.x.0
                   ▲   (regression + smoke)                      │
                   └──────────────── back-merge PR ──────────────┘
```

- Branch from an up-to-date `develop` as `type/area-short-description` (`feat/ai-…`, `fix/ui-…`, `chore/infra-…`); conventional commits, small and frequent. PRs target `develop`.
- Before the pull request: the relevant checks pass locally, plus `90-verify.ps1` for any backend change. Bring a branch up to date with a merge from `develop`, never a rebase of pushed commits.
- `gh pr create` with the template filled in and labels: one or more `area:` (ai, backend, frontend, ui-ux, data, security, docs, infra) and one `type:` (feat, fix, perf, refactor, test, chore).
- Wait for CI (`Backend`, `Frontend` in `.github/workflows/ci.yml`; tests marked `ollama` run only locally). Fix on the branch with new commits.
- Merge commits only (squash and rebase merges are off in the repository settings); delete the feature branch afterwards. Self-merge is allowed once CI is green, except pull requests with a migration, a security/RLS/masking change or a design-decision change: label those `needs-owner-review` and wait for the owner.
- Release to staging: PR `develop` → `staging`. Before merging, run the full regression (full backend suite, `pnpm verify`, `90-verify.ps1`) and a smoke test (app starts, sign-in, Dashboard, Insights, Priorities, PRDs, Roadmap and Assistant load on the Evaluation workspace); record the results in the PR.
- Release to main: PR `staging` → `main`, with `staging` exactly what is released. After merging, tag `v0.x.0` on `main` and publish the release with that version's `CHANGELOG.md` section as its notes (`gh release create`), then a back-merge PR `main` → `develop`. Release notes live in `CHANGELOG.md` (Keep a Changelog): before the release PR to staging, move `[Unreleased]` under the version heading and add anything missing.
- Never push directly to `develop`, `staging` or `main`, never force-push, never merge with failing checks. One pull request per logical change.

**Issues, discussions and credit (owner's instruction, 15 Dec 2026; standing, done genuinely, no padded activity):**
- Every real feature, bug or docs task gets a GitHub issue with its `area:`/`type:` labels and, when it belongs to one, its milestone (Milestone 4 = milestone 1). The PR body starts with `Closes #N`. `gh pr edit` needs a scope the token lacks: edit PR bodies and milestones through `gh api` (REST).
- Questions go to GitHub Discussions (Q&A category), not issues.
- `Co-authored-by` only for a real teammate who genuinely contributed to that change, with their GitHub noreply email. Never Claude or any AI as co-author; the attribution setting stays off (`"attribution": {"commit": "", "pr": ""}` in the user settings).
- PRs small and logical, but never split work just to raise the PR count.

**Authorship and contribution (owner's instruction, 15 Dec 2026; standing):**
- All commits, PRs, issues, comments, reviews, code comments and docs read as written by me, the repo owner, in a professional first-person style. Never mention Claude, AI or "generated" (as in who wrote them) anywhere in them.
- Attribution stays off. Never an AI co-author.
- GitHub achievements only through genuine work: small, logical PRs for real changes (Pull Shark); real issues closed by PRs, including closing genuine duplicates quickly (Quickdraw). Never fake accounts, fake stars, empty PRs or padded activity.
- A real bug or docs mistake found in a library we use is noted to me, so I can submit a genuine upstream fix.

### Releases

- **v0.1.0, 13 Dec 2026.**
  - PRs: #30 (release notes), #31 (`develop` → `staging`), #32 (`staging` → `main`) and #33 (back-merge).
  - Tag `v0.1.0` on `main` (`f5b5199`), GitHub release notes from `CHANGELOG.md`.
  - Regression on `d3f9eb6`: 90-verify 13 of 13, 707 backend tests, 140 frontend tests. Smoke test on Evaluation: 0 failures (recorded in #31).
  - Start Ollama before 90-verify: without it, `/health/model-runtime` fails and the live-model tests are skipped.
- **v0.2.0, 15 Dec 2026** (#82).
  - PRs: #83 (release notes, version 0.2.0 in pyproject, `__init__`, package.json, uv.lock), #84 (`develop` → `staging`), #85 (`staging` → `main`) and #86 (back-merge).
  - Tag `v0.2.0` on `main` (`e0ca162`), GitHub release notes from `CHANGELOG.md`.
  - Regression on `2d8ce47` (tree equal to `develop` at `1718dfe`): 90-verify 13 of 13, 804 backend tests, 162 frontend tests. Smoke test (`tmp/smoke.py`, 12 pages, scoring, stories, milestones, reports and export, metrics on a metrics workspace, one Assistant answer): 0 failures (recorded in #84).
  - Migrations 0016-0018 shipped; each was owner-approved in its own PR.
- **v0.2.1, 16 Dec 2026.** The QA fixes of v0.2.0; no migration. Regression and smoke results are in the `develop` → `staging` PR.
- **v0.3.0, 23 Dec 2026** (#156).
  - PRs: #155 (QA report), #157 (release notes, version 0.3.0), #158 (`develop` → `staging`), #159 (`staging` → `main`) and #160 (back-merge).
  - Tag `v0.3.0` on `main` (`07da101`), GitHub release notes from `CHANGELOG.md`.
  - Regression on `5aeaf55`: 90-verify 13 of 13, 918 backend tests, 216 frontend tests. Smoke test on Evaluation: 0 failures (recorded in #158).
  - Migrations 0019-0021 shipped; each was owner-approved in its own PR.
  - Keep the laptop awake during long runs: `SetThreadExecutionState(0x80000001)` in the PowerShell process that runs them (pass it as an unsigned value).
- **Next release:** same steps (CONTRIBUTING "Releases"). Before the PR to `staging`, move `[Unreleased]` under the new version.
- **Each release:** move `[tool.uv] exclude-newer` in `backend/pyproject.toml` (and the `[options]` line in `uv.lock`) to 14 days before that day, in its own PR with full 90-verify, so Dependabot's backend updates keep flowing. Last moved 24 Dec 2026 to `2026-12-10`.

## Stack

Backend: Python 3.12 (uv-managed), FastAPI 0.162.2, Pydantic 2.14, SQLAlchemy 2.1 (sync) + psycopg 3, Alembic, cryptography (Fernet, IMP-29), Presidio + spaCy en_core_web_sm (PII, IMP-31), scikit-learn (PCA, HDBSCAN, agglomerative), PostgreSQL 18.7 + pgvector 0.8.7 (in WSL2 Ubuntu, IMP-01), PostgreSQL job queue for the worker. Frontend: React 19, TypeScript 6.0.3, Vite 8, Tailwind 4, shadcn-style components, TanStack Query, React Router 8, three + @react-three/fiber + @react-three/drei (sign-in hero only), pnpm 12.16.1, Node 22.22 or newer. AI: Ollama, `qwen3:4b` (generation, kept after the benchmark), `qwen3-embedding:0.6b` (embeddings, `vector(1024)`); optional Gemini backup over plain HTTP (IMP-38).

## Commands (Windows, from the project root)

```powershell
.\scripts\windows\run-local.ps1      # install from lockfiles, start API (:8000) and web app (:5173)
.\scripts\windows\90-verify.ps1      # all checks plus a live API check
```

Backend (in `backend/`): `uv run ruff format --check .` · `uv run ruff check .` · `uv run mypy` · `uv run pytest`
Frontend (in `frontend/`): `pnpm verify` (typecheck, lint, format check, tests, build)

Database tests need `TEST_DATABASE_URL`; without it they are skipped.

## Layout

- `backend/src/elucis/`: `core/`, `db/` (models, engines, RLS), `ai/` (Ollama and Gemini clients, versioned prompts), `api/v1/`, `workers/` (queue, runtime, handlers), `modules/`: `identity`, `ingestion` (reading, mapping, validation), `imports` (API-14 to 18, ingest job), `preprocessing` (clean, noise, standardise, PII, duplicates), `analysis` (run API, orchestrator `STEPS`: embed, classify, cluster, stats, name, requests), `insights` (SQL statistics, trends, dashboard API), `evaluation` (metrics, split, sweep, synthetic plan), `prioritisation` (RICE rules, ranking, effort, carry-over between runs), `documents` (CP-06 PRD job, citation checks, edit, export), `roadmap` (lanes, moves), `review` (queue, human labels, export), `assistant` (CP-09 plan, tools, checks, SSE routes), `reports` (CP-08 executive summary job, snapshot, export), `audit`. Error envelope `{error: {code, message, details, request_id}}`; routes under `/api/v1`.
- `backend/scripts/`: `evaluate.py`, `benchmark_models.py`, `tune_clustering.py`, `prepare_zenodo.py`, `check_gemini.py`, `generate_synthetic_feedback.py`, `measure_throughput.py`, `check_prds.py`, `check_stories.py`, `check_milestones.py`, `check_reports.py`, `check_support.py`, `evaluate_assistant.py` (question set in `scripts/assistant_eval/`). Migrations 0001–0021 in `backend/migrations/` (0017 in PR #48, 0018 for milestones, 0019 run stages, 0020 member access, 0021 human labels cascade with their record).
- `frontend/src/features/`: `auth`, `workspaces`, `sources` (Imports), `imports` (report page), `analysis` (run panel), `insights` (dashboard), `priorities` (/priorities), `documents` (/prds), `roadmap` (/roadmap), `review` (/review), `themes` (/themes), `requests` (/requests), `assistant` (/assistant), `dashboard`, `reports` (/reports), `system`.
- `docs/evaluation/` (benchmark, accuracy, tuning), `docs/learning/CODE_WALKTHROUGH.md`. `database/`, `scripts/windows/`.

## Status (23 Dec 2026)

**v0.3.0 post-demo brief (owner, 17 Dec):** ten features, each an issue in milestone v0.3.0 (#125 to #134), in the order 1, 2, 6, 3, 4, 5, then 7 to 10: pipeline visibility #125, floating Assistant #126, token usage #127, per-import views #128, members and access #129, observability #130, incremental analysis #131, run comparison #132, global search #133, deletion and retention #134. Then a QA pass (QA_REPORT.md) and release v0.3.0.
- Owner's standing approval (22 Dec) for this batch: self-merge `needs-owner-review` PRs once CI, 90-verify and evals are green; still ask before deleting data, weakening security or changing an accepted design decision.
- **Merged:** #125 (PR #135, IMP-80, migration 0019, `elucis_dev` at 0019), #126 (PR #136, IMP-81, floating Assistant, typo tolerance, eval set now 35 with M1-M10), #127 (PR #137, IMP-82 token usage), #138 (PR #139, count phrases with a typo; Assistant eval 35/35 in 3 runs, temperature 0 and seed 42 already set).
- **#128 per-import view** merged (PR #140, IMP-83, no migration).
- **#129 members and access** merged (PR #141, IMP-84, migration 0020; `elucis_dev` at 0020). QA test accounts created by the invitation check: `invitee.*@example.test` in QA Fresh.
- **#130 observability** merged (PR #142, IMP-85, no migration). `record_classifications.llm_call_id` is never set, so lineage shows the run's CP-02 model and prompt, not the single call.
- **#131 incremental analysis** merged (PR #143, IMP-86, no migration): incremental is the default; whole CP-02 batches only (a label depends on its batch neighbours). INCREMENTAL.md: 2.1 vs 6.3 min, agreement with a full run equal to full-vs-full noise. Measurement workspace "Incremental check 2 (Zenodo validation)" under the QA owner.
- **#132 run comparison** merged (PR #144, IMP-87, no migration). Changes count only above 5 records and 2·√(before+after): request groups regroup between runs.
- **#133 global search** merged (PR #145, IMP-88, no migration). Model-free; masked text only; F-06 measured (43 ms at 10,000 records), no SECURITY DEFINER needed.
- **#134 deletion** merged (PR #148, IMP-89 accepted 23 Dec, migration 0021; `elucis_dev` at 0021). Owner-only record delete and import removal (typed name), impact first, scrub-and-flag citations, orphan scan over every column. After the owner's review: one record's row is cut out of its stored file (re-parsed check, else 409 `file_rewrite_failed`), and theme names citing it read "Theme N, renaming after deletion" (request groups take the remaining shared ask, or "Request group N, …"). The four "Deletion check …" browser check workspaces were deleted after the release (23 Dec).
- #149 (PR #150): CSV quotes are read the RFC 4180 way; only the separator comes from `csv.Sniffer` (its quoting guess differed between Python 3.12.3 on CI and 3.12.14 here).
- QA pass of v0.3.0 done (23 Dec, QA_REPORT.md): 1 major (CSV quoting, #150) and 3 minor problems found, all fixed (#148, #153); Assistant eval 35/35 with the laptop kept awake, smoke test 0 failures. **v0.3.0 released 23 Dec** (see Releases).
- After the batch (owner, 22 Dec): issue for the sign-in and workspaces frontend tests that time out under load; fix the cause (not the timeout) and prove it with 5 frontend suite runs under 90-verify load, 0 failures.
- One Assistant test (`test_a_search_gives_only_the_records_the_relevance_check_keeps`) failed once under full-suite load and passed on rerun.
- Frontend tests that timed out under load (#146): Vitest ran 23 workers on 24 threads, so a file's first test (which also loads its page) took up to 15 s. `maxWorkers: "50%"` in `vite.config.ts`: 5 runs under 90-verify load, 203 of 203 each, slowest test 10.3 s.

## Status (16 Dec 2026)

**Production-readiness QA of v0.2.0 done (15-16 Dec): `docs/evaluation/QA_REPORT.md`.** 6 major problems, none critical.
- **Merged:** #91, #93, #95, #97, #98 (reports with a linked metric), #102 (cold-load test), #105 (contrast), #108, #115 (offline notice, import reports, failure messages).
- **Approved by the owner on 16 Dec and merged:** #103 (masking, IMP-77) and #106 (production session secret). Then #119 (contact lines IMP-78, idle worker IMP-79, paged Requests) closed #109, #110 and #116.
- **Open:** use by several people at once is untested; records imported before #103 keep their old masking.
- Last verified run: 16 Dec, 90-verify 13 of 13, 819 backend tests and 170 frontend tests.
- Web requests use `networkMode: "always"`: the API is local, so a browser without internet must not pause them.
- The laptop's CPU was throttled on 16 Dec (full backend suite 35 min): don't record timings in that state.


**Milestone 4 done (owner's brief, 15 Dec).** Three items, each its own branch and PR into `develop`: (1) milestone suggestions on the Roadmap, (2) executive summary and strategy report (Reports page, Markdown and PDF export), (3) after both merge, an output-quality pass across PRDs, stories, Assistant, milestones and reports in `docs/evaluation/OUTPUT_QUALITY.md`.
- **Item 1, milestones (IMP-75, migration 0018, CP-11 1.3.0):** approved by the owner on 15 Dec and merged (#51, closes #57). MILESTONE_QUALITY.md on Evaluation: 5 of 5 written, 59 of 59 markers valid, 28 of 28 cited records real, 0 invented numbers. `elucis_dev` is at 0018.
- **Item 2, executive summary and Reports (IMP-76, CP-08 1.1.0, no migration):** approved by the owner on 15 Dec and merged (#53, closes #58). `/reports` routes (proposed D09 API-59a-d), Reports page and reader, Markdown export, PDF via the browser's print dialog (no new dependency). REPORT_QUALITY.md on Evaluation: 3 of 3 written, 72 of 72 markers valid, 24 of 24 cited records real, 0 invented numbers, figures equal to the database. CP-08 1.0.0 failed on Evaluation (uncited roadmap/risk statements, "growing" without dates), hence 1.1.0.
- **Item 3, output quality (#59, merged #71):** OUTPUT_QUALITY.md on Evaluation, 15 Dec. First pass: every citation real, 0 invented numbers; Assistant 23 of 25; 2 unsupported milestone statements; 4 of 13 stories "so that I can to". Fixed the same day, one PR each: #68 (PR #72, plan index lists each PRD title once), #69 (PR #73, a plan naming 2+ items reads each theme), #67 (PR #74, milestone support rule: 1+ shared content word and 1 in 10, retried, else grouping only; recorded in IMP-75), #70 (stories drop a leading "to"). After: Assistant 25 of 25, TurboTax 9 of 10 (TA1 as on 6 Dec), 0 unsupported milestone statements (4 of 5 written), 0 of 13 stories with "can to". F-19 fixed and merged (#66).
- F-19 (resolved, #56, PR #66): the downgrade guards of 0016 and 0017 now lift forced RLS for their check, like 0018.

**Milestone 3 done and approved by the owner (14 Dec).**

The v0.2.0 regression on 15 Dec: 90-verify 13 of 13 checks, 804 backend tests and 162 frontend tests. `main` = tag `v0.2.0`. Since then: TECHNICAL_REPORT.md (#81), and the story/report statements flagged by the milestone support rule read and found supported (#79, rule stays milestones-only).

- **User stories** (IMP-71, PR #36). CP-06/stories 1.5.0 runs in the `generate_document` job. Every story cites records of the PRD's evidence and uses no invented numbers. Stories are stored in `document_versions.content`, edited with the PRD and exported with its Markdown. STORY_QUALITY.md: 4 of 4 PRDs, 39 of 39 markers valid.
- **Configurable scoring** (IMP-72, PR #39, migration 0016). An Owner chooses RICE (default), ICE, Value vs Effort or Weighted. All four use the same inputs. Choices are versions in `scoring_configs` and are audited as `scoring.changed`.
- IMP-71 and IMP-72 were **accepted** by the owner on 14 Dec, including the parts proposed for D03, D04, D07 and D09.
- **Module 3, product analytics** (SRS §3.3), in two PRs. Sample and test data: `samples/product-analytics-sample.csv` (#37).
  - **Part 1, merged (#47, IMP-73).** Metric imports: the replace/keep choice on overlap (409 `metric_overlap`), report received = imported + rejected + kept; `/metrics` series with null gaps (never filled in); releases; the Metrics page. No migration.
  - **Part 2, merged (#48, IMP-74, migration 0017), accepted by the owner on 15 Dec** with its proposed D07/D09 parts. Metric links by dimension, SVC-13 conflicts (both signals shown, Confidence lowered one level), optional usage reach (off by default), Usage metrics on Priorities, "Feedback and usage" on Insights, links carried between runs. Not built: suggested links (FR-ANA-06), release before/after.
- Owner decisions, 14 Dec: #46 (CSV blank lines before the header are skipped) then #37 and #38 merged as is, teammate branches kept; #45 samples README follow-up; #4 Docker Compose approved and merged.

**PRs and branches (audit, 14 Dec).**
- PRs #1 to #48. #1 to #8 targeted `main` (before the branch flow); from #9 on they target `develop`, except the release PRs #31 (`staging`), #32 (`main`) and #33 (back-merge to `develop`).
- Open: none of ours.
- Teammates (three accounts):
  - Every teammate PR branch is kept.
  - Every merged teammate commit is on `develop` and linked to its GitHub account.
  - `docs/feature-request-template-1` has no PR; its file already matches `develop`.
- Branches:
  - `main` = tag `v0.1.0` (`f5b5199`), with the same tree as `staging`.
  - `develop` contains `main` and everything since.
- Two early local commit identities are not linked to an account. History is not rewritten.

**Earlier status (6 Dec 2026).** 
Verified then: 684 backend tests, 136 frontend tests, `pnpm verify` and `90-verify.ps1` passing. Milestone 2 (28 Nov) built accounts and workspaces, stored imports, preprocessing with PII masking, analysis runs (embeddings, CP-02, HDBSCAN themes, CP-03 names with checked citations, CP-04 request groups, statistics, trends), the Insights dashboard, the model benchmark, Zenodo accuracy (issue F1 0.89, request F1 0.86), the optional Gemini backup and the EXP-06 tuning tools.

Added since (owner's phased brief, 4 Dec):
- **Phase 0, data and speed.** JSON Lines import (IMP-47). Synthetic Brindlewick dataset, 10,000 + 600 records with exact ground truth, labelled synthetic everywhere (IMP-48; SYNTHETIC_ACCURACY.md). Concurrent model calls `ANALYSIS_CONCURRENCY` (IMP-49, default 4 since 5 Dec; needs `OLLAMA_NUM_PARALLEL=4`). At 4: 10,000 records take 54.9 min instead of 154.8, and Evaluation takes 8.4 min instead of 16-20; Zenodo F1 is unchanged (PERFORMANCE.md). Compact CP-02 output was tried and dropped. Flash attention (54.8 against 54.9 min at 10,000 records) and other embedding batch sizes (16 to 64 equal, 128 crashes) were measured on 5 Dec and not adopted.
- **Classification speed, 5 Dec.** Public copies of the SRS and design files (originals in `docs/private/`); UI label guard with generic patterns. CP-02 1.1.0 (IMP-56, adopted under the owner's rule): one keyed `"<category> <sentiment>"` value per record, batches of 20; Evaluation 8.4 → 6.6 min, 10,000 records 54.9 → 40.5 min, Zenodo F1 within 0.02. Fast classifier before CP-02 (IMP-55, **accepted** 5 Dec, setting `FAST_CLASSIFIER`, off by default): calibrated logistic regressions on embeddings, trained by `scripts/train_fast_classifier.py` on the Zenodo training split and synthetic training part, threshold 0.94 from validation with a guard on Zenodo's unlabelled rows; each label stores its `method`, shown in the record drawer. Evaluation 6.6 → 5.8 min (87% still to CP-02), 10,000 synthetic 40.5 → 18.6 min (11% to CP-02); not the default because on real reviews it only answers bug or request and its sentiment has seen only generated text. It can be improved with reviewed labels from the Review page; retraining on them is the condition for reconsidering.
- **Phase 1, Priorities (IMP-50).** RICE scores for pain-point themes and request groups, computed from the current run, with every input's value, origin and reasons. Effort is an editable person-weeks estimate (default 2) kept as `score_inputs` history and audited. `GET /priorities` and `PUT …/effort`; Priorities page. No migration.
- **Phase 2, PRDs (IMP-51).** CP-06 1.0.0 through the `generate_document` job. The model gets masked evidence only (E1…E10) and a facts block; uncited statements, unknown markers and numbers missing from the facts are rejected and retried. Saved drafts flag bad citations. Edits create new versions (with `base_version`); Markdown export. PRDs pages, and Generate PRD on Priorities and Insights. PRD_QUALITY.md: 3 of 3 drafts written in 13-17 s, all 42 markers valid.
- **Phase 3, Roadmap (IMP-52).** `POST /roadmaps` places the top 12 priorities in Now, Next and Later by rank and lane capacity (6 person-weeks); `PATCH …/items/{id}` moves an item, kept and marked manual. Scores and efforts are read live. The board supports drag and drop, arrows and a lane menu, and links each card to its dossier (`/priorities?item=`) and PRD. Not built: dependencies, approval, export, roadmap-only effort, `base_version`.
- **Owner decisions, 5 Dec.** IMP-44 to IMP-52 accepted. Names never masked (F-14, IMP-53): a per-workspace allow-list an Owner sets, exact and case-insensitive, audited; everything else stays fail-closed. Carry-over (IMP-54): when a run becomes current, each previous theme or request group is matched to a new one by shared records (Jaccard ≥ 0.5, best first, one-to-one), and its effort, history, roadmap place and PRDs follow; unmatched ones show as no longer present. The PRD reader shows the cited quotes under each statement. Request-ask embeddings now retry twice like record batches (DR-38).
- **Later on 5 Dec.** Live analysis progress (IMP-57): each step reports done of total, and the dashboard and run panel show "640 of 1,585 records" and the time left in the step, hidden until 20 s and 10% of the step have passed. Demo pass: undated records show "No dates" instead of a steady trend (and PRD facts say so), PRDs whose source left the latest analysis are tagged, the Dashboard's Decide step links to Priorities, settings copy corrected. F-16 fixed (vector search under RLS). `qwen3:1.7b` for CP-02 measured and not adopted (IMP-58: Zenodo F1 −0.05/−0.06 for an 11-18% faster run).
- **6 Dec.** Review (IMP-59): human labels kept apart from model output, versioned, audited, under RLS; queue order puts fast-classifier vs LLM issue/request disagreements first, then the unrounded category score (sentiment only filters); reviewed labels export as JSON Lines. The sheet import of IMP-60 (migration 0012) was withdrawn on 7 Dec; migration 0015 drops its columns and the unused `evaluation_items` labeller columns. Themes page (IMP-61) and Requests page (IMP-62) reuse the Insights explorer and table, with search, sort, linked records (API-26) and each item's rank, PRDs and roadmap lane; no merge or split yet. Exact vector search (IMP-63, owner's decision): workspace searches sort the workspace's rows by exact distance and the HNSW index is dropped (migration 0013), so no row can be missed (F-17); 8.8 ms at 2,000 rows, 35 ms at 10,000, 165 ms at 50,000 (PERFORMANCE.md).
- **Assistant, 6 Dec (IMP-64 to IMP-66).** `/assistant` replaces "Coming next": a bounded read-only CP-09 loop (one plan call, at most 4 of 8 tools, a streamed answer, one fix call, 60 s deadline), under RLS with the workspace from the session. Each statement is shown only after deterministic checks: cited E-codes read in this answer, exact quotes from masked text, numbers from tool facts and bound to the item named, no comparison in words, no internal codes; failures are retried once, then dropped and counted. "Not enough evidence" below a search similarity of 0.62 (query instruction). SSE steps, citation chips, PullQuote cards with Open record, charts and links from tool data, "How this answer was built", history per user per workspace (`chat_messages.answer`, migration 0014). ASSISTANT_QUALITY.md: 25 of 25, citations 100% valid, 0 unverified numbers, 4 of 4 "Not enough evidence", 3 of 3 injection; warm median 6.9 s, slowest 12.5 s (15.6 s cold). `qwen3:4b-instruct` 14 of 25, not adopted.
- **Hardening, 6 Dec (IMP-67).** Spam and AI-instruction rules (CP-01 minimal): D06 §6 signals plus a **proposed** injection signal (0.8, spam on its own); at import and over the whole workspace when an analysis starts; flagged records stay stored, listed on Review ("Flagged as spam or AI instructions") with the reason, and are left out of themes, groups, priorities, PRDs and Assistant search. 0 flagged in 16,047 real and synthetic records; the 6 planted records flagged and the planted request group gone; Evaluation unchanged (Zenodo F1 0.87 / 0.86). No CP-01 model: the 0.4-0.8 band stays analysable and is counted.
- **Evidence cut-off, 6 Dec (IMP-68).** The fixed 0.62 cut-off failed on the TurboTax demo workspace (5 of 10). A search now needs the planner's phrase at 0.50 or more, the person's question above a per-workspace gate (best of 10 unrelated calibration questions + 0.05; Evaluation 0.488, TurboTax 0.529), and a CP-09 relevance call (subject, then true/false per record) that keeps only records about the question; plus a planner fallback for questions about customers marked unrelated. TurboTax 9 of 10 in two runs, Evaluation 25 of 25; costs about 2.5-3 s per searching question (answerable median 10.0 s). Margins thin; recheck on new workspaces. `evaluate_assistant.py --questions questions_turbotax.json` with the demo account.
- **Workflow, 7 Dec.** GitHub Actions CI (Backend, Frontend; `ollama` tests local only), PR template, CONTRIBUTING.md, labels; `main` protected (PR and both checks required, no force-push or deletion, admins included). PR #1.
- Navigation: "Opportunities" is now Priorities (`/priorities`), "Documents" is now PRDs (`/prds`).

Decisions (details in FOUNDATION_NOTES; **proposed** = needs design sign-off). Since Milestone 2: IMP-44 theme segmentation switch (off), IMP-45 Evidence Room design, IMP-46 cited phrases (CP-03 1.1.0), IMP-47 to IMP-54 above, all **accepted** by the owner on 5 Dec; IMP-55 accepted (off by default) and IMP-56 adopted; IMP-57 implemented (its API fields **proposed** for D09); IMP-58 not adopted; IMP-59, IMP-61 and IMP-62 implemented, their schema and API additions **proposed** for D07/D09; IMP-60 **withdrawn** by the owner on 7 Dec (migration 0015). IMP-63 exact vector search, HNSW index dropped: **accepted** by the owner on 6 Dec (D05/D07). IMP-64 the Assistant (ADR-17 changed to stream checked statements; flat plan schema, similarity floor, routes and event fields for D04/D09), IMP-65 `chat_messages.answer` (D07) and IMP-66 the assistant evaluation set: all **accepted** by the owner on 6 Dec. IMP-68 evidence cut-off (question gate, CP-09 relevance call, planner fallback, D04): **accepted** by the owner on 7 Dec. IMP-71 user stories and IMP-72 scoring frameworks: **accepted** by the owner on 14 Dec. IMP-73 metric imports implemented (API additions **proposed** for D09); IMP-74 metric links, conflicts and usage reach: **accepted** by the owner on 15 Dec. IMP-67 spam and AI-instruction rules: implemented; injection signal, Review list route and the unmodelled 0.4-0.8 band **proposed** for D06/D09. Milestone 2:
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
- F-08 request grouping at 0.25 splits near-synonyms → clustering tuning needs a labelled CSV with theme/request group names.
- F-09 the Zenodo set is an indicative privacy-domain benchmark, not our data.
- F-10 Gemini free tier: Google may use the data and humans may read it.
- F-11 (resolved) Windows "Best power efficiency" capped the GPU at 210 MHz: keep Best performance.
- F-12 themes cover 19% of records (target 70%), 265 request groups for 379 requests → clustering tuning needs a labelled CSV with theme/request group names.
- F-13 WSL can hang after the laptop sleeps: keep it awake during long jobs (fix steps in WINDOWS_SETUP §6).
- F-14 (resolved by IMP-53) masking removed the product's own name.
- F-15 Ollama runners: stopping `ollama.exe` leaves `llama-server` holding the GPU (stop them too, WINDOWS_SETUP §6); the embedding runner can drop a call, now retried (DR-38).
- F-16 (superseded by IMP-63) an HNSW scan under RLS could return fewer rows than its LIMIT; the `hnsw.iterative_scan` setting is gone with the index.
- F-17 (resolved by IMP-63) vectors pointing away from all other data could be unreachable in the shared HNSW graph (a search returned 0 of 5; no scan setting helped).
- F-18 (resolved, PR #11) the unpinned CI image `pgvector/pgvector:pg18` moved to pgvector 1.0.0 and failed every build; CI uses `0.8.7-pg18`. Rule: pin every container image to an exact tag.
- Still open from before: F-01 (`qwen3:4b` leaks reasoning in free text; schema calls are fine). F-06 measured 22 Dec: 43 ms at 10,000 records, no change needed.

Not built yet: the CP-01 model for the spam band (rules only, IMP-67), CP-05, CP-07 and CP-10 and their screens (CP-08 summaries built in IMP-76, without editing or approval); roadmap dependencies, approval and export; theme merge/split (API-35); API-26's other filters. Deferred: sarcasm, language detection, a second local fallback model. Module 3 is merged (#47, #48).

This laptop: project at `C:\dev\elucis-ai` (the old OneDrive copy is kept until the owner confirms); PostgreSQL 18.7 + pgvector 0.8.7 in WSL Ubuntu 24.04 (`dev-db.ps1 start`), `elucis_dev` at migration 0018, `elucis_test`; Ollama 0.40.4 with `qwen3:4b`, `qwen3:4b-instruct`, `qwen3-embedding:0.6b`; Node 22.23.5; power mode Best performance; user env `OLLAMA_NUM_PARALLEL=4`. `GEMINI_API_KEY` not set yet.

## Next tasks, in order

1. Several people at once: tested 24 Dec with 9 people on one workspace (QA_REPORT.md, IMP-90, #172); the 3 races found are fixed with advisory locks (`db/locks.py`). Next release: same steps; move `[Unreleased]` under the new version first.
2. Clustering tuning with `scripts/tune_clustering.py` (IMP-40, a dev tool): it needs a labelled CSV with theme/request group names. Change the job only after the owner approves.
3. When `GEMINI_API_KEY` is set: run `scripts/check_gemini.py` and record the result in IMP-38.
4. Language detection (deferred); roadmap dependencies (API-71) if wanted.

Decided follow-ups: before the first free-text CP call, re-check F-01 (reasoning leakage in free text).

## Housekeeping

- "Elucis" is also the name of an FDA-cleared surgical-planning product and has a US trademark record (IMP-21). Fine for non-commercial use; check before any commercial release.
