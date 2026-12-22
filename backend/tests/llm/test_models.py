"""Tests for the structured output schema and the tolerant parser.

PLAN.md 12 asks for "structured output parsing handles all valid schemas,
graceful handling of malformed responses".
"""

import pytest

from app.llm.models import (
    MAX_MESSAGE_CHARS,
    LlmParseError,
    LlmResponse,
    TradeAction,
    WatchlistChange,
    parse_llm_response,
)


class TestSchema:
    def test_message_only(self):
        resp = LlmResponse(message="Hello")
        assert resp.message == "Hello"
        assert resp.trades == []
        assert resp.watchlist_changes == []

    def test_defaults_are_not_shared_between_instances(self):
        first = LlmResponse(message="a")
        first.trades.append(TradeAction(ticker="AAPL", side="buy", quantity=1))
        assert LlmResponse(message="b").trades == []

    def test_with_trades(self):
        resp = LlmResponse(
            message="Buying AAPL",
            trades=[TradeAction(ticker="AAPL", side="buy", quantity=10)],
        )
        assert resp.trades[0].ticker == "AAPL"
        assert resp.trades[0].quantity == 10

    def test_with_watchlist_changes(self):
        resp = LlmResponse(
            message="Adding PYPL",
            watchlist_changes=[WatchlistChange(ticker="PYPL", action="add")],
        )
        assert resp.watchlist_changes[0].action == "add"

    def test_message_is_required(self):
        with pytest.raises(Exception):
            LlmResponse()

    def test_schema_matches_the_contract(self):
        """TEAM.md 2.4: message, trades, watchlist_changes and nothing else."""
        schema = LlmResponse.model_json_schema()
        assert set(schema["properties"]) == {"message", "trades", "watchlist_changes"}
        trade = TradeAction.model_json_schema()["properties"]
        assert set(trade) == {"ticker", "side", "quantity"}
        change = WatchlistChange.model_json_schema()["properties"]
        assert set(change) == {"ticker", "action"}


class TestParseValidShapes:
    def test_full_response(self):
        raw = (
            '{"message": "Done", '
            '"trades": [{"ticker": "AAPL", "side": "buy", "quantity": 10}], '
            '"watchlist_changes": [{"ticker": "PYPL", "action": "add"}]}'
        )
        resp, warnings = parse_llm_response(raw)
        assert warnings == []
        assert resp.message == "Done"
        assert resp.trades[0].ticker == "AAPL"
        assert resp.watchlist_changes[0].ticker == "PYPL"

    def test_minimal_response(self):
        resp, warnings = parse_llm_response('{"message": "Hi"}')
        assert (resp.message, resp.trades, resp.watchlist_changes, warnings) == ("Hi", [], [], [])

    def test_explicit_nulls_mean_empty(self):
        resp, warnings = parse_llm_response(
            '{"message": "Hi", "trades": null, "watchlist_changes": null}'
        )
        assert resp.trades == [] and resp.watchlist_changes == [] and warnings == []

    def test_empty_arrays(self):
        resp, warnings = parse_llm_response('{"message": "Hi", "trades": [], "watchlist_changes": []}')
        assert resp.trades == [] and warnings == []

    def test_multiple_trades(self):
        raw = (
            '{"message": "Rebalancing", "trades": ['
            '{"ticker": "AAPL", "side": "buy", "quantity": 2},'
            '{"ticker": "MSFT", "side": "sell", "quantity": 1.5}]}'
        )
        resp, _ = parse_llm_response(raw)
        assert [t.ticker for t in resp.trades] == ["AAPL", "MSFT"]
        assert resp.trades[1].quantity == 1.5

    def test_unknown_top_level_keys_are_ignored(self):
        resp, warnings = parse_llm_response('{"message": "Hi", "confidence": 0.9}')
        assert resp.message == "Hi" and warnings == []

    def test_ticker_and_side_are_normalised(self):
        resp, _ = parse_llm_response(
            '{"message": "x", "trades": [{"ticker": " aapl ", "side": "BUY", "quantity": 1}]}'
        )
        assert resp.trades[0].ticker == "AAPL"
        assert resp.trades[0].side == "buy"


