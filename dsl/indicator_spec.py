"""Define reusable metadata and computation adapters for daily indicators."""

from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, Field


class Period(BaseModel):
    """Supported period input."""

    name: str = "period"
    label: str = "Trading sessions"
    default: int
    min: int = 1
    max: int = 1000
    step: int = 1
    type: Literal["integer"] = "integer"


Category = Literal[
    "Price",
    "Trend",
    "Momentum",
    "Volatility",
    "Volume",
    "Statistical",
    "Candlestick patterns",
]


class Indicator(BaseModel):
    """Daily operand metadata shared by parsing and UI."""

    id: str
    name: str
    category: Category
    explanation: str
    unit: str = "price"
    typical_range: str = "Depends on the scrip"
    parameters: tuple[Period, ...] = ()
    lines: dict[str, str] = {"value": "{id}"}
    common_values: tuple[int, ...] = (0, 1)
    aliases: tuple[str, ...] = ()
    typical_use: str = "Compare the series with another value in the same units."
    value_kind: str = "price-scale"
    bounds: tuple[float, float] | None = None
    warmup: str = "One completed session unless a period is specified"
    output_kinds: dict[str, str] = Field(default_factory=dict)
    compute: Callable[[dict[str, Any], int], dict[str, Any]] = Field(
        default=lambda context, n: {}, exclude=True
    )
    legacy: bool = Field(default=False, exclude=True)


RANGES: dict[str, tuple[str, str, tuple[int, ...], tuple[float, float] | None]] = {
    "price-scale": ("price", "Depends on the scrip", (0, 1), None),
    "bounded 0-100": ("points", "0–100", (20, 50, 80), (0, 100)),
    "oscillator around zero": (
        "points",
        "Around zero; scale depends on the scrip or formula",
        (-1, 0, 1),
        None,
    ),
    "percentage": ("%", "Percentage points; depends on the scrip", (-5, 0, 5), None),
    "ratio": ("ratio", "1 means equal to the reference", (0, 1, 2), None),
    "volume-scale": (
        "units traded",
        "Nonnegative when measuring volume; flow can be signed",
        (0, 100000, 1000000),
        None,
    ),
    "boolean": ("flag", "0 = false, 1 = true", (0, 1), (0, 1)),
}


def _line_tokens(identifier: str, lines: str, with_period: bool) -> dict[str, str]:
    names = lines.split()
    period_token = "_{period}" if with_period else ""
    return {
        line: identifier + ("_" + line if len(names) > 1 else "") + period_token
        for line in names
    }


def indicator(
    identifier: str,
    name: str,
    category: Category,
    explanation: str,
    function: Callable[[Any, int], Any],
    *,
    period: int | None = None,
    lines: str = "value",
    kind: str = "price-scale",
    aliases: str = "",
    use: str,
    warmup: str = "One completed session",
    minimum: int = 2,
    output_kinds: dict[str, str] | None = None,
    bounds: tuple[float, float] | None = None,
    typical: str | None = None,
    common: tuple[int, ...] | None = None,
) -> Indicator:
    """Build metadata for a frame-based indicator."""

    def compute(context: dict[str, Any], n: int) -> dict[str, Any]:
        calculated = function(context["frame"], n)
        return calculated if isinstance(calculated, dict) else {"value": calculated}

    unit, range_text, defaults, domain = RANGES[kind]
    return Indicator(
        id=identifier,
        name=name,
        category=category,
        explanation=explanation,
        compute=compute,
        parameters=()
        if period is None
        else (Period(default=period, min=minimum, max=1000),),
        lines=_line_tokens(identifier, lines, period is not None),
        aliases=(identifier, *aliases.split()),
        value_kind=kind,
        unit=unit,
        bounds=bounds or domain,
        typical_range=typical or range_text,
        common_values=common or defaults,
        output_kinds=output_kinds or {},
        typical_use=use,
        warmup=warmup,
    )
