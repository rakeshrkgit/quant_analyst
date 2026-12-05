import pytest

from backtest.engine import Result, Trade
from backtest.statistics import summarize
from validation.resampling import (
    adjusted_probability,
    bootstrap,
    confidence_interval,
    monte_carlo,
)


def test_trade_order_preserves_endpoint_but_changes_drawdown() -> None:
    trades = (0.2, -0.1, -0.15, 0.3)
    simulation = monte_carlo(trades, seed=17, draws=250)
    assert simulation == monte_carlo(trades, seed=17, draws=250)
    assert len(simulation.curves) == 250
    assert {round(path[-1], 6) for path in simulation.curves} == {1.1934}
    assert simulation.drawdown is not None
    assert simulation.drawdown.low < simulation.drawdown.high
    assert simulation.losing_streak is not None
    assert simulation.losing_streak.high == 2
    assert not monte_carlo((), seed=17).curves


def test_bootstrap_resamples_trade_blocks_and_reports_missing_metrics() -> None:
    equity = (1.0, 1.0, 1.1, 1.1, 1.01)
    trades = (Trade(2, 2, 0.1), Trade(4, 4, 1.01 / 1.1 - 1))
    result = Result(
        equity, trades, summarize(equity, tuple(t.net_return for t in trades)), 21
    )
    intervals = bootstrap(result, draws=250)
    assert intervals == bootstrap(result, draws=250)
    assert intervals["average_trade"] is not None
    assert intervals["average_trade"].low == pytest.approx(trades[1].net_return)
    assert intervals["average_trade"].high == pytest.approx(0.1)
    assert intervals["trade_count"] is not None
    assert intervals["trade_count"].low == intervals["trade_count"].high == 2
    assert all(
        interval is None
        for interval in bootstrap(
            Result((1.0, 1.0), (), summarize((1.0, 1.0), ()), 21)
        ).values()
    )


def test_bonferroni_uses_trial_count_and_stays_bounded() -> None:
    assert adjusted_probability(0.01, 5) == 0.05
    assert adjusted_probability(0.9, 5) == 1.0
    with pytest.raises(ValueError, match="probability"):
        adjusted_probability(-0.1, 5)
    with pytest.raises(ValueError, match="draws"):
        monte_carlo((0.1,), seed=17, draws=0)
    with pytest.raises(ValueError, match="draws"):
        bootstrap(Result((), (), summarize((), ()), 1), draws=0)
    assert confidence_interval(()) is None
