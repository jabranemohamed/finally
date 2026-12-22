"""Shared helpers for API routes.

Nothing here touches SQL — routes call repository functions in ``app.db``.
"""

import re

from fastapi import Request

from app.market import PriceCache

# A ticker is 1-10 chars: starts with a letter, then letters/digits/dot/dash.
_TICKER_RE = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


def normalize_ticker(raw: str) -> str:
    """Uppercase and validate a ticker symbol.

    Raises ValueError for anything that is not a plausible symbol so that
    callers can map it to a 400 (routes) or an inline error (chat).
    """
    ticker = (raw or "").strip().upper()
    if not _TICKER_RE.match(ticker):
        raise ValueError(f"Invalid ticker: {raw!r}")
    return ticker


def get_price_cache(request: Request) -> PriceCache:
    """The app-wide PriceCache.

    Set at import time in ``app.main`` and again by the lifespan, so this is
    present even when the app is mounted in a test without running lifespan.
    """
    cache = getattr(request.app.state, "price_cache", None)
    if cache is None:  # pragma: no cover - defensive
        raise RuntimeError("price_cache is not configured on app.state")
    return cache


def get_market_source(request: Request):
    """The live market data source, or None if the lifespan has not started one.

    Returning None (rather than raising) keeps watchlist edits working in
    tests and before startup completes; streaming simply is not affected.
    """
    return getattr(request.app.state, "market_source", None)
