"""Apply close-based breakeven and trailing stop amendments."""

from math import floor

from backtest.managed_market import Market
from backtest.managed_state import Lot
from dsl.risk import Distance, Trail
from research_engine.indicators import Bar


def _ratchet(lot: Lot, level: float, reason: str, side: int) -> None:
    if level > 0 and (lot.stop is None or (level - lot.stop) * side > 0):
        lot.stop, lot.reason = level, reason


def _activated(
    market: Market, lot: Lot, spec: Distance | None, index: int, price: float
) -> bool:
    if spec is None:
        return True
    threshold = market.distance(spec, lot.entry, lot.initial_risk, index)
    return threshold is not None and (price - lot.entry) * market.side >= threshold


def _trailing_level(market: Market, lot: Lot, index: int, trail: Trail) -> float | None:
    side = market.side
    if trail.kind in {"ema", "sma"}:
        level = market.indicator(trail.kind, trail.period, index)
    elif trail.kind == "step":
        steps = floor((lot.anchor - lot.entry) * side / trail.step_trigger)
        base = lot.entry - side * (lot.initial_risk or trail.value)
        level = base + side * steps * trail.value
    else:
        distance = market.distance(trail, lot.anchor, lot.initial_risk, index)
        level = lot.anchor - side * distance if distance is not None else None
    return level


def _adjust_breakeven(market: Market, lot: Lot, index: int, favourable: float) -> None:
    risk, side = market.risk, market.side
    breakeven = risk.breakeven
    if risk.breakeven_after_first and any(
        fill.reason == "take profit" for fill in lot.fills
    ):
        _ratchet(lot, lot.entry, "breakeven stop", side)
    if breakeven and _activated(market, lot, breakeven.trigger, index, favourable):
        _ratchet(
            lot, lot.entry + side * breakeven.offset_points, "breakeven stop", side
        )


def trail(market: Market, lot: Lot, index: int, bar: Bar) -> None:
    """Amend stop levels using only the just-completed session."""
    risk, side = market.risk, market.side
    favourable = bar.high if side == 1 else bar.low
    _adjust_breakeven(market, lot, index, favourable)
    trail = risk.trail
    if trail is None:
        return
    basis = bar.close if trail.basis == "close" else favourable
    lot.anchor = max(lot.anchor, basis) if side == 1 else min(lot.anchor, basis)
    lot.trailing_active = lot.trailing_active or _activated(
        market, lot, trail.activation, index, lot.anchor
    )
    if not lot.trailing_active:
        return
    level = _trailing_level(market, lot, index, trail)
    if level is not None:
        _ratchet(lot, level, "trailing stop", side)
