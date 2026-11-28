"""Parse and validate the supported daily strategy grammar."""

import re
from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise
from math import isfinite
from typing import Literal

from pydantic import BaseModel, Field

StrategyType = Literal["LONG_EQUITY", "SHORT_EQUITY", "OPTIONS_PUT", "OPTIONS_CALL"]
Operand = str | float
ENTRY = "ema50 > ema200"
EXIT = "ema50 < ema200"
_IDEA = re.compile(r"(buy|long|short) (nifty|[a-z0-9&-]+\.ns)(?: (puts?|calls?))? when\s*:?\s*(.+)", re.S)
_INDICATOR = re.compile(r"(ema|sma|rsi|atr|rolling_low_|rolling_high_|donchian_lower_|donchian_upper_)(-?\d+)(_slope)?")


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
    parameters: Parameters = Field(default_factory=Parameters)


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
    return tuple(_natural_condition(part.strip()) for part in re.split(r"\s+and\s+|[\n,]+", text)
                 if part.strip())


def _natural_condition(part: str) -> str:
    falling = re.fullmatch(r"(ema\d+) falling", part)
    if falling:
        return f"{falling[1]}_slope < 0"
    breakout = re.fullmatch(r"(?:fresh )?(\d+)-day (low|high)", part)
    if breakout:
        operator = "<" if breakout[2] == "low" else ">"
        return f"close {operator} rolling_{breakout[2]}_{breakout[1]}"
    return part


def parse_idea(idea: str, *, asset_override: str | None = None) -> Strategy:
    """Extract asset and direction, then construct DSL from supported idea syntax."""
    text = idea.lower().strip()
    shorthand = re.fullmatch(r"(ema\d+)\s*([<>])\s*(ema\d+)", text)
    if shorthand:
        left, operator, right = shorthand.groups()
        opposite = "<" if operator == ">" else ">"
        return Strategy(asset=asset_override or "NIFTY", entry_conditions=(f"{left} {operator} {right}",),
                        exit_conditions=(f"{left} {opposite} {right}",))
    match = _IDEA.fullmatch(text)
    if match is None:
        raise ValueError("Idea does not match the supported daily strategy grammar")
    verb, asset, option, conditions = match.groups()
    if asset_override is not None and asset.upper() != asset_override:
        raise ValueError(f"The idea names {asset.upper()}, but the scrip field selects {asset_override}")
    kind: StrategyType = "SHORT_EQUITY" if verb == "short" else "LONG_EQUITY"
    if option:
        if verb == "short":
            raise ValueError("Only long options are supported")
        kind = "OPTIONS_PUT" if option.startswith("put") else "OPTIONS_CALL"
    sides = re.split(r"\s*;?\s*exit when\s*:?\s*", conditions, maxsplit=1)
    entries = _conditions(sides[0])
    if len(sides) == 2:
        exits = _conditions(sides[1])
    elif kind == "OPTIONS_PUT" and EXIT in entries:
        exits = (ENTRY,)
    else:
        raise ValueError("Specify an exit with 'exit when'")
    return Strategy(asset=asset.upper(), strategy_type=kind,
                    entry_conditions=entries, exit_conditions=exits)


def _operand(text: str) -> Operand:
    if text in {"rsi", "atr"}:
        return text + "14"
    if text in {"open", "high", "low", "close", "volume"}:
        return text
    indicator = _INDICATOR.fullmatch(text)
    if indicator is not None:
        if not 1 <= int(indicator[2]) <= 1000:
            raise ValueError(f"Invalid indicator window in {text}")
        if indicator[3] and indicator[1] != "ema":
            raise ValueError(f"Found unknown indicator: {text}")
        return text
    if re.fullmatch(r"-?(?:\d+(?:\.\d*)?|\.\d+)", text):
        value = float(text)
        if isfinite(value):
            return value
    raise ValueError(f"Found unknown operand: {text}")


def parse_comparison(condition: str) -> Comparison:
    """Parse an allowlisted binary comparison with no arbitrary expressions."""
    match = re.fullmatch(r"\s*([\w.-]+)\s*(<=|>=|==|<|>)\s*([\w.-]+)\s*", condition.lower())
    if match is None:
        raise ValueError(f"Expected a supported comparison: {condition}")
    lhs, operation, rhs = match.groups()
    return Comparison(_operand(lhs), operation, _operand(rhs))


def _order_edges(rules: list[Comparison]) -> list[tuple[Operand, Operand, bool]]:
    edges: list[tuple[Operand, Operand, bool]] = []
    for rule in rules:
        if rule.operator in {"<", "<=", "=="}:
            edges.append((rule.left, rule.right, rule.operator == "<"))
        if rule.operator in {">", ">=", "=="}:
            edges.append((rule.right, rule.left, rule.operator == ">"))
    numbers = sorted({value for left, right, _ in edges for value in (left, right)
                      if isinstance(value, float)})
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


def validate(strategy: Strategy) -> Validation:
    """Reject missing rules, invalid operands and impossible conjunctions."""
    for label, group in (("entry", strategy.entry_conditions), ("exit", strategy.exit_conditions)):
        if not group:
            return Validation(False, f"Missing {label} conditions")
        try:
            if _contradictory([parse_comparison(condition) for condition in group]):
                return Validation(False, f"Found contradictory {label} conditions")
        except ValueError as error:
            return Validation(False, str(error))
    parameters = strategy.parameters
    if parameters.costs_bps + parameters.slippage_bps >= 10_000:
        return Validation(False, "Total trading costs must be below 100%")
    return Validation(True)


def vary_windows(strategy: Strategy, scale: float) -> Strategy:
    """Scale only explicit indicator lookbacks, leaving thresholds and costs stable."""
    def operand(value: Operand) -> str:
        indicator = _INDICATOR.fullmatch(value) if isinstance(value, str) else None
        if indicator is None:
            return value if isinstance(value, str) else format(Decimal(str(value)), "f")
        prefix, window, suffix = indicator.groups()
        resized = min(1000, max(1, round(int(window) * scale)))
        return f"{prefix}{resized}{suffix or ''}"

    def comparison(text: str) -> str:
        rule = parse_comparison(text)
        return f"{operand(rule.left)} {rule.operator} {operand(rule.right)}"

    return strategy.model_copy(update={
        "entry_conditions": tuple(map(comparison, strategy.entry_conditions)),
        "exit_conditions": tuple(map(comparison, strategy.exit_conditions)),
    })
