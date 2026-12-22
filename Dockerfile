# FinAlly — single-container image: FastAPI serves the API and the Next.js static
# export on port 8000. See planning/PLAN.md §11.
#
#   docker build -t finally .
#   docker run -d --name finally -v finally-data:/app/db -p 8000:8000 --env-file .env finally

# ---------------------------------------------------------------------------
# Stage 1 — build the Next.js static export (output: "export" -> frontend/out)
# ---------------------------------------------------------------------------
FROM node:20-slim AS frontend-build

ENV NEXT_TELEMETRY_DISABLED=1

WORKDIR /app/frontend

# Manifests first: this layer is cached until the dependency set changes.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

# Then the source. devDependencies are needed here (typescript, tailwind).
COPY frontend/ ./

# --webpack is deliberate. `next build` on Next 16 defaults to Turbopack, whose
# PostCSS worker spawns a process that binds a port; build environments that
# forbid that (rootless Docker, restricted CI runners, sandboxed builders) fail
# with "binding to a port / Operation not permitted". The webpack builder is
# also the path that has actually been observed producing a correct export here.
# package.json keeps plain `next build` for local development.
# Revisit when Next drops the webpack builder — the flag is defined by the
# pinned next@16.1.6 CLI as "Builds using webpack.".
# The test guard turns a silently empty or relocated export into a build failure
# instead of a blank page at runtime.
RUN npm run build -- --webpack && test -f out/index.html

# ---------------------------------------------------------------------------
# Stage 2 — Python runtime: FastAPI + the static frontend
# ---------------------------------------------------------------------------
FROM python:3.12-slim

# uv, pinned for reproducible builds (bump deliberately, not implicitly).
COPY --from=ghcr.io/astral-sh/uv:0.12.13 /uv /uvx /usr/local/bin/

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/backend/.venv \
    PATH="/app/backend/.venv/bin:${PATH}" \
    FINALLY_DB_PATH=/app/db/finally.db

# Non-root from here on. /app/db is the volume mount point: it must exist and
# be owned by the runtime user *in the image*, because Docker seeds a fresh
# named volume from the image directory — contents, ownership and mode. Get
# this wrong and the first SQLite write fails: "unable to open database file".
# Everything is installed as appuser too, so no chown -R of the whole
# dependency tree is needed afterwards.
RUN groupadd --system --gid 10001 appuser \
    && useradd --system --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/backend /app/db \
    && chown -R appuser:appuser /app

USER appuser
WORKDIR /app/backend

# Dependency manifests only -> the heavy install layer is cached until the
# lockfile changes. README.md is required: hatchling reads it as the long
# description. --frozen honours uv.lock; --no-dev keeps pytest/ruff out.
COPY --chown=appuser:appuser backend/pyproject.toml backend/uv.lock backend/README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# Backend source, then install the project itself into the same environment.
COPY --chown=appuser:appuser backend/ ./
RUN uv sync --frozen --no-dev

# Static frontend. app/main.py serves Path(__file__).parent.parent / "static",
# which is /app/backend/static — keep these two in step.
COPY --from=frontend-build --chown=appuser:appuser /app/frontend/out ./static/

EXPOSE 8000

# python here is the venv python (see PATH); python:3.12-slim has no curl.
HEALTHCHECK --interval=10s --timeout=5s --start-period=15s --retries=5 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).status == 200 else 1)"]

# uvicorn comes from the virtualenv directly: `uv run` would re-validate the
# environment and want to write to .venv at startup, which a non-root user
# cannot do.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
