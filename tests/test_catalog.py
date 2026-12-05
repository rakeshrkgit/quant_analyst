from csv import DictReader
from datetime import date, timedelta

import pytest

from backtest.catalog import confirmations, run
from research_engine.catalog_rules import ENTRY, Daily, Unsupported
from research_engine.indicators import Bar
from research_engine.market_data import MarketData, synthetic_market
from scripts.catalog_study import CATALOG, _evaluate


def test_catalog_only_evaluates_supported_causal_expressions() -> None:
    market = synthetic_market("NIFTY", date(2025, 12, 31), 100, 42)
    expression = "cross_dir(EMA(5),EMA(20),d)"
    assert Daily(market).trigger(expression, 1)[:70] == Daily(
        synthetic_market("NIFTY", market.dates[69], 70, 42)
    ).trigger(expression, 1)
    with pytest.raises(Unsupported):
        Daily(market).trigger("unknown_pattern(d)", 1)


def test_same_bar_bracket_uses_stop_first() -> None:
    bars = [Bar(100, 101, 99, 100, 10), Bar(100, 103, 98, 101, 10)]
    entries = confirmations(bars, [True, False], [False, False], [0, 0], 1, "Close")
    metrics = run(bars, entries, [False, False], [0, 0], [1, 1], 1, "Close")
    assert metrics.trade_count == 1
    assert metrics.total_return == pytest.approx(98.95 * 0.999 / (100 * 1.001) - 1)


def test_retest_entry_separates_trigger_from_confirmation() -> None:
    entry = "d=1; trigger=(cross_dir(close,WMA(50),d)); after(trigger,confirmation); fill=next_open"
    parts = ENTRY.fullmatch(entry)
    assert parts is not None and parts[2] == "cross_dir(close,WMA(50),d)"


def test_harmonic_completion_never_appears_before_the_right_window() -> None:
    nodes = [112.0, 100, 200, 138.2, 165, 121.4, 133]
    prices = [
        a + (b - a) * step / 4 for a, b in zip(nodes, nodes[1:]) for step in range(4)
    ] + [nodes[-1]]
    dates = tuple(date(2025, 1, 1) + timedelta(days=i) for i in range(len(prices)))
    bars = tuple(Bar(p, p, p, p, 10) for p in prices)
    expression = "confirmed_XABCD(B_XA=0.618,D_XA=0.786,BC_AB=0.382..0.886,CD_BC=1.272..1.618,tolerance=0.05,d)"
    market = MarketData("NIFTY", dates, bars, "synthetic fixture", "none", True)
    result = Daily(market).trigger(expression, 1)
    assert [i for i, flag in enumerate(result) if flag] == [23]
    for stop in (21, 22, 23, 24):
        truncated = MarketData(
            "NIFTY", dates[:stop], bars[:stop], "synthetic fixture", "none", True
        )
        assert Daily(truncated).trigger(expression, 1) == result[:stop]


def test_entire_catalog_runs_when_requested_daily_inputs_exist() -> None:
    with CATALOG.open(encoding="utf-8", newline="") as handle:
        rows = list(DictReader(handle))
    market = synthetic_market("NIFTY", date(2025, 12, 31), 180, 42)
    outcomes = _evaluate(rows, Daily(market), len(market.bars))
    executed = [row for row in outcomes if row.metrics is not None]
    assert len(executed) == 544
    assert {row.status for row in outcomes} <= {"ran", "zero_trades", "blocked"}
    assert all(
        row.rule["timeframe"] != "1D"
        or row.rule["strategy_family"]
        in {
            "Options-Inspired",
            "Volume Profile",
        }
        for row in outcomes
        if row.status == "blocked"
    )
