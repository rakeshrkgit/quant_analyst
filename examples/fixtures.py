"""Load reproducible acceptance cases and price paths with known trade outcomes."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from pydantic import TypeAdapter

from codegen.signals import compile_strategy, signals
from dsl.rules import Parameters, Strategy
from research_engine.indicators import Bar
from research_engine.market_data import MarketData, synthetic_market
from validation.windows import split_index


@dataclass(frozen=True)
class Fixture:
    """One plain-English test idea with authoritative expected DSL and outcome."""

    key: str
    idea: str
    expected: str
    dsl: Strategy | None = None


def load_fixtures() -> tuple[Fixture, ...]:
    """Read the packaged idea/DSL examples."""
    return TypeAdapter(tuple[Fixture, ...]).validate_json(
        Path(__file__).with_name("strategies.json").read_bytes()
    )


def _trade_path(
    bars: list[Bar], offsets: Sequence[int], returns: Sequence[float]
) -> None:
    parameters = Parameters()
    friction = (parameters.costs_bps + parameters.slippage_bps) / 10_000
    for index, net in zip(offsets, returns, strict=True):
        bars[index] = Bar(100, 100, 100, 100, 1000)
        price = 100 * (1 + friction) * (1 + net) / (1 - friction)
        bars[index + 2] = Bar(price, price, price, price, 100)


def engineered_market(end: date, seed: int, *, collapse: bool = False) -> MarketData:
    """Create measurable sparse overfit or collapsing trades in offline daily bars."""
    count = 420
    sample = synthetic_market("NIFTY", end, count, seed)
    bars = [Bar(100, 100, 100, 100, 100)] * count
    offsets = tuple(range(2, 2 + 18 * 4, 4))
    returns = (0.035,) * 18 if collapse else (0.035, -0.01) * 9
    _trade_path(bars, offsets, returns)
    if collapse:
        start = split_index(count) + 2
        _trade_path(bars, tuple(range(start, start + 18 * 4, 4)), (-0.02,) * 18)
    return replace(
        sample, bars=tuple(bars), provider="Engineered synthetic acceptance fixture"
    )


def future_dependent(
    evaluate: Callable[[Sequence[Bar]], Sequence[object]],
    bars: Sequence[Bar],
    boundary: int,
) -> bool:
    """Detect whether including future bars changes a previously observed signal."""
    return tuple(evaluate(bars[:boundary])) != tuple(evaluate(bars)[:boundary])


def caught_cheating_fixture() -> bool:
    """Verify that the detector catches the fixture and accepts causal comparisons."""
    values = [98.0, 102.0, 100.0, 110.0]
    bars = [Bar(value, value, value, value, 1) for value in values]

    def cheating(data: Sequence[Bar]) -> list[bool]:
        return [
            tomorrow.close > today.close if tomorrow else False
            for today, tomorrow in zip(data, [*data[1:], None], strict=True)
        ]

    program = compile_strategy(Strategy(entry_conditions=("close > 100",)))
    return future_dependent(cheating, bars, 3) and not future_dependent(
        lambda sample: signals(program, sample), bars, 3
    )
