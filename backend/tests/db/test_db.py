"""Repository functions: happy paths, return shapes and constraint violations."""

import json
import sqlite3

import pytest

from app.db import (
    DEFAULT_TICKERS,
    DEFAULT_USER_ID,
    add_to_watchlist,
    delete_position,
    get_cash_balance,
    get_chat_history,
    get_portfolio_history,
    get_position,
    get_positions,
    get_trades,
    get_watchlist,
    insert_chat_message,
    insert_snapshot,
    insert_trade,
    remove_from_watchlist,
    update_cash_balance,
    upsert_position,
)

pytestmark = pytest.mark.usefixtures("seeded_db")


class TestCashBalance:
    async def test_get_default_balance(self):
        assert await get_cash_balance() == 10000.0

    async def test_update_balance(self):
        assert await update_cash_balance(5000.0) == 5000.0
        assert await get_cash_balance() == 5000.0

    async def test_update_balance_to_zero(self):
        await update_cash_balance(0.0)
        assert await get_cash_balance() == 0.0

    async def test_unknown_user_has_no_balance(self):
        assert await get_cash_balance(user_id="nobody") == 0.0


class TestWatchlist:
    async def test_default_watchlist_shape(self):
        watchlist = await get_watchlist()
        assert len(watchlist) == 10
        assert set(watchlist[0]) == {"id", "ticker", "added_at"}

    async def test_add_ticker(self):
        entry = await add_to_watchlist("PYPL")
        assert entry["ticker"] == "PYPL"
        assert entry["user_id"] == DEFAULT_USER_ID
        assert entry["id"] and entry["added_at"]
        assert "PYPL" in [e["ticker"] for e in await get_watchlist()]

    async def test_add_ticker_uppercases(self):
        assert (await add_to_watchlist("pypl"))["ticker"] == "PYPL"
        assert "PYPL" in [e["ticker"] for e in await get_watchlist()]

    async def test_add_duplicate_violates_unique_constraint(self):
        with pytest.raises(sqlite3.IntegrityError):
            await add_to_watchlist("AAPL")

    async def test_add_duplicate_lowercase_violates_unique_constraint(self):
        with pytest.raises(sqlite3.IntegrityError):
            await add_to_watchlist("aapl")

    async def test_failed_duplicate_leaves_watchlist_untouched(self):
        with pytest.raises(sqlite3.IntegrityError):
            await add_to_watchlist("AAPL")
        assert len(await get_watchlist()) == len(DEFAULT_TICKERS)

    async def test_remove_ticker(self):
        assert await remove_from_watchlist("AAPL") is True
        assert "AAPL" not in [e["ticker"] for e in await get_watchlist()]

    async def test_remove_is_case_insensitive(self):
        assert await remove_from_watchlist("aapl") is True

    async def test_remove_nonexistent_returns_false(self):
        assert await remove_from_watchlist("ZZZZ") is False

    async def test_remove_then_add_again(self):
        await remove_from_watchlist("AAPL")
        await add_to_watchlist("AAPL")
        assert len(await get_watchlist()) == len(DEFAULT_TICKERS)

    async def test_ordered_by_insertion(self):
        await add_to_watchlist("PYPL")
        assert [e["ticker"] for e in await get_watchlist()] == [*DEFAULT_TICKERS, "PYPL"]


class TestPositions:
    async def test_no_positions_initially(self):
        assert await get_positions() == []

    async def test_upsert_creates_position(self):
        pos = await upsert_position("AAPL", 10, 150.0)
        assert pos["ticker"] == "AAPL"
        assert pos["quantity"] == 10
        assert pos["avg_cost"] == 150.0
        assert pos["id"] and pos["updated_at"]

    async def test_upsert_uppercases(self):
        await upsert_position("aapl", 10, 150.0)
        assert await get_position("AAPL") is not None

    async def test_upsert_updates_existing_in_place(self):
        first = await upsert_position("AAPL", 10, 150.0)
        second = await upsert_position("AAPL", 20, 155.0)
        assert second["id"] == first["id"]
        assert second["quantity"] == 20
        assert second["avg_cost"] == 155.0
        assert len(await get_positions()) == 1

    async def test_upsert_never_violates_the_unique_constraint(self):
        for quantity in range(1, 6):
            await upsert_position("AAPL", quantity, 150.0)
        assert len(await get_positions()) == 1

    async def test_get_position_shape(self):
        await upsert_position("AAPL", 10, 150.0)
        pos = await get_position("AAPL")
        assert set(pos) == {"id", "ticker", "quantity", "avg_cost", "updated_at"}

    async def test_get_nonexistent_position(self):
        assert await get_position("ZZZZ") is None

    async def test_positions_ordered_by_ticker(self):
        await upsert_position("TSLA", 1, 1.0)
        await upsert_position("AAPL", 1, 1.0)
        await upsert_position("MSFT", 1, 1.0)
        assert [p["ticker"] for p in await get_positions()] == ["AAPL", "MSFT", "TSLA"]

    async def test_delete_position(self):
        await upsert_position("AAPL", 10, 150.0)
        assert await delete_position("AAPL") is True
        assert await get_position("AAPL") is None

    async def test_delete_nonexistent_returns_false(self):
        assert await delete_position("ZZZZ") is False

    async def test_fractional_shares(self):
        pos = await upsert_position("AAPL", 0.25, 190.12)
        assert pos["quantity"] == 0.25
        assert (await get_position("AAPL"))["quantity"] == 0.25


