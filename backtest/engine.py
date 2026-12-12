"""Execute causal signals using next-open fills and bounded positions."""

from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite

from backtest.options import (
    OPTION_ALLOCATION,
    OPTION_EXPIRY_SESSIONS,
    Contract,
    realized_volatility,
)
from backtest.statistics import MINIMUM_BACKTEST_SESSIONS, Metrics, summarize
from codegen.signals import Signal, compile_strategy, signals
from dsl.rules import Parameters, Strategy, StrategyType
from research_engine.indicators import Bar


@dataclass(frozen=True)
class ExitFill:
    """One full or partial exit order."""

    bar: int
    price: float
    quantity: float
    reason: str
    pnl: float


@dataclass(frozen=True)
class Trade:
    """Completed position measured as a fraction of entry portfolio value."""

    entry_bar: int
    exit_bar: int
    net_return: float
    exit_reason: str | None = None
    entry_price: float | None = None
    exit_price: float | None = None
    mae: float | None = None
    mfe: float | None = None
    r_multiple: float | None = None
    fills: tuple[ExitFill, ...] = ()


@dataclass(frozen=True)
class Result:
    """Daily marked equity, completed trades and corresponding metrics."""

    equity: tuple[float, ...]
    trades: tuple[Trade, ...]
    metrics: Metrics
    seed: int
    ambiguous_bars: int = 0
    risk_notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Position:
    bar: int
    entry: float
    starting_equity: float
    contract: Contract | None


def _valid_bar(bar: Bar) -> bool:
    prices = (bar.open, bar.high, bar.low, bar.close)
    return all(isfinite(price) and price > 0 for price in prices)


def _check_inputs(bars: Sequence[Bar], strategy: Strategy) -> float:
    if len(bars) < MINIMUM_BACKTEST_SESSIONS:
        raise ValueError("Prices and signals must align across at least two bars")
    if not all(map(_valid_bar, bars)):
        raise ValueError("Prices must be finite and positive")
    if any(
        bar.low > min(bar.open, bar.close)
        or bar.high < max(bar.open, bar.close)
        or not isfinite(bar.volume)
        or bar.volume < 0
        for bar in bars
    ):
        raise ValueError("Invalid OHLC or volume")
    parameters = strategy.parameters
    friction = (parameters.costs_bps + parameters.slippage_bps) / 10_000
    if friction >= 1:
        raise ValueError("Total trading costs must be below 100%")
    return friction


def _open(
    bar: Bar,
    index: int,
    cash: float,
    volatility: float,
    kind: str,
) -> _Position:
    contract = None
    price = bar.open
    if kind.startswith("OPTIONS_"):
        contract = Contract(
            price, index + OPTION_EXPIRY_SESSIONS, kind == "OPTIONS_PUT"
        )
        price = contract.price(price, index, volatility)
    return _Position(index, price, cash, contract)


def _value(
    pos: _Position,
    price: float,
    friction: float,
    short: bool,
    closing: bool,
    *,
    long_allocation: float = 1.0,
) -> float:
    exit_cost = friction if closing else 0.0
    if short:
        pnl = 0.5 * (pos.entry * (1 - friction) - price * (1 + exit_cost)) / pos.entry
    else:
        allocation = OPTION_ALLOCATION if pos.contract else long_allocation
        pnl = allocation * (price * (1 - exit_cost) / (pos.entry * (1 + friction)) - 1)
    return max(0.0, pos.starting_equity * (1 + pnl))


def _mark(pos: _Position, spot: float, index: int, volatility: float) -> float:
    return pos.contract.price(spot, index, volatility) if pos.contract else spot


def _expired(pos: _Position, index: int) -> bool:
    return pos.contract is not None and index >= pos.contract.expires


@dataclass(frozen=True)
class PreparedExecution:
    """Validated market and precomputed causal inputs reusable across signal paths."""

    bars: tuple[Bar, ...]
    kind: StrategyType
    friction: float
    volatilities: tuple[float, ...]
    long_allocation: float = 1.0

    def run(
        self,
        flags: Sequence[Signal],
        seed: int,
        *,
        liquidate_at_end: bool = True,
    ) -> Result:
        """Mark daily, trade at the next open, and liquidate at the terminal close."""
        return _execute(self, flags, seed, liquidate_at_end)


def prepare_execution(
    bars: Sequence[Bar],
    strategy: Strategy,
    *,
    long_allocation: float = 1.0,
) -> PreparedExecution:
    """Validate immutable inputs and compute the volatility path once."""
    friction = _check_inputs(bars, strategy)
    if not 0 < long_allocation <= 1:
        raise ValueError("Long allocation must be in (0, 1]")
    kind = strategy.strategy_type
    volatilities = (
        tuple(realized_volatility(bars))
        if kind.startswith("OPTIONS_")
        else (0.0,) * len(bars)
    )
    return PreparedExecution(tuple(bars), kind, friction, volatilities, long_allocation)


def _close_trade(
    market: PreparedExecution,
    position: _Position,
    mark: float,
    index: int,
    trades: list[Trade],
) -> float:
    cash = _value(
        position,
        mark,
        market.friction,
        market.kind == "SHORT_EQUITY",
        closing=True,
        long_allocation=market.long_allocation,
    )
    trades.append(Trade(position.bar, index, cash / position.starting_equity - 1))
    return cash


