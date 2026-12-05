import subprocess
import sys
from csv import DictReader
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from statistics import fmean, median, stdev

import pytest

from research_engine.context_data import ContextStore, ExchangeBreadth
from research_engine.market_data import synthetic_market
from research_engine.research_desk import DeskJournal, scan
from scripts import research_desk


def test_scan_aligns_market_and_flags_an_unusual_move() -> None:
    benchmark = synthetic_market("NIFTY", date(2025, 12, 31), 70, 42)
    bars = list(benchmark.bars)
    last = bars[-1]
    bars[-1] = replace(
        last, high=last.high * 1.2, close=last.close * 1.2, volume=last.volume * 5
    )
    stock = replace(benchmark, asset="INFY.NS", bars=tuple(bars))
    brief = scan(benchmark, [stock])
    assert brief.session == benchmark.dates[-1]
    assert brief.advance_count == 1
    assert brief.stocks[0].relative_20 > 0
    assert {"large move", "unusual volume"}.issubset(brief.stocks[0].flags)
    previous = [bar.close for bar in bars[-22:-1]]
    prior_returns = [b / a - 1 for a, b in zip(previous, previous[1:])]
    expected_z = (bars[-1].close / bars[-2].close - 1 - fmean(prior_returns)) / stdev(
        prior_returns
    )
    assert brief.stocks[0].move_z == pytest.approx(expected_z)
    assert brief.stocks[0].volume_ratio == pytest.approx(
        bars[-1].volume / median(b.volume for b in bars[-21:-1])
    )
    stale = replace(stock, bars=stock.bars[:-1], dates=stock.dates[:-1])
    with pytest.raises(ValueError, match="latest session"):
        scan(benchmark, [stale])
    with pytest.raises(ValueError, match="stale"):
        scan(benchmark, [stock], cutoff=date(2026, 1, 12))
    with pytest.raises(ValueError, match="outside"):
        scan(benchmark, [stock], cutoff=date(2025, 12, 31))
    with pytest.raises(ValueError, match="51 common sessions"):
        scan(
            benchmark, [replace(stock, bars=stock.bars[-50:], dates=stock.dates[-50:])]
        )


def test_journal_preserves_hypothesis_and_review(tmp_path: Path) -> None:
    db = tmp_path / "research.sqlite3"
    session, due = date(2025, 12, 31), date(2026, 1, 5)
    with DeskJournal(db) as journal:
        item = journal.record(session, "INFY.NS", "Volume shock persists", due)
        assert journal.due(session) == []
    with DeskJournal(db) as journal:
        assert journal.due(due) == [item]
        reviewed = date(2026, 1, 6)
        journal.resolve(item.id, reviewed, "Volume normalized the next session")
        assert journal.due(due) == [item]
        assert journal.due(reviewed) == []
        assert journal.list()[0].outcome == "Volume normalized the next session"
        with pytest.raises(ValueError, match="open"):
            journal.resolve(item.id, due, "Attempt to replace evidence")


def test_offline_cli_round_trip(tmp_path: Path) -> None:
    db = tmp_path / "journal.sqlite3"
    output = tmp_path / "output"
    base = [sys.executable, "-m", "scripts.research_desk", "--database", str(db)]

    def run(*args: str) -> str:
        return subprocess.run(
            [*base, *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        ).stdout

    assert "#1" in run(
        "note",
        "INFY.NS",
        "Review volume",
        "--session",
        "2026-01-02",
        "--due",
        "2026-01-05",
    )
    assert "#1" in run("resolve", "1", "Future outcome", "--reviewed", "2026-01-08")
    assert "Future outcome" in run("journal")
    run("brief", "--offline", "--end-date", "2026-01-08", "--output", str(output))
    folder = output / "2026-01-07-synthetic"
    report = (folder / "brief.md").read_text(encoding="utf-8")
    assert "SYNTHETIC DATA" in report and "Review volume" in report
    assert "Future outcome" not in report
    with (folder / "stocks.csv").open(encoding="utf-8", newline="") as file:
        rows = list(DictReader(file))
    assert len(rows) == 10
    assert all(
        row["session"] == "2026-01-07" and row["synthetic"] == "True" for row in rows
    )


def test_real_desk_brief_joins_nse_only_after_availability(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = date(2025, 12, 31)
    benchmark = replace(synthetic_market("NIFTY", session, 70, 42), synthetic=False)
    stock = replace(benchmark, asset="INFY.NS")
    monkeypatch.setattr(
        research_desk, "_load", lambda end, offline: (benchmark, [stock])
    )
    path = tmp_path / "research.sqlite3"
    store = ContextStore(path)
    store.insert(
        [
            ExchangeBreadth(
                kind="exchange_breadth",
                provider="NSE fixture",
                session=session,
                observed_at=datetime.fromisoformat("2025-12-31T12:00:00Z"),
                synthetic=False,
                advances=3,
                declines=2,
                unchanged=1,
                total_stocks=6,
            )
        ]
    )
    base = [
        "research_desk",
        "--database",
        str(path),
        "brief",
        "--end-date",
        "2026-01-01",
        "--output",
        str(tmp_path),
        "--context-as-of",
    ]
    report = tmp_path / "2025-12-31-market" / "brief.md"
    monkeypatch.setattr(sys, "argv", [*base, "2025-12-31T11:00:00Z"])
    research_desk.main()
    assert "exchange-wide" not in report.read_text(encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [*base, "2025-12-31T13:00:00Z"])
    research_desk.main()
    assert "3 up / 2 down / 1 unchanged across 6 stocks" in report.read_text(
        encoding="utf-8"
    )
