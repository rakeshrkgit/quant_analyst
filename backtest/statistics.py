"""Summarize equal-interval daily equity and completed trades."""

from collections.abc import Sequence
from dataclasses import dataclass
from math import sqrt
from statistics import fmean, stdev

MINIMUM_BACKTEST_SESSIONS = 2

SESSIONS_PER_YEAR = 252


@dataclass(frozen=True)
class Metrics:
    """Headline equity, risk and trade statistics."""

    cagr: float
    total_return: float
    annual_return: float
    win_rate: float
    profit_factor: float | None
    sharpe: float
    sortino: float
    max_drawdown: float
    mar: float | None
    average_trade: float
    trade_count: int


def daily_returns(equity: Sequence[float]) -> list[float]:
    """Compute one-period portfolio returns; insolvency is absorbing."""
    return [
        current / previous - 1 if previous > 0 else 0.0
        for previous, current in zip(equity, equity[1:])
    ]


def drawdowns(equity: Sequence[float]) -> list[float]:
    """Return peak-to-current losses as nonnegative fractions."""
    peak = 0.0
    result = []
    for value in equity:
        peak = max(peak, value)
        result.append(1 - value / peak if peak else 0.0)
    return result


def summarize(equity: Sequence[float], trades: Sequence[float]) -> Metrics:
    """Use a zero cash rate, arithmetic annual returns and 252 daily sessions."""
    returns = daily_returns(equity)
    avg = fmean(returns) if returns else 0.0
    volatility = stdev(returns) if len(returns) > 1 else 0.0
    downside = sqrt(sum(min(value, 0) ** 2 for value in returns) / max(1, len(returns)))
    total = equity[-1] / equity[0] - 1 if equity else 0.0
    years = len(returns) / SESSIONS_PER_YEAR
    cagr = (1 + total) ** (1 / years) - 1 if years else 0.0
    drawdown = max(drawdowns(equity), default=0.0)
    win_rate, profit_factor = _trade_metrics(trades)
    return Metrics(
        cagr,
        total,
        avg * SESSIONS_PER_YEAR,
        win_rate,
        profit_factor,
        _ratio(avg, volatility),
        _ratio(avg, downside),
        drawdown,
        cagr / drawdown if drawdown else None,
        fmean(trades) if trades else 0.0,
        len(trades),
    )


def _ratio(mean: float, deviation: float) -> float:
    return mean / deviation * sqrt(SESSIONS_PER_YEAR) if deviation else 0.0


def _trade_metrics(trades: Sequence[float]) -> tuple[float, float | None]:
    wins = [item for item in trades if item > 0]
    losses = -sum(min(item, 0) for item in trades)
    return len(wins) / len(trades) if trades else 0.0, sum(
        wins
    ) / losses if losses else None
