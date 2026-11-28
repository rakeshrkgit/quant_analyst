"""Describe the indicators available to daily strategies and the builder."""

import re
from typing import Literal

from pydantic import BaseModel


class Period(BaseModel):
    """Supported period input."""

    name: str = "period"
    label: str = "Trading sessions"
    default: int
    min: int = 1
    max: int = 1000
    step: int = 1


class Indicator(BaseModel):
    """Daily operand metadata shared by parsing and UI."""

    id: str
    name: str
    category: Literal["Price", "Trend", "Momentum", "Volatility", "Volume"]
    explanation: str
    unit: str = "price"
    typical_range: str = "Depends on the scrip"
    parameters: tuple[Period, ...] = ()
    lines: dict[str, str] = {"value": "{id}"}
    common_values: tuple[int, ...] = (0, 1)


INDICATORS = (
    Indicator(id="open", name="Open", category="Price", explanation="The first price on the daily bar."),
    Indicator(id="high", name="High", category="Price", explanation="The highest price on the daily bar."),
    Indicator(id="low", name="Low", category="Price", explanation="The lowest price on the daily bar."),
    Indicator(id="close", name="Close", category="Price", explanation="The last price on the daily bar."),
    Indicator(id="volume", name="Volume", category="Volume", explanation="The number of units traded that day.",
              unit="units traded", common_values=(100000, 1000000)),
    Indicator(id="ema", name="Exponential moving average (EMA)", category="Trend",
              explanation="An average that gives more weight to recent closing prices.",
              parameters=(Period(default=25),), lines={"average": "ema{period}", "daily change": "ema{period}_slope"}),
    Indicator(id="sma", name="Simple moving average (SMA)", category="Trend",
              explanation="The average closing price over the chosen number of sessions.",
              parameters=(Period(default=200),), lines={"average": "sma{period}"}),
    Indicator(id="rsi", name="Relative strength index (RSI)", category="Momentum",
              explanation="A 0–100 reading of recent gains relative to losses. 30 is commonly called oversold.",
              unit="RSI points", typical_range="0–100", parameters=(Period(default=14),),
              common_values=(30, 65, 70), lines={"value": "rsi{period}"}),
    Indicator(id="atr", name="Average true range (ATR)", category="Volatility",
              explanation="Typical daily price movement including gaps.",
              parameters=(Period(default=14),), lines={"value": "atr{period}"}),
    Indicator(id="rolling", name="Prior closing range", category="Price",
              explanation="The highest or lowest close across prior sessions.",
              parameters=(Period(default=20),), lines={"upper": "rolling_high_{period}", "lower": "rolling_low_{period}"}),
    Indicator(id="donchian", name="Donchian channel", category="Price",
              explanation="The highest high or lowest low across prior sessions.",
              parameters=(Period(default=20),), lines={"upper": "donchian_upper_{period}", "lower": "donchian_lower_{period}"}),
)
REGISTRY = {item.id: item for item in INDICATORS}


def resolve_indicator(text: str) -> tuple[str, str, int | None] | None:
    """Resolve a parser token into its registry ID, output and period."""
    for item in INDICATORS:
        for line, template in item.lines.items():
            match = re.fullmatch(template.format(id=item.id, period=r"(?P<period>-?\d+)"), text)
            if match:
                period = match.groupdict().get("period")
                return item.id, line, int(period) if period else None
    return None
