"""Evaluate the supported, allowlisted daily expressions in the strategy catalog."""

import ast
import operator as op
import re
from collections.abc import Callable
from importlib import import_module
from typing import Any

from research_engine.catalog_patterns import Patterns
from research_engine.indicators import indicator_values
from research_engine.market_data import MarketData

pd = import_module("pandas")
_BINARY = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv}
_COMPARE = {ast.Lt: op.lt, ast.Gt: op.gt, ast.LtE: op.le, ast.GtE: op.ge, ast.Eq: op.eq}
ENTRY = re.compile(r"d=(-?1); trigger=\((.*?)\); (.*)")
_INTERVAL = re.compile(r"(\d+(?:\.\d+)?)\.\.(\d+(?:\.\d+)?)")
_NAMED_DIRECTION = re.compile(r"((?:confirmed_XABCD|confirmed_ABC)\([^()]*),d\)")
_PATTERN_FIELDS = {
    "confirmed_neckline",
    "right_shoulder_volume",
    "left_shoulder_volume",
    "pattern_neckline",
    "pattern_midpoint",
    "wave1_endpoint",
    "wave3_endpoint",
    "wave_C_last_minor_pivot",
}


class Unsupported(ValueError):
    """A catalog rule requires an unavailable primitive."""


_WEEKLY_TREND_PERIOD = 20


def _prior_weekly_trend(market: MarketData, price: Any) -> Any:
    weeks = pd.Series([day - pd.Timedelta(days=day.weekday()) for day in market.dates])
    previous = price.groupby(weeks).last()
    average = previous.ewm(
        span=_WEEKLY_TREND_PERIOD, adjust=False, min_periods=_WEEKLY_TREND_PERIOD
    ).mean()
    return weeks.map((previous - average).shift())


def _rolling_zscore(values: Any, window: int) -> Any:
    rolling = values.rolling(window)
    return (values - rolling.mean()) / rolling.std(ddof=0)


