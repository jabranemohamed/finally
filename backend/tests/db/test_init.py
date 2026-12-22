"""Schema creation, seeding and idempotency."""

import asyncio
import os

import pytest

from app.db import (
    DEFAULT_CASH_BALANCE,
    DEFAULT_TICKERS,
    DEFAULT_USER_ID,
    add_to_watchlist,
    get_cash_balance,
    get_connection,
    get_db_path,
    get_watchlist,
    init_db,
    remove_from_watchlist,
    reset_db_path,
    set_db_path,
    update_cash_balance,
)
from app.db.connection import DB_PATH_ENV_VAR, DEFAULT_DB_PATH

EXPECTED_TABLES = {
    "users_profile",
    "watchlist",
    "positions",
    "trades",
    "portfolio_snapshots",
    "chat_messages",
}

# PLAN.md section 7, column for column.
EXPECTED_COLUMNS = {
    "users_profile": ["id", "cash_balance", "created_at"],
    "watchlist": ["id", "user_id", "ticker", "added_at"],
    "positions": ["id", "user_id", "ticker", "quantity", "avg_cost", "updated_at"],
    "trades": ["id", "user_id", "ticker", "side", "quantity", "price", "executed_at"],
    "portfolio_snapshots": ["id", "user_id", "total_value", "recorded_at"],
    "chat_messages": ["id", "user_id", "role", "content", "actions", "created_at"],
}


async def _table_names() -> set[str]:
    db = await get_connection()
    try:
        cursor = await db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        return {row["name"] for row in await cursor.fetchall()}
    finally:
        await db.close()


async def _columns(table: str) -> list[dict]:
    db = await get_connection()
    try:
        cursor = await db.execute(f"PRAGMA table_info({table})")
        return [dict(row) for row in await cursor.fetchall()]
    finally:
        await db.close()


async def _count(table: str) -> int:
    db = await get_connection()
    try:
        cursor = await db.execute(f"SELECT COUNT(*) AS n FROM {table}")
        row = await cursor.fetchone()
        return row["n"]
    finally:
        await db.close()


async def _rows(table: str, order_by: str) -> list[dict]:
    db = await get_connection()
    try:
        cursor = await db.execute(f"SELECT * FROM {table} ORDER BY {order_by}")
        return [dict(row) for row in await cursor.fetchall()]
    finally:
        await db.close()


class TestCreationFromNothing:
    async def test_creates_the_database_file(self, db_path):
        assert not os.path.exists(db_path)
        await init_db()
        assert os.path.exists(db_path)

    async def test_creates_missing_parent_directory(self, tmp_path):
        nested = tmp_path / "volume" / "db" / "finally.db"
        set_db_path(str(nested))
        await init_db()
        assert nested.exists()

    async def test_creates_every_table(self):
        await init_db()
        assert EXPECTED_TABLES <= await _table_names()

    @pytest.mark.parametrize("table", sorted(EXPECTED_COLUMNS))
    async def test_columns_match_the_spec(self, table):
        await init_db()
        names = [col["name"] for col in await _columns(table)]
        assert names == EXPECTED_COLUMNS[table]

    @pytest.mark.parametrize(
        "table", ["watchlist", "positions", "trades", "portfolio_snapshots", "chat_messages"]
    )
    async def test_user_id_defaults_to_default(self, table):
        await init_db()
        user_id = next(col for col in await _columns(table) if col["name"] == "user_id")
        assert user_id["dflt_value"] == "'default'"

    async def test_profile_id_defaults_to_default(self):
        await init_db()
        pk = next(col for col in await _columns("users_profile") if col["name"] == "id")
        assert pk["dflt_value"] == "'default'"

    @pytest.mark.parametrize("table", ["watchlist", "positions"])
    async def test_unique_user_id_ticker(self, table):
        await init_db()
        db = await get_connection()
        try:
            cursor = await db.execute(f"PRAGMA index_list({table})")
            indexes = [dict(row) for row in await cursor.fetchall()]
            unique_columns = []
            for index in indexes:
                if not index["unique"]:
                    continue
                cursor = await db.execute(f"PRAGMA index_info({index['name']})")
                unique_columns.append([row["name"] for row in await cursor.fetchall()])
        finally:
            await db.close()
        assert ["user_id", "ticker"] in unique_columns

    async def test_journal_mode_and_foreign_keys(self):
        await init_db()
        db = await get_connection()
        try:
            cursor = await db.execute("PRAGMA journal_mode")
            assert (await cursor.fetchone())[0].lower() == "wal"
            cursor = await db.execute("PRAGMA foreign_keys")
            assert (await cursor.fetchone())[0] == 1
        finally:
            await db.close()


