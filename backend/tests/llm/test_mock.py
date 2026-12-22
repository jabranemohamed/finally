"""Tests for the deterministic mock used when LLM_MOCK=true.

The E2E suite runs entirely against this, so the phrases asserted in
test/e2e/chat.spec.ts are pinned here too.
"""

import pytest

from app.llm.mock import mock_chat

CTX_EMPTY = {"cash": 10000.0, "positions": [], "total_value": 10000.0}
CTX_HELD = {
    "cash": 5000.0,
    "positions": [{"ticker": "AAPL"}, {"ticker": "MSFT"}],
    "total_value": 8000.0,
}


class TestTrades:
    @pytest.mark.parametrize(
        ("text", "side", "ticker", "quantity"),
        [
            ("buy 10 AAPL", "buy", "AAPL", 10),
            ("buy 5 shares of MSFT", "buy", "MSFT", 5),
            ("Buy 2.5 TSLA please", "buy", "TSLA", 2.5),
            ("BUY 1 NVDA", "buy", "NVDA", 1),
            ("sell 3 GOOGL", "sell", "GOOGL", 3),
            ("sell 1 share of NVDA", "sell", "NVDA", 1),
            ("please sell 50 AAPL now", "sell", "AAPL", 50),
        ],
    )
    def test_recognised_orders(self, text, side, ticker, quantity):
        result = mock_chat(text, CTX_EMPTY)
        assert len(result.trades) == 1
        trade = result.trades[0]
        assert (trade.side, trade.ticker, trade.quantity) == (side, ticker, quantity)
        assert result.watchlist_changes == []

    def test_quantity_is_rendered_without_a_trailing_zero(self):
        assert "10 shares" in mock_chat("buy 10 AAPL", CTX_EMPTY).message
        assert "1 share " in mock_chat("sell 1 NVDA", CTX_EMPTY).message

    @pytest.mark.parametrize("text", ["buy 10 shares", "buy AAPL", "sell everything"])
    def test_incomplete_orders_do_not_trade(self, text):
        assert mock_chat(text, CTX_EMPTY).trades == []


class TestWatchlist:
    @pytest.mark.parametrize(
        ("text", "ticker"),
        [
            ("watch PYPL", "PYPL"),
            ("add TSLA to my watchlist", "TSLA"),
            ("add PYPL to watchlist", "PYPL"),
            ("Add the COIN to my watch list", "COIN"),
        ],
    )
    def test_add(self, text, ticker):
        result = mock_chat(text, CTX_EMPTY)
        assert len(result.watchlist_changes) == 1
        assert result.watchlist_changes[0].ticker == ticker
        assert result.watchlist_changes[0].action == "add"
        assert result.trades == []

    @pytest.mark.parametrize(
        ("text", "ticker"),
        [
            ("remove AAPL from my watchlist", "AAPL"),
            ("unwatch NFLX", "NFLX"),
            ("drop META from the watchlist", "META"),
        ],
    )
    def test_remove(self, text, ticker):
        result = mock_chat(text, CTX_EMPTY)
        assert len(result.watchlist_changes) == 1
        assert result.watchlist_changes[0].ticker == ticker
        assert result.watchlist_changes[0].action == "remove"

    @pytest.mark.parametrize(
        "text",
        [
            "what should I add to my watchlist?",
            "remove it from the watchlist",
            "show me the watchlist",
        ],
    )
    def test_no_ticker_means_no_change(self, text):
        """A stopword must never be mistaken for a ticker."""
        assert mock_chat(text, CTX_EMPTY).watchlist_changes == []


class TestPortfolioAnalysis:
    def test_no_positions(self):
        message = mock_chat("show my portfolio", CTX_EMPTY).message
        assert "10,000.00" in message
        assert "in cash" in message

    def test_with_positions(self):
        message = mock_chat("analyze my portfolio", CTX_HELD).message
        assert "8,000.00" in message
        assert "AAPL" in message and "MSFT" in message
        assert "portfolio is worth" in message

    @pytest.mark.parametrize(
        "text", ["my positions", "current holdings", "what is my p&l?", "give me an analysis"]
    )
    def test_trigger_phrases(self, text):
        assert "cash" in mock_chat(text, CTX_EMPTY).message

    def test_missing_context_keys_do_not_raise(self):
        assert mock_chat("show my portfolio", {}).message
        assert mock_chat("show my portfolio", {"positions": None}).message


class TestFallback:
    @pytest.mark.parametrize("text", ["hello", "hi there", "what can you do?", "thanks!"])
    def test_greeting(self, text):
        result = mock_chat(text, CTX_EMPTY)
        assert "FinAlly" in result.message
        assert result.trades == [] and result.watchlist_changes == []

    @pytest.mark.parametrize("text", ["", "   ", "watch ", "add ", "buy ", "!!!", "123"])
    def test_degenerate_input_never_raises(self, text):
        result = mock_chat(text, CTX_EMPTY)
        assert result.message
        assert result.trades == [] and result.watchlist_changes == []

    def test_none_input(self):
        assert mock_chat(None, CTX_EMPTY).message


class TestDeterminism:
    CASES = [
        "hello",
        "buy 10 AAPL",
        "sell 3 GOOGL",
        "watch PYPL",
        "remove AAPL from my watchlist",
        "show my portfolio",
        "something entirely unrelated",
    ]

    @pytest.mark.parametrize("text", CASES)
    def test_same_input_gives_the_same_output(self, text):
        def snapshot():
            result = mock_chat(text, CTX_HELD)
            return (
                result.message,
                tuple((t.ticker, t.side, t.quantity) for t in result.trades),
                tuple((c.ticker, c.action) for c in result.watchlist_changes),
            )

        assert len({snapshot() for _ in range(10)}) == 1


class TestE2EContract:
    """Phrases test/e2e/chat.spec.ts matches on. Changing these breaks E2E."""

    def test_greeting_says_trading_assistant(self):
        assert "trading assistant" in mock_chat("hello", CTX_EMPTY).message

    def test_portfolio_reply_says_in_cash_or_portfolio_is_worth(self):
        assert "in cash" in mock_chat("show my portfolio", CTX_EMPTY).message
        assert "portfolio is worth" in mock_chat("show my portfolio", CTX_HELD).message

    def test_mock_can_exercise_a_trade_and_a_watchlist_change(self):
        assert mock_chat("buy 5 AAPL", CTX_EMPTY).trades
        assert mock_chat("add PYPL to watchlist", CTX_EMPTY).watchlist_changes
