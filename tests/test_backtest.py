import pytest

from backtest.engine import execute, run_backtest
from backtest.statistics import summarize
from dsl.rules import Parameters, Strategy
from research_engine.indicators import Bar


def _market(prices: list[float]) -> list[Bar]:
    return [Bar(price, price, price, price, 1) for price in prices]


def test_long_mark_to_market_and_next_open_fill() -> None:
    bars = _market([10, 11, 13, 15, 16])
    bars[2] = Bar(12, 13, 12, 13, 1)
    strategy = Strategy(
        entry_conditions=("close > 10",),
        exit_conditions=("close > 13",),
        parameters=Parameters(costs_bps=0, slippage_bps=0),
    )
    result = run_backtest(strategy, bars, seed=17)
    assert result.seed == 17
    assert result.equity == pytest.approx([1, 1, 13 / 12, 15 / 12, 16 / 12])
    assert [(trade.entry_bar, trade.exit_bar) for trade in result.trades] == [(2, 4)]
    assert result.metrics.total_return == pytest.approx(1 / 3)
    assert result.metrics.trade_count == 1


def test_short_is_fully_collateralized_and_exposure_is_bounded() -> None:
    flags = [(True, False), (False, False), (False, False)]
    assets = _market([100, 100, 50])
    result = execute(assets, flags, Strategy(strategy_type="SHORT_EQUITY"), 42)
    assert result.trades[0].net_return == pytest.approx(0.24925)
    assert result.trades[0].exit_bar == 2
    busted = execute(
        _market([100, 100, 400]), flags, Strategy(strategy_type="SHORT_EQUITY"), 42
    )
    assert busted.equity[-1] == 0.0


def test_costs_and_no_last_bar_lookahead() -> None:
    flags = [(True, False), (False, True), (True, False)]
    bars = _market([10, 10, 11])
    free = execute(
        bars, flags, Strategy(parameters=Parameters(costs_bps=0, slippage_bps=0)), 1
    )
    paid = execute(bars, flags, Strategy(), 1)
    assert len(paid.trades) == 1
    assert paid.metrics.total_return < free.metrics.total_return
    assert (
        execute(bars, [(False, False)] * 2 + [(True, False)], Strategy(), 1).trades
        == ()
    )


def test_metrics_have_expected_sign_and_empty_case() -> None:
    metrics = summarize((1.0, 1.1, 0.88, 1.0), (0.1, -0.2, 0.12))
    assert metrics.total_return == pytest.approx(0)
    assert metrics.cagr == pytest.approx(0)
    assert metrics.max_drawdown == pytest.approx(0.2)
    assert metrics.win_rate == pytest.approx(2 / 3)
    assert metrics.average_trade == pytest.approx(0.02 / 3)
    assert metrics.profit_factor == pytest.approx(1.1)
    assert metrics.mar == pytest.approx(0)
    assert metrics.annual_return > 0
    assert metrics.sharpe > 0
    assert metrics.sortino > 0
    empty = summarize((), ())
    assert empty.profit_factor is None
    assert empty.trade_count == 0
    assert empty.sharpe == 0


def test_bad_inputs_fail() -> None:
    with pytest.raises(ValueError, match="align"):
        execute(_market([1, 2]), [], Strategy(), 10)
    with pytest.raises(ValueError, match="positive"):
        execute(_market([1, 0]), [(False, False)] * 2, Strategy(), 10)
    with pytest.raises(ValueError, match="OHLC"):
        execute([Bar(2, 1, 1, 2, 10)] * 2, [(False, False)] * 2, Strategy(), 10)
    with pytest.raises(ValueError, match="below 100%"):
        execute(
            _market([1, 2]),
            [(False, False)] * 2,
            Strategy(parameters=Parameters(costs_bps=10_000)),
            10,
        )
    assert (
        execute(
            _market([1, 2]),
            [(False, False)] * 2,
            Strategy(strategy_type="OPTIONS_PUT"),
            10,
        ).trades
        == ()
    )
