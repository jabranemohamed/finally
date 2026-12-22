"""LLM integration for the FinAlly chat assistant.

Public surface:
    chat_with_llm      - handle one chat turn (context -> model -> actions)
    LlmResponse        - the structured output schema (TEAM.md 2.4)
    parse_llm_response - tolerant parser for raw model output
"""

from .mock import mock_chat
from .models import (
    LlmParseError,
    LlmResponse,
    TradeAction,
    WatchlistChange,
    parse_llm_response,
)
from .service import chat_with_llm

__all__ = [
    "chat_with_llm",
    "mock_chat",
    "parse_llm_response",
    "LlmParseError",
    "LlmResponse",
    "TradeAction",
    "WatchlistChange",
]
