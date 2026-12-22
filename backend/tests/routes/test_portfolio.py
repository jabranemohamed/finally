"""Tests for portfolio endpoints."""

import pytest

from app.db import (
    TradeError,
    get_portfolio_history,
    get_position,
    get_positions,
    upsert_position,
)
from app.routes.portfolio import build_portfolio, execute_trade_order


class TestGetPortfolio:
    async def test_empty_portfolio(self, client):
        resp = await client.get("/api/portfolio")
        assert resp.status_code == 200
        data = resp.json()
        assert data["positions"] == []
        assert data["cash_balance"] == 10000.0
        assert data["total_value"] == 10000.0
        assert data["total_unrealized_pnl"] == 0.0

    async def test_response_has_contract_keys(self, client):
        data = (await client.get("/api/portfolio")).json()
        for key in ("cash_balance", "positions", "total_value", "total_unrealized_pnl"):
            assert key in data, key

    async def test_portfolio_with_positions(self, client, test_db):
        await upsert_position("AAPL", 10, 180.0)
        resp = await client.get("/api/portfolio")
        data = resp.json()
        assert len(data["positions"]) == 1

        pos = data["positions"][0]
        assert pos["ticker"] == "AAPL"
        assert pos["quantity"] == 10
        assert pos["avg_cost"] == 180.0
        assert pos["current_price"] == 190.50  # from price_cache fixture
        assert pos["market_value"] == 1905.0
        assert pos["unrealized_pnl"] == 105.0
        assert pos["pnl_percent"] == pytest.approx(5.83, abs=0.01)
        # total = cash + market value
        assert data["total_value"] == 10000.0 + 1905.0
        assert data["total_unrealized_pnl"] == 105.0

    async def test_position_without_cached_price_does_not_crash(self, client, test_db):
        """A held ticker with no price falls back to cost, not an exception."""
        await upsert_position("ZZZZ", 3, 50.0)
        resp = await client.get("/api/portfolio")
        assert resp.status_code == 200
        pos = next(p for p in resp.json()["positions"] if p["ticker"] == "ZZZZ")
        assert pos["current_price"] == 50.0
        assert pos["unrealized_pnl"] == 0.0

    async def test_loss_making_position_reports_negative_pnl(self, client, test_db):
        await upsert_position("AAPL", 10, 200.0)
        data = (await client.get("/api/portfolio")).json()
        assert data["positions"][0]["unrealized_pnl"] == -95.0
        assert data["total_unrealized_pnl"] == -95.0


class TestHelperContract:
    """build_portfolio / execute_trade_order are called directly by app/llm.

    A renamed key here breaks the chat prompt silently, so pin the surface.
    """

    async def test_build_portfolio_key_set(self, test_db, price_cache):
        await upsert_position("AAPL", 2, 100.0)
        portfolio = await build_portfolio(price_cache)
        assert set(portfolio) == {
            "positions",
            "cash_balance",
            "total_market_value",
            "total_value",
            "total_unrealized_pnl",
        }
        assert set(portfolio["positions"][0]) == {
            "ticker",
            "quantity",
            "avg_cost",
            "current_price",
            "market_value",
            "unrealized_pnl",
            "pnl_percent",
        }

    async def test_trade_record_key_set(self, test_db, price_cache):
        record = await execute_trade_order("AAPL", "buy", 1, price_cache)
        assert {"id", "ticker", "side", "quantity", "price", "executed_at"} <= set(record)

    async def test_rejection_raises_tradeerror_and_writes_nothing(self, test_db, price_cache):
        with pytest.raises(TradeError):
            await execute_trade_order("AAPL", "buy", 10_000, price_cache)

        assert await get_positions() == []
        assert await get_portfolio_history() == []


