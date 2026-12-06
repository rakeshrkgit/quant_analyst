"""Seeded trade-order simulation, trade-block confidence intervals and adjustment."""

from collections.abc import Sequence
from dataclasses import dataclass, fields
from itertools import accumulate, chain, groupby, repeat
from math import ceil, floor
from random import Random

from backtest.engine import Result
from backtest.statistics import Metrics, daily_returns, drawdowns, summarize


@dataclass(frozen=True)
class Interval:
    """Equal-tail empirical interval."""

    low: float
    high: float


@dataclass(frozen=True)
class MonteCarlo:
    """Simulated wealth paths and 95% intervals for path-dependent risk."""

    curves: tuple[tuple[float, ...], ...]
    drawdown: Interval | None
    losing_streak: Interval | None


def worst_streak(returns: Sequence[float]) -> int:
    """Count the longest consecutive run of negative returns."""
    return max(
        (
            sum(1 for _ in group)
            for loss, group in groupby(returns, lambda r: r < 0)
            if loss
        ),
        default=0,
    )


def _equity(returns: Sequence[float]) -> tuple[float, ...]:
    return tuple(
        accumulate(returns, lambda wealth, move: wealth * (1 + move), initial=1.0)
    )


def _quantile(ordered: Sequence[float], p: float) -> float:
    position = (len(ordered) - 1) * p
    lower, upper = floor(position), ceil(position)
    return ordered[lower] + (position - lower) * (ordered[upper] - ordered[lower])


def confidence_interval(values: Sequence[float]) -> Interval | None:
    """Return a linear-interpolated empirical 95% interval or missing for no sample."""
    if not values:
        return None
    ordered = sorted(values)
    return Interval(_quantile(ordered, 0.025), _quantile(ordered, 0.975))


def monte_carlo(
    returns: Sequence[float], *, seed: int, draws: int = 2000
) -> MonteCarlo:
    """Permute complete trades; terminal return stays fixed while path risk changes."""
    if draws < 1:
        raise ValueError("Monte Carlo draws must be positive")
    if not returns:
        return MonteCarlo((), None, None)
    rng = Random(seed)
    reuse = list(returns)
    curves = []
    losses = []
    streaks = []
    for _ in range(draws):
        rng.shuffle(reuse)
        equity = _equity(reuse)
        curves.append(equity)
        losses.append(max(drawdowns(equity)))
        streaks.append(worst_streak(reuse))
    return MonteCarlo(
        tuple(curves), confidence_interval(losses), confidence_interval(streaks)
    )


def _record_sample(samples: dict[str, list[float]], metrics: Metrics) -> None:
    for name, values in samples.items():
        value = getattr(metrics, name)
        if value is not None:
            values.append(float(value))


def _sample_blocks(selected: list[tuple[list[float], float]], idle: int) -> Metrics:
    cash_and_trades = [
        *chain.from_iterable(block for block, _ in selected),
        *repeat(0.0, idle),
    ]
    return summarize(_equity(cash_and_trades), [value for _, value in selected])


def bootstrap(result: Result, *, draws: int = 500) -> dict[str, Interval | None]:
    """Resample completed trade blocks, including daily returns and idle cash sessions."""
    if draws < 1:
        raise ValueError("Bootstrap draws must be positive")
    samples: dict[str, list[float]] = {field.name: [] for field in fields(Metrics)}
    daily = daily_returns(result.equity)
    blocks = [
        (daily[trade.entry_bar - 1 : trade.exit_bar], trade.net_return)
        for trade in result.trades
    ]
    if not blocks:
        return dict.fromkeys(samples)
    idle = len(daily) - sum(len(block) for block, _ in blocks)
    rng = Random(result.seed)
    for _ in range(draws):
        selected = rng.choices(blocks, k=len(blocks))
        metrics = _sample_blocks(selected, idle)
        _record_sample(samples, metrics)
    return {name: confidence_interval(values) for name, values in samples.items()}


def bootstrap_portfolio(
    result: Result, *, draws: int = 500
) -> dict[str, Interval | None]:
    """Resample contiguous portfolio returns without double-counting concurrent lots."""
    if draws < 1:
        raise ValueError("Bootstrap draws must be positive")
    samples: dict[str, list[float]] = {field.name: [] for field in fields(Metrics)}
    if not result.trades:
        return dict.fromkeys(samples)
    daily = daily_returns((1.0, *result.equity))
    width = min(5, len(daily))
    starts = range(len(daily) - width + 1)
    trades = [trade.net_return for trade in result.trades]
    rng = Random(result.seed)
    for _ in range(draws):
        indices = rng.choices(starts, k=ceil(len(daily) / width))
        moves = [move for index in indices for move in daily[index : index + width]][
            : len(daily)
        ]
        metrics = summarize(_equity(moves), rng.choices(trades, k=len(trades)))
        _record_sample(samples, metrics)
    return {name: confidence_interval(values) for name, values in samples.items()}


def adjusted_probability(p: float, variants: int) -> float:
    """Apply Bonferroni adjustment for selection among distinct evaluated variants."""
    if not 0 <= p <= 1 or variants < 1:
        raise ValueError(
            "Expected a probability in [0, 1] and a positive variant count"
        )
    return min(1.0, p * variants)