class TestParseDirtyButRecoverable:
    def test_fenced_json(self):
        resp, _ = parse_llm_response('```json\n{"message": "Fenced"}\n```')
        assert resp.message == "Fenced"

    def test_fence_without_language(self):
        resp, _ = parse_llm_response('```\n{"message": "Fenced"}\n```')
        assert resp.message == "Fenced"

    def test_prose_around_the_json(self):
        resp, _ = parse_llm_response('Sure!\n{"message": "Wrapped"}\nHope that helps.')
        assert resp.message == "Wrapped"

    def test_braces_inside_strings_do_not_confuse_the_scanner(self):
        resp, _ = parse_llm_response('{"message": "use {curly} \\"quoted\\" braces"}')
        assert resp.message == 'use {curly} "quoted" braces'

    def test_quantity_as_string(self):
        resp, _ = parse_llm_response(
            '{"message": "x", "trades": [{"ticker": "AAPL", "side": "buy", "quantity": "10"}]}'
        )
        assert resp.trades[0].quantity == 10.0

    def test_quantity_with_thousands_separator(self):
        resp, _ = parse_llm_response(
            '{"message": "x", "trades": [{"ticker": "AAPL", "side": "buy", "quantity": "1,000"}]}'
        )
        assert resp.trades[0].quantity == 1000.0

    def test_single_trade_object_instead_of_a_list(self):
        resp, warnings = parse_llm_response(
            '{"message": "x", "trades": {"ticker": "AAPL", "side": "buy", "quantity": 3}}'
        )
        assert resp.trades[0].ticker == "AAPL" and warnings == []

    def test_symbol_and_shares_aliases(self):
        resp, _ = parse_llm_response(
            '{"message": "x", "trades": [{"symbol": "nvda", "action": "sell", "shares": 2}]}'
        )
        assert (resp.trades[0].ticker, resp.trades[0].side, resp.trades[0].quantity) == (
            "NVDA", "sell", 2.0,
        )

    def test_message_under_an_alternative_key(self):
        resp, warnings = parse_llm_response('{"content": "from content"}')
        assert resp.message == "from content" and warnings == []

    def test_escaped_quotes_inside_a_scanned_object(self):
        """The brace scanner must respect string escapes, not just count braces."""
        raw = r'Here you go: {"message": "say \"hi\" {ok} \\ done"} cheers'
        resp, _ = parse_llm_response(raw)
        assert resp.message == r'say "hi" {ok} \ done'

    def test_empty_code_fence_falls_through(self):
        resp, _ = parse_llm_response('```\n\n```\n{"message": "after the fence"}')
        assert resp.message == "after the fence"

    def test_overlong_message_is_truncated(self):
        resp, _ = parse_llm_response('{"message": "' + "x" * (MAX_MESSAGE_CHARS + 500) + '"}')
        assert len(resp.message) == MAX_MESSAGE_CHARS + 3
        assert resp.message.endswith("...")


class TestParseKeepsInvalidValuesForTheExecutor:
    """Semantically bad values must reach the executor so it can report them."""

    @pytest.mark.parametrize("quantity", [-5, 0])
    def test_non_positive_quantity_is_kept(self, quantity):
        resp, warnings = parse_llm_response(
            '{"message": "x", "trades": [{"ticker": "AAPL", "side": "buy", "quantity": %s}]}'
            % quantity
        )
        assert resp.trades[0].quantity == quantity
        assert warnings == []

    def test_unknown_side_is_kept(self):
        resp, _ = parse_llm_response(
            '{"message": "x", "trades": [{"ticker": "AAPL", "side": "hold", "quantity": 1}]}'
        )
        assert resp.trades[0].side == "hold"

    def test_missing_side_becomes_empty_string(self):
        resp, _ = parse_llm_response(
            '{"message": "x", "trades": [{"ticker": "AAPL", "quantity": 1}]}'
        )
        assert resp.trades[0].side == ""

    def test_unknown_watchlist_action_is_kept(self):
        resp, _ = parse_llm_response(
            '{"message": "x", "watchlist_changes": [{"ticker": "PYPL", "action": "star"}]}'
        )
        assert resp.watchlist_changes[0].action == "star"


