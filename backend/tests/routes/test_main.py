"""Tests for application wiring: lifespan, routing order, static fallback."""

import asyncio

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from starlette.routing import Mount

from app import main
from app.db import get_portfolio_history, upsert_position
from app.market import PriceCache


class FakeSource:
    def __init__(self):
        self.started = None
        self.stopped = False

    async def start(self, tickers):
        self.started = list(tickers)

    async def stop(self):
        self.stopped = True

    async def add_ticker(self, ticker):
        pass

    async def remove_ticker(self, ticker):
        pass

    def get_tickers(self):
        return []


class TestRouting:
    async def test_unknown_api_path_is_json_404(self, client):
        resp = await client.get("/api/does-not-exist")
        assert resp.status_code == 404
        assert resp.json()["detail"].startswith("No such API endpoint")

    def test_stream_route_is_registered(self):
        paths = [getattr(route, "path", None) for route in main.app.routes]
        assert "/api/stream/prices" in paths
        assert paths.count("/api/stream/prices") == 1

    def test_api_routes_are_matched_before_any_static_mount(self):
        routes = main.app.routes
        mounts = [i for i, r in enumerate(routes) if isinstance(r, Mount) and r.path == ""]
        if not mounts:
            pytest.skip("no static build present in this checkout")
        last_api = max(
            i for i, r in enumerate(routes) if str(getattr(r, "path", "")).startswith("/api")
        )
        assert last_api < mounts[0]


class TestSpaStaticFiles:
    async def test_unknown_path_falls_back_to_index(self, tmp_path):
        (tmp_path / "index.html").write_text("<html>finally</html>")
        app = FastAPI()
        app.mount("/", main.SpaStaticFiles(directory=str(tmp_path), html=True), name="static")

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            root = await ac.get("/")
            assert root.status_code == 200
            assert "finally" in root.text

            deep = await ac.get("/some/client/route")
            assert deep.status_code == 200
            assert "finally" in deep.text

    async def test_export_404_page_does_not_beat_the_spa_fallback(self, tmp_path):
        """next export writes a 404.html; a client route must still get the app."""
        (tmp_path / "index.html").write_text("<html>finally</html>")
        (tmp_path / "404.html").write_text("<html>not found</html>")
        app = FastAPI()
        app.mount("/", main.SpaStaticFiles(directory=str(tmp_path), html=True), name="static")

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.get("/some/client/route")
            assert resp.status_code == 200
            assert "finally" in resp.text

    async def test_missing_index_still_404s(self, tmp_path):
        app = FastAPI()
        app.mount("/", main.SpaStaticFiles(directory=str(tmp_path), html=True), name="static")
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.get("/anything")
            assert resp.status_code == 404


class TestLifespan:
    async def test_startup_and_shutdown(self, test_db, monkeypatch):
        fake = FakeSource()
        monkeypatch.setattr(main, "create_market_data_source", lambda cache: fake)

        app = FastAPI()
        async with main.lifespan(app):
            assert app.state.price_cache is main.price_cache
            assert app.state.market_source is fake
            # Started on the seeded watchlist.
            assert fake.started is not None
            assert "AAPL" in fake.started
            # One snapshot recorded at startup.
            assert len(await get_portfolio_history()) == 1

        assert fake.stopped is True
        assert app.state.market_source is None

    async def test_tickers_include_held_positions(self, test_db):
        await upsert_position("ZZZZ", 1, 10.0)
        tickers = await main._tickers_to_stream()
        assert "ZZZZ" in tickers
        assert "AAPL" in tickers
        assert len(tickers) == len(set(tickers))


class TestSnapshotLoop:
    async def test_records_snapshots_and_cancels_cleanly(self, test_db):
        cache = PriceCache()
        task = asyncio.create_task(main._snapshot_loop(cache, interval=0.01))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(await get_portfolio_history()) >= 1

    async def test_survives_a_failing_snapshot(self, test_db, monkeypatch):
        async def boom(cache):
            raise RuntimeError("db exploded")

        monkeypatch.setattr(main, "record_snapshot", boom)
        task = asyncio.create_task(main._snapshot_loop(PriceCache(), interval=0.01))
        await asyncio.sleep(0.05)
        assert not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
