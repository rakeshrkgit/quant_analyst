"""Execute causal signals using next-open fills and bounded positions."""

from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite

from backtest.statistics import Metrics, summarize
from codegen.signals import Signal, compile_strategy, signals
from dsl.rules import Strategy
from research_engine.indicators import Bar


@dataclass(frozen=True)
class Trade:
    """Completed position measured as a fraction of entry portfolio value."""

    entry_bar: int
    exit_bar: int
    net_return: float


@dataclass(frozen=True)
class Result:
    """Daily marked equity, completed trades and corresponding metrics."""

    equity: tuple[float, ...]
    trades: tuple[Trade, ...]
    metrics: Metrics
    seed: int


@dataclass(frozen=True)
class _Position:
    bar: int
    entry: float
    starting_equity: float


def _valid_bar(bar: Bar) -> bool:
    prices = (bar.open, bar.high, bar.low, bar.close)
    return all(isfinite(price) and price > 0 for price in prices)


def _check_inputs(bars: Sequence[Bar], flags: Sequence[Signal], strategy: Strategy) -> float:
    if len(bars) != len(flags) or len(bars) < 2:
        raise ValueError("Prices and signals must align across at least two bars")
    if not all(map(_valid_bar, bars)):
        raise ValueError("Prices must be finite and positive")
    if any(bar.low > min(bar.open, bar.close) or bar.high < max(bar.open, bar.close)
           or not isfinite(bar.volume) or bar.volume < 0 for bar in bars):
        raise ValueError("Invalid OHLC or volume")
    if strategy.strategy_type.startswith("OPTIONS_"):
        raise ValueError("Modeled options are not yet supported by the equity engine")
    parameters = strategy.parameters
    friction = (parameters.costs_bps + parameters.slippage_bps) / 10_000
    if friction >= 1:
        raise ValueError("Total trading costs must be below 100%")
    return friction


def _value(pos: _Position, price: float, friction: float, short: bool, closing: bool) -> float:
    exit_cost = friction if closing else 0.0
    if short:
        pnl = 0.5 * (pos.entry * (1 - friction) - price * (1 + exit_cost)) / pos.entry
    else:
        pnl = price * (1 - exit_cost) / (pos.entry * (1 + friction)) - 1
    return max(0.0, pos.starting_equity * (1 + pnl))


def execute(
    bars: Sequence[Bar], flags: Sequence[Signal], strategy: Strategy, seed: int,
    *, liquidate_at_end: bool = True,
) -> Result:
    """Mark daily, trade at the next open, and liquidate at the terminal close."""
    friction = _check_inputs(bars, flags, strategy)
    short = strategy.strategy_type == "SHORT_EQUITY"
    trades: list[Trade] = []
    equity = [1.0]
    pos: _Position | None = None
    for index, ((enter, leave), bar) in enumerate(zip(flags[:-1], bars[1:], strict=True), start=1):
        cash = equity[-1]
        if pos is None and enter and cash > 0:
            pos = _Position(index, bar.open, cash)
        elif pos is not None and leave:
            cash = _value(pos, bar.open, friction, short, closing=True)
            trades.append(Trade(pos.bar, index, cash / pos.starting_equity - 1))
            pos = None
        if pos is not None:
            cash = _value(pos, bar.close, friction, short, closing=False)
            if cash == 0 or (liquidate_at_end and index == len(bars) - 1):
                cash = _value(pos, bar.close, friction, short, closing=True)
                trades.append(Trade(pos.bar, index, cash / pos.starting_equity - 1))
                pos = None
        equity.append(cash)
    return Result(tuple(equity), tuple(trades), summarize(equity, [t.net_return for t in trades]), seed)


def run_backtest(strategy: Strategy, bars: Sequence[Bar], seed: int = 42) -> Result:
    """Compile validated rules and execute their daily signals."""
    return execute(bars, signals(compile_strategy(strategy), bars), strategy, seed)
