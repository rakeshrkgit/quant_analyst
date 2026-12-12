"""Causal daily OHLCV formulas for the indicator registry."""

from importlib import import_module
from math import isfinite
from typing import Any

from research_engine.catalog_patterns import supertrend as trail_supertrend

_MINIMUM_PAIRED_BARS = 2
_DOJI_BODY_PERCENT = 10

np = import_module("numpy")
pd = import_module("pandas")


def divide(left: Any, right: Any) -> Any:
    """Represent undefined ratios as missing observations."""
    return left / right.where(right != 0)


def ema(series: Any, n: int) -> Any:
    """First-price-seeded exponential average."""
    return series.ewm(span=n, adjust=False, min_periods=n).mean()


def wilder(series: Any, n: int) -> Any:
    """Seed Wilder smoothing from the first complete arithmetic window."""
    seed = series.rolling(n).mean()
    first = seed.first_valid_index()
    if first is None:
        return seed
    initial = series.copy()
    initial.loc[:first] = seed.loc[:first]
    return initial.ewm(alpha=1 / n, adjust=False).mean()


def rsi(series: Any, n: int) -> Any:
    """Compute Wilder RSI with 50 on flat completed windows."""
    delta = series.diff()
    gain, loss = wilder(delta.clip(lower=0), n), wilder(-delta.clip(upper=0), n)
    total = gain + loss
    return (100 * divide(gain, total)).mask(total == 0, 50)


def true_range(frame: Any) -> Any:
    """Retain overnight gaps in daily range."""
    previous = frame.close.shift()
    return pd.concat(
        [
            frame.high - frame.low,
            (frame.high - previous).abs(),
            (frame.low - previous).abs(),
        ],
        axis=1,
    ).max(axis=1)


def _central_pivot_range(high: Any, low: Any, pivot: Any) -> dict[str, Any]:
    bc = (high + low) / 2
    tc = 2 * pivot - bc
    return {
        "pivot": pivot,
        "bc": bc,
        "tc": tc,
        "lower": np.minimum(bc, tc),
        "upper": np.maximum(bc, tc),
        "width_pct": 100 * divide((tc - bc).abs(), pivot),
    }


_CAMARILLA_DIVISORS = (12, 6, 4, 2)
_CAMARILLA_RANGE_FACTOR = 1.1
_FIBONACCI_FACTORS = (0.382, 0.618, 1.0)


def _camarilla_levels(pivot: Any, close: Any, width: Any) -> dict[str, Any]:
    return {
        "pivot": pivot,
        **{
            f"{side}{i}": close + sign * width * _CAMARILLA_RANGE_FACTOR / divisor
            for side, sign in (("r", 1), ("s", -1))
            for i, divisor in enumerate(_CAMARILLA_DIVISORS, 1)
        },
    }


def _pivot_levels(
    pivot: Any, center: Any, width: Any, factors: tuple[float, ...]
) -> dict[str, Any]:
    return {
        "pivot": pivot,
        **{
            f"{side}{i}": center + sign * width * factor
            for side, sign in (("r", 1), ("s", -1))
            for i, factor in enumerate(factors, 1)
        },
    }


def pivots(frame: Any, n: int, kind: str) -> dict[str, Any]:
    """Use only the previous session to compute daily levels."""
    high, low, close = frame.high.shift(), frame.low.shift(), frame.close.shift()
    pivot = (high + low + close) / 3
    width = high - low
    if kind == "cpr":
        return _central_pivot_range(high, low, pivot)
    if kind == "camarilla":
        return _camarilla_levels(pivot, close, width)
    if kind == "fibonacci":
        return _pivot_levels(pivot, pivot, width, _FIBONACCI_FACTORS)
    return {
        "pivot": pivot,
        "r1": 2 * pivot - low,
        "s1": 2 * pivot - high,
        "r2": pivot + width,
        "s2": pivot - width,
        "r3": high + 2 * (pivot - low),
        "s3": low - 2 * (high - pivot),
    }


