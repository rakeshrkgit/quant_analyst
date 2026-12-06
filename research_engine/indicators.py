"""Compute causal daily indicators and expose missing warm-up values."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from importlib import import_module
from statistics import fmean
from typing import Any


@dataclass(frozen=True)
class Bar:
    """Daily adjusted OHLCV in chronological index order."""

    open: float
    high: float
    low: float
    close: float
    volume: float


Values = list[float | None]
Selector = Callable[[Sequence[float]], float]
_MOVING = re.compile(r"(ema|sma|rsi|atr)(\d+)(_slope)?")
_BREAKOUT = re.compile(
    r"(rolling_low|rolling_high|donchian_lower|donchian_upper)_(\d+)"
)
_BREAKOUT_FIELDS: dict[str, tuple[str, Selector]] = {
    "rolling_low": ("close", min),
    "rolling_high": ("close", max),
    "donchian_lower": ("low", min),
    "donchian_upper": ("high", max),
}


def _average(
    values: Sequence[float], period: int, alpha: float | None = None
) -> Values:
    if len(values) < period:
        return [None] * len(values)
    start = period - 1
    average = fmean(values[:period])
    if alpha is not None:
        average = values[0]
        for value in values[1:period]:
            average += (value - average) * alpha
    result: Values = [None] * start + [average]
    for value in values[period:]:
        average += (value - average) * (alpha if alpha is not None else 1 / period)
        result.append(average)
    return result


def _rolling(
    values: Sequence[float], period: int, offset: int, reducer: Selector
) -> Values:
    start = period - 1 + offset
    result: Values = [None] * min(start, len(values))
    result.extend(
        reducer(values[i + 1 - offset - period : i + 1 - offset])
        for i in range(start, len(values))
    )
    return result


def _rsi(closes: Sequence[float], period: int) -> Values:
    changes = [current - previous for previous, current in zip(closes, closes[1:])]
    gains = _average([max(change, 0.0) for change in changes], period)
    losses = _average([max(-change, 0.0) for change in changes], period)
    if not closes:
        return []
    result: Values = [None]
    for gain, loss in zip(gains, losses, strict=True):
        if gain is None or loss is None:
            result.append(None)
        else:
            result.append(50 if gain + loss == 0 else 100 * gain / (gain + loss))
    return result


def _true_ranges(bars: Sequence[Bar]) -> list[float]:
    if not bars:
        return []
    return [
        bars[0].high - bars[0].low,
        *(
            max(
                bar.high - bar.low,
                abs(bar.high - prior.close),
                abs(bar.low - prior.close),
            )
            for prior, bar in zip(bars, bars[1:])
        ),
    ]


def _changes(average: Values) -> Values:
    return [
        None,
        *(
            current - prior if current is not None and prior is not None else None
            for prior, current in zip(average, average[1:])
        ),
    ]


def _moving(name: str, period: int, slope: bool, bars: Sequence[Bar]) -> Values:
    closes = [bar.close for bar in bars]
    if name == "rsi":
        return _rsi(closes, period)
    if name == "atr":
        return _average(_true_ranges(bars), period)
    average = (
        _rolling(closes, period, 0, fmean)
        if name == "sma"
        else _average(closes, period, 2 / (period + 1))
    )
    if not slope or not average:
        return average
    return _changes(average)


def legacy_values(name: str, bars: Sequence[Bar]) -> Values:
    """Return values at bar close, using prior bars only for breakout thresholds."""
    if name in {"open", "high", "low", "close", "volume"}:
        return [float(getattr(bar, name)) for bar in bars]
    if name in {"rsi", "atr"}:
        return _moving(name, 14, False, bars)
    moving = _MOVING.fullmatch(name)
    if moving and int(moving[2]) in range(1, 1001):
        return _moving(moving[1], int(moving[2]), bool(moving[3]), bars)
    breakout = _BREAKOUT.fullmatch(name)
    if breakout and int(breakout[2]) in range(1, 1001):
        field, reducer = _BREAKOUT_FIELDS[breakout[1]]
        values = [float(getattr(bar, field)) for bar in bars]
        return _rolling(values, int(breakout[2]), 1, reducer)
    raise ValueError(f"Unknown daily indicator: {name}")


def _indicator_reference(
    name: str,
) -> tuple[str, str, int | None, str | None, int | None]:
    from dsl.registry import REGISTRY, operand_parts, resolve_indicator

    base, change, length = operand_parts(name)
    canonical = f"{base}14" if base in {"rsi", "atr"} else base
    reference = resolve_indicator(canonical)
    if reference is None:
        raise ValueError(f"Unknown daily indicator: {name}")
    identifier, line, period = reference
    item = REGISTRY[identifier]
    if (
        period is not None
        and not item.parameters[0].min <= period <= item.parameters[0].max
    ):
        raise ValueError(f"Invalid indicator window in {name}")
    return identifier, line, period, change, length


def _indicator_frame(bars: Sequence[Bar]) -> Any:
    pandas = import_module("pandas")
    return pandas.DataFrame(
        {
            field: [getattr(bar, field) for bar in bars]
            for field in ("open", "high", "low", "close", "volume")
        },
        dtype=float,
    )


def indicator_columns(names: Sequence[str], bars: Sequence[Bar]) -> dict[str, Values]:
    """Compute each requested indicator family and parameter set once per signal pass."""
    from dsl.registry import REGISTRY
    from research_engine.indicator_math import clean, transform

    context: dict[str, Any] = {"bars": bars}
    cache: dict[tuple[str, int | None], dict[str, Any]] = {}
    output = {}
    for name in names:
        identifier, line, period, change, length = _indicator_reference(name)
        item = REGISTRY[identifier]
        key = identifier, period
        if key not in cache:
            if not item.legacy and "frame" not in context:
                context["frame"] = _indicator_frame(bars)
            cache[key] = item.compute(context, period or 1)
        values = cache[key][line]
        if change is not None and length is not None:
            values = transform(values, change, length)
        output[name] = clean(values)
    return output


def indicator_values(name: str, bars: Sequence[Bar]) -> Values:
    """Return causal values for one registered daily operand."""
    return indicator_columns([name], bars)[name]
