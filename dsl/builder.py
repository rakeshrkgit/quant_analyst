"""Compile typed strategy builder requests through the daily DSL."""

from decimal import Decimal
from itertools import product
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from dsl.registry import INDICATORS, REGISTRY, resolve_indicator
from dsl.rules import OPERATORS, parse_comparison, parse_idea, validate

LIMIT = 8


class OperandInput(BaseModel):
    """Reference a registry indicator and one output."""

    id: str
    period: int | None = None
    line: str | None = None


class Rule(BaseModel):
    """One authored comparison."""

    model_config = ConfigDict(allow_inf_nan=False)
    left: OperandInput
    operator: str
    right: OperandInput | float | None = None


class Group(BaseModel):
    """A bounded set of rules with the same combinator."""

    logic: Literal["and", "or"] = "and"
    items: list[Rule] = Field(max_length=LIMIT)


class Side(BaseModel):
    """Rules and optionally one level of grouping."""

    logic: Literal["and", "or"] = "and"
    items: list[Rule | Group] = Field(max_length=LIMIT)


class Draft(BaseModel):
    """Equity direction, selected instrument, and entry and exit rules."""

    asset: str = Field(pattern=r"^(NIFTY|[A-Z0-9&-]+\.NS)$")
    direction: Literal["buy", "short"] = "buy"
    entry: Side
    exit: Side


def _token(operand: OperandInput) -> tuple[str, str, str]:
    indicator = REGISTRY.get(operand.id)
    if indicator is None:
        raise ValueError("Choose a supported indicator")
    line = operand.line or next(iter(indicator.lines))
    if line not in indicator.lines:
        raise ValueError("Choose a valid indicator output")
    period = operand.period
    if indicator.parameters:
        parameter = indicator.parameters[0]
        period = parameter.default if period is None else period
        if not parameter.min <= period <= parameter.max:
            raise ValueError(f"Use a period from {parameter.min} to {parameter.max} sessions")
    name = indicator.name.split(" (")[-1].rstrip(")") if " (" in indicator.name else indicator.name
    description = f"{name} ({period} sessions)" if indicator.parameters else name
    if len(indicator.lines) > 1:
        description += " " + line
    return indicator.lines[line].format(id=indicator.id, period=period), description, indicator.unit


def _comparison(rule: Rule, warnings: list[str]) -> tuple[str, str]:
    left, label, unit = _token(rule.left)
    if rule.operator not in OPERATORS:
        raise ValueError("Choose a comparison")
    if rule.right is None:
        raise ValueError("Choose an indicator or a number on the right")
    if isinstance(rule.right, OperandInput):
        right, other, other_unit = _token(rule.right)
        if unit != other_unit:
            warnings.append("These indicators use different units")
        first, second = resolve_indicator(left), resolve_indicator(right)
        if (rule.operator.startswith("crosses") and first and second
                and first[0] in {"ema", "sma"} and second[0] in {"ema", "sma"}
                and first[2] is not None and second[2] is not None and first[2] >= second[2]):
            warnings.append("A fast moving average usually has a shorter period than the slow average")
    else:
        if rule.left.id == "rsi" and not 0 <= rule.right <= 100:
            raise ValueError("RSI thresholds must be between 0 and 100")
        right = other = format(Decimal(str(rule.right)).normalize(), "f")
    return f"{left} {rule.operator} {right}", f"{label} {OPERATORS[rule.operator].lower()} {other}"


def _side(side: Side, warnings: list[str]) -> tuple[str, str]:
    count = sum(len(item.items) if isinstance(item, Group) else 1 for item in side.items)
    if not count or count > LIMIT:
        raise ValueError(f"Provide 1 to {LIMIT} rules")
    options: list[list[list[str]]] = []
    descriptions = []
    for index, item in enumerate(side.items, 1):
        group = item if isinstance(item, Group) else Group(items=[item])
        if not group.items:
            raise ValueError(f"Group {index} needs a rule")
        rules = []
        labels = []
        for position, rule in enumerate(group.items, 1):
            try:
                text, label = _comparison(rule, warnings)
            except ValueError as error:
                raise ValueError(f"Rule {index}" + (f".{position}" if isinstance(item, Group) else "")
                                 + f": {error}") from error
            rules.append(text)
            labels.append(label)
        options.append([rules] if group.logic == "and" else [[rule] for rule in rules])
        descriptions.append(
            (("all of: " if group.logic == "and" else "any of: ") if len(labels) > 1 else "")
            + f" {group.logic.upper()} ".join(labels))
    branches = ([sum(choice, []) for choice in product(*options)] if side.logic == "and"
                else [branch for choices in options for branch in choices])
    if sum(map(len, branches)) > 48:
        raise ValueError("The grouping expands into too many comparisons. Simplify the groups.")
    if any(len(set(branch)) != len(branch) for branch in branches):
        warnings.append("A conjunction contains duplicate comparisons")
    return " OR ".join(" AND ".join(branch) for branch in branches), f" {side.logic.upper()} ".join(descriptions)


