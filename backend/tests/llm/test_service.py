"""Tests for the chat service: context building, the model call, action execution.

The LiteLLM call is always faked (see conftest.no_network) - these tests never
touch the network and never need an API key.
"""

import json

import pytest

from app.db import (
    get_cash_balance,
    get_portfolio_history,
    get_position,
    get_watchlist,
    insert_chat_message,
    upsert_position,
)
from app.llm import service
from app.llm.models import LlmResponse, TradeAction, WatchlistChange
from app.llm.service import (
    EXTRA_BODY,
    HISTORY_CHAR_LIMIT,
    HISTORY_LIMIT,
    MAX_TRADES,
    MAX_WATCHLIST_CHANGES,
    MODEL,
    _build_context,
    _build_messages,
    _execute_actions,
    _format_context,
    _trim_history,
    chat_with_llm,
)

from .conftest import NetworkCallAttemptedError, fake_completion


def response_json(message="ok", trades=None, watchlist_changes=None) -> str:
    return json.dumps({
        "message": message,
        "trades": trades or [],
        "watchlist_changes": watchlist_changes or [],
    })


class TestBuildContext:
    async def test_defaults(self, test_db, price_cache):
        ctx = await _build_context(price_cache)
        assert ctx["cash"] == 10000.0
        assert ctx["positions"] == []
        assert ctx["total_value"] == 10000.0
        assert ctx["total_unrealized_pnl"] == 0.0
        assert len(ctx["watchlist"]) == 10

    async def test_position_is_priced_from_the_cache(self, test_db, price_cache):
        await upsert_position("AAPL", 10, 180.0)
        ctx = await _build_context(price_cache)
        pos = ctx["positions"][0]
        assert pos["ticker"] == "AAPL"
        assert pos["current_price"] == 190.50
        assert pos["unrealized_pnl"] == 105.0  # (190.50 - 180) * 10
        assert ctx["total_value"] == pytest.approx(10000.0 + 1905.0)

    async def test_watchlist_carries_live_prices_and_none_when_unpriced(self, test_db, price_cache):
        ctx = await _build_context(price_cache)
        prices = {w["ticker"]: w["price"] for w in ctx["watchlist"]}
        assert prices["AAPL"] == 190.50
        # Seeded tickers with no cached price must report None, not a guess.
        assert prices["TSLA"] is None

    async def test_unpriced_position_falls_back_to_cost(self, test_db, price_cache):
        await upsert_position("ZZZZ", 4, 25.0)
        ctx = await _build_context(price_cache)
        pos = next(p for p in ctx["positions"] if p["ticker"] == "ZZZZ")
        assert pos["current_price"] == 25.0
        assert pos["unrealized_pnl"] == 0.0


class TestTrimHistory:
    def test_bounded_by_turn_count(self):
        history = [{"role": "user", "content": f"m{i}"} for i in range(100)]
        assert len(_trim_history(history, "new")) == HISTORY_LIMIT

    def test_drops_the_echo_of_the_incoming_message(self):
        """The chat route stores the user message before calling the service."""
        history = [
            {"role": "user", "content": "older"},
            {"role": "assistant", "content": "reply"},
            {"role": "user", "content": "buy 5 AAPL"},
        ]
        trimmed = _trim_history(history, "buy 5 AAPL")
        assert [m["content"] for m in trimmed] == ["older", "reply"]

    def test_keeps_an_identical_earlier_message(self):
        history = [
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi"},
        ]
        assert len(_trim_history(history, "hello")) == 2

    def test_drops_rows_that_are_not_usable_turns(self):
        history = [
            {"role": "system", "content": "nope"},
            {"role": "user", "content": ""},
            {"role": "assistant", "content": None},
            {"role": "assistant", "content": "keep"},
        ]
        assert _trim_history(history, "x") == [{"role": "assistant", "content": "keep"}]

    def test_truncates_a_very_long_turn(self):
        history = [{"role": "assistant", "content": "y" * 10_000}]
        content = _trim_history(history, "x")[0]["content"]
        assert len(content) < 10_000 and content.endswith("...")

    def test_empty_history(self):
        assert _trim_history([], "x") == []
        assert _trim_history(None, "x") == []

    @pytest.mark.parametrize(
        "length",
        [
            HISTORY_CHAR_LIMIT - 1,
            HISTORY_CHAR_LIMIT,
            HISTORY_CHAR_LIMIT + 1,
            HISTORY_CHAR_LIMIT * 2,
        ],
    )
    def test_the_echo_is_dropped_at_any_length(self, length):
        """Regression: truncating before the comparison broke dedupe past the limit.

        A message over HISTORY_CHAR_LIMIT used to be replayed as
        content[:limit] + "...", which can never equal the incoming message, so
        the pop never fired and the model saw the message twice.
        """
        message = "A" * length
        history = [
            {"role": "assistant", "content": "earlier reply"},
            {"role": "user", "content": message},  # the row chat.py persists pre-call
        ]
        trimmed = _trim_history(history, message)
        assert [row["role"] for row in trimmed] == ["assistant"]

    def test_a_long_earlier_turn_is_still_truncated(self):
        """Only the echo is dropped; other long turns are clipped, not kept whole."""
        history = [
            {"role": "user", "content": "B" * (HISTORY_CHAR_LIMIT + 500)},
            {"role": "assistant", "content": "short"},
        ]
        trimmed = _trim_history(history, "something else")
        assert len(trimmed) == 2
        assert len(trimmed[0]["content"]) == HISTORY_CHAR_LIMIT + 3
        assert trimmed[0]["content"].endswith("...")

    def test_exactly_at_the_limit_is_not_truncated(self):
        content = "C" * HISTORY_CHAR_LIMIT
        trimmed = _trim_history([{"role": "assistant", "content": content}], "x")
        assert trimmed[0]["content"] == content


