"""Execute versioned risk settings on daily equity bars."""

from collections.abc import Sequence
from math import floor

from backtest.engine import ExitFill, Result, Trade
from backtest.managed_market import Market
from backtest.managed_market import prepare as prepare
from backtest.managed_state import Account as Account
from backtest.managed_state import Lot as Lot
from backtest.managed_stops import trail as _trail
from backtest.statistics import summarize
from codegen.signals import Signal
from research_engine.indicators import Bar


def _mark(account: Account, price: float, side: int) -> float:
    return account.cash + sum(
        (price - lot.entry) * side * lot.remaining for lot in account.lots
    )


def _swing_stop(market: Market, period: int, known: int) -> float | None:
    end = known + market.offset + 1
    if end < period:
        return None
    bars = market.bars[end - period : end]
    return (
        min(bar.low for bar in bars)
        if market.side == 1
        else max(bar.high for bar in bars)
    )


def _initial_stop(market: Market, entry: float, known: int) -> float | None:
    spec, side = market.risk.stop, market.side
    if spec is None:
        return None
    if spec.kind == "price":
        return spec.value
    if spec.kind == "swing":
        return _swing_stop(market, spec.period, known)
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


def _entry_targets(
    market: Market, entry: float, initial: float | None, known: int
) -> list[tuple[float, float]] | None:
    targets = []
    for spec in market.risk.targets:
        distance = market.distance(spec, entry, initial, known)
        if distance is None:
            return None
        level = spec.value if spec.kind == "price" else entry + market.side * distance
        if level <= 0 or (level - entry) * market.side <= 0:
            return None
        targets.append((level, spec.fraction_pct))
    targets.sort(key=lambda item: item[0] * market.side)
    return targets


def _activation_after_target(
    market: Market,
    entry: float,
    initial: float | None,
    known: int,
    targets: list[tuple[float, float]],
) -> bool:
    trail = market.risk.trail
    if targets and trail and trail.activation:
        trigger = market.distance(trail.activation, entry, initial, known)
        if trigger is not None and trigger > (targets[0][0] - entry) * market.side:
            return True
    return False


def _invalid_stop(stop: float | None, initial: float | None) -> bool:
    return initial is None or initial <= 0 or (stop is not None and stop <= 0)


def _fund_entry(
    market: Market,
    account: Account,
    index: int,
    equity: float,
    entry: float,
    stop: float | None,
    initial: float | None,
    targets: list[tuple[float, float]],
) -> Lot | None:
    requested = _quantity(market, account, entry, initial, equity)
    qty = market.entry_capacity(index, requested)
    account.capacity_limited += qty < requested
    fee = market.fee(entry, qty)
    if qty > 0 and equity > fee:
        account.cash -= fee
        account.adds = account.adds + 1 if account.lots else 0
        lot = Lot(index, entry, equity, qty, qty, -fee, stop, initial, targets, entry)
        account.lots.append(lot)
        return lot
    return None


def _enter(
    market: Market, account: Account, index: int, known: int, price: float
) -> Lot | None:
    equity = _mark(account, price, market.side)
    entry = market.fill(price, market.side)
    stop = _initial_stop(market, entry, known)
    initial = (entry - stop) * market.side if stop is not None else None
    if market.risk.stop and _invalid_stop(stop, initial):
        account.skipped_levels += 1
        return None
    targets = _entry_targets(market, entry, initial, known)
    if targets is None:
        account.skipped_levels += 1
        return None
    if _activation_after_target(market, entry, initial, known, targets):
        account.late_trail = True
    return _fund_entry(market, account, index, equity, entry, stop, initial, targets)


def _excursion(lot: Lot, price: float, side: int) -> None:
    change = (price - lot.entry) * side / lot.entry
    lot.mae = min(lot.mae, change)
    lot.mfe = max(lot.mfe, change)


def _complete_lot(
    market: Market, account: Account, lot: Lot, exit_fill: ExitFill
) -> None:
    index, fill, reason = exit_fill.bar, exit_fill.price, exit_fill.reason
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
    _complete_lot(market, account, lot, lot.fills[-1])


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


def _target_precedes_stop(
    market: Market, opened: float, stop: float, target: float
) -> bool:
    policy = market.risk.execution.ambiguity
    return policy == "target" or (
        policy == "nearest" and abs(opened - target) < abs(opened - stop)
    )