def year_range(frame: Any, n: int) -> dict[str, Any]:
    """Use the trailing 252-session high and low, including the current bar."""
    high = frame.high.rolling(252).max()
    low = frame.low.rolling(252).min()
    return {
        "high": high,
        "low": low,
        "from_high": 100 * (divide(frame.close, high) - 1),
        "from_low": 100 * (divide(frame.close, low) - 1),
    }


def drawdown(frame: Any, n: int) -> Any:
    """Return the worst peak-relative loss wholly inside each trailing window."""
    return frame.close.rolling(n).apply(
        lambda a: 100 * np.min(a / np.maximum.accumulate(a) - 1), raw=True
    )


def streak(changes: Any) -> Any:
    """Count signed consecutive moves; ties reset the streak."""
    signs = np.sign(changes.fillna(0))
    groups = signs.ne(signs.shift()).cumsum()
    return (signs.groupby(groups).cumcount() + 1) * signs


def flow(frame: Any) -> Any:
    """Volume weighted by the close’s position within the bar."""
    return (
        divide(2 * frame.close - frame.high - frame.low, frame.high - frame.low).fillna(
            0
        )
        * frame.volume
    )


def mfi(frame: Any, n: int) -> Any:
    """Balance positive and negative volume-weighted typical prices."""
    typical = (frame.high + frame.low + frame.close) / 3
    money = typical * frame.volume
    delta = typical.diff()
    positive = money.where(delta > 0, 0).where(delta.notna()).rolling(n).sum()
    negative = money.where(delta < 0, 0).where(delta.notna()).rolling(n).sum()
    return (100 * divide(positive, positive + negative)).mask(
        (positive + negative) == 0, 50
    )


def weighted(series: Any, n: int) -> Any:
    """Linearly weight more recent prices."""
    weights = np.arange(1, n + 1)
    return series.rolling(n).apply(lambda a: a.dot(weights) / weights.sum(), raw=True)


def triple(series: Any, n: int) -> tuple[Any, Any, Any]:
    """Return three consecutive levels of EMA smoothing."""
    first = ema(series, n)
    second = ema(first, n)
    return first, second, ema(second, n)


def kama(frame: Any, n: int) -> Any:
    """Compute Kaufman's adaptive average with fast 2 and slow 30."""
    close = frame.close
    volatility = close.diff().abs().rolling(n).sum()
    efficiency = divide(close.diff(n).abs(), volatility).mask(volatility == 0, 0)
    smooth = (efficiency * (2 / 3 - 2 / 31) + 2 / 31) ** 2
    result = np.full(len(close), np.nan)
    for i in range(n, len(close)):
        prior = result[i - 1] if i > n else close.iloc[i - 1]
        result[i] = prior + smooth.iloc[i] * (close.iloc[i] - prior)
    return pd.Series(result, index=close.index)


def macd(frame: Any, n: int) -> dict[str, Any]:
    """EMA 12 versus configurable slow EMA, plus its nine-session signal."""
    line = ema(frame.close, 12) - ema(frame.close, n)
    signal = ema(line, 9)
    return {"line": line, "signal": signal, "histogram": line - signal}


def adx(frame: Any, n: int) -> dict[str, Any]:
    """Calculate Wilder directional indices and average directional movement."""
    up, down = frame.high.diff(), -frame.low.diff()
    atr = wilder(true_range(frame), n)
    plus = (100 * divide(wilder(up.where((up > down) & (up > 0), 0), n), atr)).mask(
        atr == 0, 0
    )
    minus = (
        100 * divide(wilder(down.where((down > up) & (down > 0), 0), n), atr)
    ).mask(atr == 0, 0)
    total = plus + minus
    dx = (100 * divide((plus - minus).abs(), total)).mask(total == 0, 0)
    return {"adx": wilder(dx, n), "plus_di": plus, "minus_di": minus}


