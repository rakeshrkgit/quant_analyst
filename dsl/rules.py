"""Parse and validate the supported daily strategy grammar."""

import re
from dataclasses import dataclass
from decimal import Decimal
from difflib import get_close_matches
from itertools import pairwise
from math import isfinite
from typing import Literal

from pydantic import BaseModel, Field

from dsl.registry import REGISTRY, operand_parts, resolve_indicator
from dsl.risk import MAX_PERCENT, Risk

_FULL_NOTIONAL_BPS = 10_000

StrategyType = Literal["LONG_EQUITY", "SHORT_EQUITY", "OPTIONS_PUT", "OPTIONS_CALL"]
Operand = str | float
ENTRY = "ema50 > ema200"
EXIT = "ema50 < ema200"
_IDEA = re.compile(
    r"(?ai:(buy|long|short) (nifty|[a-z0-9&-]+\.ns)(?: (puts?|calls?))? when)\s*:?\s*(.+)",
    re.S,
)
MAX_STRATEGY_RULES = 48
MAX_STRATEGY_TEXT = 2000
_MAX_STRATEGY_OPERANDS = 24

OPERATORS = {
    "<": "Is below",
    ">": "Is above",
    "<=": "Is at or below",
    ">=": "Is at or above",
    "==": "Equals",
    "crosses above": "Crosses above",
    "crosses below": "Crosses below",
}


class Parameters(BaseModel):
    """Backtest execution settings attached to the strategy."""

    model_config = {"frozen": True, "extra": "forbid"}

    execution: Literal["next_bar_open"] = "next_bar_open"
    costs_bps: float = Field(default=5, ge=0, allow_inf_nan=False)
    slippage_bps: float = Field(default=5, ge=0, allow_inf_nan=False)


class Strategy(BaseModel):
    """Strategy intent, daily conditions and execution settings."""

    model_config = {"frozen": True, "extra": "forbid"}

    asset: str = Field(default="NIFTY", pattern=r"^(NIFTY|[A-Z0-9&-]+\.NS)$")
    strategy_type: StrategyType = "LONG_EQUITY"
    entry_conditions: tuple[str, ...] = (ENTRY,)
    exit_conditions: tuple[str, ...] = (EXIT,)
    entry_alternatives: tuple[tuple[str, ...], ...] = ()
    exit_alternatives: tuple[tuple[str, ...], ...] = ()
    avoid_adverse_regime: bool = False
    parameters: Parameters = Field(default_factory=Parameters)
    risk: Risk | None = None

    def branches(self, side: Literal["entry", "exit"]) -> tuple[tuple[str, ...], ...]:
        """Return the primary conjunction followed by OR alternatives."""
        if side == "entry":
            return (self.entry_conditions, *self.entry_alternatives)
        return (self.exit_conditions, *self.exit_alternatives)


@dataclass(frozen=True)
class Comparison:
    """One parsed operation between a daily field and another operand."""

    left: Operand
    operator: str
    right: Operand


@dataclass(frozen=True)
class Validation:
    """Whether the strategy is usable, with a reason for rejection."""

    valid: bool
    reason: str = ""


def _conditions(text: str) -> tuple[str, ...]:
    return tuple(
        _natural_condition(part.strip())
        for part in re.split(r"\s+and\s+|[\n,]+", text)
        if part.strip()
    )


def _natural_condition(part: str) -> str:
    falling = re.fullmatch(r"(ema\d+) falling", part)
    if falling:
        return f"{falling[1]}_slope < 0"
    breakout = re.fullmatch(r"(?:fresh )?(\d+)-day (low|high)", part)
    if breakout:
        operator = "<" if breakout[2] == "low" else ">"
        return f"close {operator} rolling_{breakout[2]}_{breakout[1]}"
    return part


def _strategy_type(verb: str, option: str | None) -> StrategyType:
    kind: StrategyType = "SHORT_EQUITY" if verb == "short" else "LONG_EQUITY"
    if option:
        if verb == "short":
            raise ValueError("Only long options are supported")
        kind = "OPTIONS_PUT" if option.startswith("put") else "OPTIONS_CALL"
    return kind


def _parse_sides(
    conditions: str, kind: StrategyType
) -> tuple[
    tuple[str, ...], tuple[str, ...], list[tuple[str, ...]], list[tuple[str, ...]]
]:
    sides = re.split(r"\s*;?\s*exit when\s*:?\s*", conditions, maxsplit=1)
    entries, *entry_alternatives = map(_conditions, sides[0].split(" or "))
    exit_alternatives: list[tuple[str, ...]] = []
    if len(sides) > 1:
        exits, *exit_alternatives = map(_conditions, sides[1].split(" or "))
    elif kind == "OPTIONS_PUT" and EXIT in entries:
        exits = (ENTRY,)
    else:
        raise ValueError("Specify an exit with 'exit when'")
    return entries, exits, entry_alternatives, exit_alternatives