class TestBuildMessages:
    async def test_shape(self, test_db, price_cache):
        ctx = await _build_context(price_cache)
        messages = _build_messages(ctx, [{"role": "assistant", "content": "earlier"}], "hi")
        assert messages[0]["role"] == "system"
        assert "FinAlly" in messages[0]["content"]
        assert messages[1] == {"role": "assistant", "content": "earlier"}
        assert messages[-1] == {"role": "user", "content": "hi"}

    async def test_system_message_carries_the_portfolio_numbers(self, test_db, price_cache):
        await upsert_position("AAPL", 10, 180.0)
        ctx = await _build_context(price_cache)
        system = _build_messages(ctx, [], "hi")[0]["content"]
        assert "AAPL" in system
        assert "$190.50" in system
        assert "Cash: $10,000.00" in system


class TestLongMessageIsNotDuplicatedInThePrompt:
    """End-to-end cover for the _trim_history truncation/dedupe ordering."""

    @pytest.mark.parametrize("length", [50, HISTORY_CHAR_LIMIT + 500])
    async def test_message_reaches_the_model_exactly_once(
        self, test_db, price_cache, api_key, monkeypatch, length
    ):
        message = "A" * length
        await insert_chat_message(role="assistant", content="earlier reply")
        await insert_chat_message(role="user", content=message)  # stored by the route

        fake = fake_completion(json.dumps({"message": "ok"}))
        monkeypatch.setattr(service, "completion", fake)
        await chat_with_llm(message, price_cache)

        sent = fake.calls[0]["messages"]
        assert [m["role"] for m in sent] == ["system", "assistant", "user"]
        # The clipped form of the echo must not be in there either.
        occurrences = sum(1 for m in sent if message[:200] in m["content"])
        assert occurrences == 1
        assert sent[-1]["content"] == message


