"""Describe the indicators available to daily strategies and the builder."""

import re
from collections.abc import Callable
from functools import lru_cache, partial
from math import sqrt
from typing import Any, Literal

from pydantic import BaseModel, Field

from research_engine import indicator_math as math
from research_engine.indicators import legacy_values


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


def _legacy(item: Indicator) -> Indicator:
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

    return item.model_copy(
        update={
            "compute": calculate,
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
            "warmup": {
                "ema": "N bars; N + 1 for slope",
                "sma": "N bars; N + 1 for slope",
                "rsi": "N + 1 bars",
                "atr": "N bars",
                "rolling": "N + 1 bars",
                "donchian": "N + 1 bars",
            }.get(item.id, "One bar"),
            "output_kinds": {"daily change": "oscillator around zero"}
            if item.id in {"ema", "sma"}
            else {},
        }
    )


_RANGES: dict[str, tuple[str, str, tuple[int, ...], tuple[float, float] | None]] = {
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


def _add(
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
    names = lines.split()
    period_token = "_{period}" if period is not None else ""
    tokens = {
        line: identifier + ("_" + line if len(names) > 1 else "") + period_token
        for line in names
    }

    def compute(context: dict[str, Any], n: int) -> dict[str, Any]:
        calculated = function(context["frame"], n)
        return calculated if isinstance(calculated, dict) else {"value": calculated}

    unit, range_text, defaults, domain = _RANGES[kind]
    return Indicator(
        id=identifier,
        name=name,
        category=category,
        explanation=explanation,
        compute=compute,
        parameters=()
        if period is None
        else (Period(default=period, min=minimum, max=1000),),
        lines=tokens,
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


_LEVELS = "pivot r1 r2 r3 s1 s2 s3"
_PRICE = (
    _add(
        "typical",
        "Typical price",
        "Price",
        "Averages the high, low and close.",
        lambda d, n: (d.high + d.low + d.close) / 3,
        aliases="hlc3",
        use="Compare the typical trading level with yesterday’s close.",
    ),
    _add(
        "median_price",
        "Median price (HL2)",
        "Price",
        "The midpoint of the session high and low.",
        lambda d, n: (d.high + d.low) / 2,
        aliases="hl2 midpoint",
        use="Use the midpoint when the close is noisy.",
    ),
    _add(
        "weighted_close",
        "Weighted close (HLCC4)",
        "Price",
        "Gives the close twice the weight of high or low.",
        lambda d, n: (d.high + d.low + 2 * d.close) / 4,
        aliases="hlcc4",
        use="Compare closing strength with a daily midpoint.",
    ),
    _add(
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
        _add(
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
    _add(
        "gap",
        "Opening gap %",
        "Price",
        "Open relative to the previous adjusted close.",
        lambda d, n: 100 * (math.divide(d.open, d.close.shift()) - 1),
        kind="percentage",
        warmup="2 bars",
        use="Identify unusually large overnight moves.",
    ),
    _add(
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
    _add(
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
    _add(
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
    _add(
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
    _add(
        "obv",
        "On-balance volume (OBV)",
        "Volume",
        "Adds volume on up closes and subtracts it on down closes.",
        lambda d, n: (math.np.sign(d.close.diff().fillna(0)) * d.volume).cumsum(),
        kind="volume-scale",
        aliases="on balance volume",
        use="Compare the OBV trend with the price trend.",
    ),
    _add(
        "adl",
        "Accumulation/distribution line",
        "Volume",
        "Accumulates volume weighted by close location.",
        lambda d, n: math.flow(d).cumsum(),
        kind="volume-scale",
        aliases="ad accumulation distribution",
        use="Look for buying or selling pressure over several sessions.",
    ),
    _add(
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
    _add(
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
    _add(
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
    _add(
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
        _add(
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
    _add(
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
    _add(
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
    _add(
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
    _add(
        "sar",
        "Parabolic SAR",
        "Trend",
        "Trails price with acceleration 0.02, capped at 0.20.",
        math.sar,
        aliases="stop reverse parabolic",
        warmup="2 bars",
        use="Compare price with the trailing level.",
    ),
    _add(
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
    _add(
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
    _add(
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

_MOMENTUM = (
    *(
        _add(
            key,
            name,
            "Momentum",
            note,
            partial(math.stochastic, on_rsi=flag),
            period=14,
            lines="k d",
            kind="bounded 0-100",
            aliases="stoch overbought oversold",
            warmup=warmup,
            use="Look for the faster line turning up from below 20.",
        )
        for key, name, note, flag, warmup in (
            (
                "stoch",
                "Stochastic",
                "Locates the close within the rolling high-low range.",
                False,
                "N + 2 bars for %D",
            ),
            (
                "stochrsi",
                "Stochastic RSI",
                "Locates RSI within its own recent range.",
                True,
                "2N + 1 bars for %D",
            ),
        )
    ),
    _add(
        "willr",
        "Williams %R",
        "Momentum",
        "Measures how far the close is below the rolling high.",
        lambda d, n: (
            100
            * math.divide(
                d.close - d.high.rolling(n).max(),
                d.high.rolling(n).max() - d.low.rolling(n).min(),
            )
        ),
        period=14,
        kind="oscillator around zero",
        bounds=(-100, 0),
        typical="−100 to 0",
        common=(-80, -50, -20),
        aliases="williams overbought oversold",
        warmup="N bars",
        use="Values near −80 indicate a close near the low.",
    ),
    _add(
        "cci",
        "Commodity channel index (CCI)",
        "Momentum",
        "Typical-price deviation scaled by mean absolute deviation.",
        lambda d, n: cci(d, n),
        period=20,
        kind="oscillator around zero",
        typical="Often −200 to +200",
        common=(-100, 0, 100),
        warmup="N bars",
        use="Use ±100 as reference levels for unusually strong deviations.",
    ),
    _add(
        "ultimate",
        "Ultimate oscillator",
        "Momentum",
        "Combines buying pressure across 7, 14 and 28 sessions.",
        math.ultimate,
        kind="bounded 0-100",
        warmup="29 bars",
        use="Look for weak pressure when the reading falls near 30.",
    ),
    _add(
        "trix",
        "TRIX",
        "Momentum",
        "One-session percentage change in a triple-smoothed EMA.",
        lambda d, n: 100 * math.triple(d.close, n)[2].pct_change(fill_method=None),
        period=15,
        kind="percentage",
        warmup="3N − 1 bars",
        use="A zero crossing marks a change in the smoothed trend’s direction.",
    ),
    _add(
        "awesome",
        "Awesome oscillator",
        "Momentum",
        "Five-session minus 34-session mean of the high-low midpoint.",
        lambda d, n: (
            ((d.high + d.low) / 2).rolling(5).mean()
            - ((d.high + d.low) / 2).rolling(34).mean()
        ),
        kind="oscillator around zero",
        aliases="ao",
        warmup="34 bars",
        use="Compare the oscillator with its zero line.",
    ),
    _add(
        "momentum",
        "Momentum difference",
        "Momentum",
        "Today's close minus the close N sessions earlier.",
        lambda d, n: d.close.diff(n),
        period=10,
        minimum=1,
        kind="oscillator around zero",
        warmup="N + 1 bars",
        use="Positive values indicate a price increase over the period.",
    ),
    _add(
        "connors",
        "Connors RSI",
        "Momentum",
        "Combines price RSI, streak RSI and rank of the latest daily return.",
        math.connors,
        period=100,
        lines="value rsi streak_rsi rank",
        kind="bounded 0-100",
        warmup="N + 2 bars for composite",
        aliases="crsi streak percentile",
        use="Very high or low readings can identify short-term extremes.",
    ),
)


def cci(frame: Any, n: int) -> Any:
    """Compute CCI with mean absolute deviation around each window mean."""
    typical = (frame.high + frame.low + frame.close) / 3
    mad = typical.rolling(n).apply(
        lambda a: math.np.mean(math.np.abs(a - a.mean())), raw=True
    )
    return math.divide(typical - typical.rolling(n).mean(), 0.015 * mad)


_VOLATILITY = (
    _add(
        "bollinger",
        "Bollinger Bands",
        "Volatility",
        "Bands sit two population standard deviations around the close SMA.",
        partial(math.channel, bollinger=True),
        period=20,
        lines="upper middle lower percent_b bandwidth",
        output_kinds={"percent_b": "ratio", "bandwidth": "percentage"},
        aliases="bb bands squeeze",
        warmup="N bars",
        use="Compare close with a band, or track narrowing bandwidth.",
    ),
    _add(
        "keltner",
        "Keltner Channels",
        "Volatility",
        "Two Wilder ATRs on either side of an EMA.",
        partial(math.channel, bollinger=False),
        period=20,
        lines="upper middle lower",
        aliases="kc bands squeeze",
        warmup="N bars",
        use="Use channel boundaries as volatility-adjusted price levels.",
    ),
    _add(
        "stddev",
        "Standard deviation",
        "Volatility",
        "Population dispersion of the recent adjusted closing prices.",
        lambda d, n: d.close.rolling(n).std(ddof=0),
        period=20,
        aliases="standard deviation stdev",
        warmup="N bars",
        use="Compare recent price dispersion across periods on the same scrip.",
    ),
    _add(
        "histvol",
        "Historical volatility",
        "Volatility",
        "Daily simple-return sample deviation annualized over 252 sessions.",
        lambda d, n: (
            100 * 252**0.5 * d.close.pct_change(fill_method=None).rolling(n).std()
        ),
        period=20,
        kind="percentage",
        warmup="N + 1 bars",
        aliases="realized annual volatility",
        use="Higher readings indicate larger recent daily price swings.",
    ),
    _add(
        "natr",
        "Normalized ATR (NATR)",
        "Volatility",
        "Wilder ATR divided by the current close, as a percentage.",
        lambda d, n: 100 * math.divide(math.wilder(math.true_range(d), n), d.close),
        period=14,
        kind="percentage",
        warmup="N bars",
        use="Compare relative daily movement across scrips.",
    ),
    _add(
        "tr",
        "True range",
        "Volatility",
        "Tracks the session range including gaps from yesterday's close.",
        lambda d, n: math.true_range(d),
        aliases="gap range atr",
        use="Spot a session with an unusually large range.",
    ),
    _add(
        "squeeze",
        "Bollinger squeeze flag",
        "Volatility",
        "True when both Bollinger Bands sit strictly inside Keltner Channels.",
        math.squeeze,
        period=20,
        kind="boolean",
        aliases="bb bands keltner compression",
        warmup="N bars",
        use="A value of 1 identifies volatility compression.",
    ),
    _add(
        "chandelier",
        "Chandelier exit",
        "Volatility",
        "Trails the rolling high or low by three Wilder ATRs.",
        lambda d, n: {
            "long": d.high.rolling(n).max() - 3 * math.wilder(math.true_range(d), n),
            "short": d.low.rolling(n).min() + 3 * math.wilder(math.true_range(d), n),
        },
        period=22,
        lines="long short",
        aliases="trailing stop chandelier",
        warmup="N bars",
        use="Compare the close with the long trailing level.",
    ),
)
_STATISTICAL = (
    _add(
        "zscore",
        "Closing-price z-score",
        "Statistical",
        "Number of population deviations from the rolling close mean.",
        lambda d, n: math.divide(
            d.close - d.close.rolling(n).mean(), d.close.rolling(n).std(ddof=0)
        ),
        period=20,
        kind="oscillator around zero",
        typical="Often −3 to +3",
        common=(-2, 0, 2),
        aliases="standard deviation mean reversion",
        warmup="N bars",
        use="Values below −2 flag an unusually low close.",
    ),
    _add(
        "rank",
        "Closing-price percentile rank",
        "Statistical",
        "Ranks the current close against the N-session window.",
        lambda d, n: 100 * d.close.rolling(n).rank(pct=True),
        period=20,
        kind="bounded 0-100",
        aliases="percent rank percentile",
        warmup="N bars",
        use="A high rank places the close near the top of its recent range.",
    ),
    _add(
        "drawdown",
        "Rolling maximum drawdown",
        "Statistical",
        "Worst peak-to-later-trough percentage loss within the window.",
        math.drawdown,
        period=63,
        kind="percentage",
        typical="−100% to 0%",
        common=(-20, -10, 0),
        warmup="N bars",
        use="Measure how far prices previously fell from a local peak.",
    ),
    _add(
        "streak",
        "Closing streak",
        "Statistical",
        "Counts consecutive up or down closes; flat closes reset the count.",
        lambda d, n: math.streak(d.close.diff()),
        kind="oscillator around zero",
        aliases="consecutive up down",
        use="A reading of −3 means three declining closes in a row.",
    ),
    _add(
        "candles",
        "Candlestick features",
        "Candlestick patterns",
        "Measures the candle body and wicks, and compares neighboring bars.",
        math.candle,
        lines="body_pct upper_wick_pct lower_wick_pct inside outside bullish_engulfing bearish_engulfing doji",
        kind="bounded 0-100",
        output_kinds={
            key: "boolean"
            for key in (
                "inside",
                "outside",
                "bullish_engulfing",
                "bearish_engulfing",
                "doji",
            )
        },
        aliases="candle doji inside outside engulfing wick body",
        warmup="2 bars for previous-bar patterns",
        use="A pattern flag of 1 means the selected pattern appeared on the current bar.",
    ),
)
INDICATORS = (
    *tuple(map(_legacy, _LEGACY)),
    *_PRICE,
    *_VOLUME,
    *_TREND,
    *_MOMENTUM,
    *_VOLATILITY,
    *_STATISTICAL,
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
    if name not in TRANSFORMS or not window.isdecimal() or not 1 <= int(window) <= 250:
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
    unit, typical, values, bounds = _RANGES[kind]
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
