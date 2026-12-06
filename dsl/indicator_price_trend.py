"""Register price, volume and trend indicators."""

from functools import partial
from math import sqrt
from typing import Any

from dsl.indicator_spec import indicator
from research_engine import indicator_math as math

_LEVELS = "pivot r1 r2 r3 s1 s2 s3"
_PRICE = (
    indicator(
        "typical",
        "Typical price",
        "Price",
        "Averages the high, low and close.",
        lambda d, n: (d.high + d.low + d.close) / 3,
        aliases="hlc3",
        use="Compare the typical trading level with yesterday’s close.",
    ),
    indicator(
        "median_price",
        "Median price (HL2)",
        "Price",
        "The midpoint of the session high and low.",
        lambda d, n: (d.high + d.low) / 2,
        aliases="hl2 midpoint",
        use="Use the midpoint when the close is noisy.",
    ),
    indicator(
        "weighted_close",
        "Weighted close (HLCC4)",
        "Price",
        "Gives the close twice the weight of high or low.",
        lambda d, n: (d.high + d.low + 2 * d.close) / 4,
        aliases="hlcc4",
        use="Compare closing strength with a daily midpoint.",
    ),
    indicator(
        "prior",
        "Prior day levels",
        "Price",
        "Prices from the previous completed session.",
        lambda d, n: {key: d[key].shift() for key in ("high", "low", "close")},
        lines="high low close",
        aliases="previous yesterday",
        warmup="2 bars",
        use="Test whether today's close exceeded yesterday's high.",
    ),
    *(
        indicator(
            key,
            title,
            "Price",
            "Prior-session levels computed from completed adjusted OHLC.",
            partial(math.pivots, kind=key),
            lines=lines,
            aliases="pivot support resistance",
            output_kinds={"width_pct": "percentage"} if key == "cpr" else None,
            warmup="2 bars",
            use="Compare the current close with a level known at the start of the session.",
        )
        for key, title, lines in (
            ("classic", "Classic pivots", _LEVELS),
            ("fibonacci", "Fibonacci pivots", _LEVELS),
            ("camarilla", "Camarilla pivots", _LEVELS + " r4 s4"),
            ("cpr", "Central pivot range (CPR)", "pivot bc tc lower upper width_pct"),
        )
    ),
    indicator(
        "gap",
        "Opening gap %",
        "Price",
        "Open relative to the previous adjusted close.",
        lambda d, n: 100 * (math.divide(d.open, d.close.shift()) - 1),
        kind="percentage",
        warmup="2 bars",
        use="Identify unusually large overnight moves.",
    ),
    indicator(
        "roc",
        "Rate of change (ROC)",
        "Momentum",
        "Percentage change from N sessions earlier.",
        lambda d, n: 100 * (math.divide(d.close, d.close.shift(n)) - 1),
        period=20,
        minimum=1,
        aliases="percent change return",
        kind="percentage",
        warmup="N + 1 bars",
        use="A positive value means the price rose over the chosen period.",
    ),
    indicator(
        "yearly",
        "52-week range",
        "Price",
        "Trailing high and low over 252 trading sessions, plus percentage distances.",
        math.year_range,
        aliases="52 week highest lowest distance",
        lines="high low from_high from_low",
        output_kinds={"from_high": "percentage", "from_low": "percentage"},
        warmup="252 bars",
        use="Compare the close with the previous year’s range.",
    ),
)
_VOLUME = (
    indicator(
        "volsma",
        "Volume SMA",
        "Volume",
        "Average reported daily traded volume.",
        lambda d, n: d.volume.rolling(n).mean(),
        period=20,
        kind="volume-scale",
        warmup="N bars",
        use="Compare today’s volume with a typical recent session.",
    ),
    indicator(
        "volratio",
        "Volume ratio",
        "Volume",
        "Today's volume divided by the trailing average including today.",
        lambda d, n: math.divide(d.volume, d.volume.rolling(n).mean()),
        period=20,
        kind="ratio",
        warmup="N bars",
        aliases="spike relative volume",
        use="A reading of 2 means twice the recent average.",
    ),
    indicator(
        "obv",
        "On-balance volume (OBV)",
        "Volume",
        "Adds volume on up closes and subtracts it on down closes.",
        lambda d, n: (math.np.sign(d.close.diff().fillna(0)) * d.volume).cumsum(),
        kind="volume-scale",
        aliases="on balance volume",
        use="Compare the OBV trend with the price trend.",
    ),
    indicator(
        "adl",
        "Accumulation/distribution line",
        "Volume",
        "Accumulates volume weighted by close location.",
        lambda d, n: math.flow(d).cumsum(),
        kind="volume-scale",
        aliases="ad accumulation distribution",
        use="Look for buying or selling pressure over several sessions.",
    ),
    indicator(
        "cmf",
        "Chaikin money flow (CMF)",
        "Volume",
        "Volume-weighted close location averaged over a window.",
        lambda d, n: math.divide(
            math.flow(d).rolling(n).sum(), d.volume.rolling(n).sum()
        ),
        period=20,
        kind="ratio",
        bounds=(-1, 1),
        typical="−1 to +1",
        common=(-1, 0, 1),
        warmup="N bars",
        aliases="chaikin flow",
        use="Positive values indicate closes tended toward the highs.",
    ),
    indicator(
        "mfi",
        "Money flow index (MFI)",
        "Volume",
        "Combines typical-price direction and traded volume.",
        math.mfi,
        period=14,
        kind="bounded 0-100",
        aliases="money overbought oversold",
        warmup="N + 1 bars",
        use="Use low values to flag weak volume-weighted momentum.",
    ),
    indicator(
        "vwap",
        "Rolling daily VWAP",
        "Volume",
        "Volume-weights daily typical prices over N completed bars.",
        lambda d, n: math.divide(
            (((d.high + d.low + d.close) / 3) * d.volume).rolling(n).sum(),
            d.volume.rolling(n).sum(),
        ),
        period=20,
        aliases="vwap weighted volume",
        warmup="N bars",
        use="Compare closing price against a multi-session reference; this is not intraday VWAP.",
    ),
    indicator(
        "turnover",
        "Estimated turnover",
        "Volume",
        "Adjusted close multiplied by reported volume.",
        lambda d, n: d.close * d.volume,
        kind="volume-scale",
        aliases="traded value",
        use="Compare the approximate value traded across sessions.",
    ),
)