class TestExecuteTrades:
    async def test_buy(self, test_db, price_cache):
        resp = LlmResponse(message="x", trades=[TradeAction(ticker="AAPL", side="buy", quantity=5)])
        results = await _execute_actions(resp, price_cache)
        trade = results["trades"][0]
        assert trade["status"] == "executed"
        assert trade["price"] == 190.50
        assert await get_cash_balance() == pytest.approx(10000 - 952.50)
        assert (await get_position("AAPL"))["quantity"] == 5

    async def test_sell(self, test_db, price_cache):
        await upsert_position("AAPL", 10, 100.0)
        resp = LlmResponse(message="x", trades=[TradeAction(ticker="AAPL", side="sell", quantity=4)])
        results = await _execute_actions(resp, price_cache)
        assert results["trades"][0]["status"] == "executed"
        assert (await get_position("AAPL"))["quantity"] == 6

    async def test_trade_goes_through_the_manual_path_and_writes_a_snapshot(
        self, test_db, price_cache
    ):
        """execute_trade_order records a snapshot; seeing one proves we used it."""
        before = len(await get_portfolio_history())
        resp = LlmResponse(message="x", trades=[TradeAction(ticker="AAPL", side="buy", quantity=1)])
        await _execute_actions(resp, price_cache)
        assert len(await get_portfolio_history()) == before + 1

    async def test_empty_trades(self, test_db, price_cache):
        results = await _execute_actions(LlmResponse(message="x"), price_cache)
        assert results == {"trades": [], "watchlist_changes": []}

    @pytest.mark.parametrize(
        ("trade", "expected"),
        [
            (("AAPL", "sell", 5), "Insufficient shares"),
            (("NVDA", "buy", 100), "Insufficient cash"),
            (("ZZZZ", "buy", 1), "No price available"),
            (("AAPL", "buy", -5), "quantity must be positive"),
            (("AAPL", "buy", 0), "quantity must be positive"),
            (("AAPL", "hold", 1), "side must be"),
            (("AAPL", "", 1), "side must be"),
            (("", "buy", 1), "Invalid ticker"),
            (("NOT A TICKER", "buy", 1), "Invalid ticker"),
        ],
    )
    async def test_invalid_trade_is_reported_not_raised(
        self, test_db, price_cache, trade, expected
    ):
        ticker, side, quantity = trade
        resp = LlmResponse(
            message="x", trades=[TradeAction(ticker=ticker, side=side, quantity=quantity)]
        )
        results = await _execute_actions(resp, price_cache)
        assert expected in results["trades"][0]["error"]
        # Nothing was charged for a trade that did not happen.
        assert await get_cash_balance() == 10000.0

    async def test_one_failure_does_not_stop_the_others(self, test_db, price_cache):
        resp = LlmResponse(
            message="x",
            trades=[
                TradeAction(ticker="AAPL", side="sell", quantity=1),   # no position
                TradeAction(ticker="MSFT", side="buy", quantity=1),    # fine
                TradeAction(ticker="ZZZZ", side="buy", quantity=1),    # no price
                TradeAction(ticker="GOOGL", side="buy", quantity=2),   # fine
            ],
        )
        results = await _execute_actions(resp, price_cache)
        statuses = [t.get("status") or "error" for t in results["trades"]]
        assert statuses == ["error", "executed", "error", "executed"]
        assert (await get_position("MSFT"))["quantity"] == 1
        assert (await get_position("GOOGL"))["quantity"] == 2

    async def test_absurd_number_of_trades_is_capped(self, test_db, price_cache):
        trades = [TradeAction(ticker="AAPL", side="buy", quantity=0.001) for _ in range(MAX_TRADES + 3)]
        results = await _execute_actions(LlmResponse(message="x", trades=trades), price_cache)
        assert len(results["trades"]) == MAX_TRADES + 3
        assert all("Skipped" in t["error"] for t in results["trades"][MAX_TRADES:])

    async def test_fractional_shares(self, test_db, price_cache):
        resp = LlmResponse(
            message="x", trades=[TradeAction(ticker="AAPL", side="buy", quantity=0.5)]
        )
        results = await _execute_actions(resp, price_cache)
        assert results["trades"][0]["status"] == "executed"
        assert (await get_position("AAPL"))["quantity"] == 0.5


class TestExecuteWatchlistChanges:
    async def test_add(self, test_db, price_cache):
        resp = LlmResponse(
            message="x", watchlist_changes=[WatchlistChange(ticker="PYPL", action="add")]
        )
        results = await _execute_actions(resp, price_cache)
        assert results["watchlist_changes"][0]["status"] == "done"
        assert "PYPL" in [w["ticker"] for w in await get_watchlist()]

    async def test_remove(self, test_db, price_cache):
        resp = LlmResponse(
            message="x", watchlist_changes=[WatchlistChange(ticker="AAPL", action="remove")]
        )
        results = await _execute_actions(resp, price_cache)
        assert results["watchlist_changes"][0]["status"] == "done"
        assert "AAPL" not in [w["ticker"] for w in await get_watchlist()]

    @pytest.mark.parametrize(
        ("ticker", "action", "expected"),
        [
            ("AAPL", "add", "already in the watchlist"),
            ("PYPL", "remove", "not in the watchlist"),
            ("PYPL", "star", "action must be"),
            ("", "add", "Invalid ticker"),
            ("NOT A TICKER", "add", "Invalid ticker"),
        ],
    )
    async def test_invalid_change_is_reported_not_raised(
        self, test_db, price_cache, ticker, action, expected
    ):
        resp = LlmResponse(
            message="x", watchlist_changes=[WatchlistChange(ticker=ticker, action=action)]
        )
        results = await _execute_actions(resp, price_cache)
        assert expected in results["watchlist_changes"][0]["error"]

    async def test_lowercase_ticker_is_normalised(self, test_db, price_cache):
        resp = LlmResponse(
            message="x", watchlist_changes=[WatchlistChange(ticker=" pypl ", action="ADD")]
        )
        results = await _execute_actions(resp, price_cache)
        assert results["watchlist_changes"][0] == {
            "ticker": "PYPL", "action": "add", "status": "done",
        }

    async def test_one_failure_does_not_stop_the_others(self, test_db, price_cache):
        resp = LlmResponse(
            message="x",
            watchlist_changes=[
                WatchlistChange(ticker="AAPL", action="add"),   # duplicate
                WatchlistChange(ticker="PYPL", action="add"),   # fine
            ],
        )
        results = await _execute_actions(resp, price_cache)
        assert "error" in results["watchlist_changes"][0]
        assert results["watchlist_changes"][1]["status"] == "done"


