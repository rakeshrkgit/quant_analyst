"""Daily market diagnostics and a persistent research hypothesis journal."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from statistics import fmean, median, pstdev, stdev
from typing import Self

from research_engine.indicators import Bar
from research_engine.market_data import MarketData

_MIN_VOLUME_HISTORY = 10
_UNUSUAL_MOVE_Z = 2
_UNUSUAL_VOLUME_MULTIPLE = 2
_MIN_ALIGNED_HISTORY = 51


@dataclass(frozen=True)
class StockPulse:
    """One stock's same-session return, relative strength and anomalies."""

    asset: str
    daily_return: float
    relative_20: float
    move_z: float | None
    volume_ratio: float | None
    above_sma50: bool
    flags: tuple[str, ...]


@dataclass(frozen=True)
class DeskBrief:
    """Cross-sectional diagnostics calculated on common sessions."""

    session: date
    benchmark: str
    benchmark_return: float
    benchmark_above_sma50: bool
    advance_count: int
    decline_count: int
    above_sma50_count: int
    dispersion: float
    stocks: tuple[StockPulse, ...]
    synthetic: bool
    providers: tuple[str, ...]
    adjustments: tuple[str, ...]


def _volume_multiple(bars: Sequence[Bar]) -> float | None:
    sizes = [bar.volume for bar in bars[-21:-1] if bar.volume > 0]
    multiple = (
        bars[-1].volume / median(sizes)
        if len(sizes) >= _MIN_VOLUME_HISTORY and bars[-1].volume > 0
        else None
    )
    return multiple


def _pulse(asset: str, bars: Sequence[Bar], benchmark_return: float) -> StockPulse:
    closes = [bar.close for bar in bars]
    changes = [b / a - 1 for a, b in zip(closes, closes[1:])]
    history = changes[-21:-1]
    deviation = stdev(history)
    z = (changes[-1] - fmean(history)) / deviation if deviation else None
    multiple = _volume_multiple(bars)
    flags = []
    if z is not None and abs(z) >= _UNUSUAL_MOVE_Z:
        flags.append("large move")
    if multiple is not None and multiple >= _UNUSUAL_VOLUME_MULTIPLE:
        flags.append("unusual volume")
    if multiple is None:
        flags.append("volume unavailable")
    relative = (closes[-1] / closes[-21]) / (1 + benchmark_return) - 1
    return StockPulse(
        asset,
        changes[-1],
        relative,
        z,
        multiple,
        closes[-1] > fmean(closes[-50:]),
        tuple(flags),
    )


def _validate_cutoff(session: date, cutoff: date | None) -> None:
    if cutoff is not None and not cutoff - timedelta(days=7) <= session < cutoff:
        raise ValueError(
            f"Latest session {session} is stale or outside the exclusive cutoff {cutoff}"
        )


def _valid_panel(
    benchmark: MarketData, markets: Sequence[MarketData], cutoff: date | None
) -> None:
    if (
        not markets
        or len({benchmark.asset, *(market.asset for market in markets)})
        != len(markets) + 1
    ):
        raise ValueError("The desk requires a nonempty universe of distinct assets")
    if any(market.synthetic != benchmark.synthetic for market in markets):
        raise ValueError("Keep real and synthetic diagnostics in separate briefs")
    if any(market.dates[-1] != benchmark.dates[-1] for market in markets):
        raise ValueError("All histories must share the latest session")
    _validate_cutoff(benchmark.dates[-1], cutoff)


def _rank_stocks(
    markets: Sequence[MarketData],
    lookups: list[dict[date, Bar]],
    dates: list[date],
    index: list[float],
) -> tuple[StockPulse, ...]:
    base = index[-1] / index[-21] - 1
    stocks = tuple(
        sorted(
            (
                _pulse(market.asset, [lookup[day] for day in dates], base)
                for market, lookup in zip(markets, lookups[1:], strict=True)
            ),
            key=lambda value: (-value.relative_20, value.asset),
        )
    )
    return stocks