def _parse_matched_idea(match: re.Match[str], asset_override: str | None) -> Strategy:
    verb, asset, option, conditions = match.groups()
    if asset_override is not None and asset.upper() != asset_override:
        raise ValueError(
            f"The idea names {asset.upper()}, but the scrip field selects {asset_override}"
        )
    kind = _strategy_type(verb.lower(), option.lower() if option else None)
    entries, exits, entry_alternatives, exit_alternatives = _parse_sides(
        conditions.lower(), kind
    )
    return Strategy(
        asset=asset.upper(),
        strategy_type=kind,
        entry_conditions=entries,
        exit_conditions=exits,
        entry_alternatives=tuple(entry_alternatives),
        exit_alternatives=tuple(exit_alternatives),
    )


def parse_idea(idea: str, *, asset_override: str | None = None) -> Strategy:
    """Extract asset and direction, then construct DSL from supported idea syntax."""
    text = idea.strip()
    shorthand = re.fullmatch(r"(ema\d+)\s*([<>])\s*(ema\d+)", text.lower())
    if shorthand:
        left, operator, right = shorthand.groups()
        opposite = "<" if operator == ">" else ">"
        return Strategy(
            asset=asset_override or "NIFTY",
            entry_conditions=(f"{left} {operator} {right}",),
            exit_conditions=(f"{left} {opposite} {right}",),
        )
    match = _IDEA.fullmatch(text)
    if match is None:
        raise ValueError(
            "Expected a supported entry such as 'Buy NIFTY when RSI < 30; exit when RSI > 65'. "
            "Use the Strategy Builder to select rules."
        )
    return _parse_matched_idea(match, asset_override)


def _unknown_operand(text: str, base: str) -> ValueError:
    choices = [
        token.format(
            id=item.id, period=item.parameters[0].default if item.parameters else 1
        )
        for item in REGISTRY.values()
        for token in item.lines.values()
    ]
    suggestion = get_close_matches(base, choices, n=1, cutoff=0.65)
    return ValueError(
        f"Found unknown operand: {text}"
        + (f". Did you mean {suggestion[0]}?" if suggestion else "")
    )


def _operand(text: str) -> Operand:
    base, transform, length = operand_parts(text)
    if base in {"rsi", "atr"}:
        base += "14"
    indicator = resolve_indicator(base)
    if indicator is not None:
        identifier, _, period = indicator
        params = REGISTRY[identifier].parameters
        if period is not None and not params[0].min <= period <= params[0].max:
            raise ValueError(f"Invalid indicator window in {text}")
        return f"{base}__{transform}_{length}" if transform else base
    if transform is None and re.fullmatch(r"-?(?:\d+(?:\.\d*)?|\.\d+)", text):
        value = float(text)
        if isfinite(value):
            return value
    raise _unknown_operand(text, base)


def _phrase_comparison(name: str, operation: str, count: str) -> Comparison:
    kind = {
        "rising for": "rising",
        "falling for": "falling",
        "highest in": "high",
        "lowest in": "low",
    }[operation]
    transformed = _operand(f"{name}__{kind}_{count}")
    return (
        Comparison(transformed, "==", 1.0)
        if kind in {"rising", "falling"}
        else Comparison(_operand(name), "==", transformed)
    )


def parse_comparison(condition: str) -> Comparison:
    """Parse an allowlisted binary comparison with no arbitrary expressions."""
    phrase = re.fullmatch(
        r"\s*([\w]+) is (rising for|falling for|highest in|lowest in) (\d+) bars?\s*",
        condition.lower(),
    )
    if phrase:
        return _phrase_comparison(*phrase.groups())
    operators = "|".join(
        re.escape(value) for value in sorted(OPERATORS, key=len, reverse=True)
    )
    match = re.fullmatch(
        rf"\s*([\w.-]+)\s*({operators}|within \d+(?:\.\d+)?% of)\s*([\w.-]+)\s*",
        condition.lower(),
    )
    if match is None:
        raise ValueError(f"Expected a supported comparison: {condition}")
    lhs, operation, rhs = match.groups()
    if (
        operation.startswith("within")
        and not 0 < float(operation.split()[1][:-1]) <= MAX_PERCENT
    ):
        raise ValueError("Use a distance greater than 0 and at most 100%")
    rule = Comparison(_operand(lhs), operation, _operand(rhs))
    if operation.startswith("crosses") and not any(
        isinstance(value, str) for value in (rule.left, rule.right)
    ):
        raise ValueError("A crossover needs at least one indicator")
    return rule