def compile_draft(draft: Draft) -> dict[str, Any]:
    """Return exact parser text, the matching summary, and per-section issues."""
    warnings: list[str] = []
    errors: dict[str, str] = {}
    compiled = {}
    for label, side in (("entry", draft.entry), ("exit", draft.exit)):
        try:
            compiled[label] = _side(side, warnings)
        except ValueError as error:
            errors[label] = str(error)
    if errors:
        return {"errors": errors, "warnings": warnings}
    entry, opening = compiled["entry"]
    exit_, closing = compiled["exit"]
    text = f"{draft.direction.title()} {draft.asset} when {entry}; exit when {exit_}"
    if len(text) > 2000:
        return {"errors": {"strategy": "The compiled strategy is too long. Simplify the groups."},
                "warnings": warnings}
    result = validate(parse_idea(text))
    if not result.valid:
        if "contradictory" in result.reason:
            warnings.append("The contradictory conjunction cannot trigger")
        return {"errors": {"strategy": result.reason}, "warnings": warnings}
    return {"text": text, "summary": f"{draft.direction.title()} {draft.asset} when {opening}. Exit when {closing}.",
            "errors": {}, "warnings": list(dict.fromkeys(warnings))}


def _input(value: str | float) -> OperandInput | float:
    if isinstance(value, float):
        return value
    resolved = resolve_indicator(value)
    if resolved is None:
        raise ValueError(f"Unsupported operand {value}")
    identifier, line, period = resolved
    return OperandInput(id=identifier, line=line, period=period)


def import_text(text: str) -> Draft:
    """Convert supported equity DSL into editable groups."""
    strategy = parse_idea(text)
    if strategy.strategy_type not in {"SHORT_EQUITY", "LONG_EQUITY"}:
        raise ValueError("Modeled options remain available in Advanced text")
    sides = []
    for label in ("entry", "exit"):
        groups: list[Rule | Group] = []
        for branch in strategy.branches(label):
            rules = []
            for condition in branch:
                parsed = parse_comparison(condition)
                left = _input(parsed.left)
                if not isinstance(left, OperandInput):
                    raise ValueError("Builder rules need an indicator on the left")
                rules.append(Rule(left=left, operator=parsed.operator, right=_input(parsed.right)))
            groups.extend([Group(items=rules)] if len(strategy.branches(label)) > 1 else rules)
        sides.append(Side(items=groups, logic="or" if len(strategy.branches(label)) > 1 else "and"))
    return Draft(asset=strategy.asset, direction="short" if strategy.strategy_type == "SHORT_EQUITY" else "buy",
                 entry=sides[0], exit=sides[1])


def schema() -> dict[str, Any]:
    """Expose indicator metadata, executable presets and editor limits."""
    examples = (
        ("RSI oversold bounce", "Enter below 30 and exit above 65.",
         "rsi14 < 30; exit when rsi14 > 65"),
        ("EMA crossover", "Use the crossings of the 9- and 25-session averages.",
         "ema9 crosses above ema25; exit when ema9 crosses below ema25"),
        ("N-day breakout", "Use the prior 20-session high and 10-session low.",
         "close > donchian_upper_20; exit when close < donchian_lower_10"),
        ("200-day average pullback", "Look for weakness above the long-term average.",
         "close > sma200 and rsi14 < 40; exit when rsi14 > 65 or close < sma200"),
    )
    return {"indicators": INDICATORS, "operators": OPERATORS, "max_rules": LIMIT,
            "presets": [{"name": name, "description": description, "draft": import_text(f"Buy NIFTY when {rule}")}
                        for name, description, rule in examples],
            "scrips": ["NIFTY", "RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS"]}
