"""LLM chat service: build context, call OpenRouter/Cerebras, execute actions.

Model access follows the house pattern (the ``cerebras`` skill): LiteLLM ->
OpenRouter -> ``openrouter/openai/gpt-oss-120b`` with Cerebras as the inference
provider, using Structured Outputs rather than parsing freeform text.

Actions the model returns are executed through the *same* code path as a manual
trade (TEAM.md 2.4): ``app.routes.portfolio.execute_trade_order`` is the single
trade-execution path, and valuation goes through ``build_portfolio``. Nothing
here writes SQL or re-implements validation.

One failing action never aborts the reply: each is attempted, its error is
captured, and the rest still run. The caller gets ``errors`` alongside the
message so the user can be told what went wrong.
"""

import asyncio
import logging
import os

# litellm fetches its model-cost map from raw.githubusercontent.com on import.
# We only ever call one known model, so use the copy bundled in the package:
# no network at startup, no delay, and the container starts fine offline.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

from litellm import completion  # noqa: E402

from app.db import get_chat_history, get_watchlist
from app.market import PriceCache

from .mock import mock_chat
from .models import LlmParseError, LlmResponse, parse_llm_response

logger = logging.getLogger(__name__)

MODEL = "openrouter/openai/gpt-oss-120b"
EXTRA_BODY = {"provider": {"order": ["cerebras"]}}

# How much conversation we replay. The chat_messages table grows forever, so
# history is bounded by both turn count and per-message length.
HISTORY_LIMIT = 20
HISTORY_CHAR_LIMIT = 1000

# Guard rails against a model that returns an absurd number of actions.
MAX_TRADES = 20
MAX_WATCHLIST_CHANGES = 20

REQUEST_TIMEOUT_SECONDS = 60

_GENERIC_FAILURE = (
    "I had trouble reaching the model just now, so I could not act on that. "
    "Please try again."
)
_UNPARSEABLE = (
    "I got a malformed response from the model, so I did not act on it. "
    "Please try rephrasing."
)
_NO_API_KEY = (
    "The AI assistant is not configured: OPENROUTER_API_KEY is not set. "
    "Set it in .env and restart, or run with LLM_MOCK=true for mock responses."
)

SYSTEM_PROMPT = """You are FinAlly, an AI trading assistant for a simulated trading workstation.

The portfolio is simulated and funded with fake money, so speak plainly and do not
hedge with disclaimers. You can:
- Analyze portfolio composition, risk concentration, and P&L
- Suggest trades with brief, concrete reasoning
- Execute trades: when the user asks for one, or agrees to one you proposed, put it
  in the "trades" array and it is filled immediately at the current market price
- Manage the watchlist via "watchlist_changes"

Rules:
- All orders are market orders, filled instantly at the current price. No fees.
- Only trade tickers that appear in the portfolio state below; you have no prices
  for anything else and the trade will be rejected.
- Quantity must be a positive number. Side must be exactly "buy" or "sell".
- You can only sell shares that are actually held, and only buy what the cash
  balance covers. Check the numbers below before proposing a size.
- Never invent prices, positions or P&L. Use the values given to you.
- Be concise and data-driven: a few sentences, concrete numbers, no filler.
- Respond only with JSON matching the required schema. "message" is always
  required; omit or leave empty the arrays you are not using."""


async def _build_context(price_cache: PriceCache) -> dict:
    """Portfolio snapshot for the prompt. Prices come only from the PriceCache."""
    from app.routes.portfolio import build_portfolio

    portfolio = await build_portfolio(price_cache)

    watchlist = []
    for entry in await get_watchlist():
        ticker = entry["ticker"]
        price = price_cache.get_price(ticker)
        watchlist.append({
            "ticker": ticker,
            "price": round(price, 2) if price is not None else None,
        })

    return {
        "cash": portfolio["cash_balance"],
        "positions": portfolio["positions"],
        "watchlist": watchlist,
        "total_value": portfolio["total_value"],
        "total_market_value": portfolio["total_market_value"],
        "total_unrealized_pnl": portfolio["total_unrealized_pnl"],
    }


def _format_context(context: dict) -> str:
    """Render the context dict as compact text for the system message."""
    lines = [
        f"Cash: ${context['cash']:,.2f}",
        f"Total portfolio value: ${context['total_value']:,.2f}",
        f"Total unrealized P&L: ${context['total_unrealized_pnl']:+,.2f}",
    ]

    if context["positions"]:
        lines.append("Positions (ticker, qty, avg cost, current price, unrealized P&L):")
        for pos in context["positions"]:
            lines.append(
                f"  {pos['ticker']}: {pos['quantity']:g} @ ${pos['avg_cost']:.2f} avg, "
                f"now ${pos['current_price']:.2f}, "
                f"P&L ${pos['unrealized_pnl']:+,.2f} ({pos['pnl_percent']:+.2f}%)"
            )
    else:
        lines.append("Positions: none.")

    if context["watchlist"]:
        quoted = ", ".join(
            f"{w['ticker']} ${w['price']:.2f}" if w["price"] is not None else f"{w['ticker']} (no price)"
            for w in context["watchlist"]
        )
        lines.append(f"Watchlist: {quoted}")
    else:
        lines.append("Watchlist: empty.")

    return "\n".join(lines)