def _average_bundle(frame: Any, n: int, kind: str) -> dict[str, Any]:
    close = frame.close
    if kind == "wma":
        average = math.weighted(close, n)
    elif kind == "hma":
        average = math.weighted(
            2 * math.weighted(close, n // 2) - math.weighted(close, n), int(sqrt(n))
        )
    elif kind == "kama":
        average = math.kama(frame, n)
    else:
        a, b, c = math.triple(close, n)
        average = 2 * a - b if kind == "dema" else 3 * a - 3 * b + c
    return {"average": average, "slope": average.diff()}


_TREND = (
    *(
        indicator(
            key,
            name,
            "Trend",
            note,
            partial(_average_bundle, kind=key),
            period=20,
            lines="average slope",
            aliases="moving average slope",
            output_kinds={"slope": "oscillator around zero"},
            warmup=warmup,
            use="Compare price with the average, or read a positive slope as rising.",
        )
        for key, name, note, warmup in (
            (
                "wma",
                "Weighted moving average (WMA)",
                "Weights recent prices more heavily.",
                "N bars",
            ),
            (
                "hma",
                "Hull moving average (HMA)",
                "Uses weighted averages to reduce lag.",
                "N + floor(√N) − 1 bars",
            ),
            (
                "dema",
                "Double exponential average (DEMA)",
                "Combines two layers of EMA smoothing.",
                "2N − 1 bars",
            ),
            (
                "tema",
                "Triple exponential average (TEMA)",
                "Combines three layers of EMA smoothing.",
                "3N − 2 bars",
            ),
            (
                "kama",
                "Kaufman adaptive average (KAMA)",
                "Speeds up when recent price changes are directional.",
                "N + 1 bars",
            ),
        )
    ),
    indicator(
        "macd",
        "Moving average convergence/divergence (MACD)",
        "Trend",
        "EMA 12 minus the slow EMA; the signal is a 9-bar EMA.",
        math.macd,
        period=26,
        minimum=13,
        lines="line signal histogram",
        kind="oscillator around zero",
        aliases="convergence divergence signal histogram",
        warmup="N bars for line, N + 8 for signal",
        use="Look for the MACD line crossing above its signal.",
    ),
    indicator(
        "adx",
        "Average directional index (ADX)",
        "Trend",
        "Measures trend strength; the two directional lines separate up and down movement.",
        math.adx,
        period=14,
        lines="adx plus_di minus_di",
        kind="bounded 0-100",
        aliases="di dmi trend strength",
        common=(20, 25, 40),
        warmup="2N − 1 bars for ADX, N for directional lines",
        use="ADX above 25 suggests the recent trend is relatively pronounced.",
    ),
    indicator(
        "supertrend",
        "Supertrend",
        "Trend",
        "A trailing price level three ATRs from the midpoint before band adjustment.",
        math.supertrend,
        period=10,
        lines="line direction",
        output_kinds={"direction": "oscillator around zero"},
        warmup="N bars",
        use="A close above the band can identify an upward trend.",
    ),
    indicator(
        "sar",
        "Parabolic SAR",
        "Trend",
        "Trails price with acceleration 0.02, capped at 0.20.",
        math.sar,
        aliases="stop reverse parabolic",
        warmup="2 bars",
        use="Compare price with the trailing level.",
    ),
    indicator(
        "ichimoku",
        "Ichimoku cloud",
        "Trend",
        "Tenkan 9, kijun 26 and cloud visible as of today; Chikou is today's unshifted close.",
        math.cloud,
        period=52,
        lines="tenkan kijun senkou_a senkou_b chikou",
        aliases="cloud senkou chikou",
        warmup="Up to N + 26 bars for visible Senkou B",
        use="Compare price with both visible cloud boundaries.",
    ),
    indicator(
        "linreg",
        "Linear regression slope",
        "Trend",
        "Fits a straight line through N closes.",
        math.regression,
        period=20,
        kind="oscillator around zero",
        aliases="regression ols slope",
        warmup="N bars",
        use="Use a positive slope to identify a rising fitted price trend.",
    ),
    indicator(
        "aroon",
        "Aroon",
        "Trend",
        "Tracks how recently the highest high and lowest low occurred.",
        math.aroon,
        period=25,
        lines="up down oscillator",
        kind="bounded 0-100",
        output_kinds={"oscillator": "oscillator around zero"},
        warmup="N + 1 bars",
        use="A high Aroon Up means a recent high.",
    ),
)

PRICE = (*_PRICE, *_VOLUME, *_TREND)
