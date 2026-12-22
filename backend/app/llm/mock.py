"""Deterministic mock LLM responses for LLM_MOCK=true.

No network call, no API key, same input -> same output every time. The E2E
suite (test/e2e/chat.spec.ts) depends on the exact phrases produced here:

  * a greeting contains "trading assistant"
  * a portfolio question contains "portfolio is worth" or "in cash"

Rules are evaluated in a fixed order and every one of them is total: an input
that half-matches a pattern falls through to the next rule rather than raising.
"""

import re

from .models import LlmResponse, TradeAction, WatchlistChange

# Words that look like a ticker to a regex but never are one.
_NOT_A_TICKER = frozenset(
    {
        "A", "AN", "ALL", "AND", "ANY", "ARE", "AT", "BACK", "BUY", "CAN", "DO",
        "FOR", "FROM", "GET", "HOW", "IN", "INTO", "IS", "IT", "ITS", "LIST",
        "ME", "MORE", "MY", "NEW", "NOW", "OF", "ON", "ONE", "OR", "OUT",
        "OVER", "SELL", "SHARE", "SOME", "THAT", "THE", "THEM", "THIS", "TO",
        "TWO", "UP", "US", "WHAT", "WITH", "YOU",
    }
)

_QUANTITY = r"(\d+(?:\.\d+)?)"
_TICKER = r"([A-Za-z]{1,5})"

_BUY_RE = re.compile(rf"\bbuy\s+{_QUANTITY}\s+(?:shares?\s+(?:of\s+)?)?{_TICKER}\b", re.IGNORECASE)
_SELL_RE = re.compile(rf"\bsell\s+{_QUANTITY}\s+(?:shares?\s+(?:of\s+)?)?{_TICKER}\b", re.IGNORECASE)
_ADD_RE = re.compile(
    rf"\b(?:watch|add)\s+(?:the\s+)?{_TICKER}\b(?:\s+(?:to|on))?", re.IGNORECASE
)
_REMOVE_RE = re.compile(
    rf"\b(?:unwatch|remove|drop|delete)\s+(?:the\s+)?{_TICKER}\b", re.IGNORECASE
)

_PORTFOLIO_KEYWORDS = ("portfolio", "positions", "holdings", "analysis", "analyze", "p&l", "pnl")
_WATCHLIST_KEYWORDS = ("watchlist", "watch list")

_GREETING = (
    "I'm FinAlly, your AI trading assistant. I can analyze your portfolio, "
    "execute trades, and manage your watchlist. How can I help?"
)


def _ticker_from(match: re.Match | None) -> str | None:
    """Return a plausible ticker from a regex match, or None."""
    if match is None:
        return None
    ticker = match.group(1).upper()
    return None if ticker in _NOT_A_TICKER else ticker


def _ticker_from_quantity_match(match: re.Match | None) -> str | None:
    """Ticker from a ``<verb> <qty> <ticker>`` match (group 2), or None."""
    if match is None:
        return None
    ticker = match.group(2).upper()
    return None if ticker in _NOT_A_TICKER else ticker


def _format_quantity(quantity: float) -> str:
    return str(int(quantity)) if quantity == int(quantity) else f"{quantity:g}"


def _shares(quantity: float) -> str:
    """e.g. "1 share", "2.5 shares"."""
    return f"{_format_quantity(quantity)} share" + ("" if quantity == 1 else "s")


def _mentions_watchlist(msg: str) -> bool:
    return any(keyword in msg for keyword in _WATCHLIST_KEYWORDS)


def mock_chat(user_message: str, context: dict) -> LlmResponse:
    """Return a deterministic response for ``user_message``.

    ``context`` is the same portfolio context dict the real prompt is built
    from; only the portfolio-analysis branch reads it.
    """
    msg = (user_message or "").lower().strip()

    # 1. Buy: "buy 10 AAPL", "buy 5 shares of MSFT", "buy 2.5 TSLA"
    buy = _BUY_RE.search(msg)
    buy_ticker = _ticker_from_quantity_match(buy)
    if buy_ticker:
        quantity = float(buy.group(1))
        return LlmResponse(
            message=f"Executing purchase of {_shares(quantity)} of {buy_ticker}.",
            trades=[TradeAction(ticker=buy_ticker, side="buy", quantity=quantity)],
        )

    # 2. Sell: "sell 3 GOOGL", "sell 1 share of NVDA"
    sell = _SELL_RE.search(msg)
    sell_ticker = _ticker_from_quantity_match(sell)
    if sell_ticker:
        quantity = float(sell.group(1))
        return LlmResponse(
            message=f"Executing sale of {_shares(quantity)} of {sell_ticker}.",
            trades=[TradeAction(ticker=sell_ticker, side="sell", quantity=quantity)],
        )

    # 3. Watchlist removal: "remove TSLA from my watchlist", "unwatch NFLX"
    if _mentions_watchlist(msg) or msg.startswith("unwatch "):
        ticker = _ticker_from(_REMOVE_RE.search(msg))
        if ticker:
            return LlmResponse(
                message=f"Removing {ticker} from your watchlist.",
                watchlist_changes=[WatchlistChange(ticker=ticker, action="remove")],
            )

    # 4. Watchlist addition: "watch PYPL", "add TSLA to my watchlist"
    if _mentions_watchlist(msg) or msg.startswith("watch "):
        ticker = _ticker_from(_ADD_RE.search(msg))
        if ticker:
            return LlmResponse(
                message=f"Adding {ticker} to your watchlist.",
                watchlist_changes=[WatchlistChange(ticker=ticker, action="add")],
            )

    # 5. Portfolio analysis.
    if any(keyword in msg for keyword in _PORTFOLIO_KEYWORDS):
        cash = context.get("cash", 0.0) if context else 0.0
        positions = (context.get("positions") or []) if context else []
        total_value = (context.get("total_value", cash) if context else cash) or cash
        if positions:
            tickers = ", ".join(str(p.get("ticker", "?")) for p in positions)
            return LlmResponse(
                message=(
                    f"Your portfolio is worth ${total_value:,.2f} with "
                    f"${cash:,.2f} in cash. You hold: {tickers}."
                ),
            )
        return LlmResponse(
            message=(
                f"You have ${cash:,.2f} in cash and no open positions. "
                "Consider starting with a diversified set of holdings."
            ),
        )

    # 6. Fallback greeting.
    return LlmResponse(message=_GREETING)