class TestMockMode:
    async def test_makes_no_network_call(self, test_db, price_cache, mock_mode):
        # conftest replaces completion with a function that raises; reaching it fails.
        result = await chat_with_llm("hello", price_cache)
        assert "trading assistant" in result["message"]

    async def test_needs_no_api_key(self, test_db, price_cache, mock_mode, monkeypatch):
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        assert (await chat_with_llm("hello", price_cache))["message"]

    @pytest.mark.parametrize("flag", ["true", "TRUE", "True", "1", "yes", "on"])
    async def test_flag_spellings(self, test_db, price_cache, monkeypatch, flag):
        monkeypatch.setenv("LLM_MOCK", flag)
        assert (await chat_with_llm("hello", price_cache))["message"]

    async def test_is_deterministic(self, test_db, price_cache, mock_mode):
        first = await chat_with_llm("show my portfolio", price_cache)
        second = await chat_with_llm("show my portfolio", price_cache)
        assert first == second

    async def test_executes_a_trade(self, test_db, price_cache, mock_mode):
        result = await chat_with_llm("buy 5 AAPL", price_cache)
        assert result["trades"][0]["status"] == "executed"
        assert result["errors"] == []
        assert (await get_position("AAPL"))["quantity"] == 5

    async def test_executes_a_watchlist_change(self, test_db, price_cache, mock_mode):
        result = await chat_with_llm("add PYPL to watchlist", price_cache)
        assert result["watchlist_changes"][0] == {
            "ticker": "PYPL", "action": "add", "status": "done",
        }

    async def test_failed_trade_is_surfaced_not_raised(self, test_db, price_cache, mock_mode):
        result = await chat_with_llm("sell 50 AAPL", price_cache)
        assert result["message"]
        assert "Insufficient shares" in result["errors"][0]
        assert await get_cash_balance() == 10000.0

    async def test_blank_message(self, test_db, price_cache, mock_mode):
        result = await chat_with_llm("   ", price_cache)
        assert result["message"] and result["trades"] == [] and result["errors"] == []


