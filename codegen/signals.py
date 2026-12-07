"""Compile safe signal code using a closed template and numeric inputs."""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import cast

from dsl.rules import Comparison, Operand, Strategy, parse_comparison, validate
from research_engine.indicators import Bar, indicator_columns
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
        prior = Comparison(
            _previous(rule.left), "<=" if above else ">=", _previous(rule.right)
        )
        return f"({_expression(prior, slots)} and {_expression(current, slots)})"
    parts = (rule.left, rule.right)
    references = [f"values[{slots[item]}]" for item in parts if isinstance(item, str)]
    guards = [f"{reference} is not None" for reference in references]
    left, right = (_literal_or_slot(item, slots) for item in parts)
    if rule.operator.startswith("within"):
        fraction = float(rule.operator.split()[1][:-1]) / 100
        comparison = f"({left} - {right}) ** 2 <= ({fraction!r} * {right}) ** 2"
    else:
        comparison = f"{left} {rule.operator} {right}"
    return "(" + " and ".join([*guards, comparison]) + ")"


def _previous(operand: Operand) -> Operand:
    return "previous:" + operand if isinstance(operand, str) else operand


def _literal_or_slot(operand: Operand, slots: dict[str, int]) -> str:
    return f"values[{slots[operand]}]" if isinstance(operand, str) else repr(operand)


def _signal_operands(rule: Comparison) -> tuple[Operand, ...]:
    operands = (rule.left, rule.right)
    if rule.operator.startswith("crosses"):
        return (*operands, _previous(rule.left), _previous(rule.right))
    return operands


def _render_side(
    side: tuple[tuple[Comparison, ...], ...], slots: dict[str, int]
) -> str:
    return " or ".join(
        "(" + " and ".join(_expression(rule, slots) for rule in rules) + ")"
        for rules in side
    )


def _operand_names(
    groups: tuple[tuple[tuple[Comparison, ...], ...], ...],
) -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                item
                for side in groups
                for rules in side
                for rule in rules
                for item in _signal_operands(rule)
                if isinstance(item, str)
            }
        )
    )


def _template(strategy: Strategy) -> tuple[str, tuple[str, ...]]:
    outcome = validate(strategy)
    if not outcome.valid:
        raise ValueError(outcome.reason)
    groups = tuple(
        tuple(
            tuple(map(parse_comparison, branch)) for branch in strategy.branches(side)
        )
        for side in ("entry", "exit")
    )
    names = _operand_names(groups)
    slots = {name: index for index, name in enumerate(names)}
    entry, exit_ = (_render_side(side, slots) for side in groups)
    return f"def compare(values):\n    return ({entry}, {exit_})\n", names


def generate(strategy: Strategy) -> str:
    """Emit Python from fixed syntax, validated operators and numeric slots."""
    return _template(strategy)[0]


def compile_strategy(strategy: Strategy) -> SignalProgram:
    """Compile the closed template with no built-ins or ambient globals."""
    source, operands = _template(strategy)
    scope: dict[str, object] = {"__builtins__": {}}
    exec(compile(source, "<strategy comparisons>", "exec"), scope)
    blocked = (
        ("Bull" if strategy.strategy_type == "SHORT_EQUITY" else "Bear")
        if strategy.avoid_adverse_regime
        else None
    )
    return SignalProgram(
        source, operands, cast(SignalFunction, scope["compare"]), blocked
    )


def missing_history(strategy: Strategy, bars: Sequence[Bar]) -> list[str]:
    """Identify operands that never produce a usable value in the supplied window."""
    _, operands = _template(strategy)
    names = sorted({name.removeprefix("previous:") for name in operands})
    values = indicator_columns(names, bars)
    return [
        name for name in names if not any(point is not None for point in values[name])
    ]


def _signal_columns(
    program: SignalProgram, bars: Sequence[Bar]
) -> list[list[float | None]]:
    data = indicator_columns(
        [name for name in program.operands if not name.startswith("previous:")], bars
    )
    return [
        [None, *data[name.removeprefix("previous:")][:-1]]
        if name.startswith("previous:")
        else data[name]
        for name in program.operands
    ]


def _effective(
    program: SignalProgram, bars: Sequence[Bar], flags: list[Signal]
) -> list[Signal]:
    if program.blocked_regime is None:
        return flags
    # A signal on this close can enter only at the following session's open.
    regimes = [*market_regimes(bars)[1:], None]
    return [
        (enter and regime != program.blocked_regime, leave)
        for (enter, leave), regime in zip(flags, regimes, strict=True)
    ]


def _inputs(
    program: SignalProgram, bars: Sequence[Bar]
) -> Iterable[tuple[float | None, ...]]:
    columns = _signal_columns(program, bars)
    return zip(*columns, strict=True) if columns else [()] * len(bars)


def signals(program: SignalProgram, bars: Sequence[Bar]) -> list[Signal]:
    """Apply compiled signals to causal indicators for every bar."""
    if not bars:
        return []
    return _effective(
        program, bars, [program.compare(row) for row in _inputs(program, bars)]
    )


@dataclass(frozen=True)
class SignalTrace:
    """Named inputs, rule flags and flags after regime filtering."""

    operands: tuple[str, ...]
    inputs: list[tuple[float | None, ...]]
    raw: list[Signal]
    effective: list[Signal]


def trace_signals(program: SignalProgram, bars: Sequence[Bar]) -> SignalTrace:
    """Return the same decision inputs and flags used by execution."""
    rows = list(_inputs(program, bars))
    raw = [program.compare(row) for row in rows]
    return SignalTrace(
        program.operands, rows, raw, _effective(program, bars, raw) if bars else []
    )
