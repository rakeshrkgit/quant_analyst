"""Shared provenance and status helpers for market context panels."""

from collections.abc import Sequence
from datetime import date
from typing import Any, TypeVar

from research_engine.context_data import Breadth, Flows, Observation, Options, utc_key

OBSERVATION_STALE_DAYS = 7

T = TypeVar("T", Options, Flows, Breadth)


def history_by_session(items: Sequence[T]) -> list[T]:
    """Select the latest observation per session in chronological order."""
    latest: dict[date, T] = {}
    for item in sorted(items, key=lambda obs: utc_key(obs.observed_at)):
        latest[item.session] = item
    return [latest[day] for day in sorted(latest)]


def stamp(record: Observation) -> dict[str, str]:
    """Format provenance shared by all context panels."""
    return {
        "provider": record.provider,
        "session": str(record.session),
        "observed_at": record.observed_at.isoformat(),
    }


def panel(
    data: Any, record: Observation | None, day: date, *, insufficient: bool = False
) -> dict[str, Any]:
    """Label a panel with its evidence and freshness status."""
    if record is None:
        return {"status": "missing", "source": None, "data": data}
    status = (
        "stale"
        if (day - record.session).days > OBSERVATION_STALE_DAYS
        else ("insufficient history" if insufficient else "available")
    )
    return {"status": status, "source": stamp(record), "data": data}


def difference(a: float | None, b: float | None) -> float | None:
    """Return a difference when both measurements are available."""
    return a - b if a is not None and b is not None else None
