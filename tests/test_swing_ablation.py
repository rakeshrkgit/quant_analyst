from dataclasses import replace
from datetime import date, timedelta
from math import exp
from pathlib import Path

import pytest

from backtest.engine import prepare_execution
from dsl.rules import Strategy
from research_engine.catalog_rules import Daily
from research_engine.indicators import Bar
from research_engine.market_data import synthetic_market
from research_engine.swing_ablation import VARIANTS, _flags, borrow_adjust, chandelier
from scripts.major_swing_ablation import study


def test_chandelier_respects_next_open_and_never_loosens() -> None:
    bars = [Bar(p, p, p, p, 1) for p in [100, 102, 110, 108, 106]]
    flags = chandelier(bars, [True, False, False, False, False], [1, 1, 1, 1, 5], 1)
    assert flags == [
        (True, False),
        (False, False),
        (False, False),
        (False, False),
        (False, True),
    ]


def test_equal_allocation_and_calendar_borrow_reconcile() -> None:
    bars = [Bar(p, p, p, p, 1) for p in [100, 100, 110, 120]]
    flags = [(True, False)] + [(False, False)] * 3
    long = prepare_execution(bars, Strategy(), long_allocation=0.5).run(flags, 42)
    assert long.metrics.total_return == pytest.approx(
        0.5 * (120 * 0.999 / (100 * 1.001) - 1)
    )
    short = prepare_execution(bars, Strategy(strategy_type="SHORT_EQUITY")).run(
        flags, 42
    )
    dates = [date(2025, 1, 1) + timedelta(days=i) for i in (0, 1, 4, 6)]
    adjusted = borrow_adjust(short, dates, 0.05)
    assert adjusted.equity[-1] == pytest.approx(
        short.equity[-1] * exp(-0.05 * 0.5 * 5 / 365)
    )
    assert adjusted.trades[0].net_return == pytest.approx(adjusted.equity[-1] - 1)


def test_ablations_are_prefix_invariant() -> None:
    full = synthetic_market("NIFTY", date(2025, 12, 31), 320, 42)
    prefix = replace(full, dates=full.dates[:285], bars=full.bars[:285])
    a, b = Daily(full), Daily(prefix)
    for side in (1, -1):
        for rule in VARIANTS:
            assert _flags(a, rule, side, 50, 320)[:235] == _flags(
                b, rule, side, 50, 285
            )


def test_offline_study_runs_both_sides_and_marks_fixture(tmp_path: Path) -> None:
    end = date(2022, 12, 30)
    markets = [
        synthetic_market(asset, end, 3000, 42) for asset in ("INFY.NS", "TCS.NS")
    ]
    report = study(markets, tmp_path, tmp_path / "research.sqlite3").read_text(
        encoding="utf-8"
    )
    assert "SYNTHETIC DATA" in report and "Historical stress check" in report
    assert "### Long:" in report and "### Short:" in report
    assert "Zero borrow" in (tmp_path / "results.csv").read_text(encoding="utf-8")