class TestRealCallPath:
    async def test_uses_the_cerebras_house_pattern(self, test_db, price_cache, api_key, monkeypatch):
        fake = fake_completion(response_json("hi"))
        monkeypatch.setattr(service, "completion", fake)

        await chat_with_llm("hello", price_cache)

        assert len(fake.calls) == 1
        kwargs = fake.calls[0]
        assert kwargs["model"] == "openrouter/openai/gpt-oss-120b" == MODEL
        assert kwargs["extra_body"] == {"provider": {"order": ["cerebras"]}} == EXTRA_BODY
        assert kwargs["response_format"] is LlmResponse  # structured output, not freeform
        assert kwargs["reasoning_effort"] == "low"

    async def test_history_is_sent_without_duplicating_the_new_message(
        self, test_db, price_cache, api_key, monkeypatch
    ):
        await insert_chat_message(role="user", content="older question")
        await insert_chat_message(role="assistant", content="older answer")
        await insert_chat_message(role="user", content="what now?")  # the route stores this

        fake = fake_completion(response_json("hi"))
        monkeypatch.setattr(service, "completion", fake)
        await chat_with_llm("what now?", price_cache)

        messages = fake.calls[0]["messages"]
        assert [m["role"] for m in messages] == ["system", "user", "assistant", "user"]
        assert [m["content"] for m in messages][1:] == [
            "older question", "older answer", "what now?",
        ]

    async def test_history_is_bounded(self, test_db, price_cache, api_key, monkeypatch):
        for i in range(40):
            await insert_chat_message(role="user", content=f"message {i}")

        fake = fake_completion(response_json("hi"))
        monkeypatch.setattr(service, "completion", fake)
        await chat_with_llm("latest", price_cache)

        # system + at most HISTORY_LIMIT replayed turns + the new user message
        assert len(fake.calls[0]["messages"]) <= HISTORY_LIMIT + 2

    async def test_trade_from_the_model_is_executed(
        self, test_db, price_cache, api_key, monkeypatch
    ):
        content = response_json(
            "Buying Apple.", trades=[{"ticker": "AAPL", "side": "buy", "quantity": 2}]
        )
        monkeypatch.setattr(service, "completion", fake_completion(content))

        result = await chat_with_llm("buy some apple", price_cache)
        assert result["message"] == "Buying Apple."
        assert result["trades"][0]["status"] == "executed"
        assert (await get_position("AAPL"))["quantity"] == 2

    async def test_watchlist_change_from_the_model_is_applied(
        self, test_db, price_cache, api_key, monkeypatch
    ):
        content = response_json(
            "Watching PayPal.", watchlist_changes=[{"ticker": "PYPL", "action": "add"}]
        )
        monkeypatch.setattr(service, "completion", fake_completion(content))

        result = await chat_with_llm("watch paypal", price_cache)
        assert result["watchlist_changes"][0]["status"] == "done"
        assert "PYPL" in [w["ticker"] for w in await get_watchlist()]

    async def test_missing_api_key_short_circuits_without_calling_out(
        self, test_db, price_cache, monkeypatch
    ):
        fake = fake_completion(response_json("should not happen"))
        monkeypatch.setattr(service, "completion", fake)

        result = await chat_with_llm("hello", price_cache)
        assert fake.calls == []
        assert "OPENROUTER_API_KEY" in result["message"]
        assert result["errors"] == ["OPENROUTER_API_KEY is not set"]

    async def test_blank_api_key_is_treated_as_missing(
        self, test_db, price_cache, monkeypatch
    ):
        monkeypatch.setenv("OPENROUTER_API_KEY", "   ")
        result = await chat_with_llm("hello", price_cache)
        assert "OPENROUTER_API_KEY" in result["message"]


class TestRealCallPathDegradesGracefully:
    """None of these may raise; every one returns the contract shape."""

    @pytest.mark.parametrize(
        "content",
        [
            "not json at all",
            "",
            "{",
            '{"message": "truncated", "trades": [{"ticker": "AA"',
            '["a list, not an object"]',
            '"a bare string"',
            "null",
        ],
    )
    async def test_malformed_output(self, test_db, price_cache, api_key, monkeypatch, content):
        monkeypatch.setattr(service, "completion", fake_completion(content))
        result = await chat_with_llm("hello", price_cache)
        assert set(result) == {"message", "trades", "watchlist_changes", "errors"}
        assert result["message"]
        assert result["trades"] == [] and result["watchlist_changes"] == []
        assert result["errors"]

    async def test_missing_message_falls_back_to_an_action_summary(
        self, test_db, price_cache, api_key, monkeypatch
    ):
        content = json.dumps({"trades": [{"ticker": "AAPL", "side": "buy", "quantity": 1}]})
        monkeypatch.setattr(service, "completion", fake_completion(content))

        result = await chat_with_llm("buy one apple", price_cache)
        assert result["trades"][0]["status"] == "executed"
        assert "AAPL" in result["message"]
        assert "no message text" in result["errors"][0]

    async def test_missing_message_and_no_actions_still_replies(
        self, test_db, price_cache, api_key, monkeypatch
    ):
        monkeypatch.setattr(service, "completion", fake_completion("{}"))
        result = await chat_with_llm("hello", price_cache)
        assert result["message"]
        assert result["errors"]

    async def test_bad_values_inside_a_valid_envelope_are_reported(
        self, test_db, price_cache, api_key, monkeypatch
    ):
        content = response_json(
            "Here you go.",
            trades=[
                {"ticker": "AAPL", "side": "buy", "quantity": -5},
                {"ticker": "GOOGL", "side": "teleport", "quantity": 1},
                {"ticker": "NOPE!", "side": "buy", "quantity": 1},
                {"ticker": "MSFT", "side": "buy", "quantity": 1},
            ],
        )
        monkeypatch.setattr(service, "completion", fake_completion(content))

        result = await chat_with_llm("do stuff", price_cache)
        assert result["message"] == "Here you go."
        assert len(result["errors"]) == 3
        assert result["trades"][3]["status"] == "executed"

    async def test_provider_error_degrades(self, test_db, price_cache, api_key, monkeypatch):
        def boom(*args, **kwargs):
            raise RuntimeError("upstream exploded")

        monkeypatch.setattr(service, "completion", boom)
        result = await chat_with_llm("hello", price_cache)
        assert result["trades"] == []
        assert "upstream exploded" in result["errors"][0]
        assert result["message"]

    async def test_response_object_without_choices_degrades(
        self, test_db, price_cache, api_key, monkeypatch
    ):
        monkeypatch.setattr(service, "completion", lambda *a, **k: object())
        result = await chat_with_llm("hello", price_cache)
        assert result["message"] and result["errors"]

    async def test_a_guard_rail_is_actually_installed(self, price_cache):
        """Sanity check on the fixture that keeps these tests offline."""
        with pytest.raises(NetworkCallAttemptedError):
            service.completion()