def _target_fills(
    market: Market,
    account: Account,
    lot: Lot,
    index: int,
    bar: Bar,
    favourable: float,
    gap: bool,
) -> None:
    while (
        lot.remaining > 0
        and lot.targets
        and (favourable - lot.targets[0][0]) * market.side >= 0
    ):
        _target(market, account, lot, index, bar.open if gap else lot.targets[0][0])


def _barrier_hits(
    market: Market, lot: Lot, bar: Bar, gap: bool
) -> tuple[float | None, float | None, float]:
    side = market.side
    adverse, favourable = (bar.low, bar.high) if side == 1 else (bar.high, bar.low)
    if gap:
        adverse = favourable = bar.open
    stop = lot.stop
    hit_stop = stop if stop is not None and (adverse - stop) * side <= 0 else None
    target = lot.targets[0][0] if lot.targets else None
    hit_target = (
        target if target is not None and (favourable - target) * side >= 0 else None
    )
    return hit_stop, hit_target, favourable


def _bracket(
    market: Market, account: Account, lot: Lot, index: int, bar: Bar, *, gap: bool
) -> None:
    stop, target, favourable = _barrier_hits(market, lot, bar, gap)
    if stop is not None and target is not None and not gap:
        account.warnings += 1
        if not _target_precedes_stop(market, bar.open, stop, target):
            _exit(market, account, lot, index, stop, lot.reason)
            return
    _target_fills(market, account, lot, index, bar, favourable, gap)
    if stop is not None and lot.remaining > 0:
        _exit(market, account, lot, index, bar.open if gap else stop, lot.reason)


def _reentry_allowed(market: Market, state: Account, index: int, fresh: bool) -> bool:
    risk = market.risk
    if risk.reentry == "cooldown" and index <= state.stopped + risk.cooldown:
        return False
    return not (
        risk.reentry == "fresh"
        and state.fresh_required
        and not (fresh and index > state.stopped)
    )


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
    return _reentry_allowed(market, state, index, fresh)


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


def _session_open(
    market: Market,
    state: Account,
    index: int,
    bar: Bar,
    leave: bool,
    enter: bool,
    fresh: bool,
) -> None:
    existing = bool(state.lots)
    _open_orders(market, state, index, bar, leave)
    if enter and not (leave and existing) and _allowed(market, state, index, fresh):
        lot = _enter(market, state, index, index - 1, bar.open)
        if lot is not None:
            _bracket(market, state, lot, index, bar, gap=True)


def _result(state: Account, values: list[float], seed: int, same_close: bool) -> Result:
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
        (
            f"The prior-session volume cap reduced or blocked {state.capacity_limited} entries.",
            state.capacity_limited > 0,
        ),
    )
    return Result(
        tuple(values),
        tuple(state.trades),
        summarize(metric_path, [trade.net_return for trade in state.trades]),
        seed,
        state.warnings,
        tuple(note for note, present in notes if present),
    )


def _finish_session(
    market: Market,
    state: Account,
    bar: Bar,
    index: int,
    terminal: bool,
    close_entry: bool,
    fresh: bool,
) -> None:
    if terminal:
        for lot in state.lots[:]:
            _exit(market, state, lot, index, bar.close, "end of data")
    if close_entry and not terminal and _allowed(market, state, index, fresh):
        _enter(market, state, index, index, bar.close)


def _entry_edge(state: Account, enter: bool, prior: bool) -> bool:
    if not enter:
        state.fresh_required = False
    return enter and not prior


def _managed_session(
    market: Market,
    state: Account,
    flags: Sequence[Signal],
    values: list[float],
    index: int,
    prior: bool,
    terminal: bool,
) -> bool:
    bar = market.bars[market.offset + index]
    capital = market.risk.starting_capital
    same_close = market.risk.execution.entry_fill == "same_bar_close"
    next_enter, leave = flags[index - 1] if index else (False, False)
    enter = flags[index][0] if same_close else next_enter
    fresh = _entry_edge(state, enter, prior)
    _session_open(market, state, index, bar, leave, not same_close and enter, fresh)
    _close_orders(market, state, index, bar)
    _limits(
        market, state, index, bar.close, values[-1] * capital if values else capital
    )
    close_entry = same_close and enter and not flags[index][1]
    _finish_session(market, state, bar, index, terminal, close_entry, fresh)
    values.append(max(0, _mark(state, bar.close, market.side)) / capital)
    return enter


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
    terminal_index = len(bars) - 1 if liquidate else -1
    for index in range(len(bars)):
        prior = _managed_session(
            market, state, flags, values, index, prior, index == terminal_index
        )
    return _result(state, values, seed, same_close)
