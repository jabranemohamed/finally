# FinAlly — AI Trading Workstation

A Bloomberg-flavoured trading terminal with an AI copilot: live streaming prices, a
simulated $10,000 portfolio, and an LLM chat assistant that can analyse your positions
and place trades for you in plain English.

Everything runs in **one Docker container on one port**. No login, no signup, no
database server, no cloud account.

Built entirely by coding agents as the capstone project for an agentic AI coding course.

---

## Quick start

You need [Docker Desktop](https://docs.docker.com/get-docker/) running. Nothing else —
no Node, no Python, no `uv` on your machine.

**macOS / Linux**

```bash
git clone <this-repo> && cd finally
cp .env.example .env          # then paste your OpenRouter key into OPENROUTER_API_KEY
./scripts/start_mac.sh
```

**Windows (PowerShell)**

```powershell
git clone <this-repo>; cd finally
Copy-Item .env.example .env   # then paste your OpenRouter key into OPENROUTER_API_KEY
.\scripts\start_windows.ps1
```

The script builds the image on first run (a few minutes), starts the container, waits
until the app answers on `/api/health`, prints the URL and opens your browser at
**http://localhost:8000**.

Get an OpenRouter key at <https://openrouter.ai/keys>. Without one the terminal still
works — live prices, trading, charts, watchlist — only the AI chat panel will tell you
no key is configured.

### Stop it

```bash
./scripts/stop_mac.sh            # macOS / Linux
.\scripts\stop_windows.ps1       # Windows
```

Stopping removes the container but **never** the data volume, so your cash, positions,
trade history and chat survive a restart.

### Script options

| | |
|---|---|
| `--build` (`-Build`) | Rebuild the image even if it already exists. Use after changing code. |
| `--no-browser` (`-NoBrowser`) | Start without opening a browser. |
| `PORT=8080 ./scripts/start_mac.sh` | Use a different host port. On Windows: `$env:PORT=8080` first. |

All four scripts are idempotent — running one twice is safe, and stopping something that
is not running just says so.

---

## Running it by hand

The scripts are a convenience. The underlying commands are:

```bash
docker build -t finally .
docker run -d --name finally \
  -v finally-data:/app/db \
  -p 8000:8000 \
  --env-file .env \
  finally

curl http://localhost:8000/api/health     # -> {"status":"ok"}
docker logs -f finally                    # follow the logs
docker rm -f finally                      # stop and remove (volume untouched)
```

Or with Compose, which uses the same image, container and volume names:

```bash
docker compose up -d --build
docker compose down          # stops; the finally-data volume is kept
```

---

## Environment variables

Copy `.env.example` to `.env` and edit. The file is gitignored; never commit a real key.

| Variable | Required | Default | What it does |
|---|---|---|---|
| `OPENROUTER_API_KEY` | For AI chat | empty | OpenRouter key used by the chat assistant (`openrouter/openai/gpt-oss-120b` via Cerebras). Empty = chat replies that no key is set; everything else works. |
| `MASSIVE_API_KEY` | No | empty | Massive (Polygon.io) key. Set it for real market data; leave empty to use the built-in GBM simulator. |
| `LLM_MOCK` | No | `false` | `true` returns deterministic offline mock LLM responses. Used by the E2E suite. |
| `FINALLY_DB_PATH` | No | `/app/db/finally.db` | Advanced. Where the SQLite file is written; inside the container it must stay under `/app/db` or data will not persist. |

---

## Your data

The SQLite database lives in the named Docker volume `finally-data`, mounted at
`/app/db` in the container. It is created and seeded automatically on first start
($10,000 cash, ten default tickers).

```bash
docker volume inspect finally-data     # where it is
docker volume rm finally-data          # ERASE everything and start fresh
```

Neither stop script ever deletes the volume — erasing is always an explicit choice.

---

## Tests

**End-to-end (Playwright).** A separate compose stack runs the app with a mocked LLM
alongside a Playwright container, so browser dependencies stay out of the production
image. Run it from the repository root:

```bash
docker compose -f test/docker-compose.test.yml up --build --force-recreate \
    --abort-on-container-exit --exit-code-from playwright
docker compose -f test/docker-compose.test.yml down -v
```

The Playwright container waits for the app's `/api/health` healthcheck before the first
test runs, and reaches it at `http://app:8000` over the compose network — the stack sets
`PLAYWRIGHT_BASE_URL`, which `test/playwright.config.ts` falls back from to
`http://localhost:8000` when you run the suite from your own machine instead. Stop the
normal container first (`./scripts/stop_mac.sh`) — the test stack also publishes
port 8000.

**Unit tests**, if you have the toolchains locally:

```bash
cd backend  && uv run --extra dev pytest -v && uv run --extra dev ruff check app tests
cd frontend && npm install && npm test && npm run lint
```

---

## Architecture

```
┌──────────────────────────────────────────────┐
│ Docker container — port 8000                 │
│                                              │
│  FastAPI (Python 3.12, uv)                   │
│   ├── /api/*          REST                   │
│   ├── /api/stream/*   SSE price stream       │
│   └── /*              Next.js static export  │
│                                              │
│  SQLite at /app/db/finally.db  (volume)      │
│  Background task: market simulator or poller │
└──────────────────────────────────────────────┘
```

The image is built in two stages: Node 20 builds the Next.js static export, then a
Python 3.12 image installs the backend from `uv.lock` and copies the built frontend into
`/app/backend/static`, which is where FastAPI serves it from. The container runs as the
non-root user `appuser` (uid 10001), which owns `/app/db`.

```
finally/
├── frontend/    # Next.js + TypeScript + Tailwind, static export
├── backend/     # FastAPI uv project (API, SSE, market data, LLM, SQLite)
├── planning/    # Specification and the agent team's working contract
├── test/        # Playwright E2E suite and its compose stack
├── scripts/     # start/stop for macOS, Linux and Windows
└── db/          # Volume mount point for the SQLite file at runtime
```

---

## Local development without Docker

The frontend talks to the backend at the relative path `/api`, so it must be served from
the same origin. Build it once into the backend's static directory, then run the backend:

```bash
cd frontend && npm install && npm run build && rm -rf ../backend/static && cp -r out ../backend/static
cd ../backend && uv sync --extra dev && uv run uvicorn app.main:app --reload --port 8000
```

The backend writes `db/finally.db` at the repository root in this mode (not the Docker
volume), so local and container data are separate.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Docker is installed but the daemon is not responding` | Start Docker Desktop and wait for it to finish starting. |
| `.env not found` | `cp .env.example .env` (PowerShell: `Copy-Item .env.example .env`). |
| Port 8000 already in use | Stop whatever is using it, or `PORT=8080 ./scripts/start_mac.sh`. |
| Prices are not moving | Check the status dot in the header. The SSE stream reconnects by itself; `docker logs finally` shows the backend side. |
| AI chat says no key is configured | Put a real key in `.env` as `OPENROUTER_API_KEY=sk-or-...` and restart with `./scripts/start_mac.sh`. |
| Want a clean slate | `./scripts/stop_mac.sh && docker volume rm finally-data && ./scripts/start_mac.sh` |

---

## License

See [LICENSE](LICENSE).
