"""Pydantic models and tolerant parsing for the LLM structured output.

The wire schema is fixed by TEAM.md 2.4:

    {"message": "...", "trades": [...], "watchlist_changes": [...]}

``LlmResponse`` is handed to LiteLLM as ``response_format`` so the provider
constrains generation to this shape. ``parse_llm_response`` is the defensive
second line: models still return fenced code blocks, prose around the JSON, a
single object where a list was asked for, or numbers as strings. Nothing in
here raises for *semantically* bad values (negative quantity, a side that is
neither buy nor sell) -- those are kept so the execution layer can report them
back to the user as per-trade errors instead of silently dropping them.
"""

import json
import math
import re
from typing import Any

from pydantic import BaseModel, Field

MAX_MESSAGE_CHARS = 4000


class TradeAction(BaseModel):
    ticker: str = Field(description="Ticker symbol in upper case, e.g. AAPL")
    side: str = Field(description='Either "buy" or "sell"')
    quantity: float = Field(description="Number of shares to trade; must be greater than zero")


class WatchlistChange(BaseModel):
    ticker: str = Field(description="Ticker symbol in upper case, e.g. PYPL")
    action: str = Field(description='Either "add" or "remove"')


class LlmResponse(BaseModel):
    message: str = Field(description="The conversational reply shown to the user")
    trades: list[TradeAction] = Field(
        default_factory=list,
        description="Trades to execute immediately; empty list when no trade is requested",
    )
    watchlist_changes: list[WatchlistChange] = Field(
        default_factory=list,
        description="Watchlist edits to apply; empty list when none are requested",
    )


class LlmParseError(ValueError):
    """Raised when model output cannot be salvaged into an LlmResponse."""


_FENCE_RE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)


def _strip_fences(text: str) -> str:
    match = _FENCE_RE.search(text)
    return match.group(1).strip() if match else text


def _first_json_object(text: str) -> str | None:
    """Return the first balanced ``{...}`` span, ignoring braces inside strings."""
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None


def _load_json(text: str) -> Any:
    """Parse ``text`` as JSON, tolerating code fences and surrounding prose."""
    for candidate in (text, _strip_fences(text)):
        candidate = candidate.strip()
        if not candidate:
            continue
        try:
            return json.loads(candidate)
        except ValueError:
            pass
    # Fall back to scanning for a brace-balanced object. The fenced text is
    # tried first (fences usually hold the real payload) and then the original,
    # so an empty or stray fence cannot hide JSON that sits outside it.
    error: ValueError | None = None
    for candidate in (_strip_fences(text), text):
        span = _first_json_object(candidate)
        if span is None:
            continue
        try:
            return json.loads(span)
        except ValueError as exc:
            error = exc
    if error is not None:
        raise LlmParseError(f"model output was not valid JSON: {error}") from error
    if "{" in text:
        raise LlmParseError("model output looks like truncated or invalid JSON")
    raise LlmParseError("model output contained no JSON object")


def _as_number(value: Any) -> float | None:
    """Coerce a quantity to a finite float, or return None if impossible."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        cleaned = value.strip().replace(",", "").replace("$", "")
        if not cleaned:
            return None
        try:
            number = float(cleaned)
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def _as_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _as_list(value: Any) -> list[Any] | None:
    """Normalise a field that should be a list. None/missing means empty."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        # Models occasionally emit a single object where a list was requested.
        return [value]
    return None


def _coerce_trades(raw: Any, warnings: list[str]) -> list[TradeAction]:
    items = _as_list(raw)
    if items is None:
        warnings.append("Ignored 'trades': expected a list.")
        return []

    trades: list[TradeAction] = []
    for item in items:
        if not isinstance(item, dict):
            warnings.append("Ignored a trade entry that was not an object.")
            continue
        ticker = _as_text(item.get("ticker") or item.get("symbol")).upper()
        side = _as_text(item.get("side") or item.get("action")).lower()
        quantity = _as_number(item.get("quantity", item.get("shares")))
        if not ticker:
            warnings.append("Ignored a trade entry with no ticker.")
            continue
        if quantity is None:
            warnings.append(f"Ignored a trade for {ticker}: quantity was not a number.")
            continue
        # Semantically invalid values are kept on purpose; the execution layer
        # validates them and reports a per-trade error.
        trades.append(TradeAction(ticker=ticker, side=side, quantity=quantity))
    return trades


def _coerce_watchlist_changes(raw: Any, warnings: list[str]) -> list[WatchlistChange]:
    items = _as_list(raw)
    if items is None:
        warnings.append("Ignored 'watchlist_changes': expected a list.")
        return []

    changes: list[WatchlistChange] = []
    for item in items:
        if not isinstance(item, dict):
            warnings.append("Ignored a watchlist entry that was not an object.")
            continue
        ticker = _as_text(item.get("ticker") or item.get("symbol")).upper()
        action = _as_text(item.get("action")).lower()
        if not ticker:
            warnings.append("Ignored a watchlist entry with no ticker.")
            continue
        changes.append(WatchlistChange(ticker=ticker, action=action))
    return changes


def parse_llm_response(raw: Any) -> tuple[LlmResponse, list[str]]:
    """Parse raw model output into an ``LlmResponse`` plus a list of warnings.

    Raises ``LlmParseError`` only when the output is unusable (no JSON object at
    all, or a JSON value that is not an object). A missing or blank ``message``
    is reported as a warning and left empty for the caller to fill in.
    """
    if raw is None:
        raise LlmParseError("model returned no content")
    text = raw if isinstance(raw, str) else str(raw)
    if not text.strip():
        raise LlmParseError("model returned empty content")

    data = _load_json(text)
    if not isinstance(data, dict):
        raise LlmParseError(f"model returned {type(data).__name__}, expected a JSON object")

    warnings: list[str] = []
    message = _as_text(data.get("message"))
    if not message:
        # Some models put the prose under a different key before giving up.
        message = _as_text(data.get("content") or data.get("reply") or data.get("text"))
    if not message:
        warnings.append("The model's reply had no message text.")
    elif len(message) > MAX_MESSAGE_CHARS:
        message = message[:MAX_MESSAGE_CHARS].rstrip() + "..."

    return (
        LlmResponse(
            message=message,
            trades=_coerce_trades(data.get("trades"), warnings),
            watchlist_changes=_coerce_watchlist_changes(data.get("watchlist_changes"), warnings),
        ),
        warnings,
    )