class TestExecuteTrade:
    async def test_buy(self, client):
        resp = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "buy", "quantity": 5},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["trade"]["ticker"] == "AAPL"
        assert data["trade"]["side"] == "buy"
        assert data["trade"]["quantity"] == 5
        assert data["trade"]["price"] == 190.50
        assert "executed_at" in data["trade"]
        # Cash should be 10000 - (5 * 190.50) = 9047.50
        assert data["cash_balance"] == 9047.5

    async def test_trade_response_includes_updated_portfolio(self, client):
        data = (
            await client.post(
                "/api/portfolio/trade",
                json={"ticker": "AAPL", "side": "buy", "quantity": 2},
            )
        ).json()
        assert [p["ticker"] for p in data["positions"]] == ["AAPL"]
        assert data["total_value"] == pytest.approx(10000.0, abs=0.01)
        assert data["total_unrealized_pnl"] == 0.0

    async def test_ticker_is_normalized_to_uppercase(self, client):
        data = (
            await client.post(
                "/api/portfolio/trade",
                json={"ticker": "aapl", "side": "BUY", "quantity": 1},
            )
        ).json()
        assert data["trade"]["ticker"] == "AAPL"

    async def test_sell(self, client, test_db):
        await upsert_position("AAPL", 10, 180.0)
        resp = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "sell", "quantity": 5},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["trade"]["side"] == "sell"
        # Cash should be 10000 + (5 * 190.50) = 10952.50
        assert data["cash_balance"] == 10952.5

    async def test_sell_leaves_avg_cost_untouched(self, client, test_db):
        await upsert_position("AAPL", 10, 180.0)
        await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "sell", "quantity": 4},
        )
        pos = await get_position("AAPL")
        assert pos["quantity"] == 6
        assert pos["avg_cost"] == 180.0

    async def test_sell_at_a_loss(self, client, test_db):
        """Selling below average cost still pays out the market price."""
        await upsert_position("AAPL", 10, 250.0)
        data = (
            await client.post(
                "/api/portfolio/trade",
                json={"ticker": "AAPL", "side": "sell", "quantity": 10},
            )
        ).json()
        # Proceeds are market price, not cost: 10 * 190.50 = 1905.00
        assert data["cash_balance"] == 11905.0
        assert data["positions"] == []
        assert data["total_value"] == 11905.0

    async def test_sell_all_shares_removes_position(self, client, test_db):
        await upsert_position("AAPL", 5, 180.0)
        resp = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "sell", "quantity": 5},
        )
        assert resp.status_code == 200
        assert await get_positions() == []
        portfolio = await client.get("/api/portfolio")
        assert portfolio.json()["positions"] == []

    async def test_fractional_buy_and_full_fractional_sell(self, client):
        buy = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "buy", "quantity": 0.25},
        )
        assert buy.status_code == 200
        assert buy.json()["trade"]["quantity"] == 0.25
        pos = await get_position("AAPL")
        assert pos["quantity"] == pytest.approx(0.25)

        sell = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "sell", "quantity": 0.25},
        )
        assert sell.status_code == 200
        # No float-dust row left behind.
        assert await get_position("AAPL") is None

    async def test_fractional_dust_does_not_leave_a_row(self, client, test_db):
        await upsert_position("AAPL", 0.1 + 0.2, 100.0)  # 0.30000000000000004
        resp = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "sell", "quantity": 0.3},
        )
        assert resp.status_code == 200
        assert await get_position("AAPL") is None

    async def test_buy_insufficient_cash(self, client):
        resp = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "buy", "quantity": 1000},
        )
        assert resp.status_code == 400
        assert "Insufficient cash" in resp.json()["detail"]

    async def test_insufficient_cash_changes_nothing(self, client):
        await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "buy", "quantity": 1000},
        )
        data = (await client.get("/api/portfolio")).json()
        assert data["cash_balance"] == 10000.0
        assert data["positions"] == []

    async def test_sell_insufficient_shares(self, client):
        resp = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "sell", "quantity": 5},
        )
        assert resp.status_code == 400
        assert "Insufficient shares" in resp.json()["detail"]

    async def test_sell_more_than_held(self, client, test_db):
        await upsert_position("AAPL", 2, 180.0)
        resp = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "sell", "quantity": 2.5},
        )
        assert resp.status_code == 400
        assert "Insufficient shares" in resp.json()["detail"]
        assert (await get_position("AAPL"))["quantity"] == 2

    async def test_invalid_side(self, client):
        resp = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "short", "quantity": 5},
        )
        assert resp.status_code == 400
        assert "side must be" in resp.json()["detail"]

    async def test_zero_quantity(self, client):
        resp = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "buy", "quantity": 0},
        )
        assert resp.status_code == 400
        assert "quantity must be positive" in resp.json()["detail"]

    async def test_negative_quantity(self, client):
        resp = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "sell", "quantity": -3},
        )
        assert resp.status_code == 400
        assert "quantity must be positive" in resp.json()["detail"]

    async def test_invalid_ticker(self, client):
        resp = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "  ", "side": "buy", "quantity": 1},
        )
        assert resp.status_code == 400
        assert "Invalid ticker" in resp.json()["detail"]

    async def test_missing_field_is_422(self, client):
        resp = await client.post("/api/portfolio/trade", json={"ticker": "AAPL"})
        assert resp.status_code == 422

    async def test_no_price_available(self, client):
        resp = await client.post(
            "/api/portfolio/trade",
            json={"ticker": "UNKNOWN", "side": "buy", "quantity": 1},
        )
        assert resp.status_code == 400
        assert "No price available" in resp.json()["detail"]

    async def test_buy_updates_avg_cost(self, client, test_db):
        await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "buy", "quantity": 10},
        )
        await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "buy", "quantity": 10},
        )
        portfolio = await client.get("/api/portfolio")
        pos = portfolio.json()["positions"][0]
        assert pos["quantity"] == 20
        assert pos["avg_cost"] == 190.50

    async def test_buy_averages_two_different_prices(self, client, test_db, price_cache):
        await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "buy", "quantity": 10},
        )
        price_cache.update("AAPL", 210.50)
        await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "buy", "quantity": 10},
        )
        pos = await get_position("AAPL")
        assert pos["quantity"] == 20
        assert pos["avg_cost"] == pytest.approx(200.50, abs=1e-9)


class TestPortfolioHistory:
    async def test_history_empty(self, client):
        resp = await client.get("/api/portfolio/history")
        assert resp.status_code == 200
        assert resp.json()["snapshots"] == []

    async def test_history_after_trade(self, client):
        await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "buy", "quantity": 1},
        )
        resp = await client.get("/api/portfolio/history")
        snapshots = resp.json()["snapshots"]
        assert len(snapshots) == 1
        assert snapshots[0]["total_value"] > 0
        assert "recorded_at" in snapshots[0]

    async def test_every_trade_writes_a_snapshot(self, client):
        for _ in range(3):
            await client.post(
                "/api/portfolio/trade",
                json={"ticker": "AAPL", "side": "buy", "quantity": 1},
            )
        snapshots = (await client.get("/api/portfolio/history")).json()["snapshots"]
        assert len(snapshots) == 3

    async def test_failed_trade_writes_no_snapshot(self, client):
        await client.post(
            "/api/portfolio/trade",
            json={"ticker": "AAPL", "side": "buy", "quantity": 99999},
        )
        snapshots = (await client.get("/api/portfolio/history")).json()["snapshots"]
        assert snapshots == []
