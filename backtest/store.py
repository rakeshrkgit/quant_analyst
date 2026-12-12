"""Persist research run inputs and accounting outputs in SQLite."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from json import dumps
from pathlib import Path
from sqlite3 import Connection
from sqlite3 import connect as open_sqlite

from pydantic import TypeAdapter

from backtest.engine import Result, Trade
from backtest.statistics import Metrics
from dsl.rules import Strategy
from research_engine.market_data import MarketData

_METRICS_ADAPTER = TypeAdapter(Metrics)
_TRADE_ADAPTER = TypeAdapter(Trade)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    strategy TEXT NOT NULL,
    seed INTEGER NOT NULL,
    provider TEXT NOT NULL,
    adjustment TEXT NOT NULL,
    synthetic INTEGER NOT NULL,
    current_constituents INTEGER NOT NULL,
    metrics TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS equity (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    bar INTEGER NOT NULL,
    date TEXT NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (run_id, bar)
);
CREATE TABLE IF NOT EXISTS trades (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    trade INTEGER NOT NULL,
    entry_bar INTEGER NOT NULL,
    exit_bar INTEGER NOT NULL,
    net_return REAL NOT NULL,
    PRIMARY KEY (run_id, trade),
    FOREIGN KEY (run_id, entry_bar) REFERENCES equity(run_id, bar),
    FOREIGN KEY (run_id, exit_bar) REFERENCES equity(run_id, bar)
);
CREATE TABLE IF NOT EXISTS managed_run (
    run_id INTEGER PRIMARY KEY REFERENCES runs(id),
    ambiguous_bars INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS managed_note (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    note TEXT NOT NULL,
    PRIMARY KEY (run_id, note)
);
CREATE TABLE IF NOT EXISTS managed_trade (
    run_id INTEGER NOT NULL,
    trade INTEGER NOT NULL,
    detail TEXT NOT NULL,
    PRIMARY KEY (run_id, trade),
    FOREIGN KEY (run_id, trade) REFERENCES trades(run_id, trade)
);
"""


@contextmanager
def connect(path: Path) -> Iterator[Connection]:
    """Open a prepared database and always release its connection."""
    path.parent.mkdir(parents=True, exist_ok=True)
    db = open_sqlite(path, timeout=15)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(_SCHEMA)
        yield db
    finally:
        db.close()


def _save_managed(db: Connection, run_id: int, result: Result) -> None:
    db.execute("INSERT INTO managed_run VALUES (?, ?)", (run_id, result.ambiguous_bars))
    db.executemany(
        "INSERT INTO managed_note VALUES (?, ?)",
        ((run_id, note) for note in result.risk_notes),
    )
    db.executemany(
        "INSERT INTO managed_trade VALUES (?, ?, ?)",
        (
            (run_id, index, _TRADE_ADAPTER.dump_json(trade).decode())
            for index, trade in enumerate(result.trades)
        ),
    )


def _insert_run(
    db: Connection, strategy: Strategy, market: MarketData, result: Result
) -> int:
    cursor = db.execute(
        "INSERT INTO runs (strategy, seed, provider, adjustment, synthetic, "
        "current_constituents, metrics) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            strategy.model_dump_json(),
            result.seed,
            market.provider,
            market.adjustment,
            market.synthetic,
            market.current_constituents,
            dumps(asdict(result.metrics), allow_nan=False),
        ),
    )
    run_id = cursor.lastrowid
    assert run_id is not None
    return run_id


def _insert_run_rows(
    db: Connection, run_id: int, market: MarketData, result: Result
) -> None:
    db.executemany(
        "INSERT INTO equity VALUES (?, ?, ?, ?)",
        (
            (run_id, index, day.isoformat(), value)
            for index, (day, value) in enumerate(
                zip(market.dates, result.equity, strict=True)
            )
        ),
    )
    db.executemany(
        "INSERT INTO trades VALUES (?, ?, ?, ?, ?)",
        (
            (run_id, index, trade.entry_bar, trade.exit_bar, trade.net_return)
            for index, trade in enumerate(result.trades)
        ),
    )


def save_result(
    db: Connection, strategy: Strategy, market: MarketData, result: Result
) -> int:
    """Save one complete run with dates, equity, trades and provenance atomically."""
    if strategy.asset != market.asset or len(market.dates) != len(result.equity):
        raise ValueError("Strategy, market and run equity must align")
    with db:
        run_id = _insert_run(db, strategy, market, result)
        _insert_run_rows(db, run_id, market, result)
        if strategy.risk is not None:
            _save_managed(db, run_id, result)
    return run_id


def is_synthetic_run(db: Connection, run_id: int) -> bool:
    """Check whether a completed result is recorded as synthetic."""
    return (
        db.execute(
            "SELECT 1 FROM runs WHERE id = ? AND synthetic = 1", (run_id,)
        ).fetchone()
        is not None
    )


def _load_trades(db: Connection, run_id: int) -> tuple[Trade, ...]:
    trades = tuple(
        _TRADE_ADAPTER.validate_json(detail)
        if detail is not None
        else Trade(entry, exit_, net)
        for entry, exit_, net, detail in db.execute(
            "SELECT entry_bar, exit_bar, net_return, detail FROM trades LEFT JOIN managed_trade USING (run_id, trade) "
            "WHERE run_id = ? ORDER BY trade",
            (run_id,),
        )
    )
    return trades


def _load_managed_notes(db: Connection, run_id: int) -> tuple[int, tuple[str, ...]]:
    managed = db.execute(
        "SELECT ambiguous_bars FROM managed_run WHERE run_id = ?", (run_id,)
    ).fetchone()
    notes = tuple(
        note
        for (note,) in db.execute(
            "SELECT note FROM managed_note WHERE run_id = ? ORDER BY rowid", (run_id,)
        )
    )
    return (managed[0] if managed else 0), notes


def load_result(db: Connection, run_id: int) -> Result | None:
    """Reload a run's ordered time series, trades and headline metrics."""
    row = db.execute(
        "SELECT seed, metrics FROM runs WHERE id = ?", (run_id,)
    ).fetchone()
    if row is None:
        return None
    equity = tuple(
        value
        for (value,) in db.execute(
            "SELECT value FROM equity WHERE run_id = ? ORDER BY bar",
            (run_id,),
        )
    )
    trades = _load_trades(db, run_id)
    ambiguous_bars, notes = _load_managed_notes(db, run_id)
    return Result(
        equity,
        trades,
        _METRICS_ADAPTER.validate_json(row[1]),
        row[0],
        ambiguous_bars,
        notes,
    )