def _truncate(content: str) -> str:
    if len(content) <= HISTORY_CHAR_LIMIT:
        return content
    return content[:HISTORY_CHAR_LIMIT].rstrip() + "..."


def _trim_history(history: list[dict], user_message: str) -> list[dict]:
    """Bound and clean the replayed conversation.

    The chat route persists the incoming user message *before* calling us, so
    the newest row is usually that same message; replaying it would duplicate
    it in the prompt. Anything that is not a non-empty user/assistant turn is
    dropped, and what survives is bounded by turn count and by length.

    Order matters: the duplicate check compares the *untruncated* content. A
    message longer than HISTORY_CHAR_LIMIT would otherwise never match the one
    coming in, and the model would see it twice - once clipped, once whole.
    Truncation therefore happens last, on the rows that actually survive.
    """
    cleaned: list[dict] = []
    for row in history or []:
        role = row.get("role")
        content = row.get("content")
        if role not in ("user", "assistant") or not isinstance(content, str) or not content.strip():
            continue
        cleaned.append({"role": role, "content": content.strip()})

    if cleaned and cleaned[-1]["role"] == "user" and cleaned[-1]["content"] == user_message.strip():
        cleaned.pop()

    return [
        {"role": row["role"], "content": _truncate(row["content"])}
        for row in cleaned[-HISTORY_LIMIT:]
    ]


def _build_messages(context: dict, history: list[dict], user_message: str) -> list[dict]:
    """Construct the messages list for the LLM call."""
    messages = [
        {
            "role": "system",
            "content": f"{SYSTEM_PROMPT}\n\nCurrent portfolio state:\n{_format_context(context)}",
        }
    ]
    messages.extend(_trim_history(history, user_message))
    messages.append({"role": "user", "content": user_message})
    return messages


async def _execute_trades(trades: list, price_cache: PriceCache) -> list[dict]:
    """Run each trade through the manual-trade path, collecting results."""
    from app.routes.portfolio import TradeError, execute_trade_order

    results: list[dict] = []
    for trade in trades[:MAX_TRADES]:
        ticker = (trade.ticker or "").strip().upper()
        side = (trade.side or "").strip().lower()
        attempt = {"ticker": ticker, "side": side, "quantity": trade.quantity}
        try:
            record = await execute_trade_order(ticker, side, trade.quantity, price_cache)
        except TradeError as exc:
            results.append({**attempt, "error": str(exc)})
        except Exception as exc:  # never let one bad trade take down the reply
            logger.exception("Unexpected error executing %s %s", side, ticker)
            results.append({**attempt, "error": f"Could not execute trade: {exc}"})
        else:
            results.append({
                "ticker": record["ticker"],
                "side": record["side"],
                "quantity": record["quantity"],
                "price": record["price"],
                "executed_at": record["executed_at"],
                "status": "executed",
            })

    for trade in trades[MAX_TRADES:]:
        results.append({
            "ticker": (trade.ticker or "").strip().upper(),
            "side": (trade.side or "").strip().lower(),
            "quantity": trade.quantity,
            "error": f"Skipped: more than {MAX_TRADES} trades in one response.",
        })

    return results


async def _apply_watchlist_changes(changes: list) -> list[dict]:
    """Apply watchlist edits. The chat route mirrors these into the data source."""
    from app.db import add_to_watchlist, remove_from_watchlist
    from app.routes.common import normalize_ticker

    results: list[dict] = []
    for change in changes[:MAX_WATCHLIST_CHANGES]:
        action = (change.action or "").strip().lower()
        try:
            ticker = normalize_ticker(change.ticker)
        except ValueError as exc:
            results.append({
                "ticker": (change.ticker or "").strip().upper(),
                "action": action,
                "error": str(exc),
            })
            continue

        attempt = {"ticker": ticker, "action": action}
        if action == "add":
            existing = {entry["ticker"] for entry in await get_watchlist()}
            if ticker in existing:
                results.append({**attempt, "error": f"{ticker} is already in the watchlist"})
                continue
            try:
                await add_to_watchlist(ticker)
            except Exception as exc:
                logger.exception("Failed to add %s to the watchlist", ticker)
                results.append({**attempt, "error": f"Could not add {ticker}: {exc}"})
            else:
                results.append({**attempt, "status": "done"})
        elif action == "remove":
            try:
                removed = await remove_from_watchlist(ticker)
            except Exception as exc:
                logger.exception("Failed to remove %s from the watchlist", ticker)
                results.append({**attempt, "error": f"Could not remove {ticker}: {exc}"})
            else:
                results.append(
                    {**attempt, "status": "done"}
                    if removed
                    else {**attempt, "error": f"{ticker} is not in the watchlist"}
                )
        else:
            results.append({**attempt, "error": "action must be 'add' or 'remove'"})

    for change in changes[MAX_WATCHLIST_CHANGES:]:
        results.append({
            "ticker": (change.ticker or "").strip().upper(),
            "action": (change.action or "").strip().lower(),
            "error": f"Skipped: more than {MAX_WATCHLIST_CHANGES} watchlist changes in one response.",
        })

    return results


