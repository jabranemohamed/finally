"""The ledger: position lifecycle, average cost and atomic trade application."""

import asyncio

import pytest

from app.db import (
    InsufficientCashError,
    InsufficientSharesError,
    InvalidTradeError,
    apply_trade,
    delete_position,
    get_cash_balance,
    get_position,
    get_positions,
    get_trades,
    update_cash_balance,
    upsert_position,
)

pytestmark = pytest.mark.usefixtures("seeded_db")


class TestPositionLifecycleByHand:
    """The same lifecycle the routes drive through the individual functions."""

    async def test_open_add_partial_sell_close(self):
        # Open: 10 @ 100
        await upsert_position("AAPL", 10, 100.0)
        assert (await get_position("AAPL"))["quantity"] == 10

        # Add: 10 more @ 120 -> 20 @ 110 weighted average
        existing = await get_position("AAPL")
        quantity = existing["quantity"] + 10
        avg_cost = (existing["avg_cost"] * existing["quantity"] + 120.0 * 10) / quantity
        await upsert_position("AAPL", quantity, avg_cost)
        position = await get_position("AAPL")
        assert position["quantity"] == 20
        assert position["avg_cost"] == pytest.approx(110.0)

        # Partial sell: 5 -> 15 left, average cost untouched
        await upsert_position("AAPL", 15, position["avg_cost"])
        position = await get_position("AAPL")
        assert position["quantity"] == 15
        assert position["avg_cost"] == pytest.approx(110.0)

        # Close
        assert await delete_position("AAPL") is True
        assert await get_position("AAPL") is None
        assert await get_positions() == []


class TestApplyTradeBuy:
    async def test_opens_a_position(self):
        result = await apply_trade("AAPL", "buy", 10, 100.0)

        assert result["position"]["quantity"] == 10
        assert result["position"]["avg_cost"] == 100.0
        assert result["cash_balance"] == pytest.approx(9000.0)
        assert await get_cash_balance() == pytest.approx(9000.0)

        stored = await get_position("AAPL")
        assert stored["quantity"] == 10
        assert stored["avg_cost"] == 100.0

    async def test_appends_the_trade(self):
        result = await apply_trade("AAPL", "buy", 10, 100.0)
        trades = await get_trades()
        assert len(trades) == 1
        assert trades[0]["id"] == result["trade"]["id"]
        assert trades[0]["side"] == "buy"
        assert trades[0]["quantity"] == 10
        assert trades[0]["price"] == 100.0

    async def test_normalizes_ticker_and_side(self):
        result = await apply_trade("aapl", "BUY", 1, 100.0)
        assert result["trade"]["ticker"] == "AAPL"
        assert result["trade"]["side"] == "buy"

    async def test_adding_recomputes_the_average_cost(self):
        await apply_trade("AAPL", "buy", 10, 100.0)
        result = await apply_trade("AAPL", "buy", 10, 120.0)

        assert result["position"]["quantity"] == 20
        assert result["position"]["avg_cost"] == pytest.approx(110.0)
        assert await get_cash_balance() == pytest.approx(10000.0 - 1000.0 - 1200.0)
        assert len(await get_positions()) == 1

    async def test_insufficient_cash_is_rejected(self):
        with pytest.raises(InsufficientCashError):
            await apply_trade("AAPL", "buy", 1000, 100.0)

    async def test_rejected_buy_writes_nothing(self):
        with pytest.raises(InsufficientCashError):
            await apply_trade("AAPL", "buy", 1000, 100.0)
        assert await get_cash_balance() == 10000.0
        assert await get_positions() == []
        assert await get_trades() == []

    async def test_spending_the_last_cent_is_allowed(self):
        result = await apply_trade("AAPL", "buy", 100, 100.0)
        assert result["cash_balance"] == pytest.approx(0.0)


