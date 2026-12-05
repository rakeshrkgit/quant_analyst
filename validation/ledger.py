"""Persist all trial attempts and atomically release each lineage's holdout."""

from collections.abc import Callable
from dataclasses import dataclass
from sqlite3 import Connection

from pydantic import TypeAdapter

from backtest.statistics import Metrics

OOS_CONTAMINATED = "OOS CONTAMINATED"
_METRICS = TypeAdapter(Metrics)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS trials (
    id INTEGER PRIMARY KEY,
    lineage TEXT NOT NULL,
    variant TEXT NOT NULL,
    contaminated INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS trials_lineage ON trials (lineage, variant);
CREATE TABLE IF NOT EXISTS holdouts (
    lineage TEXT PRIMARY KEY,
    trial INTEGER NOT NULL REFERENCES trials(id),
    metrics TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class Trial:
    """The current attempt and lineage-wide search counts."""

    id: int
    attempt_count: int
    variant_count: int
    contaminated: bool


@dataclass(frozen=True)
class Holdout:
    """A first release, identical replay, or contaminated blocked attempt."""

    metrics: Metrics | None
    contaminated: bool
    reused: bool = False


def init_ledger(db: Connection) -> None:
    """Ensure the trials ledger and holdout schema exist."""
    db.executescript(_SCHEMA)


def record_trial(
    db: Connection,
    lineage: str,
    variant: str,
    *,
    selection_touched_oos: bool = False,
) -> Trial:
    """Log one evaluation attempt without treating replays as new hypotheses."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        released = _released(db, lineage)
        contaminated = selection_touched_oos or (
            released is not None and released[0] != variant
        )
        cursor = db.execute(
            "INSERT INTO trials (lineage, variant, contaminated) VALUES (?, ?, ?)",
            (lineage, variant, contaminated),
        )
        identifier = cursor.lastrowid
        assert identifier is not None
        attempts, variants = db.execute(
            "SELECT count(*), count(DISTINCT variant) FROM trials WHERE lineage = ?",
            (lineage,),
        ).fetchone()
        return Trial(identifier, attempts, variants, contaminated)


def _released(db: Connection, lineage: str) -> tuple[str, str] | None:
    row = db.execute(
        "SELECT t.variant, h.metrics FROM holdouts h JOIN trials t ON t.id = h.trial "
        "WHERE h.lineage = ?",
        (lineage,),
    ).fetchone()
    return None if row is None else (str(row[0]), str(row[1]))


def reveal_holdout(
    db: Connection, trial: Trial, calculate: Callable[[], Metrics]
) -> Holdout:
    """Compute the final holdout once or replay its stored metrics for the same variant."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT lineage, variant, contaminated FROM trials WHERE id = ?",
            (trial.id,),
        ).fetchone()
        if row is None:
            raise ValueError("Unknown trial")
        lineage, variant, contaminated = row
        if contaminated:
            return Holdout(None, True)
        released = _released(db, lineage)
        if released is not None:
            if released[0] == variant:
                return Holdout(_METRICS.validate_json(released[1]), False, True)
            db.execute("UPDATE trials SET contaminated = 1 WHERE id = ?", (trial.id,))
            return Holdout(None, True)
        metrics = calculate()
        db.execute(
            "INSERT INTO holdouts (lineage, trial, metrics) VALUES (?, ?, ?)",
            (lineage, trial.id, _METRICS.dump_json(metrics).decode()),
        )
        return Holdout(metrics, False)
