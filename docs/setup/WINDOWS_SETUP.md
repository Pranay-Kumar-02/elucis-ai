# Windows development setup

This guide is for Windows 11 laptops with an NVIDIA GPU. Every step is scripted, safe to re-run and writes a JSON report to `.setup-reports\`. That folder is git-ignored and never contains secrets.

## 1. Before you start

| Need | Why | Check |
|---|---|---|
| Project folder **outside OneDrive**, without spaces: clone to `C:\dev\elucis-ai` (section 7) | OneDrive syncs and locks `.venv` and `node_modules` (tens of thousands of files) during installs, and can disturb `.git` | `scripts\windows\10-check-prerequisites.ps1` warns |
| uv | Python 3.12 and locked backend dependencies | `uv --version` |
| Node.js **22.22.0 or newer** (latest Node.js 22 LTS: `winget install --id OpenJS.NodeJS.22 --exact`) | Vite 8 and React Router 8 | `node --version` |
| pnpm 12 | Locked frontend dependencies (the project pins 12.16.1) | `pnpm --version` |
| WSL2 with Ubuntu | Runs PostgreSQL 18 + pgvector (see section 4) | `wsl --list --verbose` |
| Ollama app | Local models on the GPU | `ollama --version` |
| About 6 GB free disk and at least 4 GB free RAM during model tests | Models: qwen3:4b 2.5 GB, qwen3-embedding:0.6b 0.6 GB | Task Manager |

## 2. One-command setup

Open PowerShell in the project folder:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows\setup.ps1
```

It runs these steps in order and stops at the first failure:

| Step | Script | What it does | Admin? |
|---|---|---|---|
| 1 | `10-check-prerequisites.ps1` | Checks tools. Installs a uv-managed Python 3.12 if missing. Offers to upgrade Node.js with winget, only after you type `y` | Only for the Node.js upgrade (Windows asks) |
| 2 | `20-setup-project.ps1` | Creates `.env` with random secrets (not shown), runs `uv sync --frozen` and `pnpm install --frozen-lockfile`, records versions | No |
| 3 | `30-setup-database.ps1` | Installs PostgreSQL 18.7 + pgvector 0.8.7 in WSL Ubuntu, creates roles and databases, runs migrations and the database check | No (runs as root inside WSL) |
| 4 | `40-setup-ollama.ps1` | Pulls `qwen3:4b` (and `qwen3-embedding:0.6b` if missing), runs the model smoke test, restarts Ollama, re-checks | No |
| 5 | `90-verify.ps1` | Lint, type checks, all tests, production build, and a live API health check; writes `verify.md` | No |

## 3. Daily commands

```powershell
.\scripts\windows\dev-db.ps1 start      # start PostgreSQL (stays up until "stop" or reboot)
.\scripts\windows\dev-api.ps1           # http://127.0.0.1:8000/api/v1/docs
.\scripts\windows\dev-worker.ps1        # background worker
.\scripts\windows\dev-web.ps1           # http://127.0.0.1:5173
.\scripts\windows\dev-db.ps1 stop       # stop PostgreSQL
```

