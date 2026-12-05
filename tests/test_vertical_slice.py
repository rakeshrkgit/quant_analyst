import pytest

from dsl.rules import Strategy
from research_engine.vertical import generate, run_ema_slice, signals


def test_ema_idea_to_executable_signal_to_next_open_trade() -> None:
    closes = [100.0] * 200 + [150.0, 150.0, 1.0, 90.0]
    opens = [100.0] * 200 + [101.0, 120.0, 140.0, 150.0]
    strategy, source, result = run_ema_slice("EMA50 > EMA200", opens, closes)

    assert strategy.asset == "NIFTY"
    assert strategy.strategy_type == "LONG_EQUITY"
    assert strategy.entry_conditions == ("ema50 > ema200",)
    assert strategy.exit_conditions == ("ema50 < ema200",)
    assert source == generate(strategy)
    assert signals(strategy, closes)[:199] == [(False, False)] * 199
    assert [(trade.entry_bar, trade.exit_bar) for trade in result.trades] == [
        (201, 203)
    ]
    assert result.total_return == pytest.approx(
        (150.0 * (1 - 0.001)) / (120.0 * (1 + 0.001)) - 1
    )


def test_ema_signal_is_causal_and_costs_reduce_returns() -> None:
    prefix = [100.0] * 200 + [150.0, 150.0, 1.0]
    strategy = Strategy()
    assert signals(strategy, []) == []
    assert signals(strategy, prefix + [2000.0])[:-1] == signals(strategy, prefix)
    prices = [100.0] * 201 + [120.0, 140.0, 150.0]
    base = run_ema_slice("EMA50 > EMA200", prices, prefix + [100.0])[2]
    expensive = run_ema_slice(
        "EMA50 > EMA200", prices, prefix + [100.0], costs_bps=100, slippage_bps=100
    )[2]
    assert expensive.total_return < base.total_return


def test_slice_rejects_unsupported_inputs() -> None:
    with pytest.raises(ValueError, match="supported"):
        run_ema_slice("unrecognized idea", [1.0, 1.0], [1.0, 1.0])
    with pytest.raises(ValueError, match="align"):
        run_ema_slice("EMA50 > EMA200", [1.0], [1.0, 1.0])
    with pytest.raises(ValueError, match="positive"):
        run_ema_slice("EMA50 > EMA200", [1.0, -1.0], [1.0, 1.0])
    with pytest.raises(ValueError, match="cost"):
        run_ema_slice("EMA50 > EMA200", [1.0, 1.0], [1.0, 1.0], costs_bps=-1)
    with pytest.raises(ValueError, match="expected"):
        generate(Strategy(entry_conditions=("unsupported",)))
