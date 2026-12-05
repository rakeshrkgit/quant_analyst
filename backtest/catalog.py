"""Next-open catalog execution with causal confirmation and bracket orders."""

from collections.abc import Sequence
from dataclasses import dataclass

from backtest.engine import Trade, _Position, _value
from backtest.statistics import Metrics, summarize
from research_engine.indicators import Bar

FRICTION = 0.001
HOLD = {"Close": 10, "Retest": 12, "Higher Timeframe": 30}
REWARD = {"Close": 1.5, "Retest": 2, "Higher Timeframe": 4}
TICK = 0.05


def confirmations(
    bars: Sequence[Bar],
    trigger: Sequence[bool],
    opposite: Sequence[bool],
    weekly: Sequence[float],
    side: int,
    profile: str,
) -> list[int | None]:
    """Return the original trigger index for each confirmed entry."""
    pending: int | None = None
    output = []
    for i, bar in enumerate(bars):
        accepted = None
        if profile == "Retest":
            if pending is not None and (opposite[i] or i - pending > 5):
                pending = None
            if pending is not None:
                level = bars[pending].close
                if (
                    bar.low <= level * 1.003
                    and bar.high >= level * 0.997
                    and (bar.close - level) * side > 0
                ):
                    accepted, pending = pending, None
            elif trigger[i]:
                pending = i
        elif trigger[i] and (profile == "Close" or weekly[i] * side > 0):
            accepted = i
        output.append(accepted)
    return output


@dataclass
class Bracket:
    """Entry and price levels for an open trade."""

    position: _Position
    stop: float
    target: float
    risk: float
    trigger_price: float


def _open(
    bars: Sequence[Bar],
    i: int,
    origin: int,
    cash: float,
    side: int,
    profile: str,
    atr: float,
) -> Bracket | None:
    entry = bars[i].open
    signal = bars[i - 1]
    extreme = signal.low if side == 1 else signal.high
    stop = (
        entry - side * 2 * atr
        if profile == "Higher Timeframe"
        else extreme - side * TICK
    )
    risk = (entry - stop) * side
    if not risk > 0 or stop <= 0:
        return None
    target = entry + side * REWARD[profile] * risk
    return Bracket(
        _Position(i, entry, cash, None), stop, target, risk, bars[origin].close
    )


def _price(bar: Bar, bracket: Bracket, side: int) -> float | None:
    adverse, favorable = (bar.low, bar.high) if side == 1 else (bar.high, bar.low)
    if (bar.open - bracket.stop) * side <= 0:
        return bar.open
    if (bar.open - bracket.target) * side >= 0:
        return bar.open
    if (adverse - bracket.stop) * side <= 0:
        return bracket.stop
    if (favorable - bracket.target) * side >= 0:
        return bracket.target
    return None


def _close_signal(
    bracket: Bracket,
    bar: Bar,
    i: int,
    side: int,
    profile: str,
    opposite: bool,
    weekly: float,
) -> bool:
    if i - bracket.position.bar + 1 >= HOLD[profile]:
        return True
    if profile == "Retest":
        return (bar.close - bracket.trigger_price) * side < 0
    return opposite or (profile == "Higher Timeframe" and weekly * side < 0)


def run(
    bars: Sequence[Bar],
    entries: Sequence[int | None],
    opposite: Sequence[bool],
    weekly: Sequence[float],
    atr: Sequence[float],
    side: int,
    profile: str,
) -> Metrics:
    """Mark after each close and settle bracket, signal, and final exits."""
    trade: Bracket | None = None
    trades: list[Trade] = []
    equity = [1.0]
    exit_next = False
    for i in range(1, len(bars)):
        bar, cash = bars[i], equity[-1]
        origin = entries[i - 1]
        if trade is None and origin is not None and cash > 0:
            trade = _open(bars, i, origin, cash, side, profile, atr[i - 1])
        if trade is not None:
            position = trade.position
            fill = bar.open if exit_next else _price(bar, trade, side)
            cash = _value(position, bar.close, FRICTION, side < 0, closing=False)
            if fill is not None or cash == 0 or i == len(bars) - 1:
                cash = _value(
                    position,
                    bar.close if fill is None else fill,
                    FRICTION,
                    side < 0,
                    closing=True,
                )
                trades.append(
                    Trade(position.bar, i, cash / position.starting_equity - 1)
                )
                trade, exit_next = None, False
            else:
                exit_next = _close_signal(
                    trade, bar, i, side, profile, opposite[i], weekly[i]
                )
                favorable = bar.high if side == 1 else bar.low
                if (
                    profile == "Higher Timeframe"
                    and (favorable - position.entry) * side >= 1.5 * trade.risk
                ):
                    trade.stop = position.entry
        equity.append(cash)
    return summarize(equity, [trade.net_return for trade in trades])
