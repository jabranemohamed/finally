# FinAlly Agent Team — Working Contract

This file is the shared contract between all team members. Read it before you start
and re-read it if you are about to touch a file outside your own area.

The authoritative product specification is `planning/PLAN.md`. This file governs *how*
the team works, not *what* is built. Where this file and `PLAN.md` disagree about the
product, `PLAN.md` wins.

---

## 1. Team roster and file ownership

Each file in this repository has exactly one owner. **Only the owner edits it.**
If you need a change in someone else's file, do not edit it — report it (see §4).

| Member | Owns (may edit) |
|---|---|
| `frontend-engineer` | `frontend/**` |
| `backend-api-engineer` | `backend/app/main.py`, `backend/app/routes/**`, `backend/app/market/**`, `backend/tests/routes/**`, `backend/tests/market/**`, `backend/tests/conftest.py` |
| `database-engineer` | `backend/app/db/**`, `backend/tests/db/**`, `backend/db/**` |
| `llm-engineer` | `backend/app/llm/**`, `backend/tests/llm/**`, `.claude/skills/cerebras/**` (read-only) |
| `devops-engineer` | `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `.env.example`, `scripts/**`, `test/docker-compose.test.yml`, `README.md` |
| `integration-tester` | `test/e2e/**`, `test/playwright.config.ts`, `test/package.json` |

Shared / orchestrator-owned (nobody on the team edits these): `planning/**`, `CLAUDE.md`,
`backend/pyproject.toml`, `backend/CLAUDE.md`, `frontend/package.json`, `.github/**`.
Need a dependency added or a plan changed? Report it to the orchestrator.

**`backend/app/market/**` is already complete, tested and reviewed** (see
`planning/MARKET_DATA_SUMMARY.md`). Treat it as a stable dependency. Do not refactor it.

---

## 2. The integration contract

These are the seams between members. **Do not change any of them unilaterally** —
a change here breaks someone else's code. Propose it, get agreement, then change it.

### 2.1 HTTP API (owned by `backend-api-engineer`, consumed by `frontend-engineer`)

| Method | Path | Request | Response |
|---|---|---|---|
| GET | `/api/health` | — | `{"status": "ok"}` |
| GET | `/api/stream/prices` | — | SSE, `data:` = `PriceUpdate.to_dict()` |
| GET | `/api/portfolio` | — | `{cash_balance, positions[], total_value, total_unrealized_pnl}` |
| POST | `/api/portfolio/trade` | `{ticker, quantity, side}` | executed trade + updated portfolio |
| GET | `/api/portfolio/history` | — | `{snapshots: [{total_value, recorded_at}]}` |
| GET | `/api/watchlist` | — | `{items: [{ticker, price, previous_price, change, change_percent, direction}]}` |
| POST | `/api/watchlist` | `{ticker}` | the added item |
| DELETE | `/api/watchlist/{ticker}` | — | success |
| POST | `/api/chat` | `{message}` | `{message, trades[], watchlist_changes[], errors[]}` |

Errors use standard HTTP status codes with `{"detail": "..."}`. Validation failures
(insufficient cash, insufficient shares, unknown ticker) are **400**, not 500.

### 2.2 Repository layer (owned by `database-engineer`, consumed by API + LLM)

`backend/app/db/repository.py` is the **only** place that executes SQL. Routes and the
LLM service call repository functions; they never write SQL themselves. If a route needs
a new query, the database engineer adds the function.

### 2.3 Price cache (owned by market data, consumed by everyone)

```python
from app.market import PriceCache, PriceUpdate, create_market_data_source, create_stream_router
```
See `backend/CLAUDE.md` for the full surface. The cache is the single source of truth for
current prices — never fetch a price any other way.

### 2.4 LLM structured output (owned by `llm-engineer`)

```json
{
  "message": "string, required",
  "trades": [{"ticker": "AAPL", "side": "buy", "quantity": 10}],
  "watchlist_changes": [{"ticker": "PYPL", "action": "add"}]
}
```
Trades from the LLM go through the **same** validation and execution path as manual
trades. The LLM engineer calls into the API/repository layer; it does not reimplement
trade logic.

### 2.5 Frontend test hooks (owned by `frontend-engineer`, consumed by `integration-tester`)

Every element the E2E suite targets must carry a stable `data-testid`. These are a
contract: renaming one breaks the E2E suite. The current set is listed in
`planning/TESTIDS.md` — keep that file accurate and in sync.

---

## 3. Definition of done

A member's area is done when **all** of these hold:

1. Code implements its part of `planning/PLAN.md` with no stubs or placeholders.
2. Unit tests cover it — happy path **and** the edge cases named in `PLAN.md` §12.
3. Those tests pass locally (or, if the toolchain is unavailable, you say so plainly —
   never report a test as passing that you did not run and see pass).
4. The linter is clean (`ruff check` for backend, `eslint` for frontend).
5. You have not edited a file you do not own.

---

## 4. How to report a cross-boundary problem

When you find a bug outside your area, or need a change in someone else's file, send
the owner a message (or report it to the orchestrator) in this shape:

```
AREA:     backend/routes
FILE:     backend/app/routes/portfolio.py:84
PROBLEM:  Selling more shares than held returns 500, not 400.
EXPECTED: 400 with {"detail": "Insufficient shares"} per TEAM.md §2.1.
EVIDENCE: curl -X POST .../api/portfolio/trade -d '{"ticker":"AAPL","quantity":999,"side":"sell"}'
          -> 500 Internal Server Error
```

Evidence means a command and its real output, a failing test, or a file and line.
A claim with no evidence is not a bug report.

---

## 5. Environment constraints (read this before you try to run anything)

This session runs inside a sandbox. As of the start of this run:

- **The network is blocked.** `registry.npmjs.org` and `files.pythonhosted.org` are not
  on the allowlist, so `npm install`, `uv sync` and `playwright install` all fail with
  `tunnel error: unsuccessful`.
- **The Docker socket is blocked** (`permission denied ... docker.sock`), so no image
  build and no container run.
- `backend/.venv` exists but is **empty**; `frontend/node_modules` and
  `test/node_modules` do not exist.
- `uv` needs `UV_CACHE_DIR="$TMPDIR/uv-cache"` — the default cache path is not writable.

Consequences:

- Try the command anyway once, so the failure is evidence rather than assumption.
- If it fails for the reasons above, **do not fake the result**. Write the code and the
  tests, state clearly in your report which commands you could not run, and give the
  exact command the user should run.
- Verification you *can* do without the network: read the code, trace the call paths by
  hand, check the contracts in §2 line up on both sides, and check imports resolve
  against what the code actually defines.

---

## 6. House rules

- Match the existing style of the file you are editing.
- Dark theme colors are fixed by `PLAN.md` §2: accent `#ecad0a`, blue `#209dd7`,
  purple `#753991` (submit buttons), background around `#0d1117`.
- No secrets in committed files. `.env` is gitignored; `.env.example` carries the keys
  with empty values.
- Do not commit. The orchestrator handles git.
- Keep changes scoped. You are completing a nearly-finished project, not rewriting it.
