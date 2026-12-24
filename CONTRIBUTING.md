# Contributing

Every change goes through a short-lived feature branch and a pull request. Three long-lived branches are protected and change only by merged pull requests with passing CI:

- **`develop`**: the default branch. Every feature and fix lands here first.
- **`staging`**: the release candidate. It moves only by a release PR from `develop`, after a full regression and a smoke test.
- **`main`**: what has been released. It moves only by a release PR from `staging`, and every release is tagged.

```mermaid
flowchart LR
  F["feature branch<br/>type/area-short-description"] -->|"PR, CI green"| D[develop]
  D -->|"release PR<br/>regression + smoke test"| S[staging]
  S -->|"release PR, then tag v0.x.0"| M[main]
  M -.->|"back-merge PR"| D
```

Ask questions in [Discussions](https://github.com/Pranay-Kumar-02/elucis-ai/discussions/categories/q-a) (**Q&A**); keep issues for work to be done.

## Everyday changes

1. Every feature, bug or docs task has an issue, with its labels and milestone; the pull request closes it with `Closes #N`.
2. Start from an up-to-date `develop`: `git switch develop && git pull --ff-only`.
3. Branch as `type/area-short-description`, for example `feat/ai-spam-filter`, `fix/ui-roadmap-capacity`, `perf/backend-classify-batch`, `docs/readme-assistant`.
4. Commit small, real changes with conventional messages: `feat(ai): …`, `fix(ui): …`, `docs(eval): …`, `test(backend): …`, `chore(infra): …`. Stage named files only, never a whole folder. Credit a teammate with a `Co-authored-by:` trailer (their GitHub noreply email) only when they genuinely worked on that change; never list an AI tool as a co-author.
5. Before opening the pull request, run the relevant checks locally, and `.\scripts\windows\90-verify.ps1` for anything that touches the backend:
   - backend (in `backend/`): `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run pytest`
   - frontend (in `frontend/`): `pnpm verify`
6. Open it with `gh pr create` (it targets `develop`, the default branch), fill in the template, and add one or more `area:` labels and one `type:` label.
7. Wait for CI. If it fails, fix it on the branch with new commits; never force-push. To bring the branch up to date, merge `develop` into it; never rebase pushed commits.
8. Merge with a merge commit (squash and rebase merges are switched off), then delete the branch.

## Releases

1. **`develop` → `staging`.** In a PR into `develop` first, move the `[Unreleased]` entries in `CHANGELOG.md` under a new `[0.x.0] - YYYY-MM-DD` heading (Keep a Changelog), adding anything merged since that is missing. Then open a PR from `develop` into `staging`. Before merging, on the `develop` commit being released:
   - run the full regression: `uv run pytest` and `pnpm verify` in full, plus `.\scripts\windows\90-verify.ps1`;
   - run a smoke test: the app starts (`run-local.ps1`), sign-in works, and Dashboard, Insights, Priorities, PRDs, Roadmap and Assistant load on the Evaluation workspace.

   Record both results (counts, failures, anything not checked) in the PR, then merge once CI is green.
2. **`staging` → `main`.** Open a PR from `staging` into `main`; `staging` must be exactly what is being released, with nothing merged into it since the regression. Merge once CI is green.
3. **Tag.** Tag the merge commit on `main` as `v0.x.0` and publish the release with that version's `CHANGELOG.md` section as its notes: `gh release create v0.x.0 --target main --title "v0.x.0" --notes-file <that section>`. `CHANGELOG.md` is the one place release notes are written.
4. **Back-merge.** Open a PR from `main` into `develop` and merge it, so `develop` holds the release merge commits. The branch rules require a PR to be up to date with its base, so without this the next release PR would be blocked.

## Review

Pull requests may be merged by their author once CI is green, except those with a database migration, a security, RLS or masking change, or a change to a design decision. Label those `needs-owner-review` and wait for the owner.

Never push directly to `develop`, `staging` or `main`, never force-push, and never merge with failing checks. One pull request per logical change.

## CI

`.github/workflows/ci.yml` runs on every pull request, whatever its target branch, and on every push to `main`:

- **Backend:** Python 3.12 with uv, PostgreSQL 18 with pgvector (`pgvector/pgvector:0.8.7-pg18`, the pinned version), the roles and databases from `database/bootstrap/`, migrations to head, ruff, mypy and pytest.
- **Frontend:** Node 22 with pnpm, `pnpm verify`.

Tests marked `ollama` need the local models and GPU; CI skips them, and they run locally in 90-verify.

## Dependency updates

Dependabot (`.github/dependabot.yml`) opens pull requests into `develop` every Monday for GitHub Actions, the frontend (pnpm) and the backend (uv):
- minor and patch updates are grouped into one pull request per ecosystem, and majors come one by one;
- at most 3 are open per ecosystem;
- only releases at least 14 days old are offered.

They follow the same rules as any other pull request: CI green, plus `pnpm verify` or 90-verify locally before merging. Backend updates resolve only up to `[tool.uv] exclude-newer` in `backend/pyproject.toml`, so moving that date is still a deliberate step: at each release, move it to 14 days before that day, in its own pull request with a full 90-verify.
