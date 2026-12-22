"""Chat API endpoint."""

import json
import logging

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.db import get_chat_history, insert_chat_message
from app.llm import chat_with_llm

from .common import get_market_source, get_price_cache
from .watchlist import start_streaming, stop_streaming

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatRequest(BaseModel):
    message: str


def _collect_errors(result: dict) -> list[str]:
    """Flatten per-action errors into one errors[] list, in order, no repeats.

    The LLM service already collects these; re-deriving them from the action
    results keeps the contract satisfied if that ever changes.
    """
    candidates = [str(err) for err in result.get("errors", []) or []]
    for action in [*result.get("trades", []), *result.get("watchlist_changes", [])]:
        if isinstance(action, dict) and action.get("error"):
            candidates.append(str(action["error"]))
    return list(dict.fromkeys(candidates))


async def _sync_market_source(request: Request, watchlist_changes: list) -> None:
    """Mirror watchlist changes made by the LLM into the live data source.

    The LLM service writes to the watchlist table directly, so without this a
    ticker added through chat would never start streaming. Both calls are
    idempotent, so doing it here is safe even if the service also does it.
    """
    source = get_market_source(request)
    if source is None:
        return
    for change in watchlist_changes:
        if not isinstance(change, dict) or change.get("error"):
            continue
        ticker = str(change.get("ticker", "")).upper()
        action = str(change.get("action", "")).lower()
        if not ticker:
            continue
        try:
            if action == "add":
                await start_streaming(ticker, source)
            elif action == "remove":
                await stop_streaming(ticker, source, get_price_cache(request))
        except Exception:
            logger.exception("Failed to sync %s %s with the market data source", action, ticker)


@router.post("")
async def chat(body: ChatRequest, request: Request):
    """Send a message to the AI assistant; any actions it returns are executed."""
    price_cache = get_price_cache(request)

    # Store the user message first so it survives an LLM failure.
    await insert_chat_message(role="user", content=body.message)

    result = await chat_with_llm(body.message, price_cache)

    trades = result.get("trades", []) or []
    watchlist_changes = result.get("watchlist_changes", []) or []
    await _sync_market_source(request, watchlist_changes)

    actions = None
    if trades or watchlist_changes:
        actions = json.dumps({"trades": trades, "watchlist_changes": watchlist_changes})

    message = result.get("message", "")
    await insert_chat_message(role="assistant", content=message, actions=actions)

    return {
        "message": message,
        "trades": trades,
        "watchlist_changes": watchlist_changes,
        "errors": _collect_errors(result),
    }


@router.get("/history")
async def chat_history():
    """Recent chat messages, oldest first."""
    return {"messages": await get_chat_history()}