class TestTrades:
    async def test_insert_trade_shape(self):
        trade = await insert_trade("AAPL", "buy", 10, 150.0)
        assert set(trade) == {
            "id", "user_id", "ticker", "side", "quantity", "price", "executed_at",
        }
        assert trade["ticker"] == "AAPL"
        assert trade["side"] == "buy"
        assert trade["quantity"] == 10
        assert trade["price"] == 150.0

    async def test_ticker_and_side_normalized(self):
        trade = await insert_trade("aapl", "BUY", 5, 100.0)
        assert trade["ticker"] == "AAPL"
        assert trade["side"] == "buy"
        assert (await get_trades())[0]["side"] == "buy"

    async def test_get_trades_newest_first(self):
        await insert_trade("AAPL", "buy", 1, 100.0)
        await insert_trade("MSFT", "buy", 2, 200.0)
        await insert_trade("AAPL", "sell", 1, 110.0)
        trades = await get_trades()
        assert [t["ticker"] for t in trades] == ["AAPL", "MSFT", "AAPL"]
        assert trades[0]["side"] == "sell"

    async def test_get_trades_limit(self):
        for i in range(5):
            await insert_trade("AAPL", "buy", i + 1, 100.0)
        assert len(await get_trades(limit=2)) == 2

    async def test_no_trades_initially(self):
        assert await get_trades() == []


class TestPortfolioSnapshots:
    async def test_insert_shape(self):
        snapshot = await insert_snapshot(10000.0)
        assert set(snapshot) == {"id", "user_id", "total_value", "recorded_at"}

    async def test_history_is_oldest_first(self):
        await insert_snapshot(10000.0)
        await insert_snapshot(10500.0)
        await insert_snapshot(10200.0)
        history = await get_portfolio_history()
        assert [s["total_value"] for s in history] == [10000.0, 10500.0, 10200.0]
        assert set(history[0]) == {"id", "total_value", "recorded_at"}

    async def test_empty_history(self):
        assert await get_portfolio_history() == []


class TestChatMessages:
    async def test_insert_and_read_back(self):
        await insert_chat_message("user", "Hello")
        await insert_chat_message("assistant", "Hi there!", json.dumps({"trades": []}))

        messages = await get_chat_history()
        assert len(messages) == 2
        assert messages[0]["role"] == "user"
        assert messages[0]["content"] == "Hello"
        assert messages[0]["actions"] is None
        assert messages[1]["role"] == "assistant"
        assert json.loads(messages[1]["actions"]) == {"trades": []}
        assert set(messages[0]) == {"id", "role", "content", "actions", "created_at"}

    async def test_history_limit_returns_the_most_recent(self):
        for i in range(10):
            await insert_chat_message("user", f"Message {i}")
        messages = await get_chat_history(limit=5)
        assert [m["content"] for m in messages] == [f"Message {i}" for i in range(5, 10)]

    async def test_empty_chat_history(self):
        assert await get_chat_history() == []


class TestUserScoping:
    async def test_rows_are_scoped_by_user_id(self):
        await upsert_position("AAPL", 10, 150.0)
        await upsert_position("AAPL", 99, 1.0, user_id="other")
        assert len(await get_positions()) == 1
        assert (await get_position("AAPL", user_id="other"))["quantity"] == 99

    async def test_same_ticker_allowed_for_two_users(self):
        await add_to_watchlist("PYPL")
        await add_to_watchlist("PYPL", user_id="other")
        assert [e["ticker"] for e in await get_watchlist(user_id="other")] == ["PYPL"]