class TestUnexpectedFailuresAreContained:
    """Anything the layers below throw at us becomes an inline error."""

    async def test_trade_path_blowing_up(self, test_db, price_cache, monkeypatch):
        def boom(*args, **kwargs):
            raise RuntimeError("ledger on fire")

        monkeypatch.setattr("app.routes.portfolio.execute_trade_order", boom)
        resp = LlmResponse(
            message="x",
            trades=[
                TradeAction(ticker="AAPL", side="buy", quantity=1),
                TradeAction(ticker="MSFT", side="buy", quantity=1),
            ],
        )
        results = await _execute_actions(resp, price_cache)
        assert all("ledger on fire" in t["error"] for t in results["trades"])

    async def test_watchlist_add_blowing_up(self, test_db, price_cache, monkeypatch):
        async def boom(*args, **kwargs):
            raise RuntimeError("disk full")

        monkeypatch.setattr("app.db.add_to_watchlist", boom)
        resp = LlmResponse(
            message="x", watchlist_changes=[WatchlistChange(ticker="PYPL", action="add")]
        )
        results = await _execute_actions(resp, price_cache)
        assert "disk full" in results["watchlist_changes"][0]["error"]

    async def test_watchlist_remove_blowing_up(self, test_db, price_cache, monkeypatch):
        async def boom(*args, **kwargs):
            raise RuntimeError("disk full")

        monkeypatch.setattr("app.db.remove_from_watchlist", boom)
        resp = LlmResponse(
            message="x", watchlist_changes=[WatchlistChange(ticker="AAPL", action="remove")]
        )
        results = await _execute_actions(resp, price_cache)
        assert "disk full" in results["watchlist_changes"][0]["error"]

    async def test_absurd_number_of_watchlist_changes_is_capped(self, test_db, price_cache):
        changes = [
            WatchlistChange(ticker=f"T{i}", action="add")
            for i in range(MAX_WATCHLIST_CHANGES + 2)
        ]
        results = await _execute_actions(LlmResponse(message="x", watchlist_changes=changes), price_cache)
        assert len(results["watchlist_changes"]) == MAX_WATCHLIST_CHANGES + 2
        assert all(
            "Skipped" in c["error"] for c in results["watchlist_changes"][MAX_WATCHLIST_CHANGES:]
        )


class TestContextFormatting:
    def test_empty_portfolio_and_watchlist_read_cleanly(self):
        text = _format_context({
            "cash": 10000.0,
            "positions": [],
            "watchlist": [],
            "total_value": 10000.0,
            "total_market_value": 0.0,
            "total_unrealized_pnl": 0.0,
        })
        assert "Positions: none." in text
        assert "Watchlist: empty." in text

    def test_unpriced_watchlist_entry_is_labelled(self):
        text = _format_context({
            "cash": 0.0,
            "positions": [],
            "watchlist": [{"ticker": "PYPL", "price": None}],
            "total_value": 0.0,
            "total_market_value": 0.0,
            "total_unrealized_pnl": 0.0,
        })
        assert "PYPL (no price)" in text


class TestFallbackMessageSummary:
    async def test_summary_mentions_a_watchlist_change(
        self, test_db, price_cache, api_key, monkeypatch
    ):
        content = json.dumps({"watchlist_changes": [{"ticker": "PYPL", "action": "add"}]})
        monkeypatch.setattr(service, "completion", fake_completion(content))

        result = await chat_with_llm("watch paypal", price_cache)
        assert result["watchlist_changes"][0]["status"] == "done"
        assert "PYPL" in result["message"]
        assert "watchlist" in result["message"]
