"""FastAPI application for FinAlly."""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

from app.db import get_positions, get_watchlist, init_db
from app.market import PriceCache, create_market_data_source, create_stream_router
from app.routes import chat, portfolio, watchlist
from app.routes.portfolio import record_snapshot

logger = logging.getLogger(__name__)

SNAPSHOT_INTERVAL_SECONDS = 30

# Module-level PriceCache — shared between the SSE router and every route.
price_cache = PriceCache()


async def _snapshot_loop(cache: PriceCache, interval: float = SNAPSHOT_INTERVAL_SECONDS) -> None:
    """Background task: record a portfolio snapshot every 30 seconds."""
    while True:
        await asyncio.sleep(interval)
        try:
            await record_snapshot(cache)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Error recording portfolio snapshot")


async def _tickers_to_stream() -> list[str]:
    """Watchlist tickers plus any ticker we hold, de-duplicated, order kept.

    Held tickers are included so a position stays correctly valued even if its
    ticker is not (or no longer) on the watchlist.
    """
    watched = [entry["ticker"] for entry in await get_watchlist()]
    held = [pos["ticker"] for pos in await get_positions()]
    return list(dict.fromkeys([*watched, *held]))


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown lifecycle."""
    # Lazy DB init: creates the file, schema and seed data if missing.
    await init_db()

    source = create_market_data_source(price_cache)
    app.state.price_cache = price_cache
    app.state.market_source = source

    tickers = await _tickers_to_stream()
    await source.start(tickers)
    logger.info("Market data source started with %d tickers", len(tickers))

    snapshot_task = asyncio.create_task(_snapshot_loop(price_cache), name="portfolio-snapshots")

    # One snapshot at startup so the P&L chart has a starting point.
    try:
        await record_snapshot(price_cache)
    except Exception:
        logger.exception("Error recording initial portfolio snapshot")

    try:
        yield
    finally:
        snapshot_task.cancel()
        try:
            await snapshot_task
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("Snapshot task failed during shutdown")

        await source.stop()
        app.state.market_source = None
        logger.info("Market data source stopped")


app = FastAPI(title="FinAlly", lifespan=lifespan)

# Available before the lifespan runs, so routes never see a missing cache.
app.state.price_cache = price_cache
app.state.market_source = None

# API routes — registered before the static mount so /api/* always wins.
app.include_router(portfolio.router)
app.include_router(watchlist.router)
app.include_router(chat.router)
app.include_router(create_stream_router(price_cache))


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.api_route(
    "/api/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False,
)
async def api_not_found(path: str):
    """Unknown /api/* paths get a JSON 404 instead of the SPA's index.html."""
    raise HTTPException(status_code=404, detail=f"No such API endpoint: /api/{path}")


class SpaStaticFiles(StaticFiles):
    """Static files with a single-page-app fallback.

    A hard refresh on a client-side route (e.g. /anything) has no matching
    exported file; serve index.html instead of 404.
    """

    async def get_response(self, path: str, scope: Scope):
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            # Nothing matched at all.
            if exc.status_code != 404 or path == "index.html":
                raise
        else:
            # StaticFiles serves the export's own 404.html with status 404;
            # for a client-side route we want the app, not the 404 page.
            if response.status_code != 404 or path == "index.html":
                return response
        return await super().get_response("index.html", scope)


# Static files (the Next.js export) — mounted last.
_static_dir = Path(__file__).parent.parent / "static"
if _static_dir.is_dir():
    app.mount("/", SpaStaticFiles(directory=str(_static_dir), html=True), name="static")
else:  # pragma: no cover - dev runs without a frontend build
    logger.warning("No static directory at %s; serving API only", _static_dir)