class TestSeeding:
    async def test_seeds_the_default_profile(self):
        await init_db()
        assert await get_cash_balance() == DEFAULT_CASH_BALANCE
        rows = await _rows("users_profile", "id")
        assert len(rows) == 1
        assert rows[0]["id"] == DEFAULT_USER_ID
        assert rows[0]["created_at"]

    async def test_seeds_the_ten_default_tickers(self):
        await init_db()
        entries = await get_watchlist()
        assert [entry["ticker"] for entry in entries] == DEFAULT_TICKERS
        assert len({entry["id"] for entry in entries}) == 10

    async def test_seeded_rows_carry_the_default_user_id(self):
        await init_db()
        rows = await _rows("watchlist", "ticker")
        assert {row["user_id"] for row in rows} == {DEFAULT_USER_ID}


class TestIdempotency:
    async def test_second_init_changes_nothing(self):
        await init_db()
        before_profile = await _rows("users_profile", "id")
        before_watchlist = await _rows("watchlist", "ticker")

        await init_db()

        assert await _rows("users_profile", "id") == before_profile
        assert await _rows("watchlist", "ticker") == before_watchlist

    async def test_many_inits_do_not_duplicate_seed_data(self):
        for _ in range(5):
            await init_db()
        assert await _count("users_profile") == 1
        assert await _count("watchlist") == len(DEFAULT_TICKERS)

    async def test_init_does_not_undo_user_changes(self):
        await init_db()
        await update_cash_balance(123.45)
        await remove_from_watchlist("AAPL")
        await add_to_watchlist("PYPL")

        await init_db()

        assert await get_cash_balance() == 123.45
        tickers = [entry["ticker"] for entry in await get_watchlist()]
        assert "AAPL" not in tickers
        assert "PYPL" in tickers
        assert len(tickers) == len(DEFAULT_TICKERS)

    async def test_concurrent_init_is_safe(self):
        await asyncio.gather(*(init_db() for _ in range(5)))
        assert await _count("users_profile") == 1
        assert await _count("watchlist") == len(DEFAULT_TICKERS)


class TestLazyInitialization:
    async def test_repository_call_initializes_the_database(self, db_path):
        # No init_db() anywhere: the first repository call must do it.
        assert not os.path.exists(db_path)
        assert await get_cash_balance() == DEFAULT_CASH_BALANCE
        assert os.path.exists(db_path)

    async def test_lazy_init_seeds_the_watchlist(self):
        assert len(await get_watchlist()) == len(DEFAULT_TICKERS)


class TestConfiguredPath:
    def test_default_path_is_the_mounted_db_directory(self):
        assert DEFAULT_DB_PATH.endswith(os.path.join("db", "finally.db"))
        # backend/app/db/connection.py -> <root>/db/finally.db, which is
        # /app/db/finally.db in the container, where the volume is mounted.
        # backend/tests/db/test_init.py -> backend/tests -> backend -> repo root
        repo_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        )
        assert DEFAULT_DB_PATH == os.path.normpath(
            os.path.join(repo_root, "db", "finally.db")
        )

    def test_environment_variable_overrides_the_default(self, monkeypatch, tmp_path):
        override = str(tmp_path / "elsewhere.db")
        monkeypatch.setenv(DB_PATH_ENV_VAR, override)
        reset_db_path()
        assert get_db_path() == override

    def test_set_db_path_wins(self, tmp_path):
        override = str(tmp_path / "explicit.db")
        set_db_path(override)
        assert get_db_path() == override