class Daily:
    """Causal rolling data and a restricted expression interpreter."""

    def __init__(self, market: MarketData) -> None:
        self.market = market
        self.fields = {
            name: pd.Series([getattr(bar, name) for bar in market.bars], dtype=float)
            for name in ("open", "high", "low", "close", "volume")
        }
        price = self.fields["close"]
        self.fields["OBV"] = (
            price.diff().map(lambda x: (x > 0) - (x < 0)) * self.fields["volume"]
        ).cumsum()
        self.fields["true_range"] = pd.concat(
            [
                self.fields["high"] - self.fields["low"],
                (self.fields["high"] - price.shift()).abs(),
                (self.fields["low"] - price.shift()).abs(),
            ],
            axis=1,
        ).max(axis=1)
        self.fields["inside_bar"] = (
            self.fields["high"] < self.fields["high"].shift()
        ) & (self.fields["low"] > self.fields["low"].shift())
        self.fields["previous_period_pivot"] = (
            (self.fields["high"] + self.fields["low"] + price) / 3
        ).shift()
        self.weekly = _prior_weekly_trend(market, price)
        self.cache: dict[tuple[str, int], Any] = {}
        self.patterns = Patterns(self.fields, self.indicator)
        self.functions = self._functions() | self.patterns.functions()

    def indicator(self, name: str, window: int) -> Any:
        """Reuse the research engine's indicator warm-up definitions."""
        key = name, window
        if key not in self.cache:
            self.cache[key] = pd.Series(
                indicator_values(f"{name}{window}", self.market.bars), dtype=float
            )
        return self.cache[key]

    def moving(self, name: str, *args: Any) -> Any:
        """Calculate a supported average of close or an explicit series."""
        if len(args) == 1 and name != "wma":
            return self.indicator(name, args[0])
        price, window = (self.fields["close"], args[0]) if len(args) == 1 else args
        if name == "ema":
            return price.ewm(span=window, adjust=False, min_periods=window).mean()
        if name == "sma":
            return price.rolling(window).mean()
        weights = list(range(1, window + 1))
        return price.rolling(window).apply(
            lambda a: a.dot(weights) / sum(weights), raw=True
        )

    def _indicator_functions(self, price: Any) -> dict[str, Callable[..., Any]]:
        return {
            "EMA": lambda *x: self.moving("ema", *x),
            "SMA": lambda *x: self.moving("sma", *x),
            "WMA": lambda *x: self.moving("wma", *x),
            "RSI": lambda n: self.indicator("rsi", n),
            "ATR": lambda n: self.indicator("atr", n),
            "ROC": lambda n: 100 * (price / price.shift(n) - 1),
            "prior_extreme": lambda x, n, d: extreme(x.shift(), n, d),
            "prior_extreme_price": self.prior_price,
            "prior_range_midpoint": lambda n: (
                (self.prior_price(n, 1) + self.prior_price(n, -1)) / 2
            ),
            "close_breaks_previous_bar": lambda d: (
                (price - self.prior_price(1, d)) * d > 0
            ),
            "percentile_rank": lambda x, n: 100 * x.rolling(n).rank(pct=True),
            "rolling_median": lambda x, n: x.rolling(n).median(),
            "ZSCORE": _rolling_zscore,
            "annualized_volatility": lambda n: (
                price.pct_change().rolling(n).std() * 252**0.5
            ),
            "mean": lambda x: sum(x) / len(x),
            "zscore": _rolling_zscore,
        }

    def _functions(self) -> dict[str, Callable[..., Any]]:
        price = self.fields["close"]
        return {
            "abs": abs,
            "lag": lambda x, n: x.shift(n),
            "slope": lambda x, n: (x - x.shift(n)) / n,
            "side": lambda a, b, d: a if d == 1 else b,
            "dir_gt": lambda a, b, d: (a - b) * d > 0,
            "dir_lt": lambda a, b, d: (a - b) * d < 0,
            "cross_dir": cross,
            "becomes": lambda x: x & ~x.shift(fill_value=False),
            "rising_dir": lambda x, n, d: (x.diff() * d > 0).rolling(n).sum() == n,
            "ordered_dir": lambda items, d: and_series(
                [(a - b) * d > 0 for a, b in zip(items, items[1:])]
            ),
            **self._indicator_functions(price),
            **self._channel_functions(price),
        }

    def _channel_functions(self, price: Any) -> dict[str, Callable[..., Any]]:
        return {
            "CMF": self.cmf,
            "WILLR": self.willr,
            "MACD": self.macd,
            "BB": lambda n, k: self.channel(
                price.rolling(n).mean(), k * price.rolling(n).std(ddof=0)
            ),
            "KC": lambda n, k: self.channel(
                self.indicator("ema", n), k * self.indicator("atr", n)
            ),
            "STOCH": self.stochastic,
            "rolling_VWAP": self.vwap,
            "rolling_VWAP_band": self.vwap_band,
            "pullback_reclaim": pullback,
            "bar_edge": lambda d: self.fields["high" if d == 1 else "low"],
            "previous_period_R1_or_S1": lambda d: (
                2 * self.fields["previous_period_pivot"]
                - self.fields["low" if d == 1 else "high"].shift()
            ),
            "previous_period_R2_or_S2": lambda d: (
                self.fields["previous_period_pivot"]
                + d * (self.fields["high"] - self.fields["low"]).shift()
            ),
            "engulfing_body": self.engulfing,
            "DI_PLUS": lambda n: self.directional(n, 1),
            "DI_MINUS": lambda n: self.directional(n, -1),
            "ADX": self.adx,
        }

    def prior_price(self, window: int, side: int) -> Any:
        """Take completed highs or lows before the current candle."""
        return extreme(
            self.fields["high" if side == 1 else "low"].shift(), window, side
        )

    def cmf(self, n: int) -> Any:
        """Calculate rolling Chaikin money flow."""
        high, low, close, volume = (
            self.fields[x] for x in ("high", "low", "close", "volume")
        )
        return (((2 * close - high - low) / (high - low)).fillna(0) * volume).rolling(
            n
        ).sum() / volume.rolling(n).sum()

    def willr(self, n: int) -> Any:
        """Calculate Williams percent range on completed daily bars."""
        high, low = (
            self.fields["high"].rolling(n).max(),
            self.fields["low"].rolling(n).min(),
        )
        return -100 * (high - self.fields["close"]) / (high - low)

    def macd(self, fast: int, slow: int, smooth: int) -> dict[str, Any]:
        """Calculate MACD line, signal and histogram."""
        line = self.moving("ema", fast) - self.moving("ema", slow)
        signal = self.moving("ema", line, smooth)
        return {"line": line, "signal": signal, "hist": line - signal}

    def channel(self, basis: Any, distance: Any) -> dict[str, Any]:
        """Return the midpoint and symmetric price envelopes."""
        return {
            "basis": basis,
            "width": 2 * distance / basis,
            "band": lambda d: basis + d * distance,
            "opposite_band": lambda d: basis - d * distance,
        }

    def stochastic(self, window: int, smooth: int, signal: int) -> dict[str, Any]:
        """Return slow stochastic lines using trailing daily highs and lows."""
        k = (100 + self.willr(window)).rolling(smooth).mean()
        return {"k": k, "d": k.rolling(signal).mean()}

    def vwap(self, window: int) -> Any:
        """Calculate the volume-weighted rolling typical price from daily bars."""
        high, low, close, volume = (
            self.fields[x] for x in ("high", "low", "close", "volume")
        )
        return (((high + low + close) / 3) * volume).rolling(
            window
        ).sum() / volume.rolling(window).sum()

    def vwap_band(self, window: int, factor: float, side: int) -> Any:
        """Build a rolling typical-price band with volume-weighted dispersion."""
        typical = (self.fields["high"] + self.fields["low"] + self.fields["close"]) / 3
        volume = self.fields["volume"]
        center = self.vwap(window)
        variance = (typical**2 * volume).rolling(window).sum() / volume.rolling(
            window
        ).sum() - center**2
        return center + side * factor * variance.clip(lower=0) ** 0.5

    def engulfing(self, side: int) -> Any:
        """Detect a real body engulfing an opposite-direction real body."""
        open_, close = self.fields["open"], self.fields["close"]
        return (
            ((close - open_) * side > 0)
            & ((open_ - close).shift() * side > 0)
            & ((open_ - close.shift()) * side <= 0)
            & ((close - open_.shift()) * side >= 0)
        )

    def directional(self, window: int, side: int) -> Any:
        """Divide smoothed directional movement by smoothed true range."""
        up, down = self.fields["high"].diff(), -self.fields["low"].diff()
        primary, secondary = (up, down) if side == 1 else (down, up)
        movement = primary.where((primary > secondary) & (primary > 0), 0)
        return 100 * wilder(movement, window) / self.indicator("atr", window)

    def adx(self, window: int) -> Any:
        """Smooth the directional index using a Wilder seed."""
        plus, minus = self.directional(window, 1), self.directional(window, -1)
        return wilder(
            100 * (plus - minus).abs() / (plus + minus).replace(0, float("nan")), window
        )

    def trigger(self, expression: str, side: int) -> list[bool]:
        """Evaluate one rule on each bar with the requested polarity."""
        self.patterns.context.clear()
        expression = _NAMED_DIRECTION.sub(r"\1,direction=d)", expression)
        expression = _INTERVAL.sub(r"(\1,\2)", expression)
        try:
            root = ast.parse(re.sub(r"\bAND\b", "and", expression), mode="eval").body
        except SyntaxError as error:
            raise Unsupported(
                "Rule syntax requires an unimplemented pattern grammar"
            ) from error
        value = self._eval(root, side)
        if not hasattr(value, "fillna"):
            raise Unsupported("Trigger does not produce a daily series")
        return [bool(item) for item in value.fillna(False)]

    def _input(self, name: str, side: int) -> Any:
        if name == "d":
            return side
        if name in self.fields:
            return self.fields[name]
        if name in self.patterns.context:
            return self.patterns.context[name]
        if name in _PATTERN_FIELDS:
            return self.fields["close"] * float("nan")
        raise Unsupported(f"Unimplemented input: {name}")

    def _call_primitive(self, name: str, node: ast.Call, side: int) -> Any:
        function = self.functions.get(name)
        if function is None:
            raise Unsupported(f"Unimplemented trigger primitive: {name}")
        keywords = {
            item.arg: self._eval(item.value, side)
            for item in node.keywords
            if item.arg is not None
        }
        if len(keywords) != len(node.keywords):
            raise Unsupported("Keyword unpacking is outside the catalog grammar")
        return function(*(self._eval(arg, side) for arg in node.args), **keywords)

    def _call(self, node: ast.Call, side: int) -> Any:
        if isinstance(node.func, ast.Name):
            return self._call_primitive(node.func.id, node, side)
        if isinstance(node.func, ast.Attribute) and not node.keywords:
            value = self._eval(node.func.value, side)
            member = value.get(node.func.attr) if isinstance(value, dict) else None
            if node.func.attr in {"band", "opposite_band"} and callable(member):
                return member(*(self._eval(arg, side) for arg in node.args))
        raise Unsupported(f"Unimplemented expression: {ast.unparse(node)}")

    def _compare_expression(self, node: ast.Compare, side: int) -> Any:
        if len(node.ops) == 1 and type(node.ops[0]) in _COMPARE:
            return _COMPARE[type(node.ops[0])](
                self._eval(node.left, side), self._eval(node.comparators[0], side)
            )
        raise Unsupported(f"Unimplemented expression: {ast.unparse(node)}")

    def _expression_value(self, node: ast.expr, side: int) -> Any:
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -self._eval(node.operand, side)
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            return _BINARY[type(node.op)](
                self._eval(node.left, side), self._eval(node.right, side)
            )
        if isinstance(node, ast.Compare):
            return self._compare_expression(node, side)
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
            return and_series([self._eval(item, side) for item in node.values])
        raise Unsupported(f"Unimplemented expression: {ast.unparse(node)}")

    def _attribute_value(self, node: ast.Attribute, side: int) -> Any:
        value = self._eval(node.value, side)
        if (
            isinstance(value, dict)
            and node.attr in value
            and not callable(value[node.attr])
        ):
            return value[node.attr]
        raise Unsupported(f"Unimplemented expression: {ast.unparse(node)}")

    def _sequence_expression(self, node: ast.List | ast.Tuple, side: int) -> Any:
        if isinstance(node, ast.List):
            return [self._eval(item, side) for item in node.elts]
        return tuple(self._eval(item, side) for item in node.elts)

    def _eval(self, node: ast.expr, side: int) -> Any:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.Name):
            return self._input(node.id, side)
        if isinstance(node, (ast.List, ast.Tuple)):
            return self._sequence_expression(node, side)
        if isinstance(node, ast.Call):
            return self._call(node, side)
        if isinstance(node, ast.Attribute):
            return self._attribute_value(node, side)
        return self._expression_value(node, side)


