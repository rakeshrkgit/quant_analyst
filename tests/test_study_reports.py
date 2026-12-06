"""Verify research CLI reports with fixed synthetic market histories."""

import sys
from collections.abc import Callable
from csv import DictReader
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from backtest.store import connect
from research_engine.major_swings import CANDIDATES, CONTROL
from research_engine.market_data import MarketData, YahooProvider, synthetic_market
from scripts import major_swing_study, swing_study
from validation.windows import split_index

pytestmark = pytest.mark.integration


def _assert_next_open_signals(path: Path, market: MarketData) -> None:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(DictReader(stream))
    assert rows
    for row in rows:
        next_bar = market.dates.index(date.fromisoformat(row["signal_date"])) + 1
        assert next_bar < split_index(len(market.bars))
        assert row["next_open_date"] == str(market.dates[next_bar])
        assert float(row["next_open"]) == market.bars[next_bar].open


def test_swing_report_replays_and_withholds_changed_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check next-open CSV fills, stable replays and one release per lineage."""
    end = date(2026, 2, 28)
    market = synthetic_market("NIFTY", end, 480, 42)
    storage = tmp_path / "runs.sqlite3"
    output = tmp_path / "cli"

    def fetch(self: YahooProvider, asset: str, start: date, stop: date) -> MarketData:
        assert (asset, start, stop) == ("NIFTY", date(2006, 2, 28), end)
        return market

    monkeypatch.setattr(YahooProvider, "fetch_range", fetch)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "swing_study",
            "--asset",
            market.asset,
            "--end-date",
            end.isoformat(),
            "--output",
            str(output),
        ],
    )
    swing_study.main()
    original = (output / "report.md").read_text(encoding="utf-8")
    assert "NIFTY 50 index levels are a research proxy" in original
    assert (
        f"## Final Holdout ({market.dates[split_index(len(market.bars))]}" in original
    )
    assert "Withheld" not in original
    _assert_next_open_signals(output / "development-signals.csv", market)
    assert (
        swing_study.study(market, tmp_path / "replay", storage).read_text(
            encoding="utf-8"
        )
        == original
    )
    changed = synthetic_market("NIFTY", end, 480, 43)
    blocked = swing_study.study(changed, tmp_path / "changed", storage)
    assert blocked.read_text(encoding="utf-8").count("Withheld") == 2
    assert "OOS CONTAMINATED" in blocked.read_text(encoding="utf-8")
    with connect(storage) as db:
        assert db.execute("SELECT COUNT(*) FROM holdouts").fetchone() == (2,)


def _assert_study_phases(rows: list[dict[str, str]], side: str, asset: str) -> None:
    expected = {*CANDIDATES, CONTROL}
    group = [row for row in rows if row["side"] == side and row["asset"] == asset]
    assert {
        row["strategy"] for row in group if row["period"] == "Development"
    } == expected
    later = {row["strategy"] for row in group if row["period"] == "Later check"}
    assert len(later) == 2 and CONTROL in later


def test_major_swing_report_aligns_panel_and_logs_each_observation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify candidate and later-period rows for both sides on shared dates."""
    end = date(2026, 11, 28)
    first = synthetic_market("FIRST.NS", end, 240, 42)
    longer = synthetic_market("SECOND.NS", end, 241, 43)
    panel = {market.asset: market for market in (first, longer)}
    output = tmp_path / "major"

    def fetch(self: YahooProvider, asset: str, start: date, stop: date) -> MarketData:
        assert (start, stop) == (date(2007, 9, 17), end)
        return replace(panel[asset], provider="Yahoo test fixture")

    monkeypatch.setattr(YahooProvider, "fetch_range", fetch)
    monkeypatch.setattr(major_swing_study, "UNIVERSE", tuple(panel))
    monkeypatch.setattr(sys, "argv", ["major_swing_study", "--output", str(output)])
    major_swing_study.main()
    report = (output / "report.md").read_text(encoding="utf-8")
    assert f"240 common sessions from {first.dates[0]} to {first.dates[-1]}" in report
    assert "is not fresh holdout evidence" in report
    with (output / "results.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(DictReader(stream))
    for side in ("LONG", "SHORT"):
        for asset in panel:
            _assert_study_phases(rows, side, asset)
    with connect(tmp_path / "runs.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM trials").fetchone() == (len(rows),)
        assert db.execute("SELECT COUNT(*) FROM holdouts").fetchone() == (0,)


@pytest.mark.parametrize("main", [swing_study.main, major_swing_study.main])
def test_study_cli_reports_provider_rejection(
    main: Callable[[], None],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Return a CLI usage error when provider inputs cannot be loaded."""

    def reject(self: YahooProvider, asset: str, start: date, stop: date) -> MarketData:
        raise ValueError("fixture data unavailable")

    monkeypatch.setattr(YahooProvider, "fetch_range", reject)
    monkeypatch.setattr(sys, "argv", ["study"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert "fixture data unavailable" in capsys.readouterr().err