Manual equivalents (inside `backend\` and `frontend\`):

```powershell
uv run uvicorn elucis.main:create_app --factory --reload --port 8000
uv run elucis-worker
uv run alembic upgrade head
uv run elucis-db-check                 # report: .setup-reports\db-check.json
uv run elucis-ollama-check             # report: .setup-reports\ollama-check.json
pnpm dev
```

## 4. Why PostgreSQL runs in WSL2

PostgreSQL 18.7 and pgvector 0.8.7 are fixed by the design (D07). On Windows we compared three options:

| Option | Result |
|---|---|
| Native Windows installer + pgvector | pgvector publishes no Windows binaries. Building it needs Visual Studio Build Tools (about 6–8 GB, admin) and `nmake`, and must be repeated for each pgvector update |
| Docker Desktop (`pgvector/pgvector:0.8.7-pg18` image) | Docker Desktop is not installed. It needs a licence check for larger organisations and adds about 2–4 GB of RAM use on a 16 GB laptop that already runs models |
| **WSL2 Ubuntu + official PostgreSQL apt repository (PGDG)** | **Chosen.** Ubuntu on WSL2 is already installed. PGDG ships `postgresql-18` 18.7 and `postgresql-18-pgvector` 0.8.7 as signed packages. No Windows admin rights are needed. Data lives in the WSL disk, never in OneDrive |

How it works:

- PostgreSQL listens on `localhost` inside WSL. WSL forwards `127.0.0.1:5432` to Windows, so the backend connects with an ordinary URL.
- WSL stops a distribution shortly after its last Windows process exits. `dev-db.ps1 start` keeps one hidden `sleep infinity` process attached so the database stays up. No global WSL settings are changed.
- Three roles follow D07 §5. `app_owner` owns the schema and runs migrations. `app_api` and `app_worker` can only read and write data, so row-level security will apply to them. Their passwords are in `.env`.
- `elucis_test` is a separate database for automated tests. Tests never touch `elucis_dev`.

## 5. Configuration

The backend reads `.env` from the project root. Every variable is listed in [`.env.example`](../../.env.example). The frontend needs no configuration for development, because the Vite dev server proxies `/api` to `127.0.0.1:8000`. See [`frontend/.env.example`](../../frontend/.env.example).

Analysis sends `ANALYSIS_CONCURRENCY` model calls at once (default 4, IMP-49). Ollama serves them in parallel only when its own limit is at least as high: run `[Environment]::SetEnvironmentVariable("OLLAMA_NUM_PARALLEL", "4", "User")`, then quit Ollama from the tray and start it again. Without it the calls queue inside Ollama; results are the same, only slower.

To rotate database passwords: edit the three URLs in `.env`, then run `30-setup-database.ps1` again. It re-applies the passwords and changes nothing else.

## 6. Troubleshooting

| Symptom | Fix |
|---|---|
| `running scripts is disabled on this system` | Use the `powershell -ExecutionPolicy Bypass -File ...` form shown above |
| A Python package from somewhere else shows up in the venv | This machine has `PYTHONPATH` set. The scripts clear it for their own session. Running `uv` by hand: `Remove-Item Env:PYTHONPATH` first |
| `127.0.0.1:5432` not reachable | `.\scripts\windows\dev-db.ps1 status`, then `start`. Check `wsl --status` |
| `pnpm install` fails with an engines error | Node.js is older than 22.22.0: run step 1 again and accept the upgrade |
| Model test is slow or runs on the CPU | Close other GPU or RAM-heavy apps. `.setup-reports\ollama-check.json` → `gpu_offload` shows how much of each model is in VRAM |
| Models are extremely slow (1–2 tokens/s) although they are "100% GPU" | Windows power mode is limiting the GPU: `nvidia-smi -q -d PERFORMANCE` shows "SW Power Cap: Active" and the clock stays near 210 MHz. Set Settings › System › Power & battery › Power mode to **Best performance** (or `powercfg /overlaysetactive ded574b5-45a0-4f42-8737-46345c09c238`), on the laptop's own power adapter (F-11) |
| After restarting Ollama, every model call is several times slower and `nvidia-smi` shows GPU memory in use before any model is loaded | The old `llama-server` runners survived the restart and still hold the GPU (F-15). Stop them all, then start the Ollama app again: `Get-Process ollama, 'ollama app', llama-server -ErrorAction SilentlyContinue \| Stop-Process -Force`. `nvidia-smi` should show about 0 MiB before you start it |
| `uv sync` or `pnpm install` stalls or reports locked files | The project is inside OneDrive: move it out (section 7) |
| `uv sync` fails: "The cloud operation cannot be performed on a file with incompatible hardlinks" (os error 396) | uv's cache hardlinks clash with cloud-file handling. The scripts set `UV_LINK_MODE=copy`; when running `uv` by hand, set `$env:UV_LINK_MODE = "copy"` first |
| After the laptop sleeps, imports or analysis stop; System status says "a running job stopped sending heartbeats" and `wsl` commands time out (`HCS_E_CONNECTION_TIMEOUT`) | The WSL virtual machine hung during sleep (F-13): PostgreSQL can still read but cannot write. Close the API, web and worker windows, then run `wsl --shutdown` (or restart Windows), `.\scripts\windows\dev-db.ps1 start`, `.\scripts\windows\run-local.ps1` and `.\scripts\windows\dev-worker.ps1`. A job that was running resumes from its last checkpoint. To avoid it, keep the laptop awake while jobs run (and during demos) |
| uv warns "`VIRTUAL_ENV=… does not match the project environment`" | The terminal auto-activated a venv from another folder (for example the old OneDrive copy). Harmless; open a new terminal in the current folder, or `Remove-Item Env:VIRTUAL_ENV` |

## 7. Moving the project out of OneDrive

Done on the development laptop on 28 Nov 2026 (IMP-39): the project now lives in `C:\dev\elucis-ai`. The same steps work for any copy:

1. Stop the API, worker and web app running from the old folder.
2. `git clone https://github.com/Pranay-Kumar-02/elucis-ai.git C:\dev\elucis-ai`.
3. Copy the git-ignored local files from the old folder: `.env`, `data\` (uploads and evaluation data) and `.setup-reports\`. Compare checksums; never open or print `.env`.
4. `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows\20-setup-project.ps1` in the new folder: it recreates `backend\.venv` and `frontend\node_modules` from the lockfiles and adds any new `.env` keys.
5. `.\scripts\windows\90-verify.ps1`. PostgreSQL (WSL) and Ollama need no change: they are not inside the project folder.
6. In VS Code: *File › Open Folder* `C:\dev\elucis-ai`. Delete the old folder only after everything works from the new one.

