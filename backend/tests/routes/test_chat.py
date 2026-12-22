"""Tests for the chat endpoint (always runs with LLM_MOCK=true)."""

from app.db import get_watchlist


class TestChat:
    async def test_send_message(self, client):
        resp = await client.post("/api/chat", json={"message": "Hello"})
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data["message"], str) and data["message"]
        assert data["trades"] == []
        assert data["watchlist_changes"] == []
        assert data["errors"] == []

    async def test_response_has_contract_keys(self, client):
        data = (await client.post("/api/chat", json={"message": "Hello"})).json()
        for key in ("message", "trades", "watchlist_changes", "errors"):
            assert key in data, key

    async def test_missing_message_is_422(self, client):
        resp = await client.post("/api/chat", json={})
        assert resp.status_code == 422

    async def test_chat_history(self, client):
        await client.post("/api/chat", json={"message": "Hello"})
        resp = await client.get("/api/chat/history")
        assert resp.status_code == 200
        messages = resp.json()["messages"]
        assert len(messages) == 2  # user + assistant
        assert messages[0]["role"] == "user"
        assert messages[0]["content"] == "Hello"
        assert messages[1]["role"] == "assistant"


class TestChatActions:
    async def test_buy_through_chat_executes(self, client):
        resp = await client.post("/api/chat", json={"message": "buy 5 AAPL"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["trades"][0]["status"] == "executed"
        assert data["errors"] == []

        portfolio = (await client.get("/api/portfolio")).json()
        assert portfolio["positions"][0]["ticker"] == "AAPL"
        assert portfolio["cash_balance"] == 9047.5

    async def test_chat_trade_writes_a_snapshot(self, client):
        await client.post("/api/chat", json={"message": "buy 1 AAPL"})
        snapshots = (await client.get("/api/portfolio/history")).json()["snapshots"]
        assert len(snapshots) == 1

    async def test_failed_chat_trade_is_reported_not_raised(self, client):
        resp = await client.post("/api/chat", json={"message": "sell 50 AAPL"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["errors"]
        assert "Insufficient shares" in data["errors"][0]
        assert (await client.get("/api/portfolio")).json()["cash_balance"] == 10000.0

    async def test_watchlist_add_through_chat_starts_streaming(self, client, market_source):
        resp = await client.post("/api/chat", json={"message": "add PYPL to watchlist"})
        assert resp.status_code == 200
        assert resp.json()["watchlist_changes"][0]["ticker"] == "PYPL"
        assert "PYPL" in [e["ticker"] for e in await get_watchlist()]
        # Without this the new ticker would sit in the table with no price.
        assert "PYPL" in market_source.added

    async def test_actions_are_persisted_on_the_assistant_message(self, client):
        await client.post("/api/chat", json={"message": "buy 1 AAPL"})
        messages = (await client.get("/api/chat/history")).json()["messages"]
        assistant = messages[-1]
        assert assistant["role"] == "assistant"
        assert assistant["actions"] is not None
        assert "AAPL" in assistant["actions"]
