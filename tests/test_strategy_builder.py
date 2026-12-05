from datetime import date

import pytest

from backtest.engine import run_backtest
from codegen.signals import compile_strategy, signals
from dsl.builder import Draft, compile_draft, import_text, schema
from dsl.registry import INDICATORS, resolve_indicator
from dsl.rules import OPERATORS, parse_idea
from research_engine.indicators import Bar, indicator_values
from research_engine.market_data import synthetic_market


def test_registry_outputs_all_execute() -> None:
    bars = synthetic_market("NIFTY", date(2026, 11, 27), 260, 42).bars
    assert len({item.id for item in INDICATORS}) == len(INDICATORS)
    for item in INDICATORS:
        for line, token in item.lines.items():
            period = item.parameters[0].default if item.parameters else None
            name = token.format(id=item.id, period=period)
            assert resolve_indicator(name) == (item.id, line, period)
            assert len(indicator_values(name, bars)) == len(bars)


@pytest.mark.parametrize("operator", OPERATORS)
def test_compiles_every_registered_operator(operator: str) -> None:
    draft = import_text(f"Buy NIFTY when close {operator} sma20; exit when RSI > 65")
    result = compile_draft(draft)
    assert not result["errors"]
    assert f"close {operator} sma20" in result["text"]
    assert compile_draft(import_text(result["text"]))["text"] == result["text"]


def test_grouping_and_crossovers_are_causal() -> None:
    draft = import_text(
        "Buy NIFTY when close crosses above 10 and volume > 2 or close < 7; exit when close < 9"
    )
    result = compile_draft(draft)
    assert not result["errors"]
    program = compile_strategy(parse_idea(result["text"]))
    bars = [Bar(v, v, v, v, 3) for v in (11, 10, 12, 6)]
    assert [entry for entry, _ in signals(program, bars)] == [False, False, True, True]
    assert signals(program, bars[:3]) == signals(program, bars)[:3]


def test_presets_round_trip_and_run_real_engine() -> None:
    bars = synthetic_market("NIFTY", date(2026, 11, 27), 320, 42).bars
    for preset in schema()["presets"]:
        result = compile_draft(preset["draft"])
        assert not result["errors"]
        assert compile_draft(import_text(result["text"]))["text"] == result["text"]
        assert len(run_backtest(parse_idea(result["text"]), bars).equity) == len(bars)


def test_reports_invalid_threshold_and_missing_exit() -> None:
    draft = Draft.model_validate(
        {
            "asset": "NIFTY",
            "entry": {
                "items": [{"left": {"id": "rsi"}, "operator": ">", "right": 150}]
            },
            "exit": {"items": []},
        }
    )
    result = compile_draft(draft)
    assert result["errors"].keys() == {"entry", "exit"}
    assert "0 and 100" in result["errors"]["entry"]
