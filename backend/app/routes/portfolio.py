"""Portfolio API endpoints.

Also exposes the single trade-execution path (``execute_trade_order``) and the
single valuation path (``build_portfolio``) so that every caller — the REST
route and the LLM chat service — shares identical validation and math.
"""

import math

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.db import (
    InvalidTradeError,
    TradeError,
    apply_trade,
    get_cash_balance,
    get_portfolio_history,
    get_positions,
    insert_snapshot,
)
from app.market import PriceCache

from .common import get_price_cache, normalize_ticker

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])

# Re-exported so callers have one name for "this trade was rejected":
# app.db.TradeError is the base of InvalidTradeError, InsufficientCashError
# and InsufficientSharesError.
__all__ = ["TradeError", "build_portfolio", "execute_trade_order", "record_snapshot", "router"]


class TradeRequest(BaseModel):
    ticker: str
    side: str  # "buy" or "sell"
    quantity: float


async def build_portfolio(cache: PriceCache) -> dict:
    """Value the portfolio against the price cache.

    total_value = cash + sum(quantity * current price)
    unrealized P&L per position = quantity * (current price - avg cost)

    A position whose ticker has no cached price falls back to its average
    cost, so an unpriced ticker shows zero P&L instead of breaking the page.
    """
    positions = await get_positions()
    cash = await get_cash_balance()

    enriched = []
    total_market_value = 0.0
    total_unrealized_pnl = 0.0

    for pos in positions:
        cached = cache.get_price(pos["ticker"])
        current_price = pos["avg_cost"] if cached is None else cached
        market_value = current_price * pos["quantity"]
        cost_basis = pos["avg_cost"] * pos["quantity"]
        unrealized_pnl = market_value - cost_basis
        pnl_percent = (unrealized_pnl / cost_basis * 100) if cost_basis else 0.0

        enriched.append({
            "ticker": pos["ticker"],
            "quantity": pos["quantity"],
            "avg_cost": round(pos["avg_cost"], 4),
            "current_price": round(current_price, 2),
            "market_value": round(market_value, 2),
            "unrealized_pnl": round(unrealized_pnl, 2),
            "pnl_percent": round(pnl_percent, 2),
        })

        total_market_value += market_value
        total_unrealized_pnl += unrealized_pnl

    cash = round(cash, 2)
    return {
        "positions": enriched,
        "cash_balance": cash,
        "total_market_value": round(total_market_value, 2),
        "total_value": round(cash + total_market_value, 2),
        "total_unrealized_pnl": round(total_unrealized_pnl, 2),
    }


async def record_snapshot(cache: PriceCache) -> float:
    """Persist the current total portfolio value. Returns that value."""
    portfolio = await build_portfolio(cache)
    await insert_snapshot(portfolio["total_value"])
    return portfolio["total_value"]


async def execute_trade_order(
    ticker: str, side: str, quantity: float, cache: PriceCache
) -> dict:
    """Execute a market order at the cache's current price. No fees.

    Input validation and the price lookup happen here; the ledger write
    (cash + position + trade row) is handed to ``app.db.apply_trade``, which
    does it in one transaction. A snapshot is written straight afterwards.

    Returns the trade record. Raises TradeError on any validation failure —
    callers map that to HTTP 400. Nothing is written when it raises.
    """
    try:
        ticker = normalize_ticker(ticker)
    except ValueError as exc:
        raise InvalidTradeError(str(exc)) from exc

    side = (side or "").strip().lower()
    if side not in ("buy", "sell"):
        raise InvalidTradeError("side must be 'buy' or 'sell'")

    if isinstance(quantity, bool) or not isinstance(quantity, (int, float)):
        raise InvalidTradeError("quantity must be positive")
    if not math.isfinite(quantity) or quantity <= 0:
        raise InvalidTradeError("quantity must be positive")

    current_price = cache.get_price(ticker)
    if current_price is None:
        raise InvalidTradeError(f"No price available for {ticker}")

    result = await apply_trade(ticker, side, float(quantity), current_price)

    # A snapshot immediately after every trade keeps the P&L chart honest.
    await record_snapshot(cache)

    return result["trade"]


@router.get("")
async def get_portfolio(request: Request):
    """Current positions, cash balance, total value, unrealized P&L."""
    return await build_portfolio(get_price_cache(request))


@router.post("/trade")
async def execute_trade(trade: TradeRequest, request: Request):
    """Execute a market order and return it alongside the updated portfolio."""
    cache = get_price_cache(request)

    try:
        trade_record = await execute_trade_order(
            trade.ticker, trade.side, trade.quantity, cache
        )
    except TradeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    portfolio = await build_portfolio(cache)
    return {"trade": trade_record, **portfolio}


@router.get("/history")
async def portfolio_history():
    """Portfolio value snapshots over time (for the P&L chart)."""
    snapshots = await get_portfolio_history()
    return {"snapshots": snapshots}
