"""Exercise the fixed EMA strategy from typed input through execution."""

from collections.abc import Sequence
from dataclasses import dataclass
from math import prod

from backtest.engine import Trade, execute
from backtest.statistics import MINIMUM_BACKTEST_SESSIONS
from codegen import signals as codegen
from dsl.rules import ENTRY, EXIT, Parameters, Strategy
from research_engine.indicators import Bar


@dataclass(frozen=True)
class SliceResult:
    """Closed trades and their compounded return."""

    trades: tuple[Trade, ...]
    total_return: float


def _program(strategy: Strategy) -> codegen.SignalProgram:
    if strategy.entry_conditions != (ENTRY,) or strategy.exit_conditions != (EXIT,):
        raise ValueError("The fixed EMA entry and exit rules were expected")
    return codegen.compile_strategy(strategy)


def generate(strategy: Strategy) -> str:
    """Emit the supported EMA slice template."""
    return _program(strategy).source


def signals(strategy: Strategy, closes: Sequence[float]) -> list[tuple[bool, bool]]:
    """Execute the fixed template on causal EMAs with full slow-window warm-up."""
    bars = [Bar(close, close, close, close, 0) for close in closes]
    return codegen.signals(_program(strategy), bars)


def run_ema_slice(
    idea: str,
    opens: Sequence[float],
    closes: Sequence[float],
    *,
    costs_bps: float = 5,
    slippage_bps: float = 5,
) -> tuple[Strategy, str, SliceResult]:
    """Run the supported idea and summarize closed-trade returns."""
    if idea.strip().lower() != ENTRY:
        raise ValueError("Only the fixed EMA idea is supported in this slice")
    if len(opens) != len(closes) or len(opens) < MINIMUM_BACKTEST_SESSIONS:
        raise ValueError("Open and close prices must align across at least two bars")
    strategy = Strategy(
        parameters=Parameters(costs_bps=costs_bps, slippage_bps=slippage_bps)
    )
    bars = [
        Bar(open_, max(open_, close), min(open_, close), close, 0)
        for open_, close in zip(opens, closes, strict=True)
    ]
    program = _program(strategy)
    trades = execute(
        bars, codegen.signals(program, bars), strategy, 42, liquidate_at_end=False
    ).trades
    return (
        strategy,
        program.source,
        SliceResult(trades, prod(1 + trade.net_return for trade in trades) - 1),
    )
