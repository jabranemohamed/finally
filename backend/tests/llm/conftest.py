"""Shared fixtures for the LLM tests.

Nothing in this package may touch the network. ``no_network`` is autouse and
replaces ``app.llm.service.completion`` with a function that fails loudly, so a
test that accidentally reaches for the real provider breaks instead of hanging.
Tests that exercise the real-call path install their own fake over the top.
"""

from types import SimpleNamespace

import pytest

from app.db import init_db, set_db_path
from app.market import PriceCache

# Fixed prices so every assertion is exact.
TEST_PRICES = {
    "AAPL": 190.50,
    "GOOGL": 175.25,
    "MSFT": 420.00,
    "NVDA": 880.00,
}


class NetworkCallAttemptedError(AssertionError):
    """Raised when a test reaches for the real LLM provider."""


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def _boom(*args, **kwargs):
        raise NetworkCallAttemptedError("litellm.completion must never be called in unit tests")

    monkeypatch.setattr("app.llm.service.completion", _boom)
    return _boom


@pytest.fixture(autouse=True)
def clean_llm_env(monkeypatch):
    """Start every test with no mock flag and no API key."""
    monkeypatch.delenv("LLM_MOCK", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)


@pytest.fixture
def mock_mode(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "true")


@pytest.fixture
def api_key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-not-real")


@pytest.fixture
async def test_db(tmp_path):
    """Point the repository layer at a temporary database."""
    db_path = str(tmp_path / "test.db")
    set_db_path(db_path)
    await init_db()
    yield db_path
    set_db_path(str(tmp_path / "unused.db"))


@pytest.fixture
def price_cache():
    cache = PriceCache()
    for ticker, price in TEST_PRICES.items():
        cache.update(ticker, price)
    return cache


def fake_completion(content: str):
    """Build a stand-in for ``litellm.completion`` returning ``content``.

    The returned function records every call in ``.calls`` so tests can assert
    on the messages and parameters that were sent.
    """

    def _completion(*args, **kwargs):
        _completion.calls.append(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )

    _completion.calls = []
    return _completion
