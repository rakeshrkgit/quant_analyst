"""Compile typed strategy builder requests through the daily DSL."""

from decimal import Decimal
from itertools import product
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from dsl.registry import (
    INDICATORS,
    REGISTRY,
    TRANSFORMS,
    Indicator,
    operand_parts,
    presentation,
    resolve_indicator,
)
from dsl.risk import Risk
from dsl.rules import (
    MAX_STRATEGY_RULES,
    MAX_STRATEGY_TEXT,
    OPERATORS,
    parse_comparison,
    parse_idea,
    validate,
)

LIMIT = 8


class OperandInput(BaseModel):
    """Reference a registry indicator and one output."""

    id: str
    period: int | None = None
    line: str | None = None
    transform: Literal["lag", "rising", "falling", "high", "low"] | None = None
    bars: int = Field(default=1, ge=1, le=250)


class Rule(BaseModel):
    """One authored comparison."""

    model_config = ConfigDict(allow_inf_nan=False)
    left: OperandInput
    operator: str
    right: OperandInput | float | None = None
    distance_pct: float = Field(default=1, gt=0, le=100)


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
    risk: Risk | None = None


def _operand_period(operand: OperandInput, indicator: Indicator) -> int | None:
    period = operand.period
    if indicator.parameters:
        parameter = indicator.parameters[0]
        period = parameter.default if period is None else period
        if not parameter.min <= period <= parameter.max:
            raise ValueError(
                f"Use a period from {parameter.min} to {parameter.max} sessions"
            )
    return period


def _token(operand: OperandInput) -> tuple[str, str, dict[str, Any]]:
    indicator = REGISTRY.get(operand.id)
    if indicator is None:
        raise ValueError("Choose a supported indicator")
    line = operand.line or next(iter(indicator.lines))
    if line not in indicator.lines:
        raise ValueError("Choose a valid indicator output")
    period = _operand_period(operand, indicator)
    name = (
        indicator.name.split(" (")[-1].rstrip(")")
        if " (" in indicator.name
        else indicator.name
    )
    description = f"{name} ({period} sessions)" if indicator.parameters else name
    if len(indicator.lines) > 1:
        description += " " + line
    token = indicator.lines[line].format(id=indicator.id, period=period)
    details = presentation(indicator, line)
    if operand.transform:
        token += f"__{operand.transform}_{operand.bars}"
        description += " · " + TRANSFORMS[operand.transform].replace(
            "N", str(operand.bars)
        )
        if operand.transform in {"rising", "falling"}:
            details = presentation(REGISTRY["squeeze"], "value")
    return token, description, details


def _warn_average_order(
    operator: str, left: str, right: str, warnings: list[str]
) -> None:
    first, second = resolve_indicator(left), resolve_indicator(right)
    if (
        operator.startswith("crosses")
        and first
        and second
        and first[0] in {"ema", "sma"}
        and second[0] in {"ema", "sma"}
        and first[2] is not None
        and second[2] is not None
        and first[2] >= second[2]
    ):
        warnings.append(
            "A fast moving average usually has a shorter period than the slow average"
        )


def _right_operand(
    operand: OperandInput | float,
    operator: str,
    left: str,
    unit: dict[str, Any],
    warnings: list[str],
) -> tuple[str, str]:
    if isinstance(operand, OperandInput):
        right, other, other_unit = _token(operand)
        if unit["unit"] != other_unit["unit"]:
            warnings.append("These indicators use different units")
        _warn_average_order(operator, left, right, warnings)
    else:
        bounds = unit["bounds"]
        if bounds and not bounds[0] <= operand <= bounds[1]:
            raise ValueError(
                f"Threshold must be between {bounds[0]:g} and {bounds[1]:g}"
            )
        right = other = format(Decimal(str(operand)).normalize(), "f")
    return right, other


def _comparison(rule: Rule, warnings: list[str]) -> tuple[str, str]:
    left, label, unit = _token(rule.left)
    if rule.operator not in OPERATORS and rule.operator != "within":
        raise ValueError("Choose a comparison")
    if rule.right is None:
        raise ValueError("Choose an indicator or a number on the right")
    right, other = _right_operand(rule.right, rule.operator, left, unit, warnings)
    if rule.operator.startswith("crosses") and unit["kind"] == "boolean":
        raise ValueError("Compare a flag with 0 or 1 using Equals")
    if rule.operator == "within":
        phrase = (
            f"within {format(Decimal(str(rule.distance_pct)).normalize(), 'f')}% of"
        )
        return f"{left} {phrase} {right}", f"{label} is {phrase} {other}"
    return (
        f"{left} {rule.operator} {right}",
        f"{label} {OPERATORS[rule.operator].lower()} {other}",
    )


