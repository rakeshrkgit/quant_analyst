"""Mutable lot and account state for a managed simulation."""

from dataclasses import dataclass, field

from backtest.engine import ExitFill, Trade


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
    capacity_limited: int = 0
