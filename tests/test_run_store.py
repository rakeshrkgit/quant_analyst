from datetime import date
from pathlib import Path
from sqlite3 import IntegrityError

import pytest

from backtest.engine import run_backtest
from backtest.store import connect, load_result, save_result
from dsl.rules import Strategy
from research_engine.market_data import synthetic_market


def test_runs_round_trip_across_connections(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite3"
    market = synthetic_market("NIFTY", date(2025, 12, 31), 420, 42)
    strategy = Strategy()
    result = run_backtest(strategy, market.bars, seed=42)
    assert result.trades
    with connect(path) as db:
        first = save_result(db, strategy, market, result)
        second = save_result(db, strategy, market, result)
        assert second != first
    with connect(path) as db:
        assert load_result(db, first) == result
        assert load_result(db, second) == result
        assert load_result(db, second + 1) is None
        assert db.execute("SELECT provider, synthetic FROM runs").fetchone() == (
            market.provider,
            1,
        )
        with pytest.raises(IntegrityError):
            db.execute("INSERT INTO equity VALUES (0, 0, '2025-01-01', 1.0)")
        db.rollback()


def test_save_rejects_misaligned_equity(tmp_path: Path) -> None:
    market = synthetic_market("NIFTY", date(2025, 12, 31), 10, 42)
    strategy = Strategy()
    result = run_backtest(strategy, market.bars[:-1])
    with connect(tmp_path / "runs.sqlite3") as db:
        with pytest.raises(ValueError, match="align"):
            save_result(db, strategy, market, result)
        assert db.execute("SELECT count(*) FROM runs").fetchone() == (0,)