def _group_rules(
    item: Rule | Group, index: int, warnings: list[str]
) -> tuple[Group, list[str], list[str]]:
    group = item if isinstance(item, Group) else Group(items=[item])
    if not group.items:
        raise ValueError(f"Group {index} needs a rule")
    rules = []
    labels = []
    for position, rule in enumerate(group.items, 1):
        try:
            text, label = _comparison(rule, warnings)
        except ValueError as error:
            raise ValueError(
                f"Rule {index}"
                + (f".{position}" if isinstance(item, Group) else "")
                + f": {error}"
            ) from error
        rules.append(text)
        labels.append(label)
    return group, rules, labels


def _describe_group(group: Group, labels: list[str]) -> str:
    return (
        ("all of: " if group.logic == "and" else "any of: ") if len(labels) > 1 else ""
    ) + f" {group.logic.upper()} ".join(labels)


def _expand_branches(options: list[list[list[str]]], logic: str) -> list[list[str]]:
    return (
        [sum(choice, []) for choice in product(*options)]
        if logic == "and"
        else [branch for choices in options for branch in choices]
    )


def _check_expansion(branches: list[list[str]], warnings: list[str]) -> None:
    if sum(map(len, branches)) > MAX_STRATEGY_RULES:
        raise ValueError(
            "The grouping expands into too many comparisons. Simplify the groups."
        )
    if any(len(set(branch)) != len(branch) for branch in branches):
        warnings.append("A conjunction contains duplicate comparisons")


def _side(side: Side, warnings: list[str]) -> tuple[str, str]:
    count = sum(
        len(item.items) if isinstance(item, Group) else 1 for item in side.items
    )
    if not count or count > LIMIT:
        raise ValueError(f"Provide 1 to {LIMIT} rules")
    options: list[list[list[str]]] = []
    descriptions = []
    for index, item in enumerate(side.items, 1):
        group, rules, labels = _group_rules(item, index, warnings)
        options.append([rules] if group.logic == "and" else [[rule] for rule in rules])
        descriptions.append(_describe_group(group, labels))
    branches = _expand_branches(options, side.logic)
    _check_expansion(branches, warnings)
    return " OR ".join(
        " AND ".join(branch) for branch in branches
    ), f" {side.logic.upper()} ".join(descriptions)


def _compile_sides(
    draft: Draft, warnings: list[str]
) -> tuple[dict[str, tuple[str, str]], dict[str, str]]:
    errors: dict[str, str] = {}
    compiled: dict[str, tuple[str, str]] = {}
    for label, side in (("entry", draft.entry), ("exit", draft.exit)):
        try:
            compiled[label] = _side(side, warnings)
        except ValueError as error:
            errors[label] = str(error)
    return compiled, errors


def _compiled_text(
    draft: Draft, compiled: dict[str, tuple[str, str]]
) -> tuple[str, str, str]:
    entry, opening = compiled["entry"]
    exit_, closing = compiled["exit"]
    text = f"{draft.direction.title()} {draft.asset} when {entry}; exit when {exit_}"
    return text, opening, closing


def _strategy_issue(text: str, warnings: list[str]) -> str | None:
    if len(text) > MAX_STRATEGY_TEXT:
        return "The compiled strategy is too long. Simplify the groups."
    result = validate(parse_idea(text))
    if not result.valid:
        if "contradictory" in result.reason:
            warnings.append("The contradictory conjunction cannot trigger")
        return result.reason
    return None


def compile_draft(draft: Draft) -> dict[str, Any]:
    """Return exact parser text, the matching summary, and per-section issues."""
    warnings: list[str] = []
    compiled, errors = _compile_sides(draft, warnings)
    if errors:
        return {"errors": errors, "warnings": warnings}
    if draft.risk and (
        risk_error := draft.risk.direction_error(draft.direction == "short")
    ):
        return {"errors": {"risk": risk_error}, "warnings": warnings}
    text, opening, closing = _compiled_text(draft, compiled)
    if issue := _strategy_issue(text, warnings):
        return {"errors": {"strategy": issue}, "warnings": warnings}
    management = " " + draft.risk.summary() if draft.risk else ""
    if draft.risk:
        warnings.extend(draft.risk.warnings())
    return {
        "text": text,
        "summary": f"{draft.direction.title()} {draft.asset} when {opening}. Exit when {closing}."
        + management,
        "errors": {},
        "warnings": list(dict.fromkeys(warnings)),
    }


def preview_operand(operand: OperandInput) -> tuple[str, str]:
    """Expose exactly the compiled operand token and its display label."""
    token, label, _ = _token(operand)
    return token, label


def _input(value: str | float) -> OperandInput | float:
    if isinstance(value, float):
        return value
    base, transform, bars = operand_parts(value)
    resolved = resolve_indicator(base)
    if resolved is None:
        raise ValueError(f"Unsupported operand {value}")
    identifier, line, period = resolved
    return OperandInput.model_validate(
        {
            "id": identifier,
            "line": line,
            "period": period,
            "transform": transform,
            "bars": bars or 1,
        }
    )


