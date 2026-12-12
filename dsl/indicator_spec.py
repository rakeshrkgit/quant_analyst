"""Define reusable metadata and computation adapters for daily indicators."""

from collections.abc import Callable
from typing import Any, Literal, TypedDict, Unpack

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


class _IndicatorOptions(TypedDict, total=False):
    period: int | None
    lines: str
    kind: str
    aliases: str
    warmup: str
    minimum: int
    output_kinds: dict[str, str] | None
    bounds: tuple[float, float] | None
    typical: str | None
    common: tuple[int, ...] | None


def _frame_calculator(
    function: Callable[[Any, int], Any],
) -> Callable[[dict[str, Any], int], dict[str, Any]]:
    def compute(context: dict[str, Any], n: int) -> dict[str, Any]:
        calculated = function(context["frame"], n)
        return calculated if isinstance(calculated, dict) else {"value": calculated}

    return compute


class _IndicatorMetadata(TypedDict):
    parameters: tuple[Period, ...]
    lines: dict[str, str]
    aliases: tuple[str, ...]
    value_kind: str
    unit: str
    bounds: tuple[float, float] | None
    typical_range: str
    common_values: tuple[int, ...]
    output_kinds: dict[str, str]
    typical_use: str
    warmup: str


def _metadata(
    identifier: str, use: str, options: _IndicatorOptions
) -> _IndicatorMetadata:
    period = options.get("period")
    kind = options.get("kind", "price-scale")
    unit, range_text, defaults, domain = RANGES[kind]
    periods = (
        ()
        if period is None
        else (Period(default=period, min=options.get("minimum", 2)),)
    )
    return {
        "parameters": periods,
        "lines": _line_tokens(
            identifier, options.get("lines", "value"), period is not None
        ),
        "aliases": (identifier, *options.get("aliases", "").split()),
        "value_kind": kind,
        "unit": unit,
        "bounds": options.get("bounds") or domain,
        "typical_range": options.get("typical") or range_text,
        "common_values": options.get("common") or defaults,
        "output_kinds": options.get("output_kinds") or {},
        "typical_use": use,
        "warmup": options.get("warmup", "One completed session"),
    }


def indicator(
    identifier: str,
    name: str,
    category: Category,
    explanation: str,
    function: Callable[[Any, int], Any],
    *,
    use: str,
    **options: Unpack[_IndicatorOptions],
) -> Indicator:
    """Build metadata for a frame-based indicator."""
    return Indicator(
        id=identifier,
        name=name,
        category=category,
        explanation=explanation,
        compute=_frame_calculator(function),
        **_metadata(identifier, use, options),
    )
