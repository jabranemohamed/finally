"""Fixtures for route tests.

Every test runs against the real FastAPI app from ``app.main`` (so the tests
exercise the shipped wiring) with a temporary SQLite file — never db/finally.db
— and a fake market data source. The lifespan is deliberately not run: these
tests should not start a real simulator or snapshot loop.
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import init_db, set_db_path
from app.market import PriceCache


@pytest.fixture(autouse=True)
def mock_llm(monkeypatch):
    """Route tests must never reach a real LLM provider."""
    monkeypatch.setenv("LLM_MOCK", "true")


@pytest.fixture
async def test_db(tmp_path):
    """Point the repository layer at a temporary database."""
    db_path = str(tmp_path / "test.db")
    set_db_path(db_path)
    await init_db()
    yield db_path
    # Reset to an unused temp path so a leaked call can never hit the real DB.
    set_db_path(str(tmp_path / "unused.db"))


@pytest.fixture
def price_cache():
    """A PriceCache with some test prices."""
    cache = PriceCache()
    cache.update("AAPL", 190.50)
    cache.update("GOOGL", 175.25)
    cache.update("MSFT", 420.00)
    return cache


class FakeMarketSource:
    """MarketDataSource stand-in that records what it was asked to stream."""

    def __init__(self, cache: PriceCache):
        self._cache = cache
        self.started: list[str] = []
        self.added: list[str] = []
        self.removed: list[str] = []

    async def start(self, tickers):
        self.started = list(tickers)

    async def stop(self):
        pass

    async def add_ticker(self, ticker):
        self.added.append(ticker)
        if self._cache.get(ticker) is None:
            # The real sources seed a price as soon as a ticker is added.
            self._cache.update(ticker, 100.0)

    async def remove_ticker(self, ticker):
        self.removed.append(ticker)
        self._cache.remove(ticker)

    def get_tickers(self):
        return []


@pytest.fixture
def market_source(price_cache):
    return FakeMarketSource(price_cache)


@pytest.fixture
async def client(test_db, price_cache, market_source):
    """Async HTTP client wired to the real app, bypassing lifespan."""
    from app.main import app as fastapi_app

    previous_cache = getattr(fastapi_app.state, "price_cache", None)
    previous_source = getattr(fastapi_app.state, "market_source", None)
    fastapi_app.state.price_cache = price_cache
    fastapi_app.state.market_source = market_source

    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    fastapi_app.state.price_cache = previous_cache
    fastapi_app.state.market_source = previous_source
