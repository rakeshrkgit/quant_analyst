"""Shared report section and numeric display model."""

from dataclasses import dataclass

from validation.resampling import Interval


@dataclass(frozen=True)
class Chart:
    """Data and axis format shared by HTML and PDF charts."""

    x: tuple[str | int, ...]
    paths: tuple[tuple[float, ...], ...]
    y_axis: str
    percent: bool = False
    histogram: bool = False


@dataclass(frozen=True)
class Section:
    """One report section with text, an optional table and an optional chart."""

    title: str
    text: tuple[str, ...] = ()
    table: tuple[tuple[str, ...], ...] = ()
    chart: Chart | None = None


def number(value: float | None, *, percent: bool = False) -> str:
    """Format a report measurement with its configured units."""
    if value is None:
        return "Unavailable"
    return f"{value:.2%}" if percent else f"{value:.4g}"


def interval(value: Interval | None, *, percent: bool = False) -> str:
    """Format a confidence interval with its configured units."""
    return (
        f"{number(value.low, percent=percent)} to {number(value.high, percent=percent)}"
        if value is not None
        else "Unavailable"
    )
