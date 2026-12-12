"""Describe concentration, downside and performance in historical regimes."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from math import prod

from backtest.engine import Result
from backtest.options import VOLATILITY_SESSIONS, realized_volatility
from backtest.statistics import (
    MINIMUM_BACKTEST_SESSIONS,
    SESSIONS_PER_YEAR,
    Metrics,
    daily_returns,
)
from research_engine.indicators import Bar
from research_engine.regimes import market_regimes
from validation.resampling import worst_streak

_DRAWDOWN_THRESHOLD = 0.25
_SHARPE_THRESHOLD = 0.5
_CONCENTRATION_THRESHOLD = 0.6


STRESS_WINDOW = 5
HIGH_VOLATILITY_FLOOR = 0.2
CONCENTRATION_TRADE_COUNT = 3
_STRESS_PERIOD_COUNT = 3
_WORST_TRADE_COUNT = 5


@dataclass(frozen=True)
class Segment:
    """Strategy CAGR and sample size for a subset of sessions."""

    label: str
    sessions: int
    cagr: float


@dataclass(frozen=True)
class Stress:
    """A non-overlapping adverse five-session underlying period."""

    start: date
    end: date
    market_return: float
    strategy_return: float


@dataclass(frozen=True)
class Risk:
    """Tail, concentration and conditional performance diagnostics."""

    top_trade_share: float | None
    worst_losing_streak: int
    worst_losses: tuple[float, ...]
    stress_periods: tuple[Stress, ...]
    by_regime: tuple[Segment, ...]
    by_volatility: tuple[Segment, ...]
    by_decade: tuple[Segment, ...]
    traded_regimes: int
    sector: str = "Not applicable to a single underlying"


def _conditional(
    returns: Sequence[float], labels: Sequence[str]
) -> tuple[Segment, ...]:
    values: dict[str, list[float]] = {}
    for value, label in zip(returns, labels, strict=True):
        values.setdefault(label, []).append(value)
    return tuple(
        Segment(
            label,
            len(group),
            prod(1 + value for value in group) ** (SESSIONS_PER_YEAR / len(group)) - 1,
        )
        for label, group in sorted(values.items())
    )


def _stress(
    result: Result, bars: Sequence[Bar], dates: Sequence[date]
) -> tuple[Stress, ...]:
    candidates = sorted(
        (bars[end].close / bars[end - STRESS_WINDOW].close - 1, end)
        for end in range(STRESS_WINDOW, len(bars))
    )
    periods: list[Stress] = []
    occupied: set[int] = set()
    for return_, end in candidates:
        span = set(range(end - STRESS_WINDOW + 1, end + 1))
        if return_ >= 0 or occupied & span:
            continue
        start = end - STRESS_WINDOW
        strategy_return = (
            result.equity[end] / result.equity[start] - 1
            if result.equity[start]
            else 0.0
        )
        periods.append(Stress(dates[start], dates[end], return_, strategy_return))
        occupied.update(span)
        if len(periods) == _STRESS_PERIOD_COUNT:
            break
    return tuple(periods)


def _volatility_regimes(bars: Sequence[Bar]) -> list[str]:
    return [
        "Warm-up"
        if index < VOLATILITY_SESSIONS
        else "High"
        if vol >= HIGH_VOLATILITY_FLOOR
        else "Low"
        for index, vol in enumerate(realized_volatility(bars)[:-1])
    ]


def _occupied_regimes(result: Result, trend: Sequence[str]) -> int:
    occupied_regimes = {
        trend[trade.entry_bar - 1] for trade in result.trades if trade.entry_bar > 0
    } - {"Warm-up"}
    return len(occupied_regimes)


def analyze_risk(result: Result, bars: Sequence[Bar], dates: Sequence[date]) -> Risk:
    """Measure strategy outcomes in lagged market regimes and observed stress periods."""
    if (
        len(result.equity) != len(bars)
        or len(bars) != len(dates)
        or len(bars) < MINIMUM_BACKTEST_SESSIONS
    ):
        raise ValueError("Risk dates, daily bars and equity must align")
    returns = daily_returns(result.equity)
    trades = [trade.net_return for trade in result.trades]
    gains = sorted((value for value in trades if value > 0), reverse=True)
    trend = market_regimes(bars)[1:]
    vol_regime = _volatility_regimes(bars)
    return Risk(
        sum(gains[:CONCENTRATION_TRADE_COUNT]) / sum(gains) if gains else None,
        worst_streak(trades),
        tuple(sorted(value for value in trades if value < 0)[:_WORST_TRADE_COUNT]),
        _stress(result, bars, dates),
        _conditional(returns, trend),
        _conditional(returns, vol_regime),
        _conditional(returns, [f"{day.year // 10 * 10}s" for day in dates[1:]]),
        _occupied_regimes(result, trend),
    )


def suggestions(metrics: Metrics, risk: Risk) -> tuple[str, ...]:
    """Suggest development-only experiments with a measurable trigger."""
    rules = (
        (
            metrics.max_drawdown >= _DRAWDOWN_THRESHOLD,
            f"Drawdown {metrics.max_drawdown:.2%} reached the {_DRAWDOWN_THRESHOLD:.0%} threshold",
            "test an ATR-based exposure filter",
        ),
        (
            metrics.sharpe < _SHARPE_THRESHOLD,
            f"Sharpe {metrics.sharpe:.3f} fell below {_SHARPE_THRESHOLD:g}",
            "test a volatility regime filter",
        ),
        (
            (risk.top_trade_share or 0.0) >= _CONCENTRATION_THRESHOLD,
            f"Trade concentration {(risk.top_trade_share or 0.0):.2%} reached the {_CONCENTRATION_THRESHOLD:.0%} threshold",
            "test a minimum volume filter",
        ),
    )
    return tuple(
        f"{reason}. Suggested development experiment: {proposal}."
        for active, reason, proposal in rules
        if active
    )
