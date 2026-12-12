"""Fixed causal swing ablations and execution measurements."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from math import exp, isfinite

from backtest.engine import Result, Trade, prepare_execution
from backtest.statistics import summarize
from codegen.signals import Signal
from dsl.rules import Parameters, Strategy
from research_engine.catalog_rules import Daily
from research_engine.indicators import Bar
from research_engine.major_swings import (
    CANDIDATES,
    CONTROL,
    Capture,
    fills,
    label_swings,
    score_swings,
    signals,
)

FAILED = CANDIDATES[2]
BUY_HOLD = "Buy and hold"
VARIANTS = (
    (CONTROL, "Original"),
    (FAILED, "Original"),
    *(
        (entry, exit_)
        for entry in (CONTROL, FAILED)
        for exit_ in ("Chandelier", "Adverse pivot")
    ),
    ("EMA20 reclaim unfiltered", "Chandelier"),
    ("EMA20 reclaim filtered", "Chandelier"),
)


@dataclass(frozen=True)
class StudyResult:
    """Trading metrics and independently scored timing for one partition."""

    result: Result
    timing: Capture
    exposure: float
    giveback: float | None
    spanning: int


def _chandelier_close(
    active: bool, bar: Bar, atr: float, side: int, extreme: float, stop: float
) -> tuple[float, float, bool]:
    if not active:
        return extreme, stop, False
    extreme = max(extreme, bar.high if side == 1 else -bar.low)
    if not isfinite(atr):
        return extreme, stop, False
    stop = max(stop, extreme - 3 * atr)
    return extreme, stop, side * bar.close <= stop


def chandelier(
    bars: Sequence[Bar], entries: Sequence[bool], atr: Sequence[float], side: int
) -> list[Signal]:
    """Trail favorable prices only while the simulated next-open position is active."""
    active = False
    pending: Signal = False, False
    extreme = stop = float("-inf")
    flags = []
    for i, bar in enumerate(bars):
        if active and pending[1]:
            active = False
        elif not active and pending[0]:
            active = True
            extreme = stop = float("-inf")
        extreme, stop, leave = _chandelier_close(
            active, bar, atr[i], side, extreme, stop
        )
        pending = (entries[i] and isfinite(atr[i]), leave)
        flags.append(pending)
    return flags


def borrow_adjust(result: Result, dates: Sequence[date], annual_rate: float) -> Result:
    """Apply a multiplicative financing drag scaled to 50% exposure and holding days."""
    if not annual_rate:
        return result
    equity = list(result.equity)
    trades = []
    factor = 1.0
    cursor = 0
    for trade in result.trades:
        start, end = trade.entry_bar, trade.exit_bar
        for i in range(cursor, start):
            equity[i] *= factor
        for i in range(start, end + 1):
            equity[i] *= factor * exp(
                -annual_rate * 0.5 * (dates[i] - dates[start]).days / 365
            )
        charge = exp(-annual_rate * 0.5 * (dates[end] - dates[start]).days / 365)
        factor *= charge
        trades.append(replace(trade, net_return=(1 + trade.net_return) * charge - 1))
        cursor = end + 1
    for i in range(cursor, len(equity)):
        equity[i] *= factor
    return Result(
        tuple(equity),
        tuple(trades),
        summarize(equity, [t.net_return for t in trades]),
        result.seed,
    )


def _flags(
    daily: Daily, rule: tuple[str, str], side: int, start: int, end: int
) -> list[Signal]:
    entry, exit_ = rule
    if entry == BUY_HOLD:
        return [(True, False)] + [(False, False)] * (end - start - 1)
    if entry in (CONTROL, FAILED):
        original = signals(daily, entry, side)[start:end]
        if exit_ == "Original":
            return original
        enter = [flag[0] for flag in original]
    else:
        enter = daily.trigger("pullback_reclaim(close,EMA(20),5,d)", side)[start:end]
        if entry.endswith(" filtered"):
            regime = daily.trigger(
                "dir_gt(close,EMA(200),d) AND dir_gt(slope(EMA(200),20),0,d)", side
            )[start:end]
            enter = [a and b for a, b in zip(enter, regime, strict=True)]
    if exit_ == "Adverse pivot":
        leave = daily.trigger("dir_lt(close,latest_confirmed_level(3,3,-d),d)", side)[
            start:end
        ]
        return list(zip(enter, leave, strict=True))
    return chandelier(
        daily.market.bars[start:end],
        enter,
        list(daily.indicator("atr", 22)[start:end]),
        side,
    )


def _gain_giveback(
    bars: Sequence[Bar],
    trades: Sequence[Trade],
    side: int,
    bps: float,
    allocation: float,
) -> float | None:
    excursion = giveback = 0.0
    for trade in trades:
        entry, exit_ = fills(
            bars, trade, side, friction=bps / 10000, long_allocation=allocation
        )
        observed = bars[trade.entry_bar : trade.exit_bar]
        mfe = max(
            (
                (bar.high - entry) if side == 1 else (entry - bar.low)
                for bar in observed
            ),
            default=0,
        )
        if mfe > 0:
            excursion += mfe / entry
            giveback += max(0.0, mfe - side * (exit_ - entry)) / entry
    return giveback / excursion if excursion else None


def _execute_variant(
    daily: Daily,
    bars: Sequence[Bar],
    rule: tuple[str, str],
    side: int,
    start: int,
    end: int,
    bps: float,
) -> tuple[Result, float]:
    parameters = Parameters(costs_bps=bps / 2, slippage_bps=bps / 2)
    strategy = Strategy(
        asset=daily.market.asset,
        parameters=parameters,
        strategy_type="LONG_EQUITY" if side == 1 else "SHORT_EQUITY",
    )
    allocation = 1.0 if rule[0] == BUY_HOLD else 0.5
    engine = prepare_execution(bars, strategy, long_allocation=allocation)
    raw = engine.run(_flags(daily, rule, side, start, end), 42)
    return raw, allocation


def evaluate(
    daily: Daily,
    rule: tuple[str, str],
    side: int,
    start: int,
    end: int,
    bps: float,
    borrow: float,
) -> StudyResult:
    """Execute one fixed rule and score completed trades after the fact."""
    bars = daily.market.bars[start:end]
    raw, allocation = _execute_variant(daily, bars, rule, side, start, end, bps)
    labels = label_swings([bar.close for bar in bars])
    timing = score_swings(
        bars, labels, raw.trades, side, friction=bps / 10000, long_allocation=allocation
    )
    giveback = _gain_giveback(bars, raw.trades, side, bps, allocation)
    spanning = sum(
        any(t.entry_bar < leg.start and t.exit_bar > leg.end for t in raw.trades)
        for leg in labels
        if leg.side == side
    )
    result = (
        borrow_adjust(raw, daily.market.dates[start:end], borrow) if side == -1 else raw
    )
    exposure = (
        allocation * sum(t.exit_bar - t.entry_bar for t in raw.trades) / (len(bars) - 1)
    )
    return StudyResult(result, timing, exposure, giveback, spanning)