class TestApplyTradeSell:
    async def test_partial_sell_leaves_average_cost_alone(self):
        await apply_trade("AAPL", "buy", 10, 100.0)
        result = await apply_trade("AAPL", "sell", 4, 150.0)

        assert result["position"]["quantity"] == 6
        assert result["position"]["avg_cost"] == 100.0
        assert result["cash_balance"] == pytest.approx(9000.0 + 600.0)

        stored = await get_position("AAPL")
        assert stored["quantity"] == 6
        assert stored["avg_cost"] == 100.0

    async def test_sell_to_zero_removes_the_row(self):
        await apply_trade("AAPL", "buy", 10, 100.0)
        result = await apply_trade("AAPL", "sell", 10, 150.0)

        assert result["position"] is None
        assert await get_position("AAPL") is None
        assert await get_positions() == []
        assert await get_cash_balance() == pytest.approx(9000.0 + 1500.0)

    async def test_sell_at_a_loss(self):
        await apply_trade("AAPL", "buy", 10, 100.0)
        result = await apply_trade("AAPL", "sell", 10, 60.0)
        assert result["cash_balance"] == pytest.approx(9600.0)

    async def test_selling_more_than_held_is_rejected(self):
        await apply_trade("AAPL", "buy", 5, 100.0)
        with pytest.raises(InsufficientSharesError):
            await apply_trade("AAPL", "sell", 6, 100.0)

    async def test_selling_what_is_not_held_is_rejected(self):
        with pytest.raises(InsufficientSharesError):
            await apply_trade("AAPL", "sell", 1, 100.0)

    async def test_rejected_sell_writes_nothing(self):
        await apply_trade("AAPL", "buy", 5, 100.0)
        cash_before = await get_cash_balance()

        with pytest.raises(InsufficientSharesError):
            await apply_trade("AAPL", "sell", 6, 100.0)

        assert await get_cash_balance() == cash_before
        assert (await get_position("AAPL"))["quantity"] == 5
        assert len(await get_trades()) == 1

    async def test_float_dust_still_closes_the_position(self):
        await apply_trade("AAPL", "buy", 0.1, 100.0)
        await apply_trade("AAPL", "buy", 0.2, 100.0)
        held = (await get_position("AAPL"))["quantity"]
        assert held != 0.3  # 0.30000000000000004

        result = await apply_trade("AAPL", "sell", 0.3, 100.0)
        assert result["position"] is None
        assert await get_position("AAPL") is None


class TestApplyTradeValidation:
    @pytest.mark.parametrize("side", ["hold", "", "BUY SELL"])
    async def test_bad_side(self, side):
        with pytest.raises(InvalidTradeError):
            await apply_trade("AAPL", side, 1, 100.0)

    @pytest.mark.parametrize("quantity", [0, -1, -0.5])
    async def test_bad_quantity(self, quantity):
        with pytest.raises(InvalidTradeError):
            await apply_trade("AAPL", "buy", quantity, 100.0)

    @pytest.mark.parametrize("price", [0, -10.0])
    async def test_bad_price(self, price):
        with pytest.raises(InvalidTradeError):
            await apply_trade("AAPL", "buy", 1, price)

    async def test_unknown_user_has_no_ledger(self):
        with pytest.raises(InvalidTradeError):
            await apply_trade("AAPL", "buy", 1, 100.0, user_id="nobody")


class TestLedgerInvariants:
    async def test_full_lifecycle_through_apply_trade(self):
        await apply_trade("AAPL", "buy", 10, 100.0)       # open
        await apply_trade("AAPL", "buy", 10, 120.0)       # add
        await apply_trade("AAPL", "sell", 5, 130.0)       # partial
        await apply_trade("AAPL", "sell", 15, 140.0)      # close

        assert await get_positions() == []

        trades = await get_trades()
        assert [t["side"] for t in trades] == ["sell", "sell", "buy", "buy"]
        assert len(trades) == 4

        # 10000 - 1000 - 1200 + 650 + 2100
        assert await get_cash_balance() == pytest.approx(10550.0)

    async def test_trades_are_append_only(self):
        await apply_trade("AAPL", "buy", 1, 100.0)
        first = (await get_trades())[0]

        await apply_trade("AAPL", "sell", 1, 110.0)
        trades = await get_trades()

        assert len(trades) == 2
        unchanged = next(t for t in trades if t["id"] == first["id"])
        assert unchanged == first

    async def test_fractional_shares_round_trip(self):
        await apply_trade("AAPL", "buy", 0.5, 190.0)
        position = await get_position("AAPL")
        assert position["quantity"] == 0.5
        assert position["avg_cost"] == 190.0
        assert await get_cash_balance() == pytest.approx(10000.0 - 95.0)

    async def test_concurrent_buys_do_not_lose_cash_updates(self):
        await update_cash_balance(10000.0)
        await asyncio.gather(
            apply_trade("AAPL", "buy", 1, 100.0),
            apply_trade("MSFT", "buy", 1, 200.0),
            apply_trade("TSLA", "buy", 1, 300.0),
        )
        assert await get_cash_balance() == pytest.approx(10000.0 - 600.0)
        assert len(await get_positions()) == 3
        assert len(await get_trades()) == 3