def _import_rule(condition: str) -> Rule:
    parsed = parse_comparison(condition)
    left = _input(parsed.left)
    if not isinstance(left, OperandInput):
        raise ValueError("Builder rules need an indicator on the left")
    within = parsed.operator.startswith("within")
    return Rule(
        left=left,
        operator="within" if within else parsed.operator,
        right=_input(parsed.right),
        distance_pct=float(parsed.operator.split()[1][:-1]) if within else 1,
    )


def _import_side(branches: tuple[tuple[str, ...], ...]) -> Side:
    rules = [[_import_rule(condition) for condition in branch] for branch in branches]
    if len(branches) > 1:
        return Side(items=[Group(items=group) for group in rules], logic="or")
    return Side(items=list(rules[0]), logic="and")


def import_text(text: str) -> Draft:
    """Convert supported equity DSL into editable groups."""
    strategy = parse_idea(text)
    if strategy.strategy_type not in {"SHORT_EQUITY", "LONG_EQUITY"}:
        raise ValueError("Modeled options remain available in Advanced text")
    entry = _import_side(strategy.branches("entry"))
    exit_ = _import_side(strategy.branches("exit"))
    return Draft(
        asset=strategy.asset,
        direction="short" if strategy.strategy_type == "SHORT_EQUITY" else "buy",
        entry=entry,
        exit=exit_,
    )


_PRESETS = (
    (
        "RSI oversold bounce",
        "Enter below 30 and exit above 65.",
        "rsi14 < 30; exit when rsi14 > 65",
    ),
    (
        "EMA crossover",
        "Use the crossings of the 9- and 25-session averages.",
        "ema9 crosses above ema25; exit when ema9 crosses below ema25",
    ),
    (
        "N-day breakout",
        "Use the prior 20-session high and 10-session low.",
        "close > donchian_upper_20; exit when close < donchian_lower_10",
    ),
    (
        "200-day average pullback",
        "Look for weakness above the long-term average.",
        "close > sma200 and rsi14 < 40; exit when rsi14 > 65 or close < sma200",
    ),
    (
        "Bollinger squeeze breakout",
        "Look for a breakout after volatility compression.",
        "squeeze_20__lag_1 == 1 and close crosses above bollinger_upper_20; exit when close < bollinger_middle_20",
    ),
    (
        "MACD signal cross",
        "Enter and exit on opposite crossings of MACD and its signal.",
        "macd_line_26 crosses above macd_signal_26; exit when macd_line_26 crosses below macd_signal_26",
    ),
    (
        "Supertrend trend follow",
        "Use the trailing trend line as the price reference.",
        "close > supertrend_line_10; exit when close < supertrend_line_10",
    ),
    (
        "Stochastic oversold cross",
        "Look for the fast stochastic rising back through 20.",
        "stoch_k_14 crosses above 20; exit when stoch_k_14 crosses below 80",
    ),
    (
        "ADX trend strength filter",
        "Require strong trend conditions for an EMA entry.",
        "ema9 > ema25 and adx_adx_14 > 25; exit when ema9 < ema25",
    ),
    (
        "Volume spike breakout",
        "Require above-average volume on a breakout.",
        "volratio_20 > 2 and close > donchian_upper_20; exit when close < sma20",
    ),
    (
        "Z-score mean reversion",
        "Test whether a depressed close returns toward its average.",
        "zscore_20 < -2; exit when zscore_20 >= 0",
    ),
    (
        "Ichimoku cloud breakout",
        "Require the close above both visible cloud lines.",
        "close > ichimoku_senkou_a_52 and close > ichimoku_senkou_b_52; exit when close < ichimoku_kijun_52",
    ),
    (
        "CPR narrow-range breakout",
        "Test closes above a tight prior-session pivot range.",
        "cpr_width_pct < .25 and close crosses above cpr_upper; exit when close < cpr_lower",
    ),
)


def schema() -> dict[str, Any]:
    """Expose indicator metadata, executable presets and editor limits."""
    indicators = [
        dict(
            item.model_dump(),
            outputs={line: presentation(item, line) for line in item.lines},
        )
        for item in INDICATORS
    ]
    return {
        "indicators": indicators,
        "operators": {**OPERATORS, "within": "Is within X% of"},
        "transforms": TRANSFORMS,
        "max_rules": LIMIT,
        "price_fields": ["open", "high", "low", "close"],
        "presets": [
            {
                "name": name,
                "description": description,
                "draft": import_text(f"Buy NIFTY when {rule}"),
            }
            for name, description, rule in _PRESETS
        ],
        "scrips": ["NIFTY", "RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS"],
    }
