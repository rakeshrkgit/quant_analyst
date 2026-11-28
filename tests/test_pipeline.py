from datetime import date
from pathlib import Path

import pytest

from backtest.store import connect, load_result
from research_engine import service
from research_engine.market_data import synthetic_market
from research_engine.pipeline import run_research

END = date(2025, 12, 31)


def test_entire_engine_studies_development_and_reuses_holdout(tmp_path: Path) -> None:
    market = synthetic_market("NIFTY", END, 340, seed=42)
    db = tmp_path / "research.sqlite3"
    first = run_research("EMA50 > EMA200", market, db)
    assert first.development_end == 238
    assert len(first.development.equity) == 238
    assert first.benchmarks.random_runs == 1000
    assert first.holdout.metrics is not None and not first.holdout.reused
    assert first.variant_count == 3
    assert first.adjusted_p >= first.benchmarks.random_p
    assert first.grade == "insufficient evidence"
    assert "Synthetic evidence only" in first.overfit.reasons
    with connect(db) as conn:
        assert load_result(conn, first.run_id) == first.development
        assert conn.execute("SELECT count(*) FROM trials").fetchone() == (3,)

    repeat = run_research("EMA50 > EMA200", market, db)
    assert repeat.holdout.reused and repeat.holdout.metrics == first.holdout.metrics
    changed = run_research("Buy NIFTY when close > 150; exit when close < 150", market, db)
    assert changed.holdout.contaminated and changed.holdout.metrics is None
    assert "OOS CONTAMINATED" in changed.overfit.reasons


def test_rejects_asset_mismatch_and_invalid_rules(tmp_path: Path) -> None:
    market = synthetic_market("NIFTY", END, 40, seed=42)
    db = tmp_path / "research.sqlite3"
    with pytest.raises(ValueError, match="asset"):
        run_research("Short INFY.NS when close > 10; exit when close < 10", market, db)
    with pytest.raises(ValueError, match="contradictory"):
        run_research("Buy NIFTY when RSI > 70 AND RSI < 30; exit when RSI < 50", market, db)


def test_changing_report_directory_does_not_reset_holdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage = tmp_path / "protected.sqlite3"
    monkeypatch.setenv("QUANT_RESEARCH_DB", str(storage))
    market = synthetic_market("NIFTY", END, 40, seed=42)
    first, paths1 = service.research_and_export("EMA50 > EMA200", tmp_path / "first", market=market)
    second, paths2 = service.research_and_export("EMA50 > EMA200", tmp_path / "second", market=market)
    assert paths1.pdf != paths2.pdf
    assert second.run_id > first.run_id
    assert not first.holdout.reused and second.holdout.reused
    assert second.holdout.metrics == first.holdout.metrics
    assert storage.is_file()
