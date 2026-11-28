"""Compile safe signal code using a closed template and numeric inputs."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import cast

from dsl.rules import Comparison, Operand, Strategy, parse_comparison, validate
from research_engine.indicators import Bar, indicator_values
from research_engine.regimes import market_regimes

Signal = tuple[bool, bool]
SignalFunction = Callable[[tuple[float | None, ...]], Signal]


@dataclass(frozen=True)
class SignalProgram:
    """Generated source, required indicator names and compiled comparison function."""

    source: str
    operands: tuple[str, ...]
    compare: SignalFunction
    blocked_regime: str | None = None


def _expression(rule: Comparison, slots: dict[str, int]) -> str:
    if rule.operator.startswith("crosses"):
        above = rule.operator == "crosses above"
        current = Comparison(rule.left, ">" if above else "<", rule.right)
        prior = Comparison(_previous(rule.left), "<=" if above else ">=", _previous(rule.right))
        return f"({_expression(prior, slots)} and {_expression(current, slots)})"
    parts = (rule.left, rule.right)
    references = [f"values[{slots[item]}]" for item in parts if isinstance(item, str)]
    guards = [f"{reference} is not None" for reference in references]
    left, right = (_literal_or_slot(item, slots) for item in parts)
    return "(" + " and ".join([*guards, f"{left} {rule.operator} {right}"]) + ")"


def _previous(operand: Operand) -> Operand:
    return "previous:" + operand if isinstance(operand, str) else operand


def _literal_or_slot(operand: Operand, slots: dict[str, int]) -> str:
    return f"values[{slots[operand]}]" if isinstance(operand, str) else repr(operand)


def _template(strategy: Strategy) -> tuple[str, tuple[str, ...]]:
    outcome = validate(strategy)
    if not outcome.valid:
        raise ValueError(outcome.reason)
    groups = tuple(tuple(tuple(map(parse_comparison, branch)) for branch in strategy.branches(side))
                   for side in ("entry", "exit"))
    names = tuple(sorted({
        item for side in groups for rules in side for rule in rules
        for item in ((rule.left, rule.right, _previous(rule.left), _previous(rule.right))
                     if rule.operator.startswith("crosses") else (rule.left, rule.right))
        if isinstance(item, str)
    }))
    slots = {name: index for index, name in enumerate(names)}
    entry, exit_ = (" or ".join("(" + " and ".join(_expression(rule, slots) for rule in rules) + ")"
                               for rules in side) for side in groups)
    return f"def compare(values):\n    return ({entry}, {exit_})\n", names


def generate(strategy: Strategy) -> str:
    """Emit Python from fixed syntax, validated operators and numeric slots."""
    return _template(strategy)[0]


def compile_strategy(strategy: Strategy) -> SignalProgram:
    """Compile the closed template with no built-ins or ambient globals."""
    source, operands = _template(strategy)
    scope: dict[str, object] = {"__builtins__": {}}
    exec(compile(source, "<strategy comparisons>", "exec"), scope)
    blocked = ("Bull" if strategy.strategy_type == "SHORT_EQUITY" else "Bear") if strategy.avoid_adverse_regime else None
    return SignalProgram(source, operands, cast(SignalFunction, scope["compare"]), blocked)


def signals(program: SignalProgram, bars: Sequence[Bar]) -> list[Signal]:
    """Apply compiled signals to causal indicators for every bar."""
    data = {name: indicator_values(name, bars) for name in program.operands if not name.startswith("previous:")}
    columns = [[None, *data[name.removeprefix("previous:")][:-1]] if name.startswith("previous:") else data[name]
               for name in program.operands]
    if not bars:
        return []
    flags = ([program.compare(row) for row in zip(*columns, strict=True)] if columns
             else [program.compare(())] * len(bars))
    if program.blocked_regime is None:
        return flags
    # A signal on this close can enter only at the following session's open.
    regimes = [*market_regimes(bars)[1:], None]
    return [(enter and regime != program.blocked_regime, leave)
            for (enter, leave), regime in zip(flags, regimes, strict=True)]