def supertrend(frame: Any, n: int) -> dict[str, Any]:
    """Trail three Wilder ATRs around the high-low midpoint."""
    middle = (frame.high + frame.low) / 2
    spread = 3 * wilder(true_range(frame), n)
    levels, sides = trail_supertrend(
        frame.close.tolist(), (middle + spread).tolist(), (middle - spread).tolist()
    )
    return {"line": levels, "direction": [side if side else None for side in sides]}


def _new_sar_extreme(high: float, low: float, extreme: float, rising: bool) -> bool:
    return high > extreme if rising else low < extreme


def _sar_step(
    highs: Any,
    lows: Any,
    i: int,
    level: float,
    extreme: float,
    acceleration: float,
    rising: bool,
) -> tuple[float, float, float, bool]:
    projected = level + acceleration * (extreme - level)
    clamp = lows if rising else highs
    level = (
        min(projected, *clamp[i - 2 : i])
        if rising
        else max(projected, *clamp[i - 2 : i])
    )
    reversed_ = lows[i] < level if rising else highs[i] > level
    if reversed_:
        level, rising, acceleration = extreme, not rising, 0.02
        extreme = highs[i] if rising else lows[i]
        return level, extreme, acceleration, rising
    if _new_sar_extreme(highs[i], lows[i], extreme, rising):
        extreme = highs[i] if rising else lows[i]
        acceleration = min(0.20, acceleration + 0.02)
    return level, extreme, acceleration, rising


def sar(frame: Any, n: int) -> Any:
    """Use a 0.02 acceleration step capped at 0.20 and two-bar clamps."""
    highs, lows = frame.high.to_numpy(), frame.low.to_numpy()
    result = np.full(len(frame), np.nan)
    if len(frame) < _MINIMUM_PAIRED_BARS:
        return pd.Series(result)
    rising = frame.close.iloc[1] >= frame.close.iloc[0]
    level = min(lows[:2]) if rising else max(highs[:2])
    extreme = max(highs[:2]) if rising else min(lows[:2])
    acceleration = 0.02
    result[1] = level
    for i in range(2, len(frame)):
        level, extreme, acceleration, rising = _sar_step(
            highs, lows, i, level, extreme, acceleration, rising
        )
        result[i] = level
    return pd.Series(result)


def cloud(frame: Any, n: int) -> dict[str, Any]:
    """Align forward-plotted spans to their visible bar without reading future prices."""

    def mid(window: int) -> Any:
        return (frame.high.rolling(window).max() + frame.low.rolling(window).min()) / 2

    tenkan, kijun = mid(9), mid(26)
    return {
        "tenkan": tenkan,
        "kijun": kijun,
        "senkou_a": ((tenkan + kijun) / 2).shift(26),
        "senkou_b": mid(n).shift(26),
        "chikou": frame.close,
    }


def aroon(frame: Any, n: int) -> dict[str, Any]:
    """Measure recency of the most recent high and low over N+1 bars."""
    up = (
        100
        * frame.high.rolling(n + 1).apply(lambda a: n - np.argmax(a[::-1]), raw=True)
        / n
    )
    down = (
        100
        * frame.low.rolling(n + 1).apply(lambda a: n - np.argmin(a[::-1]), raw=True)
        / n
    )
    return {"up": up, "down": down, "oscillator": up - down}


def stochastic(frame: Any, n: int, on_rsi: bool = False) -> dict[str, Any]:
    """Use fast %K and its three-session simple %D."""
    value = rsi(frame.close, n) if on_rsi else frame.close
    low = (value if on_rsi else frame.low).rolling(n).min()
    high = (value if on_rsi else frame.high).rolling(n).max()
    k = (100 * divide(value - low, high - low)).mask(high == low, 50)
    return {"k": k, "d": k.rolling(3).mean()}


def ultimate(frame: Any, n: int) -> Any:
    """Combine seven, fourteen and twenty-eight-session buying pressure."""
    prior = frame.close.shift()
    lo, hi = np.minimum(frame.low, prior), np.maximum(frame.high, prior)
    pressure, width = frame.close - lo, hi - lo
    return (
        100
        * sum(
            weight * divide(pressure.rolling(window).sum(), width.rolling(window).sum())
            for weight, window in ((4, 7), (2, 14), (1, 28))
        )
        / 7
    )


