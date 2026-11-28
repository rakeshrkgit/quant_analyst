"""Compile safe signal code using a closed template and numeric inputs."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import cast

from dsl.rules import Comparison, Operand, Strategy, parse_comparison, validate
from research_engine.indicators import Bar, indicator_values

Signal = tuple[bool, bool]
SignalFunction = Callable[[tuple[float | None, ...]], Signal]


@dataclass(frozen=True)
class SignalProgram:
    """Generated source, required indicator names and compiled comparison function."""

    source: str
    operands: tuple[str, ...]
    compare: SignalFunction


def _expression(rule: Comparison, slots: dict[str, int]) -> str:
    parts = (rule.left, rule.right)
    references = [f"values[{slots[item]}]" for item in parts if isinstance(item, str)]
    guards = [f"{reference} is not None" for reference in references]
    left, right = (_literal_or_slot(item, slots) for item in parts)
    return "(" + " and ".join([*guards, f"{left} {rule.operator} {right}"]) + ")"


def _literal_or_slot(operand: Operand, slots: dict[str, int]) -> str:
    return f"values[{slots[operand]}]" if isinstance(operand, str) else repr(operand)


def _template(strategy: Strategy) -> tuple[str, tuple[str, ...]]:
    outcome = validate(strategy)
    if not outcome.valid:
        raise ValueError(outcome.reason)
    groups = tuple(tuple(map(parse_comparison, group)) for group in
                   (strategy.entry_conditions, strategy.exit_conditions))
    names = tuple(sorted({
        item for rules in groups for rule in rules for item in (rule.left, rule.right)
        if isinstance(item, str)
    }))
    slots = {name: index for index, name in enumerate(names)}
    entry, exit_ = (" and ".join(_expression(rule, slots) for rule in rules) for rules in groups)
    return f"def compare(values):\n    return ({entry}, {exit_})\n", names


def generate(strategy: Strategy) -> str:
    """Emit Python from fixed syntax, validated operators and numeric slots."""
    return _template(strategy)[0]


def compile_strategy(strategy: Strategy) -> SignalProgram:
    """Compile the closed template with no built-ins or ambient globals."""
    source, operands = _template(strategy)
    scope: dict[str, object] = {"__builtins__": {}}
    exec(compile(source, "<strategy comparisons>", "exec"), scope)
    return SignalProgram(source, operands, cast(SignalFunction, scope["compare"]))


def signals(program: SignalProgram, bars: Sequence[Bar]) -> list[Signal]:
    """Apply compiled signals to causal indicators for every bar."""
    columns = [indicator_values(name, bars) for name in program.operands]
    if not columns:
        return [program.compare(())] * len(bars)
    return [program.compare(row) for row in zip(*columns, strict=True)]
