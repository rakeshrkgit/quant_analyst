from datetime import date

import pytest

from backtest.catalog import confirmations, run
from research_engine.catalog_rules import ENTRY, Daily, Unsupported
from research_engine.indicators import Bar
from research_engine.market_data import synthetic_market


def test_catalog_only_evaluates_supported_causal_expressions() -> None:
    market = synthetic_market("NIFTY", date(2025, 12, 31), 100, 42)
    expression = "cross_dir(EMA(5),EMA(20),d)"
    assert Daily(market).trigger(expression, 1)[:70] == Daily(
        synthetic_market("NIFTY", market.dates[69], 70, 42)
    ).trigger(expression, 1)
    with pytest.raises(Unsupported):
        Daily(market).trigger("confirmed_XABCD(d)", 1)


def test_same_bar_bracket_uses_stop_first() -> None:
    bars = [Bar(100, 101, 99, 100, 10), Bar(100, 103, 98, 101, 10)]
    entries = confirmations(bars, [True, False], [False, False], [0, 0], 1, "Close")
    metrics = run(bars, entries, [False, False], [0, 0], [1, 1], 1, "Close")
    assert metrics.trade_count == 1
    assert metrics.total_return == pytest.approx(98.95 * .999 / (100 * 1.001) - 1)


def test_retest_entry_separates_trigger_from_confirmation() -> None:
    entry = "d=1; trigger=(cross_dir(close,WMA(50),d)); after(trigger,confirmation); fill=next_open"
    parts = ENTRY.fullmatch(entry)
    assert parts is not None and parts[2] == "cross_dir(close,WMA(50),d)"
