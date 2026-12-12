"""Causal daily chart patterns for the catalog's explicit pattern conventions."""

from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from math import isfinite
from typing import Any

from research_engine.trend_bands import supertrend as supertrend

_NO_OVERLAP_WAVE = 4
_SECOND_WAVE_PHASE = 2
_THIRD_WAVE_PHASE = 3
_PIVOT_CLUSTER_TOLERANCE = 0.01
_MIN_CLUSTER_POINTS = 2
pd = import_module("pandas")


@dataclass(frozen=True)
class Pivot:
    """A strict swing, observable only after its right window."""

    index: int
    price: float
    side: int


def _strict_pivot(
    high: list[float], low: list[float], i: int, left: int, right: int
) -> Pivot | None:
    neighbors = (*range(i - left, i), *range(i + 1, i + right + 1))
    top = all(high[i] > high[j] for j in neighbors)
    bottom = all(low[i] < low[j] for j in neighbors)
    if top == bottom:
        return None
    return Pivot(i, high[i], 1) if top else Pivot(i, low[i], -1)


def confirmed_pivots(
    high: list[float], low: list[float], left: int, right: int
) -> list[Pivot | None]:
    """Return pivots indexed by confirmation bar, excluding double pivots."""
    if min(left, right) < 1:
        raise ValueError("Pivot windows must be positive")
    events: list[Pivot | None] = [None] * len(high)
    for i in range(left, len(high) - right):
        events[i + right] = _strict_pivot(high, low, i, left, right)
    return events


def _active_pivots(
    recent: list[Pivot], pivot: Pivot | None, i: int, window: int, side: int
) -> list[Pivot]:
    active = [p for p in recent if i - p.index <= window]
    if pivot and pivot.side == side:
        active.append(pivot)
    return active


def _cluster_price(recent: list[Pivot]) -> float:
    latest = recent[-1].price if recent else 0
    peers = [
        p.price for p in recent if abs(p.price / latest - 1) <= _PIVOT_CLUSTER_TOLERANCE
    ]
    return (
        sum(peers) / len(peers) if len(peers) >= _MIN_CLUSTER_POINTS else float("nan")
    )


def _append_alternating(
    recent: list[Pivot], pivot: Pivot, count: int
) -> list[Pivot] | None:
    if not recent or recent[-1].side != pivot.side:
        return [*recent, pivot][-count:]
    if (pivot.price - recent[-1].price) * pivot.side <= 0:
        return None
    recent[-1] = pivot
    return recent


