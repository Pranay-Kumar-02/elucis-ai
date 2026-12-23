# Testing guide

How we check that the project works before anything is merged.

## Frontend
From the `frontend` folder:
```
pnpm verify
```
This runs type checks, lint, the UI tests and the production build.

## Backend
From the `backend` folder:
```
uv run pytest
uv run ruff check .
uv run mypy .
```
These run the backend tests, the linter and the type checker.

## Full check (Windows)
From the project folder:
```
.\scripts\windows\90-verify.ps1
```
Runs every check (13 in total), including the live API health check. It needs the database and Ollama running.

## On GitHub
Every pull request runs CI automatically:
- **Backend:** the backend tests with a real PostgreSQL + pgvector database
- **Frontend:** `pnpm verify`
- **Docker:** starts the full app with Docker Compose and checks it responds

A pull request can only be merged when all checks pass.
