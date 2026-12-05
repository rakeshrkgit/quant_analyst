from datetime import date
from pathlib import Path

from research_engine.market_data import synthetic_market
from scripts.universe_study import CANDIDATES, UNIVERSE, directions, study


def test_signal_paths_are_causal() -> None:
    market = synthetic_market("NIFTY", date(2025, 12, 31), 180, 42)
    for rule in (*CANDIDATES, "EMA crossover", "Buy and hold"):
        assert directions(market.bars, rule)[:150] == directions(
            market.bars[:150], rule
        )


def test_study_reuses_holdout_and_reports_all_development_trials(
    tmp_path: Path,
) -> None:
    end = date(2025, 12, 31)
    markets = [synthetic_market(asset, end, 420, 42) for asset in UNIVERSE[:2]]
    db = tmp_path / "research.sqlite3"
    first = study(markets, tmp_path, db).read_text(encoding="utf-8")
    second = study(markets, tmp_path, db).read_text(encoding="utf-8")
    assert "Replayed stored holdout" in second
    assert "SYNTHETIC DATA" in first
    assert all(asset in first for asset in UNIVERSE[:2])
    assert len((tmp_path / "results.csv").read_text().splitlines()) == 17
