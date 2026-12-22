"""Database connection management with lazy initialization."""

import asyncio
import os
import uuid
from datetime import datetime, timezone

import aiosqlite

from .schema import DEFAULT_CASH_BALANCE, DEFAULT_TICKERS, DEFAULT_USER_ID, SCHEMA_SQL

#: Environment variable that overrides the database location.
DB_PATH_ENV_VAR = "FINALLY_DB_PATH"

#: Repo-root ``db/finally.db``. Inside the container the backend lives at
#: ``/app/backend``, so this resolves to ``/app/db/finally.db`` — the path the
#: Docker volume is mounted on.
DEFAULT_DB_PATH = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "db", "finally.db")
)

#: How long a connection waits for a write lock before giving up (milliseconds).
BUSY_TIMEOUT_MS = 5000

_DB_PATH: str | None = None
_INITIALIZED_PATH: str | None = None
_INIT_LOCK = asyncio.Lock()


def get_db_path() -> str:
    """Return the configured database path (``FINALLY_DB_PATH`` or the default)."""
    global _DB_PATH
    if _DB_PATH is None:
        _DB_PATH = os.environ.get(DB_PATH_ENV_VAR) or DEFAULT_DB_PATH
    return _DB_PATH


def set_db_path(path: str) -> None:
    """Override the database path (for testing).

    Every repository call opens its own connection, so ``":memory:"`` would hand
    each call a *different* empty database. Tests must use a real file.
    """
    global _DB_PATH, _INITIALIZED_PATH
    _DB_PATH = path
    _INITIALIZED_PATH = None


def reset_db_path() -> None:
    """Forget any override; the next call re-reads the environment."""
    global _DB_PATH, _INITIALIZED_PATH
    _DB_PATH = None
    _INITIALIZED_PATH = None


def _ensure_parent_dir(path: str) -> None:
    """Create the directory holding the database file if it does not exist."""
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)


async def _connect() -> aiosqlite.Connection:
    """Open a configured connection without triggering initialization."""
    path = get_db_path()
    _ensure_parent_dir(path)
    db = await aiosqlite.connect(path)
    db.row_factory = aiosqlite.Row
    # WAL lets the SSE stream, the snapshot task and request handlers read while
    # another task writes; busy_timeout absorbs the brief writer contention.
    await db.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
    await db.execute("PRAGMA journal_mode=WAL")
    await db.execute("PRAGMA synchronous=NORMAL")
    await db.execute("PRAGMA foreign_keys=ON")
    return db


async def get_connection() -> aiosqlite.Connection:
    """Open a connection to the database, initializing it on first use.

    Each caller gets its own connection — connections are never shared between
    tasks. The caller owns it and must close it.
    """
    await ensure_initialized()
    return await _connect()


async def ensure_initialized() -> None:
    """Create and seed the database the first time it is used in this process."""
    if _INITIALIZED_PATH == get_db_path():
        return
    await init_db()


async def init_db() -> None:
    """Create tables and seed default data if needed.

    Idempotent: running it against an already-seeded database changes nothing
    and raises nothing.
    """
    global _INITIALIZED_PATH
    path = get_db_path()
    async with _INIT_LOCK:
        db = await _connect()
        try:
            await db.executescript(SCHEMA_SQL)
            await _seed(db)
        finally:
            await db.close()
        _INITIALIZED_PATH = path


async def _seed(db: aiosqlite.Connection) -> None:
    """Insert the default profile and watchlist, once.

    Seeding is gated on the default profile row: if it is already there the
    database has been seeded before and nothing is written, so tickers the user
    removed stay removed. ``INSERT OR IGNORE`` keeps a concurrent second
    initializer from raising on the UNIQUE constraints.
    """
    cursor = await db.execute("SELECT 1 FROM users_profile WHERE id = ?", (DEFAULT_USER_ID,))
    if await cursor.fetchone() is not None:
        return

    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        "INSERT OR IGNORE INTO users_profile (id, cash_balance, created_at) VALUES (?, ?, ?)",
        (DEFAULT_USER_ID, DEFAULT_CASH_BALANCE, now),
    )
    await db.executemany(
        "INSERT OR IGNORE INTO watchlist (id, user_id, ticker, added_at) VALUES (?, ?, ?, ?)",
        [(str(uuid.uuid4()), DEFAULT_USER_ID, ticker, now) for ticker in DEFAULT_TICKERS],
    )
    await db.commit()
