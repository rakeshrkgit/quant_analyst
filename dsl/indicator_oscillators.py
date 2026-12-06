"""Register momentum, volatility and statistical indicators."""

from functools import partial
from typing import Any

from dsl.indicator_spec import indicator
from research_engine import indicator_math as math

_MOMENTUM = (
    *(
        indicator(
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
    indicator(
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
    indicator(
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
    indicator(
        "ultimate",
        "Ultimate oscillator",
        "Momentum",
        "Combines buying pressure across 7, 14 and 28 sessions.",
        math.ultimate,
        kind="bounded 0-100",
        warmup="29 bars",
        use="Look for weak pressure when the reading falls near 30.",
    ),
    indicator(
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
    indicator(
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
    indicator(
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
    indicator(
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
    indicator(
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
    indicator(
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
    indicator(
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
    indicator(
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
    indicator(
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
    indicator(
        "tr",
        "True range",
        "Volatility",
        "Tracks the session range including gaps from yesterday's close.",
        lambda d, n: math.true_range(d),
        aliases="gap range atr",
        use="Spot a session with an unusually large range.",
    ),
    indicator(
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
    indicator(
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
    indicator(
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
    indicator(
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
    indicator(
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
    indicator(
        "streak",
        "Closing streak",
        "Statistical",
        "Counts consecutive up or down closes; flat closes reset the count.",
        lambda d, n: math.streak(d.close.diff()),
        kind="oscillator around zero",
        aliases="consecutive up down",
        use="A reading of −3 means three declining closes in a row.",
    ),
    indicator(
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
OSCILLATORS = (*_MOMENTUM, *_VOLATILITY, *_STATISTICAL)
