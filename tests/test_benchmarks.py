from random import Random

import pytest

from backtest.engine import run_backtest
from backtest.statistics import summarize
from benchmarks.comparison import assess, compare, random_schedule
from dsl.rules import Parameters, Strategy
from research_engine.indicators import Bar


def _bars(prices: list[float]) -> list[Bar]:
    return [Bar(price, price, price, price, 10) for price in prices]


def test_random_schedules_match_duration_count_and_bounds() -> None:
    a = Random(42)
    b = Random(42)
    schedules = [random_schedule((1, 3, 2, 0), 30, a) for _ in range(50)]
    assert schedules == [random_schedule((1, 3, 2, 0), 30, b) for _ in range(50)]
    assert len(set(schedules)) > 1
    for schedule in schedules:
        assert sorted(end - start for start, end in schedule) == [0, 1, 2, 3]
        assert schedule[-1] == (29, 29)
        assert all(left[1] < right[0] for left, right in zip(schedule, schedule[1:]))
        assert all(1 <= start <= end < 30 for start, end in schedule)
    with pytest.raises(ValueError, match="fit"):
        random_schedule((3,), 3, a)
    with pytest.raises(ValueError, match="fit"):
        random_schedule((0, 0), 10, a)


def test_buy_hold_math_and_seeded_matched_runs() -> None:
    bars = _bars([100, 100, 110, 121, 133.1, 146.41])
    strategy = Strategy(
        entry_conditions=("close > 100",),
        exit_conditions=("close > 125",),
        parameters=Parameters(costs_bps=0, slippage_bps=0),
    )
    result = run_backtest(strategy, bars)
    benchmark = compare(strategy, bars, result)
    assert benchmark.buy_and_hold.total_return == pytest.approx(0.4641)
    assert benchmark.random_runs == 1000
    assert benchmark == compare(strategy, bars, result)
    assert 0 <= benchmark.cagr_percentile <= 100
    assert 0 < benchmark.random_p <= 1


def test_same_ema_and_option_context_are_labeled() -> None:
    bars = _bars([100.0] * 20)
    strategy = Strategy()
    baseline = compare(strategy, bars, run_backtest(strategy, bars))
    assert baseline.ema_note == "N/A (same strategy)"
    assert baseline.verdict == "Inconclusive"
    options = Strategy(strategy_type="OPTIONS_PUT")
    baseline = compare(options, bars, run_backtest(options, bars))
    assert baseline.buy_and_hold_context
    assert baseline.random_runs == 1000


def test_verdict_uses_return_risk_adjustment_and_random_rank() -> None:
    high = summarize([1, 1.1, 1.3, 1.8], ())
    low = summarize([1, 0.9, 0.95, 0.8], ())
    assert assess(high, low, 99, 99).verdict == "Outperforms"
    assert assess(low, high, 1, 1).verdict == "Underperforms"
    assert assess(high, low, 99, 50).verdict == "Inconclusive"
    assert assess(high, high, 99, 99).verdict == "Inconclusive"


def test_random_entries_show_no_edge_on_flat_data_and_pay_costs() -> None:
    bars = _bars([100.0] * 25)
    free = Strategy(
        entry_conditions=("close > 50",),
        exit_conditions=("close < 50",),
        parameters=Parameters(costs_bps=0, slippage_bps=0),
    )
    paid = free.model_copy(update={"parameters": Parameters()})
    for seed in (5, 7, 17):
        free_benchmark = compare(free, bars, run_backtest(free, bars, seed))
        paid_benchmark = compare(paid, bars, run_backtest(paid, bars, seed))
        assert free_benchmark.random_median_cagr == 0
        assert paid_benchmark.random_median_cagr < 0
        assert paid_benchmark.sharpe_percentile == 50


def test_modeled_put_baseline_preserves_expiry_holding_period() -> None:
    bars = _bars([100.0] * 30)
    strategy = Strategy(
        strategy_type="OPTIONS_PUT",
        entry_conditions=("close > 50",),
        exit_conditions=("close < 50",),
    )
    benchmark = compare(strategy, bars, run_backtest(strategy, bars))
    assert benchmark.random_runs == 1000
    assert benchmark.buy_and_hold_context