def _settle_session(
    market: PreparedExecution,
    pos: _Position | None,
    bar: Bar,
    index: int,
    cash: float,
    volatility: float,
    trades: list[Trade],
    terminal: bool,
) -> tuple[float, _Position | None]:
    if pos is not None:
        mark = _mark(pos, bar.close, index, volatility)
        cash = _value(
            pos,
            mark,
            market.friction,
            market.kind == "SHORT_EQUITY",
            closing=False,
            long_allocation=market.long_allocation,
        )
        if cash == 0 or _expired(pos, index) or terminal:
            cash = _close_trade(market, pos, mark, index, trades)
            pos = None
    return cash, pos


def _next_open(
    market: PreparedExecution,
    pos: _Position | None,
    bar: Bar,
    index: int,
    cash: float,
    volatility: float,
    enter: bool,
    leave: bool,
    trades: list[Trade],
) -> tuple[float, _Position | None]:
    if pos is None and enter and cash > 0:
        pos = _open(bar, index, cash, volatility, market.kind)
    elif pos is not None and leave:
        mark = _mark(pos, bar.open, index, volatility)
        cash = _close_trade(market, pos, mark, index, trades)
        pos = None
    return cash, pos


def _equity_result(equity: list[float], trades: list[Trade], seed: int) -> Result:
    return Result(
        tuple(equity),
        tuple(trades),
        summarize(equity, [t.net_return for t in trades]),
        seed,
    )


def _execute(
    market: PreparedExecution,
    flags: Sequence[Signal],
    seed: int,
    liquidate_at_end: bool,
) -> Result:
    bars = market.bars
    if len(flags) != len(bars):
        raise ValueError("Prices and signals must align across at least two bars")
    trades: list[Trade] = []
    equity = [1.0]
    pos: _Position | None = None
    terminal_index = len(bars) - 1 if liquidate_at_end else -1
    for index, ((enter, leave), bar) in enumerate(
        zip(flags[:-1], bars[1:], strict=True), start=1
    ):
        cash = equity[-1]
        volatility = market.volatilities[index - 1]
        cash, pos = _next_open(
            market, pos, bar, index, cash, volatility, enter, leave, trades
        )
        terminal = index == terminal_index
        cash, pos = _settle_session(
            market, pos, bar, index, cash, volatility, trades, terminal
        )
        equity.append(cash)
    return _equity_result(equity, trades, seed)


def execute(
    bars: Sequence[Bar],
    flags: Sequence[Signal],
    strategy: Strategy,
    seed: int,
    *,
    liquidate_at_end: bool = True,
    history: Sequence[Bar] = (),
) -> Result:
    """Run one signal path with validated inputs and shared execution rules."""
    if strategy.risk is not None:
        from backtest.managed import prepare, run

        _check_inputs(bars, strategy)
        if len(bars) != len(flags) or strategy.strategy_type.startswith("OPTIONS_"):
            raise ValueError(
                "Risk management requires aligned equity signals and prices"
            )
        market = prepare(
            bars, strategy.risk, strategy.strategy_type == "SHORT_EQUITY", history
        )
        return run(market, flags, seed, liquidate_at_end)
    return prepare_execution(bars, strategy).run(
        flags, seed, liquidate_at_end=liquidate_at_end
    )


def run_backtest(strategy: Strategy, bars: Sequence[Bar], seed: int = 42) -> Result:
    """Compile validated rules and execute their daily signals."""
    return execute(bars, signals(compile_strategy(strategy), bars), strategy, seed)


def _reverse_open(
    pos: _Position | None,
    side: int,
    signal: int,
    opened: float,
    index: int,
    cash: float,
    friction: float,
    trades: list[Trade],
) -> tuple[float, _Position | None, int]:
    if signal and signal != side:
        if pos is not None:
            cash = _value(pos, opened, friction, side < 0, closing=True)
            trades.append(Trade(pos.bar, index, cash / pos.starting_equity - 1))
        pos = _Position(index, opened, cash, None) if cash > 0 else None
        side = signal if pos else 0
    return cash, pos, side


def _mark_reversal(
    pos: _Position | None,
    side: int,
    close: float,
    index: int,
    cash: float,
    friction: float,
    trades: list[Trade],
    terminal: bool,
) -> tuple[float, _Position | None, int]:
    if pos is not None:
        cash = _value(pos, close, friction, side < 0, closing=False)
        if cash == 0 or terminal:
            cash = _value(pos, close, friction, side < 0, closing=True)
            trades.append(Trade(pos.bar, index, cash / pos.starting_equity - 1))
            pos, side = None, 0
    return cash, pos, side


def execute_reversals(
    bars: Sequence[Bar],
    directions: Sequence[int],
    parameters: Parameters | None = None,
) -> Result:
    """Switch exposure at the following open on a nonzero signed signal."""
    strategy = Strategy(parameters=parameters or Parameters())
    friction = _check_inputs(bars, strategy)
    if len(bars) != len(directions) or any(
        direction not in (-1, 0, 1) for direction in directions
    ):
        raise ValueError("Prices and signed signals must align")
    equity = [1.0]
    trades: list[Trade] = []
    pos: _Position | None = None
    side = 0
    for index, (signal, bar) in enumerate(
        zip(directions[:-1], bars[1:], strict=True), start=1
    ):
        cash = equity[-1]
        cash, pos, side = _reverse_open(
            pos, side, signal, bar.open, index, cash, friction, trades
        )
        cash, pos, side = _mark_reversal(
            pos, side, bar.close, index, cash, friction, trades, index == len(bars) - 1
        )
        equity.append(cash)
    return _equity_result(equity, trades, 42)
