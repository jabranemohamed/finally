"""Fixtures for the database layer tests.

Every test in this package gets its own throwaway database file. The real
``db/finally.db`` is never touched: ``db_path`` is autouse, so even a test that
forgets to ask for a fixture is pointed somewhere harmless.

A file (not ``":memory:"``) is required — each repository call opens its own
connection, and every connection to ``":memory:"`` is a different empty
database.
"""

import pytest

from app.db import init_db, reset_db_path, set_db_path


@pytest.fixture(autouse=True)
def db_path(tmp_path):
    """Point the database layer at a temp file that does not exist yet."""
    path = str(tmp_path / "finally_test.db")
    set_db_path(path)
    yield path
    reset_db_path()


@pytest.fixture
async def seeded_db(db_path):
    """A database that has been created and seeded."""
    await init_db()
    return db_path
