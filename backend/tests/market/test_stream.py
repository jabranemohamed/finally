"""Tests for the SSE price stream endpoint."""

import json
from types import SimpleNamespace

from app.market import PriceCache, create_stream_router
from app.market.stream import _generate_events


class FakeRequest:
    """Minimal stand-in: the generator only uses .client and is_disconnected()."""

    def __init__(self, alive_iterations: int = 1):
        self.client = SimpleNamespace(host="test-client")
        self._calls = 0
        self._alive = alive_iterations

    async def is_disconnected(self) -> bool:
        self._calls += 1
        return self._calls > self._alive


async def _collect(cache: PriceCache, request: FakeRequest) -> list[str]:
    return [chunk async for chunk in _generate_events(cache, request, interval=0)]


class TestStreamRouter:
    def test_exposes_the_prices_endpoint(self):
        router = create_stream_router(PriceCache())
        assert [route.path for route in router.routes] == ["/api/stream/prices"]

    def test_each_call_returns_an_independent_router(self):
        """Two apps must not share route objects bound to someone else's cache."""
        first = create_stream_router(PriceCache())
        second = create_stream_router(PriceCache())
        assert first is not second
        assert len(first.routes) == 1
        assert len(second.routes) == 1


class TestGenerateEvents:
    async def test_first_chunk_is_the_retry_directive(self):
        chunks = await _collect(PriceCache(), FakeRequest(alive_iterations=0))
        assert chunks == ["retry: 1000\n\n"]

    async def test_emits_all_cached_prices(self):
        cache = PriceCache()
        cache.update("AAPL", 190.50)
        cache.update("MSFT", 420.00)

        chunks = await _collect(cache, FakeRequest(alive_iterations=1))
        assert len(chunks) == 2
        assert chunks[1].startswith("data: ")
        assert chunks[1].endswith("\n\n")

        payload = json.loads(chunks[1][len("data: ") :].strip())
        assert set(payload) == {"AAPL", "MSFT"}
        assert payload["AAPL"]["price"] == 190.50
        assert payload["AAPL"]["direction"] == "flat"
        assert set(payload["AAPL"]) == {
            "ticker",
            "price",
            "previous_price",
            "timestamp",
            "change",
            "change_percent",
            "direction",
        }

    async def test_does_not_resend_unchanged_prices(self):
        cache = PriceCache()
        cache.update("AAPL", 190.50)
        chunks = await _collect(cache, FakeRequest(alive_iterations=3))
        # retry + exactly one data frame, despite three loop iterations
        assert len(chunks) == 2

    async def test_empty_cache_sends_no_data_frames(self):
        chunks = await _collect(PriceCache(), FakeRequest(alive_iterations=3))
        assert chunks == ["retry: 1000\n\n"]