def _aligned_sessions(
    panel: list[MarketData],
) -> tuple[list[date], list[dict[date, Bar]]]:
    lookups = [dict(zip(market.dates, market.bars, strict=True)) for market in panel]
    dates = sorted(set.intersection(*(set(lookup) for lookup in lookups)))[-51:]
    if len(dates) < _MIN_ALIGNED_HISTORY:
        raise ValueError(
            "The desk requires 51 common sessions for SMA50 and return comparisons"
        )
    return dates, lookups


def scan(
    benchmark: MarketData,
    markets: Sequence[MarketData],
    *,
    cutoff: date | None = None,
) -> DeskBrief:
    """Rank stocks against a benchmark using the latest common trading session."""
    _valid_panel(benchmark, markets, cutoff)
    panel = [benchmark, *markets]
    dates, lookups = _aligned_sessions(panel)
    index = [lookups[0][day].close for day in dates]
    stocks = _rank_stocks(markets, lookups, dates, index)
    return DeskBrief(
        dates[-1],
        benchmark.asset,
        index[-1] / index[-2] - 1,
        index[-1] > fmean(index[-50:]),
        sum(s.daily_return > 0 for s in stocks),
        sum(s.daily_return < 0 for s in stocks),
        sum(s.above_sma50 for s in stocks),
        pstdev(s.daily_return for s in stocks),
        stocks,
        benchmark.synthetic,
        tuple(sorted({market.provider for market in panel})),
        tuple(sorted({market.adjustment for market in panel})),
    )


@dataclass(frozen=True)
class Hypothesis:
    """One reviewable question and its eventual recorded outcome."""

    id: int
    session: date
    asset: str
    question: str
    due: date
    reviewed: date | None = None
    outcome: str | None = None


class DeskJournal:
    """Store research hypotheses independently of backtest trial state."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=15)
        self.db.execute("""CREATE TABLE IF NOT EXISTS desk_hypotheses (
            id INTEGER PRIMARY KEY, session TEXT NOT NULL, asset TEXT NOT NULL,
            question TEXT NOT NULL, due TEXT NOT NULL, reviewed TEXT, outcome TEXT
        )""")

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.db.close()

    def record(self, session: date, asset: str, question: str, due: date) -> Hypothesis:
        """Add a hypothesis while recording its original review deadline."""
        asset, question = asset.strip().upper(), question.strip()
        if not asset or not question or due < session:
            raise ValueError(
                "Specify an asset, a hypothesis and a review date on or after entry"
            )
        with self.db:
            cursor = self.db.execute(
                "INSERT INTO desk_hypotheses (session, asset, question, due) VALUES (?, ?, ?, ?)",
                (session.isoformat(), asset, question, due.isoformat()),
            )
        assert cursor.lastrowid is not None
        return Hypothesis(cursor.lastrowid, session, asset, question, due)

    def resolve(self, identifier: int, reviewed: date, outcome: str) -> None:
        """Close an open entry with a dated evidence note."""
        if not outcome.strip():
            raise ValueError("Provide an outcome note")
        with self.db:
            cursor = self.db.execute(
                "UPDATE desk_hypotheses SET reviewed = ?, outcome = ? "
                "WHERE id = ? AND reviewed IS NULL AND session <= ?",
                (
                    reviewed.isoformat(),
                    outcome.strip(),
                    identifier,
                    reviewed.isoformat(),
                ),
            )
            if cursor.rowcount != 1:
                raise ValueError(
                    "Review requires an open hypothesis and a valid review date"
                )

    def due(self, as_of: date) -> list[Hypothesis]:
        """Return reviews outstanding as of a date, including historical replay."""
        return [
            replace(entry, reviewed=None, outcome=None)
            for entry in self.list()
            if entry.due <= as_of and (entry.reviewed is None or entry.reviewed > as_of)
        ]

    def list(self) -> list[Hypothesis]:
        """Read journal history with completed outcome notes."""
        return [
            Hypothesis(
                i,
                date.fromisoformat(session),
                asset,
                question,
                date.fromisoformat(due),
                date.fromisoformat(reviewed) if reviewed else None,
                outcome,
            )
            for i, session, asset, question, due, reviewed, outcome in self.db.execute(
                "SELECT id, session, asset, question, due, reviewed, outcome "
                "FROM desk_hypotheses ORDER BY due, id"
            )
        ]