def and_series(items: list[Any]) -> Any:
    """Conjoin scalar and series predicates without evaluating arbitrary code."""
    result = items[0]
    for value in items[1:]:
        result = result & value
    return result


def extreme(series: Any, n: int, side: int) -> Any:
    """Return the direction-specific rolling extreme."""
    return series.rolling(n).max() if side == 1 else series.rolling(n).min()


def cross(left: Any, right: Any, side: int) -> Any:
    """Detect a signed crossover with both current and prior data available."""
    spread = (left - right) * side
    return (spread > 0) & (spread.shift() <= 0)


def pullback(price: Any, level: Any, window: int, side: int) -> Any:
    """Detect a directional reclaim after testing the other side of a level."""
    favorable = (price - level) * side > 0
    prior_trend = (
        favorable.shift(2, fill_value=False).rolling(window, min_periods=window).max()
    )
    return cross(price, level, side) & (prior_trend > 0)


def wilder(values: Any, window: int) -> Any:
    """Seed Wilder's smoothing at the first complete window."""
    seed = values.rolling(window).mean().first_valid_index()
    if seed is None:
        return values * float("nan")
    history = values.copy()
    history.iloc[:seed] = float("nan")
    history.iat[seed] = values.iloc[seed - window + 1 : seed + 1].mean()
    return history.ewm(alpha=1 / window, adjust=False).mean()
