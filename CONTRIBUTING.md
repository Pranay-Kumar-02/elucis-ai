# Contributing

Every change goes through a short-lived branch and a pull request; `main` is protected and only changes by merged pull requests with passing CI.

## Workflow

1. Start from an up-to-date `main`: `git switch main && git pull --ff-only`.
2. Branch as `type/area-short-description`, for example `feat/ai-spam-filter`, `fix/ui-roadmap-capacity`, `perf/backend-classify-batch`, `docs/readme-assistant`.
3. Commit small, real changes with conventional messages: `feat(ai): …`, `fix(ui): …`, `docs(eval): …`, `test(backend): …`, `chore(infra): …`. Stage named files only, never a whole folder.
4. Before opening the pull request, run the relevant checks locally, and `.\scripts\windows\90-verify.ps1` for anything that touches the backend:
   - backend (in `backend/`): `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run pytest`
   - frontend (in `frontend/`): `pnpm verify`
5. Open it with `gh pr create`, fill in the template, and add one or more `area:` labels and one `type:` label.
6. Wait for CI. If it fails, fix it on the branch with new commits; never force-push.
7. Merge with a merge commit or a rebase merge (never squash), then delete the branch.

## Review

Pull requests may be merged by their author once CI is green, except those with a database migration, a security, RLS or masking change, or a change to a design decision. Label those `needs-owner-review` and wait for the owner.

Never push directly to `main`, never force-push, and never merge with failing checks. One pull request per logical change.

## CI

`.github/workflows/ci.yml` runs on every pull request and push to `main`:

- **Backend:** Python 3.12 with uv, PostgreSQL 18 with pgvector (`pgvector/pgvector:0.8.7-pg18`, the pinned version), the roles and databases from `database/bootstrap/`, migrations to head, ruff, mypy and pytest.
- **Frontend:** Node 22 with pnpm, `pnpm verify`.

Tests marked `ollama` need the local models and GPU; CI skips them, and they run locally in 90-verify.
