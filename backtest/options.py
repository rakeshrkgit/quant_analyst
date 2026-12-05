"""Causal Black–Scholes proxy pricing for long options."""

from collections.abc import Sequence
from dataclasses import dataclass
from math import erf, exp, log, sqrt
from statistics import stdev

from backtest.statistics import SESSIONS_PER_YEAR, daily_returns
from research_engine.indicators import Bar

OPTION_EXPIRY_SESSIONS = 21
OPTION_ALLOCATION = 0.10
VOLATILITY_SESSIONS = 20
RISK_FREE_RATE = 0.05


def black_scholes(
    spot: float,
    strike: float,
    years: float,
    volatility: float,
    rate: float,
    *,
    put: bool,
) -> float:
    """Price a European option without dividends, including intrinsic value at expiry."""
    if years <= 0:
        return max(strike - spot if put else spot - strike, 0.0)
    spread = volatility * sqrt(years)
    d1 = (log(spot / strike) + (rate + volatility**2 / 2) * years) / spread
    d2 = d1 - spread
    discount = strike * exp(-rate * years)
    if put:
        return max(0.0, discount * _normal(-d2) - spot * _normal(-d1))
    return max(0.0, spot * _normal(d1) - discount * _normal(d2))


def _normal(value: float) -> float:
    return (1 + erf(value / sqrt(2))) / 2


def realized_volatility(bars: Sequence[Bar]) -> list[float]:
    """Use 20 completed daily returns with a 5% floor and 20% warm-up proxy."""
    returns = daily_returns([bar.close for bar in bars])
    result = [0.2] * min(VOLATILITY_SESSIONS, len(bars))
    result.extend(
        max(
            0.05,
            stdev(returns[index - VOLATILITY_SESSIONS : index])
            * sqrt(SESSIONS_PER_YEAR),
        )
        for index in range(VOLATILITY_SESSIONS, len(bars))
    )
    return result


@dataclass(frozen=True)
class Contract:
    """At-the-money European contract opened for a fixed number of sessions."""

    strike: float
    expires: int
    put: bool

    def price(self, spot: float, bar: int, volatility: float) -> float:
        """Mark an option at the supplied causal inputs."""
        return black_scholes(
            spot,
            self.strike,
            (self.expires - bar) / SESSIONS_PER_YEAR,
            volatility,
            RISK_FREE_RATE,
            put=self.put,
        )
