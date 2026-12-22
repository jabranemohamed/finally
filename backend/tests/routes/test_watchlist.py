"""Tests for watchlist endpoints."""

from app.db import get_watchlist, upsert_position


class TestGetWatchlist:
    async def test_default_watchlist(self, client):
        resp = await client.get("/api/watchlist")
        assert resp.status_code == 200
        data = resp.json()
        tickers = [item["ticker"] for item in data["items"]]
        assert "AAPL" in tickers
        assert "GOOGL" in tickers
        assert len(tickers) == 10

    async def test_watchlist_includes_prices(self, client):
        data = (await client.get("/api/watchlist")).json()
        aapl = next(item for item in data["items"] if item["ticker"] == "AAPL")
        assert aapl["price"] == 190.50
        assert aapl["previous_price"] == 190.50
        assert aapl["change"] == 0.0
        assert aapl["direction"] == "flat"

    async def test_unpriced_ticker_is_null_not_an_error(self, client):
        data = (await client.get("/api/watchlist")).json()
        nflx = next(item for item in data["items"] if item["ticker"] == "NFLX")
        assert nflx["price"] is None
        assert nflx["direction"] is None


class TestAddTicker:
    async def test_add_new_ticker(self, client, price_cache):
        price_cache.update("PYPL", 65.00)
        resp = await client.post("/api/watchlist", json={"ticker": "PYPL"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["ticker"] == "PYPL"
        assert data["price"] == 65.00
        assert "added_at" in data
        assert "PYPL" in [e["ticker"] for e in await get_watchlist()]

    async def test_add_starts_streaming(self, client, market_source):
        resp = await client.post("/api/watchlist", json={"ticker": "PYPL"})
        assert resp.status_code == 200
        assert market_source.added == ["PYPL"]
        # The source seeds a price, so the new row is not priceless.
        assert resp.json()["price"] is not None

    async def test_add_normalizes_case(self, client):
        resp = await client.post("/api/watchlist", json={"ticker": " pypl "})
        assert resp.status_code == 200
        assert resp.json()["ticker"] == "PYPL"

    async def test_add_duplicate_ticker(self, client):
        resp = await client.post("/api/watchlist", json={"ticker": "AAPL"})
        assert resp.status_code == 409
        assert "already in watchlist" in resp.json()["detail"]

    async def test_add_duplicate_is_case_insensitive(self, client):
        resp = await client.post("/api/watchlist", json={"ticker": "aapl"})
        assert resp.status_code == 409

    async def test_add_duplicate_does_not_duplicate_the_row(self, client):
        await client.post("/api/watchlist", json={"ticker": "AAPL"})
        tickers = [e["ticker"] for e in await get_watchlist()]
        assert tickers.count("AAPL") == 1

    async def test_add_invalid_ticker(self, client):
        for bad in ("", "   ", "1AAPL", "WAY-TOO-LONG-TICKER"):
            resp = await client.post("/api/watchlist", json={"ticker": bad})
            assert resp.status_code == 400, bad
            assert "Invalid ticker" in resp.json()["detail"]

    async def test_add_missing_body_is_422(self, client):
        resp = await client.post("/api/watchlist", json={})
        assert resp.status_code == 422


class TestRemoveTicker:
    async def test_remove_existing_ticker(self, client):
        resp = await client.delete("/api/watchlist/AAPL")
        assert resp.status_code == 200
        assert resp.json()["removed"] is True
        assert "AAPL" not in [e["ticker"] for e in await get_watchlist()]

    async def test_remove_stops_streaming(self, client, market_source, price_cache):
        await client.delete("/api/watchlist/AAPL")
        assert market_source.removed == ["AAPL"]
        assert price_cache.get("AAPL") is None

    async def test_remove_keeps_streaming_a_held_ticker(self, client, market_source, test_db):
        """A position must stay priced even once its ticker leaves the watchlist."""
        await upsert_position("AAPL", 5, 180.0)
        resp = await client.delete("/api/watchlist/AAPL")
        assert resp.status_code == 200
        assert market_source.removed == []
        portfolio = (await client.get("/api/portfolio")).json()
        assert portfolio["positions"][0]["current_price"] == 190.50

    async def test_remove_is_case_insensitive(self, client):
        resp = await client.delete("/api/watchlist/aapl")
        assert resp.status_code == 200

    async def test_remove_nonexistent_ticker(self, client):
        resp = await client.delete("/api/watchlist/DOESNOTEX")
        assert resp.status_code == 404
        assert "not in watchlist" in resp.json()["detail"]

    async def test_remove_invalid_ticker(self, client):
        resp = await client.delete("/api/watchlist/%20")
        assert resp.status_code == 400