class TestParseDropsUnusableEntries:
    @pytest.mark.parametrize(
        "quantity",
        ['"lots"', "NaN", "Infinity", "true", "null", '""'],
    )
    def test_unusable_quantity_is_dropped_with_a_warning(self, quantity):
        resp, warnings = parse_llm_response(
            '{"message": "x", "trades": [{"ticker": "AAPL", "side": "buy", "quantity": %s}]}'
            % quantity
        )
        assert resp.trades == []
        assert warnings and "AAPL" in warnings[0]

    def test_trade_without_a_ticker_is_dropped(self):
        resp, warnings = parse_llm_response(
            '{"message": "x", "trades": [{"side": "buy", "quantity": 1}]}'
        )
        assert resp.trades == [] and warnings

    def test_trade_that_is_not_an_object_is_dropped(self):
        resp, warnings = parse_llm_response('{"message": "x", "trades": ["AAPL"]}')
        assert resp.trades == [] and warnings

    def test_trades_of_the_wrong_type_is_reported(self):
        resp, warnings = parse_llm_response('{"message": "x", "trades": "none"}')
        assert resp.trades == []
        assert warnings == ["Ignored 'trades': expected a list."]

    def test_braces_that_are_not_json_are_unrecoverable(self):
        with pytest.raises(LlmParseError, match="not valid JSON"):
            parse_llm_response("prose {not: valid, json} more prose")

    def test_watchlist_changes_of_the_wrong_type_is_reported(self):
        resp, warnings = parse_llm_response('{"message": "x", "watchlist_changes": "PYPL"}')
        assert resp.watchlist_changes == []
        assert warnings == ["Ignored 'watchlist_changes': expected a list."]

    def test_watchlist_entry_that_is_not_an_object_is_dropped(self):
        resp, warnings = parse_llm_response('{"message": "x", "watchlist_changes": ["PYPL"]}')
        assert resp.watchlist_changes == []
        assert warnings == ["Ignored a watchlist entry that was not an object."]

    def test_watchlist_entry_without_a_ticker_is_dropped(self):
        resp, warnings = parse_llm_response(
            '{"message": "x", "watchlist_changes": [{"action": "add"}]}'
        )
        assert resp.watchlist_changes == [] and warnings

    def test_good_entries_survive_alongside_bad_ones(self):
        raw = (
            '{"message": "x", "trades": ['
            '{"ticker": "AAPL", "side": "buy", "quantity": "oops"},'
            '{"ticker": "MSFT", "side": "buy", "quantity": 2}]}'
        )
        resp, warnings = parse_llm_response(raw)
        assert [t.ticker for t in resp.trades] == ["MSFT"]
        assert len(warnings) == 1


class TestParseMissingMessage:
    def test_missing_message_warns_and_keeps_the_actions(self):
        resp, warnings = parse_llm_response(
            '{"trades": [{"ticker": "AAPL", "side": "buy", "quantity": 1}]}'
        )
        assert resp.message == ""
        assert resp.trades[0].ticker == "AAPL"
        assert warnings == ["The model's reply had no message text."]

    @pytest.mark.parametrize("raw", ['{"message": "   "}', '{"message": null}', '{"message": {"a": 1}}'])
    def test_blank_or_wrongly_typed_message_warns(self, raw):
        resp, warnings = parse_llm_response(raw)
        assert resp.message == "" and warnings


class TestParseUnrecoverable:
    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "   \n ",
            None,
            "I think you should buy Apple.",
            '{"message": "oops", "trades": [{"ticker": "AAPL"',
            "[{\"message\": \"nope\"}]",
            '"just a string"',
            "42",
            "true",
        ],
    )
    def test_unusable_output_raises_llm_parse_error(self, raw):
        with pytest.raises(LlmParseError):
            parse_llm_response(raw)

    def test_llm_parse_error_is_a_value_error(self):
        assert issubclass(LlmParseError, ValueError)