class Patterns:
    """Share confirmed chart structure and emit series on their availability bars."""

    def __init__(
        self, fields: dict[str, Any], indicator: Callable[[str, int], Any]
    ) -> None:
        self.fields = fields
        self.indicator = indicator
        self.high, self.low, self.close = (
            fields[name] for name in ("high", "low", "close")
        )
        self.context: dict[str, Any] = {}
        self._events: dict[tuple[int, int], list[Pivot | None]] = {}
        self._trend: dict[tuple[int, float], dict[str, Any]] = {}

    def _pattern_functions(self) -> dict[str, Callable[..., Any]]:
        return {
            "visible_cloud_edge": self.cloud,
            "TENKAN": self.midpoint,
            "KIJUN": self.midpoint,
            "SUPERTREND": self.supertrend,
            "rejection_wick": self.wick,
            "near_prior_extreme": self.near_extreme,
            "robust_zscore": robust_zscore,
            "confirmed_head_shoulders": self.shoulders,
            "confirmed_double_extreme": self.double,
            "confirmed_second_extreme_sweep": self.second_sweep,
            "confirmed_wave2_retracement": lambda lo, hi, d: self.wave(lo, hi, d, 2),
            "confirmed_wave4_no_overlap": lambda lo, hi, d: self.wave(lo, hi, d, 4),
            "confirmed_ABC": self.abc,
            "confirmed_XABCD": self.harmonic,
        }

    def functions(self) -> dict[str, Callable[..., Any]]:
        """Expose only catalog primitives."""
        return {
            "latest_confirmed_level": self.level,
            "confirmed_cluster_level": self.cluster,
            "sweep_and_reclaim": self.sweep,
            "confirmed_divergence": self.divergence,
            "project_last_two_confirmed_pivots": lambda left, right, d: self.line(
                left, right, d, 2
            ),
            "fit_last_three_confirmed_pivots": lambda left, right, d: self.line(
                left, right, d, 3
            ),
            "structure_sequence": self.structure,
            "rsi_failure_swing": failure_swing,
            "recent_failed_breakout": self.failed_breakout,
            "latest_confirmed_breakout_close": lambda n, d: self.breakout(n, d)[0],
            "bars_since_breakout": lambda n, d: self.breakout(n, d)[1],
            **self._pattern_functions(),
        }

    def events(self, left: int, right: int) -> list[Pivot | None]:
        """Cache confirmed events for shared windows."""
        key = left, right
        if key not in self._events:
            self._events[key] = confirmed_pivots(
                self.high.tolist(), self.low.tolist(), left, right
            )
        return self._events[key]

    def level(self, left: int, right: int, side: int) -> Any:
        """Carry forward the latest confirmed high or low."""
        return pd.Series(
            [
                p.price if p and p.side == side else float("nan")
                for p in self.events(left, right)
            ]
        ).ffill()

    def cluster(self, window: int, right: int, side: int) -> Any:
        """Require two pivots within one percent inside the trailing window."""
        recent: list[Pivot] = []
        values = []
        for i, pivot in enumerate(self.events(right, right)):
            recent = _active_pivots(recent, pivot, i, window, side)
            values.append(_cluster_price(recent))
        return pd.Series(values, dtype=float)

    def sweep(self, level: Any, side: int) -> Any:
        """Require an adverse excursion through a level followed by a close back across it."""
        extreme = self.low if side == 1 else self.high
        return ((extreme - level) * side < 0) & ((self.close - level) * side > 0)

    def divergence(
        self, price: Any, oscillator: Any, left: int, right: int, side: int
    ) -> Any:
        """Compare the last two confirmed close pivots and their oscillator readings."""
        previous = None
        signals = []
        for pivot in confirmed_pivots(price.tolist(), price.tolist(), left, right):
            hit = False
            if pivot and pivot.side == -side:
                if previous is not None:
                    hit = (pivot.price - previous.price) * side < 0 and (
                        oscillator.iat[pivot.index] - oscillator.iat[previous.index]
                    ) * side > 0
                previous = pivot
            signals.append(hit)
        return pd.Series(signals, dtype=bool)

    def line(self, left: int, right: int, side: int, count: int) -> Any:
        """Project a least-squares line using only the last confirmed same-side pivots."""
        points: list[Pivot] = []
        levels, errors = [], []
        slope = intercept = error = float("nan")
        for i, pivot in enumerate(self.events(left, right)):
            if pivot and pivot.side == side:
                points = [*points, pivot][-count:]
                if len(points) == count:
                    slope, intercept, error = fit_line(points)
            levels.append(intercept + slope * i)
            errors.append(error)
        self.context["line_max_error_pct"] = pd.Series(errors)
        return pd.Series(levels)

    def structure(self, length: int, side: int) -> Any:
        """Require both confirmed high and low sequences to move directionally."""
        legs: dict[int, list[float]] = {1: [], -1: []}
        values = []
        for pivot in self.events(3, 3):
            if pivot:
                legs[pivot.side] = [*legs[pivot.side], pivot.price][-(length + 1) :]
            values.append(
                all(
                    len(leg) > length
                    and all((y - x) * side > 0 for x, y in zip(leg, leg[1:]))
                    for leg in legs.values()
                )
            )
        return pd.Series(values, dtype=bool)

    def prior(self, window: int, side: int) -> Any:
        """Get a prior directional range edge."""
        return (
            self.high.shift().rolling(window).max()
            if side == 1
            else self.low.shift().rolling(window).min()
        )

    def failed_breakout(self, window: int, side: int, lookback: int) -> Any:
        """Find a past directional probe that closed back inside its range."""
        edge = self.prior(window, side)
        probe = self.high if side == 1 else self.low
        failed = ((probe - edge) * side > 0) & ((self.close - edge) * side <= 0)
        return failed.shift(fill_value=False).rolling(lookback).max() > 0

    def breakout(self, window: int, side: int) -> tuple[Any, Any]:
        """Retain a breach's first close and count bars since it occurred."""
        signed = (self.close - self.prior(window, side)) * side
        event = (signed > 0) & (signed.shift() <= 0)
        index = pd.Series(range(len(self.close)))
        return self.close.where(event).ffill(), index - index.where(event).ffill()

    def midpoint(self, window: int) -> Any:
        """Return the trailing high-low midpoint."""
        return (self.high.rolling(window).max() + self.low.rolling(window).min()) / 2

    def cloud(self, fast: int, slow: int, span: int, side: int) -> Any:
        """Use plotted Ichimoku spans computed slow sessions earlier."""
        a = ((self.midpoint(fast) + self.midpoint(slow)) / 2).shift(slow)
        b = self.midpoint(span).shift(slow)
        frame = pd.concat([a, b], axis=1)
        return (
            frame.max(axis=1, skipna=False)
            if side == 1
            else frame.min(axis=1, skipna=False)
        )

    def supertrend(self, window: int, multiplier: float) -> dict[str, Any]:
        """Return causal final bands and the current Supertrend direction."""
        key = window, multiplier
        if key not in self._trend:
            middle = (self.high + self.low) / 2
            distance = multiplier * self.indicator("atr", window)
            level, side = supertrend(
                self.close.tolist(),
                (middle + distance).tolist(),
                (middle - distance).tolist(),
            )
            self._trend[key] = {"level": pd.Series(level), "side": pd.Series(side)}
        return self._trend[key]

    def wick(self, side: int, min_wick_body: float) -> Any:
        """Require a directional body with a long adverse rejection wick."""
        open_ = self.fields["open"]
        body = (self.close - open_) * side
        wick = open_ - self.low if side == 1 else self.high - open_
        return (body > 0) & (wick >= min_wick_body * body)

    def near_extreme(self, window: int, side: int, tolerance: float) -> Any:
        """Check the current extreme against its prior range edge."""
        edge = self.prior(window, side)
        price = self.high if side == 1 else self.low
        return (price / edge - 1).abs() <= tolerance

    @staticmethod
    def _shape_series(snapshots: list[dict[str, float]]) -> dict[str, Any]:
        return {
            name: pd.Series([item.get(name, float("nan")) for item in snapshots])
            for name in {key for item in snapshots for key in item}
        }

    def shapes(
        self, count: int, shape: Callable[[list[Pivot]], dict[str, float] | None]
    ) -> Any:
        """Use the latest alternating confirmed sequence; keep it until a new pivot."""
        recent: list[Pivot] = []
        active: dict[str, float] = {}
        snapshots, events = [], []
        for pivot in self.events(3, 3):
            event = False
            if pivot:
                updated = _append_alternating(recent, pivot, count)
                if updated is None:
                    snapshots.append(active)
                    events.append(False)
                    continue
                recent = updated
                active = (shape(recent) or {}) if len(recent) == count else {}
                event = bool(active)
            snapshots.append(active)
            events.append(event)
        self.context.update(self._shape_series(snapshots))
        return pd.Series(events, dtype=bool), pd.Series(
            [bool(item) for item in snapshots], dtype=bool
        )

    def shoulders(self, side: int, shoulder_tolerance: float) -> Any:
        """Recognize three alternating extremes with a deeper head."""

        def shape(p: list[Pivot]) -> dict[str, float] | None:
            left, first, head, second, right = p
            if (
                right.side != -side
                or abs(right.price / left.price - 1) > shoulder_tolerance
                or (head.price - left.price) * side >= 0
                or (head.price - right.price) * side >= 0
            ):
                return None
            volume = self.fields["volume"]
            slope, intercept, _ = fit_line([first, second])
            return {
                "neckline_slope": slope,
                "neckline_intercept": intercept,
                "left_shoulder_volume": volume.iat[left.index],
                "right_shoulder_volume": volume.iat[right.index],
            }

        active = self.shapes(5, shape)[1]
        if "neckline_slope" in self.context:
            indices = pd.Series(range(len(self.close)))
            self.context["confirmed_neckline"] = (
                self.context["neckline_intercept"]
                + indices * self.context["neckline_slope"]
            )
        return active

    def double(self, side: int, tolerance: float, min_separation: int) -> Any:
        """Recognize matching confirmed extrema separated by a neckline."""

        def shape(p: list[Pivot]) -> dict[str, float] | None:
            a, neck, b = p
            if (
                b.side == -side
                and b.index - a.index >= min_separation
                and abs(b.price / a.price - 1) <= tolerance
            ):
                return {"pattern_neckline": neck.price}
            return None

        return self.shapes(3, shape)[1]

    def second_sweep(self, side: int, max_overshoot: float) -> Any:
        """Recognize a second extreme that modestly exceeds the first."""

        def shape(p: list[Pivot]) -> dict[str, float] | None:
            a, neck, b = p
            overshoot = (1 - b.price / a.price) * side
            if b.side == -side and 0 < overshoot <= max_overshoot:
                return {"pattern_midpoint": (neck.price + b.price) / 2}
            return None

        return self.shapes(3, shape)[1]

    def wave(self, lower: float, upper: float, side: int, number: int) -> Any:
        """Detect a bounded wave-2 or non-overlapping wave-4 correction."""

        def shape(p: list[Pivot]) -> dict[str, float] | None:
            if p[-1].side != -side:
                return None
            a, b, c = p[-3:]
            if not ratio(
                abs(c.price - b.price), abs(b.price - a.price), (lower, upper)
            ):
                return None
            if number == _NO_OVERLAP_WAVE and (
                (c.price - p[1].price) * side <= 0
                or (p[2].price - p[0].price) * side <= 0
            ):
                return None
            return {f"wave{number - 1}_endpoint": b.price}

        return self.shapes(number + 1, shape)[1]

    def abc(self, *, C_over_A: Any, B_retrace: Any, direction: int) -> Any:
        """Recognize a bounded three-leg corrective pattern."""
        minor = self.events(1, 1)

        def shape(p: list[Pivot]) -> dict[str, float] | None:
            x, a, b, c = p
            first = abs(a.price - x.price)
            if (
                c.side == -direction
                and ratio(abs(b.price - a.price), first, B_retrace)
                and ratio(abs(c.price - b.price), first, C_over_A)
            ):
                last = next(
                    (
                        pivot
                        for pivot in reversed(minor[b.index + 2 : c.index + 1])
                        if pivot and pivot.side == direction
                    ),
                    None,
                )
                if last:
                    return {"wave_C_last_minor_pivot": last.price}
            return None

        return self.shapes(4, shape)[1]

    def harmonic(
        self,
        *,
        B_XA: Any,
        D_XA: Any,
        BC_AB: Any,
        CD_BC: Any,
        tolerance: float,
        direction: int,
    ) -> Any:
        """Emit on confirmation of the last pivot if all specified ratios match."""

        def shape(p: list[Pivot]) -> dict[str, float] | None:
            _, a, _, _, d = p
            xa, ab, bc, cd = (abs(v.price - u.price) for u, v in zip(p, p[1:]))
            legs = (
                (ab, xa, B_XA),
                (abs(d.price - a.price), xa, D_XA),
                (bc, ab, BC_AB),
                (cd, bc, CD_BC),
            )
            if d.side == -direction and all(
                ratio(n, den, bound, tolerance) for n, den, bound in legs
            ):
                return {"harmonic_completion": d.price}
            return None

        return self.shapes(5, shape)[0]


