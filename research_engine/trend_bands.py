"""Track final Supertrend bands through completed daily closes."""

from math import isfinite


def _trend_bounds(
    direction: int, high: float, low: float, previous: float, top: float, bottom: float
) -> tuple[float, float]:
    top = high if direction == 0 or high < top or previous > top else top
    bottom = low if direction == 0 or low > bottom or previous < bottom else bottom
    return top, bottom


def _trend_direction(direction: int, price: float, top: float, bottom: float) -> int:
    if direction == 0 or (direction > 0 and price < bottom):
        return -1
    if direction < 0 and price > top:
        return 1
    return direction


def supertrend(
    close: list[float], upper: list[float], lower: list[float]
) -> tuple[list[float], list[int]]:
    """Trail final bands and flip only after a closing price crosses a band."""
    levels, sides = [], []
    direction = 0
    top = bottom = previous = float("nan")
    for price, high, low in zip(close, upper, lower, strict=True):
        if isfinite(high) and isfinite(low):
            top, bottom = _trend_bounds(direction, high, low, previous, top, bottom)
            direction = _trend_direction(direction, price, top, bottom)
        levels.append(bottom if direction == 1 else top)
        sides.append(direction)
        previous = price
    return levels, sides