def _order_edges(rules: list[Comparison]) -> list[tuple[Operand, Operand, bool]]:
    edges: list[tuple[Operand, Operand, bool]] = []
    for rule in rules:
        if rule.operator in {"<", "<=", "=="}:
            edges.append((rule.left, rule.right, rule.operator == "<"))
        if rule.operator in {">", ">=", "=="}:
            edges.append((rule.right, rule.left, rule.operator == ">"))
    numbers = sorted(
        {
            value
            for left, right, _ in edges
            for value in (left, right)
            if isinstance(value, float)
        }
    )
    edges.extend((left, right, True) for left, right in pairwise(numbers))
    return edges


def _contradictory(rules: list[Comparison]) -> bool:
    edges = _order_edges(rules)
    following: dict[Operand, list[Operand]] = {}
    for left, right, _ in edges:
        following.setdefault(left, []).append(right)
    for left, right, strict in edges:
        if not strict:
            continue
        pending = [right]
        visited: set[Operand] = set()
        while pending:
            node = pending.pop()
            if node == left:
                return True
            if node not in visited:
                visited.add(node)
                pending.extend(following.get(node, ()))
    return False


def _validate_settings(strategy: Strategy) -> Validation:
    if strategy.risk is not None and strategy.strategy_type.startswith("OPTIONS_"):
        return Validation(
            False, "Risk management is available for long and short equity strategies"
        )
    if strategy.risk is not None:
        error = strategy.risk.direction_error(strategy.strategy_type == "SHORT_EQUITY")
        if error:
            return Validation(False, error)
    if strategy.avoid_adverse_regime and strategy.strategy_type.startswith("OPTIONS_"):
        return Validation(
            False,
            "The regime entry filter is available for long and short equity strategies",
        )
    return Validation(True)


def _validate_branches(
    groups: tuple[tuple[str, ...], ...], label: str, operands: set[str]
) -> Validation:
    for group in groups:
        outcome = _validate_group(group, label)
        if not outcome.valid:
            return outcome
        for condition in group:
            rule = parse_comparison(condition)
            operands.update(
                item for item in (rule.left, rule.right) if isinstance(item, str)
            )
    return Validation(True)


def validate(strategy: Strategy) -> Validation:
    """Reject missing rules, invalid operands and impossible conjunctions."""
    settings = _validate_settings(strategy)
    if not settings.valid:
        return settings
    operands: set[str] = set()
    for label in ("entry", "exit"):
        groups = strategy.branches(label)
        if sum(map(len, groups)) > MAX_STRATEGY_RULES:
            return Validation(False, f"Too many {label} conditions")
        outcome = _validate_branches(groups, label, operands)
        if not outcome.valid:
            return outcome
    if len(operands) > _MAX_STRATEGY_OPERANDS:
        return Validation(
            False, "Use at most 24 distinct indicator outputs or transforms"
        )
    parameters = strategy.parameters
    if parameters.costs_bps + parameters.slippage_bps >= _FULL_NOTIONAL_BPS:
        return Validation(False, "Total trading costs must be below 100%")
    return Validation(True)


def _validate_group(group: tuple[str, ...], label: str) -> Validation:
    if not group:
        return Validation(False, f"Missing {label} conditions")
    try:
        if _contradictory([parse_comparison(condition) for condition in group]):
            return Validation(False, f"Found contradictory {label} conditions")
    except ValueError as error:
        return Validation(False, str(error))
    return Validation(True)


def _scaled_operand(value: Operand, scale: float) -> str:
    base, transform, length = (
        operand_parts(value) if isinstance(value, str) else ("", None, None)
    )
    indicator = resolve_indicator(base) if base else None
    if indicator is None:
        return value if isinstance(value, str) else format(Decimal(str(value)), "f")
    identifier, line, window = indicator
    if window is None:
        return str(value)
    parameter = REGISTRY[identifier].parameters[0]
    resized = min(parameter.max, max(parameter.min, round(window * scale)))
    token = REGISTRY[identifier].lines[line].format(id=identifier, period=resized)
    return f"{token}__{transform}_{length}" if transform else token


def vary_windows(strategy: Strategy, scale: float) -> Strategy:
    """Scale only explicit indicator lookbacks, leaving thresholds and costs stable."""

    def comparison(text: str) -> str:
        rule = parse_comparison(text)
        return f"{_scaled_operand(rule.left, scale)} {rule.operator} {_scaled_operand(rule.right, scale)}"

    return strategy.model_copy(
        update={
            "entry_conditions": tuple(map(comparison, strategy.entry_conditions)),
            "exit_conditions": tuple(map(comparison, strategy.exit_conditions)),
            "entry_alternatives": tuple(
                tuple(map(comparison, branch)) for branch in strategy.entry_alternatives
            ),
            "exit_alternatives": tuple(
                tuple(map(comparison, branch)) for branch in strategy.exit_alternatives
            ),
        }
    )