def fit_line(points: list[Pivot]) -> tuple[float, float, float]:
    """Project the pivot line and report the maximum percentage residual."""
    x = sum(p.index for p in points) / len(points)
    y = sum(p.price for p in points) / len(points)
    slope = sum((p.index - x) * (p.price - y) for p in points) / sum(
        (p.index - x) ** 2 for p in points
    )
    intercept = y - slope * x
    error = max(abs(p.price - (slope * p.index + intercept)) / p.price for p in points)
    return slope, intercept, error


def ratio(
    numerator: float, denominator: float, bound: Any, tolerance: float = 0
) -> bool:
    """Compare a positive leg ratio to a scalar or inclusive interval."""
    lo, hi = bound if isinstance(bound, tuple) else (bound, bound)
    return denominator > 0 and bool(
        lo - tolerance <= numerator / denominator <= hi + tolerance
    )


def robust_zscore(values: Any, window: int) -> Any:
    """Normalize by the rolling median absolute deviation."""
    median = values.rolling(window).median()
    mad = values.rolling(window).apply(lambda x: (x - x.median()).abs().median())
    return (values - median) / (1.4826 * mad.replace(0, float("nan")))


def _swing_step(
    phase: int, peak: float, signed: float, prior: float, threshold: float
) -> tuple[int, float, bool]:
    if not isfinite(signed):
        return 0, peak, False
    if signed <= threshold:
        return 1, peak, False
    if phase == 1:
        return 2, signed, False
    if phase == _SECOND_WAVE_PHASE:
        return 3 if signed < prior else 2, max(peak, signed), False
    if phase == _THIRD_WAVE_PHASE and signed > peak:
        return 0, peak, True
    return phase, peak, False


def failure_swing(values: Any, threshold: float, side: int) -> Any:
    """Detect an oscillator's extreme, rebound, shallower pullback, and rebound break."""
    phase = 0
    peak = prior = 0.0
    flags = []
    for value in values:
        signed = value * side
        phase, peak, flag = _swing_step(phase, peak, signed, prior, threshold * side)
        flags.append(flag)
        prior = signed
    return pd.Series(flags, dtype=bool)
