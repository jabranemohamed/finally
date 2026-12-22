"""Watchlist API endpoints."""

import logging
import sqlite3

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.db import add_to_watchlist, get_position, get_watchlist, remove_from_watchlist
from app.market import PriceCache

from .common import get_market_source, get_price_cache, normalize_ticker

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])


class AddTickerRequest(BaseModel):
    ticker: str


def _item(ticker: str, cache: PriceCache, added_at: str | None = None) -> dict:
    """Watchlist row enriched with the latest cached price."""
    update = cache.get(ticker)
    item = {
        "ticker": ticker,
        "price": update.price if update else None,
        "previous_price": update.previous_price if update else None,
        "change": update.change if update else None,
        "change_percent": update.change_percent if update else None,
        "direction": update.direction if update else None,
    }
    if added_at is not None:
        item["added_at"] = added_at
    return item


async def start_streaming(ticker: str, source) -> None:
    """Start streaming a ticker. No-op when no live source is attached."""
    if source is not None:
        await source.add_ticker(ticker)


async def stop_streaming(ticker: str, source, cache: PriceCache) -> None:
    """Stop streaming a ticker — unless we still hold a position in it.

    Keeping a held ticker live means the position stays correctly valued even
    once the ticker leaves the watchlist.
    """
    if await get_position(ticker):
        return
    if source is not None:
        await source.remove_ticker(ticker)
    cache.remove(ticker)


@router.get("")
async def list_watchlist(request: Request):
    """Current watchlist tickers with latest prices from the PriceCache."""
    cache = get_price_cache(request)
    items = [_item(entry["ticker"], cache, entry.get("added_at")) for entry in await get_watchlist()]
    return {"items": items}


@router.post("")
async def add_ticker(body: AddTickerRequest, request: Request):
    """Add a ticker to the watchlist and start streaming it."""
    try:
        ticker = normalize_ticker(body.ticker)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    cache = get_price_cache(request)
    source = get_market_source(request)

    existing = {entry["ticker"] for entry in await get_watchlist()}
    if ticker in existing:
        raise HTTPException(status_code=409, detail=f"{ticker} already in watchlist")

    try:
        entry = await add_to_watchlist(ticker)
    except sqlite3.IntegrityError as exc:
        # UNIQUE(user_id, ticker): lost a race with another add. Anything else
        # (locked db, disk error) is a real 500 and must not read as a 409.
        logger.warning("Lost a race adding %s to the watchlist: %s", ticker, exc)
        raise HTTPException(status_code=409, detail=f"{ticker} already in watchlist") from exc

    # Start it streaming; the source seeds a price into the cache immediately.
    await start_streaming(ticker, source)

    return _item(ticker, cache, entry["added_at"])


@router.delete("/{ticker}")
async def remove_ticker(ticker: str, request: Request):
    """Remove a ticker from the watchlist and stop streaming it."""
    try:
        ticker = normalize_ticker(ticker)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    source = get_market_source(request)
    cache = get_price_cache(request)

    removed = await remove_from_watchlist(ticker)
    if not removed:
        raise HTTPException(status_code=404, detail=f"{ticker} not in watchlist")

    await stop_streaming(ticker, source, cache)

    return {"ticker": ticker, "removed": True, "status": "ok"}
