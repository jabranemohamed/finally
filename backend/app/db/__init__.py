"""Database layer for FinAlly.

This package is the only place in the backend that executes SQL (TEAM.md §2.2).
Routes and the LLM service call these functions; they never write queries.

Public API:
    init_db              - Create tables and seed default data (idempotent)
    ensure_initialized   - Lazy init guard, run automatically on first use
    get_connection       - Get an async SQLite connection (caller closes it)
    get_db_path          - The configured database file path
    set_db_path          - Override DB file path (for testing)
    reset_db_path        - Drop the override and re-read the environment

    get_cash_balance     - Get user's cash balance
    update_cash_balance  - Set user's cash balance

    get_watchlist        - List watchlist tickers
    add_to_watchlist     - Add a ticker
    remove_from_watchlist - Remove a ticker

    get_positions        - List all positions
    get_position         - Get one position by ticker
    upsert_position      - Create or update a position
    delete_position      - Remove a position

    insert_trade         - Record a trade (append-only)
    get_trades           - Recent trades, newest first

    apply_trade          - Cash + position + trade row in one transaction
    TradeError           - Base class for apply_trade failures
    InvalidTradeError, InsufficientCashError, InsufficientSharesError

    insert_snapshot      - Record a portfolio value snapshot
    get_portfolio_history - Get snapshot history

    insert_chat_message  - Store a chat message
    get_chat_history     - Get recent chat history
"""

from .connection import (
    ensure_initialized,
    get_connection,
    get_db_path,
    init_db,
    reset_db_path,
    set_db_path,
)
from .repository import (
    InsufficientCashError,
    InsufficientSharesError,
    InvalidTradeError,
    TradeError,
    add_to_watchlist,
    apply_trade,
    delete_position,
    get_cash_balance,
    get_chat_history,
    get_portfolio_history,
    get_position,
    get_positions,
    get_trades,
    get_watchlist,
    insert_chat_message,
    insert_snapshot,
    insert_trade,
    remove_from_watchlist,
    update_cash_balance,
    upsert_position,
)
from .schema import DEFAULT_CASH_BALANCE, DEFAULT_TICKERS, DEFAULT_USER_ID

__all__ = [
    "init_db",
    "ensure_initialized",
    "get_connection",
    "get_db_path",
    "set_db_path",
    "reset_db_path",
    "get_cash_balance",
    "update_cash_balance",
    "get_watchlist",
    "add_to_watchlist",
    "remove_from_watchlist",
    "get_positions",
    "get_position",
    "upsert_position",
    "delete_position",
    "insert_trade",
    "get_trades",
    "apply_trade",
    "TradeError",
    "InvalidTradeError",
    "InsufficientCashError",
    "InsufficientSharesError",
    "insert_snapshot",
    "get_portfolio_history",
    "insert_chat_message",
    "get_chat_history",
    "DEFAULT_USER_ID",
    "DEFAULT_TICKERS",
    "DEFAULT_CASH_BALANCE",
]
