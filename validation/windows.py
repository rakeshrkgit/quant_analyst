"""Chronological development windows and final holdout boundaries."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from backtest.engine import Result, execute
from backtest.statistics import MINIMUM_BACKTEST_SESSIONS, SESSIONS_PER_YEAR, Metrics
from codegen.signals import compile_strategy, signals
from dsl.rules import Strategy
from research_engine.indicators import Bar

Fit = Callable[[Strategy, tuple[Bar, ...]], Strategy]


@dataclass(frozen=True)
class WalkResult:
    """An adjacent training/test split and metrics measured only on its test part."""

    train_start: int
    test_start: int
    test_end: int
    metrics: Metrics


def split_index(sessions: int) -> int:
    """Return the exclusive development boundary, reserving the final 30%."""
    development = sessions * 7 // 10
    if min(development, sessions - development) < MINIMUM_BACKTEST_SESSIONS:
        raise ValueError("Development and holdout each require at least two sessions")
    return development


def run_period(
    strategy: Strategy,
    bars: Sequence[Bar],
    start: int,
    end: int,
    seed: int,
) -> Result:
    """Backtest an exclusive-ended window with causal indicators and a fresh position."""
    if not 0 <= start < end <= len(bars) or end - start < MINIMUM_BACKTEST_SESSIONS:
        raise ValueError("Invalid backtest range")
    history = bars[:end]
    flags = signals(compile_strategy(strategy), history)
    return execute(
        history[start:], flags[start:], strategy, seed, history=history[:start]
    )


def walk_forward(
    strategy: Strategy,
    development: Sequence[Bar],
    seed: int,
    *,
    train_sessions: int = 7 * SESSIONS_PER_YEAR,
    test_sessions: int = SESSIONS_PER_YEAR,
    fit: Fit | None = None,
) -> tuple[WalkResult, ...]:
    """Roll adjacent train/test windows wholly within development data."""
    if min(train_sessions, test_sessions) < MINIMUM_BACKTEST_SESSIONS:
        raise ValueError("Training and test windows each require at least two sessions")
    windows = []
    width = train_sessions + test_sessions
    for start in range(0, len(development) - width + 1, test_sessions):
        test_start = start + train_sessions
        test_end = test_start + test_sessions
        candidate = (
            strategy
            if fit is None
            else fit(strategy, tuple(development[start:test_start]))
        )
        result = run_period(candidate, development, test_start, test_end, seed)
        windows.append(WalkResult(start, test_start, test_end, result.metrics))
    return tuple(windows)