async def _execute_actions(llm_response: LlmResponse, price_cache: PriceCache) -> dict:
    """Execute every trade and watchlist change, collecting per-action results."""
    return {
        "trades": await _execute_trades(llm_response.trades, price_cache),
        "watchlist_changes": await _apply_watchlist_changes(llm_response.watchlist_changes),
    }


def _summarize_actions(trades: list[dict], changes: list[dict]) -> str:
    """A reply to fall back on when the model gave us no message text."""
    done = []
    for trade in trades:
        if trade.get("status") == "executed":
            done.append(
                f"{trade['side']} {trade['quantity']:g} {trade['ticker']} "
                f"at ${trade['price']:.2f}"
            )
    for change in changes:
        if change.get("status") == "done":
            done.append(f"{change['action']} {change['ticker']} on the watchlist")
    if done:
        return "Done: " + "; ".join(done) + "."
    return "I could not produce a reply for that. Please try rephrasing."


def _collect_errors(trades: list[dict], changes: list[dict], warnings: list[str]) -> list[str]:
    errors = list(warnings)
    errors.extend(str(item["error"]) for item in trades if item.get("error"))
    errors.extend(str(item["error"]) for item in changes if item.get("error"))
    return errors


def _reply(message: str, trades=None, changes=None, errors=None) -> dict:
    return {
        "message": message,
        "trades": trades or [],
        "watchlist_changes": changes or [],
        "errors": errors or [],
    }


def _mock_enabled() -> bool:
    return os.environ.get("LLM_MOCK", "").strip().lower() in ("1", "true", "yes", "on")


async def _call_model(messages: list[dict]) -> str:
    """Call the model via LiteLLM/OpenRouter with Cerebras as the provider.

    ``completion`` is synchronous, so it runs in a worker thread: blocking the
    event loop here would stall the SSE price stream for every client.
    """
    response = await asyncio.to_thread(
        completion,
        model=MODEL,
        messages=messages,
        response_format=LlmResponse,
        reasoning_effort="low",
        extra_body=EXTRA_BODY,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    return response.choices[0].message.content


async def chat_with_llm(user_message: str, price_cache: PriceCache) -> dict:
    """Handle one chat turn.

    Returns ``{message, trades, watchlist_changes, errors}``. Never raises for
    bad model output, a failed action or a failed API call -- every failure
    degrades to a reply plus an entry in ``errors``.
    """
    user_message = (user_message or "").strip()
    if not user_message:
        return _reply("Ask me anything about your portfolio, or tell me what to trade.")

    context = await _build_context(price_cache)
    warnings: list[str] = []

    if _mock_enabled():
        # Deterministic, offline: no API key, no network call.
        llm_response = mock_chat(user_message, context)
    elif not os.environ.get("OPENROUTER_API_KEY", "").strip():
        logger.warning("OPENROUTER_API_KEY is not set and LLM_MOCK is off")
        return _reply(_NO_API_KEY, errors=["OPENROUTER_API_KEY is not set"])
    else:
        history = await get_chat_history(limit=HISTORY_LIMIT + 2)
        messages = _build_messages(context, history, user_message)
        try:
            content = await _call_model(messages)
        except Exception as exc:
            logger.exception("LLM call failed")
            return _reply(_GENERIC_FAILURE, errors=[f"LLM request failed: {exc}"])

        try:
            llm_response, warnings = parse_llm_response(content)
        except LlmParseError as exc:
            logger.warning("Could not parse model output: %s", exc)
            return _reply(_UNPARSEABLE, errors=[f"Malformed model response: {exc}"])
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("Unexpected error parsing model output")
            return _reply(_UNPARSEABLE, errors=[f"Malformed model response: {exc}"])

    results = await _execute_actions(llm_response, price_cache)
    trades = results["trades"]
    changes = results["watchlist_changes"]

    message = llm_response.message.strip() or _summarize_actions(trades, changes)
    return _reply(message, trades, changes, _collect_errors(trades, changes, warnings))
