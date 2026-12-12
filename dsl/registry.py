"""Describe the indicators available to daily strategies and the builder."""

import re
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from dsl.indicator_oscillators import OSCILLATORS
from dsl.indicator_oscillators import cci as cci
from dsl.indicator_price_trend import PRICE
from dsl.indicator_spec import RANGES
from dsl.indicator_spec import Category as Category
from dsl.indicator_spec import Indicator as Indicator
from dsl.indicator_spec import Period as Period
from research_engine.indicators import legacy_values

MAX_TRANSFORM_PERIOD = 250

_LEGACY = (
    Indicator(
        id="open",
        name="Open",
        category="Price",
        explanation="The first price on the daily bar.",
    ),
    Indicator(
        id="high",
        name="High",
        category="Price",
        explanation="The highest price on the daily bar.",
    ),
    Indicator(
        id="low",
        name="Low",
        category="Price",
        explanation="The lowest price on the daily bar.",
    ),
    Indicator(
        id="close",
        name="Close",
        category="Price",
        explanation="The last price on the daily bar.",
    ),
    Indicator(
        id="volume",
        name="Volume",
        category="Volume",
        explanation="The number of units traded that day.",
        unit="units traded",
        common_values=(100000, 1000000),
    ),
    Indicator(
        id="ema",
        name="Exponential moving average (EMA)",
        category="Trend",
        explanation="An average that gives more weight to recent closing prices.",
        parameters=(Period(default=25),),
        lines={"average": "ema{period}", "daily change": "ema{period}_slope"},
    ),
    Indicator(
        id="sma",
        name="Simple moving average (SMA)",
        category="Trend",
        explanation="The average closing price over the chosen number of sessions.",
        parameters=(Period(default=200),),
        lines={"average": "sma{period}", "daily change": "sma_slope_{period}"},
    ),
    Indicator(
        id="rsi",
        name="Relative strength index (RSI)",
        category="Momentum",
        explanation="A 0–100 reading of recent gains relative to losses. 30 is commonly called oversold.",
        unit="RSI points",
        typical_range="0–100",
        parameters=(Period(default=14),),
        common_values=(30, 65, 70),
        lines={"value": "rsi{period}"},
    ),
    Indicator(
        id="atr",
        name="Average true range (ATR)",
        category="Volatility",
        explanation="Typical daily price movement including gaps.",
        parameters=(Period(default=14),),
        lines={"value": "atr{period}"},
    ),
    Indicator(
        id="rolling",
        name="Prior closing range",
        category="Price",
        explanation="The highest or lowest close across prior sessions.",
        parameters=(Period(default=20),),
        lines={"upper": "rolling_high_{period}", "lower": "rolling_low_{period}"},
    ),
    Indicator(
        id="donchian",
        name="Donchian channel",
        category="Price",
        explanation="The highest high or lowest low across prior sessions.",
        parameters=(Period(default=20),),
        lines={"upper": "donchian_upper_{period}", "lower": "donchian_lower_{period}"},
    ),
)


_LEGACY_WARMUP = {
    "ema": "N bars; N + 1 for slope",
    "sma": "N bars; N + 1 for slope",
    "rsi": "N + 1 bars",
    "atr": "N bars",
    "rolling": "N + 1 bars",
    "donchian": "N + 1 bars",
}


def _legacy_calculation(
    item: Indicator,
) -> Callable[[dict[str, Any], int], dict[str, Any]]:
    def calculate(context: dict[str, Any], n: int) -> dict[str, Any]:
        return {
            line: legacy_values(
                f"sma{n}_slope"
                if item.id == "sma" and line == "daily change"
                else token.format(id=item.id, period=n),
                context["bars"],
            )
            for line, token in item.lines.items()
        }

    return calculate


def _legacy(item: Indicator) -> Indicator:
    return item.model_copy(
        update={
            "compute": _legacy_calculation(item),
            "legacy": True,
            "aliases": (item.id, "overbought", "oversold", "wilder momentum")
            if item.id == "rsi"
            else (item.id,),
            "value_kind": "bounded 0-100"
            if item.id == "rsi"
            else "volume-scale"
            if item.id == "volume"
            else "price-scale",
            "bounds": (0, 100) if item.id == "rsi" else None,
            "warmup": _LEGACY_WARMUP.get(item.id, "One bar"),
            "output_kinds": {"daily change": "oscillator around zero"}
            if item.id in {"ema", "sma"}
            else {},
        }
    )


INDICATORS = (
    *tuple(map(_legacy, _LEGACY)),
    *PRICE,
    *OSCILLATORS,
)
REGISTRY = {item.id: item for item in INDICATORS}
_TOKENS = tuple(
    (
        item.id,
        line,
        re.compile(template.format(id=item.id, period=r"(?P<period>-?\d+)")),
    )
    for item in INDICATORS
    for line, template in item.lines.items()
)
TRANSFORMS = {
    "lag": "Value N bars ago",
    "rising": "Rising for N bars",
    "falling": "Falling for N bars",
    "high": "Highest value in N bars",
    "low": "Lowest value in N bars",
}


def operand_parts(text: str) -> tuple[str, str | None, int | None]:
    """Decode a bounded causal transform suffix without interpreting user code."""
    if "__" not in text:
        return text, None, None
    base, _, tail = text.partition("__")
    name, _, window = tail.partition("_")
    if (
        name not in TRANSFORMS
        or not window.isdecimal()
        or not 1 <= int(window) <= MAX_TRANSFORM_PERIOD
    ):
        raise ValueError(
            "Use a known indicator transform with a period from 1 to 250 bars"
        )
    return base, name, int(window)


def presentation(item: Indicator, line: str) -> dict[str, Any]:
    """Return per-output units, comparison bounds and threshold chips."""
    kind = item.output_kinds.get(line, item.value_kind)
    if kind == item.value_kind:
        return {
            "kind": kind,
            "unit": item.unit,
            "bounds": item.bounds,
            "typical_range": item.typical_range,
            "common_values": item.common_values,
        }
    unit, typical, values, bounds = RANGES[kind]
    return {
        "kind": kind,
        "unit": unit,
        "bounds": bounds,
        "typical_range": typical,
        "common_values": values,
    }


@lru_cache(maxsize=8192)
def resolve_indicator(text: str) -> tuple[str, str, int | None] | None:
    """Resolve a parser token into its registry ID, output and period."""
    for identifier, line, pattern in _TOKENS:
        match = pattern.fullmatch(text)
        if match:
            period = match.groupdict().get("period")
            return identifier, line, int(period) if period else None
    return None