def connors(frame: Any, n: int) -> dict[str, Any]:
    """Average three-day price RSI, two-day streak RSI and prior-return rank."""
    close = frame.close
    returns = close.pct_change(fill_method=None)
    rank = returns.rolling(n + 1).apply(
        lambda a: 100 * np.mean(a[:-1] < a[-1]), raw=True
    )
    price, streak_rsi = rsi(close, 3), rsi(streak(close.diff()), 2)
    return {
        "value": (price + streak_rsi + rank) / 3,
        "rsi": price,
        "streak_rsi": streak_rsi,
        "rank": rank,
    }


def channel(frame: Any, n: int, bollinger: bool) -> dict[str, Any]:
    """Two population standard deviations or two Wilder ATRs around a center."""
    close = frame.close
    center = close.rolling(n).mean() if bollinger else ema(close, n)
    offset = 2 * (
        close.rolling(n).std(ddof=0) if bollinger else wilder(true_range(frame), n)
    )
    lower, upper = center - offset, center + offset
    result = {"upper": upper, "middle": center, "lower": lower}
    if bollinger:
        result.update(
            {
                "percent_b": divide(close - lower, upper - lower),
                "bandwidth": 100 * divide(upper - lower, center),
            }
        )
    return result


def squeeze(frame: Any, n: int) -> Any:
    """Mark Bollinger bands strictly inside Keltner bands."""
    bb, kc = channel(frame, n, True), channel(frame, n, False)
    return ((bb["upper"] < kc["upper"]) & (bb["lower"] > kc["lower"])).where(
        bb["upper"].notna() & kc["upper"].notna()
    )


def candle(frame: Any, n: int) -> dict[str, Any]:
    """Normalize candle anatomy, and compare bodies/ranges with the prior bar."""
    opening, high, low, close = frame.open, frame.high, frame.low, frame.close
    width = high - low
    body = 100 * divide((close - opening).abs(), width)
    prior_open, prior_close = opening.shift(), close.shift()
    bull = (
        (close > opening)
        & (prior_close < prior_open)
        & (opening <= prior_close)
        & (close >= prior_open)
    )
    bear = (
        (close < opening)
        & (prior_close > prior_open)
        & (opening >= prior_close)
        & (close <= prior_open)
    )
    known = prior_close.notna()
    return {
        "body_pct": body,
        "upper_wick_pct": 100 * divide(high - np.maximum(opening, close), width),
        "lower_wick_pct": 100 * divide(np.minimum(opening, close) - low, width),
        "inside": ((high < high.shift()) & (low > low.shift())).where(known),
        "outside": ((high > high.shift()) & (low < low.shift())).where(known),
        "bullish_engulfing": bull.where(known),
        "bearish_engulfing": bear.where(known),
        "doji": (body <= _DOJI_BODY_PERCENT).where(body.notna()),
    }


def regression(frame: Any, n: int) -> Any:
    """Fit a least-squares slope in price units per session."""
    offsets = np.arange(n) - (n - 1) / 2
    return frame.close.rolling(n).apply(
        lambda a: a.dot(offsets) / (offsets @ offsets), raw=True
    )


def clean(values: Any) -> list[float | None]:
    """Convert registry series to finite comparison inputs."""
    return [
        float(value) if value is not None and isfinite(value) else None
        for value in values
    ]


def transform(values: Any, kind: str, n: int) -> Any:
    """Apply a causal lag, consecutive trend, or inclusive trailing extreme."""
    series = pd.Series(values, dtype=float)
    if kind == "lag":
        return series.shift(n)
    if kind == "high":
        return series.rolling(n).max()
    if kind == "low":
        return series.rolling(n).min()
    delta = series.diff()
    positive = (delta > 0) if kind == "rising" else (delta < 0)
    counts = positive.where(delta.notna()).rolling(n).sum()
    return (counts == n).where(counts.notna())
