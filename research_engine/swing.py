"""Confirmed swing setups and causal EMA crossover signals."""

from collections.abc import Sequence

from research_engine.indicators import Bar, indicator_values

Cross = tuple[int, float | None]


def swing_setups(bars: Sequence[Bar], right: int) -> list[int]:
    """Mark strict pivots on their confirmation bar, excluding double pivots."""
    if right < 1:
        raise ValueError("Right-side window must be positive")
    left = 3 * right
    confirmed = [0] * len(bars)
    for pivot in range(left, len(bars) - right):
        peers = (*bars[pivot - left : pivot], *bars[pivot + 1 : pivot + right + 1])
        low = bars[pivot].low < min(bar.low for bar in peers)
        high = bars[pivot].high > max(bar.high for bar in peers)
        confirmed[pivot + right] = int(low) - int(high)
    return confirmed


def _crossing(
    previous: tuple[float, float] | None,
    a: float,
    b: float,
    armed: int,
    unrestricted: bool,
) -> Cross:
    if previous is None:
        return 0, None
    old = previous[0] - previous[1]
    new = a - b
    side = int(old <= 0 < new) - int(old >= 0 > new)
    if side and (unrestricted or side == armed):
        return side, previous[0] - old / (new - old) * (a - previous[0])
    return 0, None


def crossings(
    fast: Sequence[float | None],
    slow: Sequence[float | None],
    setups: Sequence[int] | None,
) -> list[Cross]:
    """Consume the latest qualifying setup and record the interpolated EMA level."""
    if setups is None:
        setups = [0] * len(fast)
        unrestricted = True
    else:
        unrestricted = False
    armed = 0
    previous: tuple[float, float] | None = None
    signals: list[Cross] = []
    for a, b, setup in zip(fast, slow, setups, strict=True):
        armed = setup or armed
        signal: Cross = (0, None)
        if a is None or b is None:
            previous = None
        else:
            signal = _crossing(previous, a, b, armed, unrestricted)
            if signal[0]:
                armed = 0
            previous = a, b
        signals.append(signal)
    return signals


def swing_crossings(bars: Sequence[Bar], right: int | None) -> list[Cross]:
    """Generate 9/25 EMA crossovers, optionally gated by confirmed swings."""
    return crossings(
        indicator_values("ema9", bars),
        indicator_values("ema25", bars),
        None if right is None else swing_setups(bars, right),
    )
