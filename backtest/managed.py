"""Execute versioned risk settings on daily equity bars."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from math import floor

from backtest.engine import ExitFill, Result, Trade
from backtest.statistics import summarize
from codegen.signals import Signal
from dsl.risk import Distance, Risk
from research_engine.indicators import Bar, Values, indicator_values


@dataclass
class Lot:
    """One independently managed entry, with realised and remaining quantity."""

    index: int
    entry: float
    equity: float
    qty: float
    remaining: float
    pnl: float
    stop: float | None
    initial_risk: float | None
    targets: list[tuple[float, float]]
    anchor: float
    reason: str = "stop loss"
    mae: float = 0
    mfe: float = 0
    trailing_active: bool = False
    target_fraction: float = 0
    fills: list[ExitFill] = field(default_factory=list)


@dataclass
class Account:
    """Realised cash, open lots and entry eligibility for one simulation."""

    cash: float
    peak: float
    lots: list[Lot] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)
    warnings: int = 0
    stopped: int = -1000
    fresh_required: bool = False
    killed: bool = False
    streak: int = 0
    pause_until: int = -1
    daily_block: int = -1
    adds: int = 0
    skipped_levels: int = 0
    late_trail: bool = False


@dataclass(frozen=True)
class Market:
    """Signed price conventions and causally prepared indicator series."""

    bars: Sequence[Bar]
    risk: Risk
    side: int
    series: dict[str, Values]
    offset: int = 0

    def indicator(self, kind: str, period: int, index: int) -> float | None:
        """Read the indicator as of the supplied session."""
        return (
            self.series[f"{kind}{period}"][index + self.offset]
            if index + self.offset >= 0
            else None
        )

    def distance(
        self, spec: Distance, entry: float, initial: float | None, index: int
    ) -> float | None:
        """Convert a relative threshold into points using known data."""
        if spec.kind == "percent":
            return entry * spec.value / 100
        if spec.kind == "r":
            return initial * spec.value if initial is not None else None
        if spec.kind == "atr":
            atr = self.indicator("atr", spec.period, index)
            return atr * spec.value if atr is not None else None
        return spec.value

    def fill(self, price: float, direction: int) -> float:
        """Apply adverse slippage to an executable OHLC quote."""
        ex = self.risk.execution
        slip = (
            price * ex.slippage / 100 if ex.slippage_unit == "percent" else ex.slippage
        )
        if price + direction * slip <= 0:
            raise ValueError(
                "Slippage exceeds a fill price. Reduce the points setting."
            )
        return price + direction * slip

    def fee(self, price: float, qty: float) -> float:
        """Apply the configured brokerage and transaction charge per order."""
        ex = self.risk.execution
        return ex.brokerage + price * qty * ex.transaction_pct / 100


def prepare(
    bars: Sequence[Bar], risk: Risk, short: bool, history: Sequence[Bar]
) -> Market:
    """Prepare shared indicators without borrowing future observations."""
    specs = [
        risk.stop,
        risk.trail,
        *risk.targets,
        risk.trail.activation if risk.trail else None,
        risk.breakeven.trigger if risk.breakeven else None,
    ]
    tokens = {
        f"{spec.kind}{spec.period}"
        for spec in specs
        if spec and spec.kind in {"atr", "ema", "sma"}
    }
    full = (*history, *bars)
    return Market(
        full,
        risk,
        -1 if short else 1,
        {token: indicator_values(token, full) for token in tokens},
        len(history),
    )


def _mark(account: Account, price: float, side: int) -> float:
    return account.cash + sum(
        (price - lot.entry) * side * lot.remaining for lot in account.lots
    )


def _initial_stop(market: Market, entry: float, known: int) -> float | None:
    spec, side = market.risk.stop, market.side
    if spec is None:
        return None
    if spec.kind == "price":
        return spec.value
    if spec.kind == "swing":
        end = known + market.offset + 1
        if end < spec.period:
            return None
        bars = market.bars[end - spec.period : end]
        return (
            min(bar.low for bar in bars) if side == 1 else max(bar.high for bar in bars)
        )
    distance = market.distance(spec, entry, None, known)
    return entry - side * distance if distance is not None else None


def _quantity(
    market: Market, account: Account, entry: float, initial: float | None, equity: float
) -> float:
    sizing = market.risk.sizing
    available = equity * sizing.exposure - sum(
        lot.remaining * entry for lot in account.lots
    )
    requested = sizing.value
    if sizing.kind == "capital":
        requested /= entry
    elif sizing.kind == "equity":
        requested *= equity / (100 * entry)
    elif sizing.kind == "risk":
        assert initial is not None
        requested *= equity / (100 * initial)
    return max(
        0, floor(min(requested, available / entry) / sizing.lot_size) * sizing.lot_size
    )


def _enter(
    market: Market, account: Account, index: int, known: int, price: float
) -> Lot | None:
    equity = _mark(account, price, market.side)
    entry = market.fill(price, market.side)
    stop = _initial_stop(market, entry, known)
    initial = (entry - stop) * market.side if stop is not None else None
    if market.risk.stop and (
        initial is None or initial <= 0 or (stop is not None and stop <= 0)
    ):
        account.skipped_levels += 1
        return None
    targets = []
    for spec in market.risk.targets:
        distance = market.distance(spec, entry, initial, known)
        if distance is None:
            account.skipped_levels += 1
            return None
        level = spec.value if spec.kind == "price" else entry + market.side * distance
        if level <= 0 or (level - entry) * market.side <= 0:
            account.skipped_levels += 1
            return None
        targets.append((level, spec.fraction_pct))
    targets.sort(key=lambda item: item[0] * market.side)
    trail = market.risk.trail
    if targets and trail and trail.activation:
        trigger = market.distance(trail.activation, entry, initial, known)
        if trigger is not None and trigger > (targets[0][0] - entry) * market.side:
            account.late_trail = True
    qty = _quantity(market, account, entry, initial, equity)
    fee = market.fee(entry, qty)
    if qty > 0 and equity > fee:
        account.cash -= fee
        account.adds = account.adds + 1 if account.lots else 0
        lot = Lot(index, entry, equity, qty, qty, -fee, stop, initial, targets, entry)
        account.lots.append(lot)
        return lot
    return None


def _excursion(lot: Lot, price: float, side: int) -> None:
    change = (price - lot.entry) * side / lot.entry
    lot.mae = min(lot.mae, change)
    lot.mfe = max(lot.mfe, change)


def _exit(
    market: Market,
    account: Account,
    lot: Lot,
    index: int,
    price: float,
    reason: str,
    qty: float | None = None,
) -> None:
    qty = lot.remaining if qty is None else qty
    fill = market.fill(price, -market.side)
    pnl = (fill - lot.entry) * market.side * qty - market.fee(fill, qty)
    account.cash += pnl
    lot.pnl += pnl
    lot.remaining -= qty
    _excursion(lot, price, market.side)
    lot.fills.append(ExitFill(index, fill, qty, reason, pnl))
    if lot.remaining > 0:
        return
    multiple = lot.pnl / (lot.initial_risk * lot.qty) if lot.initial_risk else None
    account.trades.append(
        Trade(
            lot.index,
            index,
            lot.pnl / lot.equity,
            reason,
            lot.entry,
            fill,
            lot.mae,
            lot.mfe,
            multiple,
            tuple(lot.fills),
        )
    )
    account.lots.remove(lot)
    if reason in {"stop loss", "trailing stop", "breakeven stop"}:
        account.stopped = index
        account.fresh_required = True
    account.streak = account.streak + 1 if lot.pnl < 0 else 0
    if market.risk.loss_streak and account.streak >= market.risk.loss_streak:
        account.pause_until = index + market.risk.pause_sessions
        account.streak = 0


def _ratchet(lot: Lot, level: float, reason: str, side: int) -> None:
    if level > 0 and (lot.stop is None or (level - lot.stop) * side > 0):
        lot.stop, lot.reason = level, reason


def _target(
    market: Market, account: Account, lot: Lot, index: int, price: float
) -> None:
    _, fraction = lot.targets.pop(0)
    lot.target_fraction += fraction
    lot_size = market.risk.sizing.lot_size
    qty: float = floor(lot.qty * fraction / (100 * lot_size)) * lot_size
    if lot.target_fraction >= 100 - 1e-9:
        qty = lot.remaining
    if qty > 0:
        _exit(
            market, account, lot, index, price, "take profit", min(qty, lot.remaining)
        )


def _bracket(
    market: Market, account: Account, lot: Lot, index: int, bar: Bar, *, gap: bool
) -> None:
    side = market.side
    adverse, favourable = (bar.low, bar.high) if side == 1 else (bar.high, bar.low)
    if gap:
        adverse = favourable = bar.open
    stop = lot.stop
    hit_stop = stop is not None and (adverse - stop) * side <= 0
    target = lot.targets[0][0] if lot.targets else None
    hit_target = target is not None and (favourable - target) * side >= 0
    policy = market.risk.execution.ambiguity
    if hit_stop and hit_target and not gap:
        account.warnings += 1
        assert stop is not None and target is not None
        target_first = policy == "target" or (
            policy == "nearest" and abs(bar.open - target) < abs(bar.open - stop)
        )
        if not target_first:
            _exit(market, account, lot, index, stop, lot.reason)
            return
    while (
        lot.remaining > 0
        and lot.targets
        and (favourable - lot.targets[0][0]) * side >= 0
    ):
        _target(market, account, lot, index, bar.open if gap else lot.targets[0][0])
    if hit_stop and lot.remaining > 0:
        assert stop is not None
        _exit(market, account, lot, index, bar.open if gap else stop, lot.reason)


def _activated(
    market: Market, lot: Lot, spec: Distance | None, index: int, price: float
) -> bool:
    if spec is None:
        return True
    threshold = market.distance(spec, lot.entry, lot.initial_risk, index)
    return threshold is not None and (price - lot.entry) * market.side >= threshold


def _trail(market: Market, lot: Lot, index: int, bar: Bar) -> None:
    risk, side = market.risk, market.side
    favourable = bar.high if side == 1 else bar.low
    breakeven = risk.breakeven
    if risk.breakeven_after_first and any(
        fill.reason == "take profit" for fill in lot.fills
    ):
        _ratchet(lot, lot.entry, "breakeven stop", side)
    if breakeven and _activated(market, lot, breakeven.trigger, index, favourable):
        _ratchet(
            lot, lot.entry + side * breakeven.offset_points, "breakeven stop", side
        )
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
    if trail.kind in {"ema", "sma"}:
        level = market.indicator(trail.kind, trail.period, index)
    elif trail.kind == "step":
        steps = floor((lot.anchor - lot.entry) * side / trail.step_trigger)
        base = lot.entry - side * (lot.initial_risk or trail.value)
        level = base + side * steps * trail.value
    else:
        distance = market.distance(trail, lot.anchor, lot.initial_risk, index)
        level = lot.anchor - side * distance if distance is not None else None
    if level is not None:
        _ratchet(lot, level, "trailing stop", side)


def _allowed(market: Market, state: Account, index: int, fresh: bool) -> bool:
    risk = market.risk
    if state.killed or index <= max(state.pause_until, state.daily_block):
        return False
    if state.lots and (
        not fresh
        or len(state.lots) >= risk.max_positions
        or state.adds >= risk.max_adds
    ):
        return False
    if risk.reentry == "cooldown" and index <= state.stopped + risk.cooldown:
        return False
    return not (
        risk.reentry == "fresh"
        and state.fresh_required
        and not (fresh and index > state.stopped)
    )


def _open_orders(
    market: Market, state: Account, index: int, bar: Bar, leave: bool
) -> None:
    for lot in state.lots[:]:
        _excursion(lot, bar.open, market.side)
        _bracket(market, state, lot, index, bar, gap=True)
        if lot.remaining > 0 and leave:
            _exit(market, state, lot, index, bar.open, "signal exit")


def _close_orders(market: Market, state: Account, index: int, bar: Bar) -> None:
    risk = market.risk
    for lot in state.lots[:]:
        _bracket(market, state, lot, index, bar, gap=False)
        if lot.remaining <= 0:
            continue
        _excursion(lot, bar.high, market.side)
        _excursion(lot, bar.low, market.side)
        held = index - lot.index + (risk.execution.entry_fill == "next_bar_open")
        pnl = lot.pnl + (bar.close - lot.entry) * market.side * lot.remaining
        timed = (
            risk.max_hold is not None
            and held >= risk.max_hold
            or risk.unprofitable_after is not None
            and held >= risk.unprofitable_after
            and pnl <= 0
        )
        if timed:
            _exit(market, state, lot, index, bar.close, "time exit")
        else:
            _trail(market, lot, index, bar)


def _limits(
    market: Market, state: Account, index: int, close: float, previous: float
) -> None:
    equity = _mark(state, close, market.side)
    state.peak = max(state.peak, equity)
    risk = market.risk
    state.killed = (
        state.killed
        or equity <= 0
        or (
            risk.drawdown_pct is not None
            and equity <= state.peak * (1 - risk.drawdown_pct / 100)
        )
    )
    daily = risk.daily_loss_pct is not None and equity <= previous * (
        1 - risk.daily_loss_pct / 100
    )
    if daily:
        state.daily_block = index
    if daily or state.killed:
        for lot in state.lots[:]:
            _exit(market, state, lot, index, close, "kill switch")


def run(
    market: Market,
    flags: Sequence[Signal],
    seed: int,
    liquidate: bool,
) -> Result:
    """Execute open orders, intraday brackets, and close decisions in causal order."""
    capital = market.risk.starting_capital
    state = Account(capital, capital)
    values: list[float] = []
    prior = False
    same_close = market.risk.execution.entry_fill == "same_bar_close"
    bars = market.bars[market.offset :]
    for index, bar in enumerate(bars):
        terminal = liquidate and index == len(bars) - 1
        next_enter, leave = flags[index - 1] if index else (False, False)
        enter = flags[index][0] if same_close else next_enter
        fresh = enter and not prior
        if not enter:
            state.fresh_required = False
        existing = bool(state.lots)
        _open_orders(market, state, index, bar, leave)
        if (
            not same_close
            and enter
            and not (leave and existing)
            and _allowed(market, state, index, fresh)
        ):
            lot = _enter(market, state, index, index - 1, bar.open)
            if lot is not None:
                _bracket(market, state, lot, index, bar, gap=True)
        _close_orders(market, state, index, bar)
        _limits(
            market, state, index, bar.close, values[-1] * capital if values else capital
        )
        if terminal:
            for lot in state.lots[:]:
                _exit(market, state, lot, index, bar.close, "end of data")
        if (
            same_close
            and not terminal
            and enter
            and not flags[index][1]
            and _allowed(market, state, index, fresh)
        ):
            _enter(market, state, index, index, bar.close)
        values.append(max(0, _mark(state, bar.close, market.side)) / capital)
        prior = enter
    trades = state.trades
    metric_path = [1.0, *values] if same_close else values
    notes = (
        (
            f"{state.skipped_levels} entry signals lacked an in-range stop or target with available history.",
            state.skipped_levels > 0,
        ),
        (
            "At some entries, trailing activation was farther away than the first profit target.",
            state.late_trail,
        ),
    )
    return Result(
        tuple(values),
        tuple(trades),
        summarize(metric_path, [trade.net_return for trade in trades]),
        seed,
        state.warnings,
        tuple(note for note, present in notes if present),
    )
