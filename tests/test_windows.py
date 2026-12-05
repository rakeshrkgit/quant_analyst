import pytest

from dsl.rules import Parameters, Strategy
from research_engine.indicators import Bar
from validation.windows import run_period, split_index, walk_forward


def _bars(prices: list[float]) -> list[Bar]:
    return [Bar(price, price, price, price, 10) for price in prices]


def test_final_holdout_is_last_thirty_percent() -> None:
    assert split_index(100) == 70
    assert split_index(11) == 7
    assert split_index(4) == 2
    with pytest.raises(ValueError, match="two"):
        split_index(3)


def test_rolling_windows_fit_on_train_only() -> None:
    bars = _bars([float(i) for i in range(1, 25)])
    seen: list[list[float]] = []

    def fit(strategy: Strategy, training: tuple[Bar, ...]) -> Strategy:
        seen.append([bar.close for bar in training])
        return strategy

    results = walk_forward(
        Strategy(), bars, 4, train_sessions=8, test_sessions=4, fit=fit
    )
    assert [(r.train_start, r.test_start, r.test_end) for r in results] == [
        (0, 8, 12),
        (4, 12, 16),
        (8, 16, 20),
        (12, 20, 24),
    ]
    assert seen == [
        [float(i) for i in range(start, start + 8)] for start in (1, 5, 9, 13)
    ]
    assert all(
        fit_prices[-1] < bars[row.test_start].close
        for fit_prices, row in zip(seen, results, strict=True)
    )
    assert (
        walk_forward(Strategy(), bars[:8], 4, train_sessions=8, test_sessions=4) == ()
    )
    with pytest.raises(ValueError, match="two"):
        walk_forward(Strategy(), bars, 4, train_sessions=0)


def test_window_has_past_indicator_context_without_prior_positions() -> None:
    bars = _bars([100.0] * 200 + [150.0, 151.0, 152.0, 153.0])
    strategy = Strategy(parameters=Parameters(costs_bps=0, slippage_bps=0))
    result = run_period(strategy, bars, 200, 204, 7)
    assert len(result.equity) == 4 and result.equity[0] == 1.0
    assert result.trades[0].entry_bar == 1
    assert result.metrics.total_return == pytest.approx(153 / 151 - 1)
    assert run_period(strategy, bars + _bars([100_000]), 200, 204, 7) == result
    with pytest.raises(ValueError, match="range"):
        run_period(strategy, bars, 200, 205, 7)
