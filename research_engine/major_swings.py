"""Causal major-swing candidates and an independent retrospective timing score."""

from collections.abc import Sequence
from dataclasses import dataclass

from backtest.catalog import FRICTION
from backtest.engine import Trade
from codegen.signals import Signal
from research_engine.catalog_rules import Daily
from research_engine.indicators import Bar

CANDIDATES = (
    "Confirmed pivot reclaim",
    "RSI stretch recovery",
    "Failed breakout reversal",
)
CONTROL = "EMA9/EMA25"


@dataclass(frozen=True)
class Swing:
    """A completed directional leg, used exclusively after trading."""

    start: int
    end: int
    side: int


@dataclass(frozen=True)
class Capture:
    """Endpoint and price-capture counts across completed legs."""

    swings: int
    entries: int
    exits: int
    both: int
    capture: float


def label_swings(prices: Sequence[float], ratio: float = 1.10) -> list[Swing]:
    """Confirm a leg after a reversal of the same high-to-low ratio."""
    if not prices or ratio <= 1:
        raise ValueError("A price path and a swing ratio above one are required")
    start = extreme = low = high = 0
    side = 0
    legs = []
    for i in range(1, len(prices)):
        price = prices[i]
        if side == 0:
            low = i if price < prices[low] else low
            high = i if price > prices[high] else high
            if prices[high] / prices[low] >= ratio:
                start, extreme = (low, high) if low < high else (high, low)
                side = 1 if low < high else -1
        elif (price - prices[extreme]) * side > 0:
            extreme = i
        else:
            reversal = prices[extreme] / price if side == 1 else price / prices[extreme]
            if reversal >= ratio:
                legs.append(Swing(start, extreme, side))
                start, extreme, side = extreme, i, -side
    return legs


def fills(
    bars: Sequence[Bar],
    trade: Trade,
    side: int,
    *,
    friction: float = FRICTION,
    long_allocation: float = 1.0,
) -> tuple[float, float]:
    """Recover the actual pre-friction exit from the engine's net trade return."""
    entry = bars[trade.entry_bar].open
    if side == 1:
        return entry, entry * (1 + friction) * (
            1 + trade.net_return / long_allocation
        ) / (1 - friction)
    return entry, entry * (1 - friction - 2 * trade.net_return) / (1 + friction)


def score_swings(
    bars: Sequence[Bar],
    legs: Sequence[Swing],
    trades: Sequence[Trade],
    side: int,
    *,
    friction: float = FRICTION,
    long_allocation: float = 1.0,
) -> Capture:
    """Score one trade near both endpoints and the best single-trade swing fraction."""
    count = entries = exits = both = 0
    total = 0.0
    prices = [
        (
            trade,
            *fills(
                bars, trade, side, friction=friction, long_allocation=long_allocation
            ),
        )
        for trade in trades
    ]
    for leg in legs:
        if leg.side != side:
            continue
        count += 1
        first, last = bars[leg.start].close, bars[leg.end].close
        width = abs(last - first)
        entry_hit = exit_hit = both_hit = False
        best = 0.0
        for trade, entry, exit_ in prices:
            if trade.exit_bar < leg.start or trade.entry_bar > leg.end:
                continue
            near_entry = (
                trade.entry_bar >= leg.start and abs(entry - first) <= width / 4
            )
            near_exit = trade.exit_bar <= leg.end + 5 and abs(exit_ - last) <= width / 4
            entry_hit |= near_entry
            exit_hit |= near_exit
            both_hit |= near_entry and near_exit
            left = first if trade.entry_bar < leg.start else entry
            right = last if trade.exit_bar > leg.end else exit_
            best = max(best, min(1.0, (right - left) * side / width))
        entries += entry_hit
        exits += exit_hit
        both += both_hit
        total += best
    return Capture(count, entries, exits, both, total)


def _pivot_entries(daily: Daily, side: int) -> list[bool]:
    breakout = daily.trigger("close_breaks_previous_bar(d)", side)
    result = []
    armed: int | None = None
    for i, pivot in enumerate(daily.patterns.events(3, 3)):
        if pivot:
            armed = i if pivot.side == -side else None
        fire = armed is not None and i - armed <= 10 and breakout[i]
        if fire:
            armed = None
        result.append(fire)
    return result


def signals(daily: Daily, rule: str, side: int) -> list[Signal]:
    """Compute mirrored entry and exit signals using only available daily inputs."""
    risk = daily.trigger("dir_lt(close,prior_extreme_price(10,-d),d)", side)
    if rule == CANDIDATES[0]:
        enter = _pivot_entries(daily, side)
        leave = [
            bool(pivot and pivot.side == side) for pivot in daily.patterns.events(3, 3)
        ]
    elif rule == CANDIDATES[1]:
        enter = daily.trigger("cross_dir(RSI(14),side(30,70,d),d)", side)
        leave = daily.trigger("cross_dir(RSI(14),side(70,30,d),-d)", side)
    elif rule == CANDIDATES[2]:
        rule_text = "sweep_and_reclaim(prior_extreme_price(20,-d),d)"
        enter, leave = daily.trigger(rule_text, side), daily.trigger(rule_text, -side)
    elif rule == CONTROL:
        rule_text = "cross_dir(EMA(9),EMA(25),d)"
        return list(
            zip(
                daily.trigger(rule_text, side),
                daily.trigger(rule_text, -side),
                strict=True,
            )
        )
    else:
        raise ValueError(f"Unknown swing rule: {rule}")
    return [
        (entry and not stop, exit_ or stop)
        for entry, exit_, stop in zip(enter, leave, risk, strict=True)
    ]
