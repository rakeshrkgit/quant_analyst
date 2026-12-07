import pytest

from codegen.signals import compile_strategy, generate, signals, trace_signals
from dsl.rules import Strategy
from research_engine.indicators import Bar, indicator_values


def _bars(closes: list[float]) -> list[Bar]:
    return [
        Bar(close, close + 1, close - 1, close, 100 + i)
        for i, close in enumerate(closes)
    ]


def test_indicator_windows_and_previous_bar_breakouts() -> None:
    bars = _bars([10, 12, 14, 9])
    assert indicator_values("sma2", bars) == [None, 11, 13, 11.5]
    assert indicator_values("ema2", bars) == pytest.approx(
        [None, 11.3333333333, 13.1111111111, 10.3703703704]
    )
    assert indicator_values("rsi2", bars) == pytest.approx(
        [None, None, 100, 28.57142857]
    )
    assert indicator_values("atr2", bars) == [None, 2.5, 2.75, 4.375]
    assert indicator_values("volume", bars) == [100, 101, 102, 103]
    assert indicator_values("rolling_high_2", bars) == [None, None, 12, 14]
    assert indicator_values("rolling_low_2", bars) == [None, None, 10, 12]
    assert indicator_values("donchian_upper_2", bars) == [None, None, 13, 15]
    assert indicator_values("donchian_lower_2", bars) == [None, None, 9, 11]
    assert indicator_values("ema2_slope", bars) == pytest.approx(
        [None, None, 1.7777777778, -2.7407407407]
    )


def test_generated_signal_program_matches_rules_and_warmup() -> None:
    strategy = Strategy(
        entry_conditions=("close > rolling_high_2", "volume > 100"),
        exit_conditions=("close < rolling_low_2",),
    )
    program = compile_strategy(strategy)
    assert generate(strategy) == program.source
    assert "rolling_high_2" in program.operands
    assert signals(program, _bars([10, 12, 14, 9])) == [
        (False, False),
        (False, False),
        (True, False),
        (False, True),
    ]
    assert signals(program, _bars([10, 12, 14, 100]))[:3] == [
        (False, False),
        (False, False),
        (True, False),
    ]
    assert signals(program, []) == []


def test_empty_crossover_trace_has_named_operands_but_no_rows() -> None:
    program = compile_strategy(Strategy(entry_conditions=("ema2 crosses above ema3",)))
    trace = trace_signals(program, [])
    assert "previous:ema2" in trace.operands
    assert trace.inputs == trace.raw == trace.effective == []


@pytest.mark.parametrize(
    "condition",
    [
        "__import__('os') > 0",
        "close[1] > 0",
        "close > open; import os",
        "close + 1 > 0",
    ],
)
def test_codegen_rejects_unsupported_operations(condition: str) -> None:
    with pytest.raises(ValueError, match="comparison"):
        compile_strategy(Strategy(entry_conditions=(condition,)))


def test_flat_prices_give_neutral_rsi_and_invalid_metric_fails() -> None:
    assert indicator_values("rsi2", _bars([10, 10, 10])) == [None, None, 50]
    assert indicator_values("rsi", _bars([10] * 15))[-1] == 50
    assert indicator_values("rsi2", []) == []
    assert indicator_values("atr2", []) == []
    with pytest.raises(ValueError, match="Unknown"):
        indicator_values("invalid", [])


def test_constant_signals_need_no_indicator_history() -> None:
    program = compile_strategy(
        Strategy(entry_conditions=("1 < 2",), exit_conditions=("2 == 2",))
    )
    assert signals(program, _bars([10, 11])) == [(True, True), (True, True)]
