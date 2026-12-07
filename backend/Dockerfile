# Elucis AI backend: one image for the API, the worker and migrations (docker compose picks the
# command). Dependencies come from uv.lock only; no secrets are baked in, all config is env.
FROM ghcr.io/astral-sh/uv:0.12.12 AS uv

FROM python:3.12.15-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv

# Use the image's Python (not a uv-managed download), copy files instead of linking, and keep
# the virtual environment outside the source tree.
ENV UV_PYTHON_PREFERENCE=only-system \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1

# config.py finds the repository root four levels above core/config.py, so the code lives in
# /app/backend and /app plays the repository root (no .env there: config comes from env).
WORKDIR /app/backend

# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY README.md alembic.ini ./
COPY migrations ./migrations
COPY src ./src
RUN uv sync --locked --no-dev

# Unprivileged user; uploads are shared with the worker through a volume mounted here.
RUN useradd --system --uid 10001 --home-dir /app elucis \
    && mkdir -p /data/uploads \
    && chown -R elucis /data
USER elucis
ENV UPLOAD_DIR=/data/uploads

EXPOSE 8000
CMD ["uvicorn", "elucis.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
