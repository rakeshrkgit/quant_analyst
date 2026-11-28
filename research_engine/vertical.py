"""Exercise the fixed EMA strategy from typed input through execution."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from math import isfinite, prod
from typing import Literal, cast

from pydantic import BaseModel

_ENTRY = "ema50 > ema200"
_EXIT = "ema50 < ema200"
_SIGNAL_SOURCE = f"def compare(ema50, ema200):\n    return {_ENTRY}, {_EXIT}\n"


class Strategy(BaseModel):
    """Typed strategy and next-open execution settings."""

    asset: Literal["NIFTY"] = "NIFTY"
    strategy_type: Literal["LONG_EQUITY"] = "LONG_EQUITY"
    entry_conditions: tuple[str, ...] = (_ENTRY,)
    exit_conditions: tuple[str, ...] = (_EXIT,)
    execution: Literal["next_bar_open"] = "next_bar_open"
    costs_bps: float = 5
    slippage_bps: float = 5


@dataclass(frozen=True)
class Trade:
    """One completed position and its net return."""

    entry_bar: int
    exit_bar: int
    net_return: float


@dataclass(frozen=True)
class SliceResult:
    """Closed trades and their compounded return."""

    trades: tuple[Trade, ...]
    total_return: float


def generate(strategy: Strategy) -> str:
    """Emit the audited fixed template after validating the supported rule pair."""
    if strategy.entry_conditions != (_ENTRY,) or strategy.exit_conditions != (_EXIT,):
        raise ValueError("The fixed EMA entry and exit rules were expected")
    return _SIGNAL_SOURCE


def signals(strategy: Strategy, closes: Sequence[float]) -> list[tuple[bool, bool]]:
    """Execute the fixed template on causal EMAs with full slow-window warm-up."""
    scope: dict[str, object] = {"__builtins__": {}}
    exec(compile(generate(strategy), "<fixed EMA template>", "exec"), scope)
    compare = cast(Callable[[float, float], tuple[bool, bool]], scope["compare"])
    if len(closes) == 0:
        return []
    fast = slow = closes[0]
    result = []
    for index, close in enumerate(closes):
        fast += (close - fast) * (2 / 51)
        slow += (close - slow) * (2 / 201)
        result.append(compare(fast, slow) if index >= 199 else (False, False))
    return result


def _trades(
    flags: Sequence[tuple[bool, bool]], opens: Sequence[float], friction: float
) -> tuple[Trade, ...]:
    trades: list[Trade] = []
    entry_bar = None
    for index, (enter, leave) in enumerate(flags[:-1], start=1):
        if entry_bar is None and enter:
            entry_bar = index
        elif entry_bar is not None and leave:
            entry_cost = opens[entry_bar] * (1 + friction)
            proceeds = opens[index] * (1 - friction)
            trades.append(Trade(entry_bar, index, proceeds / entry_cost - 1))
            entry_bar = None
    return tuple(trades)


def run_ema_slice(
    idea: str, opens: Sequence[float], closes: Sequence[float], *,
    costs_bps: float = 5, slippage_bps: float = 5,
) -> tuple[Strategy, str, SliceResult]:
    """Run the supported idea and summarize closed-trade returns."""
    if idea.strip().lower() != _ENTRY:
        raise ValueError("Only the fixed EMA idea is supported in this slice")
    if len(opens) != len(closes) or len(opens) < 2:
        raise ValueError("Open and close prices must align across at least two bars")
    if not all(isfinite(price) and price > 0 for series in (opens, closes) for price in series):
        raise ValueError("Open and close prices must be finite and positive")
    friction = (costs_bps + slippage_bps) / 10_000
    if not (0 <= costs_bps and 0 <= slippage_bps and friction < 1):
        raise ValueError("Trading costs and slippage must be nonnegative and total below 100%")
    strategy = Strategy(costs_bps=costs_bps, slippage_bps=slippage_bps)
    trades = _trades(signals(strategy, closes), opens, friction)
    return strategy, generate(strategy), SliceResult(
        trades, prod(1 + trade.net_return for trade in trades) - 1
    )
