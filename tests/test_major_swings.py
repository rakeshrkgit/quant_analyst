from dataclasses import replace
from datetime import date

import pytest

from backtest.engine import Trade
from research_engine.catalog_rules import Daily
from research_engine.indicators import Bar
from research_engine.major_swings import (
    CANDIDATES,
    CONTROL,
    Swing,
    fills,
    label_swings,
    score_swings,
    signals,
)
from research_engine.market_data import synthetic_market


def bars(prices: list[float]) -> list[Bar]:
    return [Bar(price, price, price, price, 100) for price in prices]


def test_only_completed_directional_changes_are_labeled() -> None:
    assert label_swings([100, 90, 100, 115, 120, 108, 100, 88, 100]) == [
        Swing(0, 1, -1),
        Swing(1, 4, 1),
        Swing(4, 7, -1),
    ]
    assert label_swings([100, 90, 100, 115, 120]) == [Swing(0, 1, -1)]


@pytest.mark.parametrize(
    "side,prices",
    [
        (1, [100.0, 102.0, 110.0, 118.0, 120.0]),
        (-1, [120.0, 118.0, 110.0, 102.0, 100.0]),
    ],
)
def test_same_trade_captures_both_ends_for_either_side(
    side: int, prices: list[float]
) -> None:
    entry, exit_ = prices[1], prices[3]
    move = (
        (exit_ * 0.999 / (entry * 1.001) - 1)
        if side == 1
        else 0.5 * (entry * 0.999 - exit_ * 1.001) / entry
    )
    trades = [Trade(1, 3, move)]
    assert fills(bars(prices), trades[0], side) == pytest.approx((entry, exit_))
    result = score_swings(bars(prices), [Swing(0, 4, side)], trades, side)
    assert (result.swings, result.entries, result.exits, result.both) == (1, 1, 1, 1)
    assert result.capture == pytest.approx(0.8)


def test_mirrored_signals_are_causal() -> None:
    market = synthetic_market("NIFTY", date(2025, 12, 31), 300, 42)
    truncated = replace(market, dates=market.dates[:230], bars=market.bars[:230])
    full, history = Daily(market), Daily(truncated)
    for side in (1, -1):
        for rule in (*CANDIDATES, CONTROL):
            assert signals(full, rule, side)[:230] == signals(history, rule, side)
