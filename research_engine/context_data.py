"""Validated observations and a point-in-time SQLite archive for market context."""

from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from sqlite3 import connect
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

_NIFTY_100_MEMBER_COUNT = 100
_MINIMUM_PRICE_SESSIONS = 2

IST = timezone(timedelta(hours=5, minutes=30))
Positive = Annotated[float, Field(gt=0)]
Nonnegative = Annotated[float, Field(ge=0)]


def utc_key(timestamp: datetime) -> str:
    """Normalize offset-aware timestamps for chronological SQLite comparison."""
    if timestamp.utcoffset() is None:
        raise ValueError("An observation or cutoff requires a timezone offset")
    return timestamp.astimezone(timezone.utc).isoformat(timespec="microseconds")


class ObservationBase(BaseModel):
    """Timestamp and provenance common to imported data."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    provider: str = Field(min_length=1)
    session: date
    observed_at: datetime
    synthetic: bool

    @model_validator(mode="after")
    def validate_time(self) -> Self:
        """Prevent ambiguous times and records available before their session."""
        utc_key(self.observed_at)
        if self.observed_at.astimezone(IST).date() < self.session:
            raise ValueError("Observation precedes its market session")
        return self


class Strike(BaseModel):
    """Open interest and optional IV/premiums for both sides of a strike."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    strike: Positive
    call_oi: int = Field(ge=0)
    put_oi: int = Field(ge=0)
    call_iv: Nonnegative | None = None
    put_iv: Nonnegative | None = None
    call_price: Nonnegative | None = None
    put_price: Nonnegative | None = None


class Options(ObservationBase):
    """One complete reported NIFTY chain for one expiry."""

    kind: Literal["options"]
    expiry: date
    spot: Positive
    strikes: list[Strike] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_chain(self) -> Self:
        """Require one row per strike and an unexpired chain at observation session."""
        if self.expiry < self.session or len(
            {row.strike for row in self.strikes}
        ) != len(self.strikes):
            raise ValueError(
                "Option chain requires distinct strikes and expiry on or after its session"
            )
        return self


class Flows(ObservationBase):
    """Institutional net cash flow by published segment and units."""

    kind: Literal["flows"]
    segment: str = Field(min_length=1)
    unit: str = Field(min_length=1)
    publication: Literal["provisional", "final"]
    fii: float
    dii: float


class Breadth(ObservationBase):
    """Point-in-time membership and per-member returns, with null for unavailable prices."""

    kind: Literal["breadth"]
    universe: Literal["NIFTY 100", "Research basket"]
    effective: date
    members: dict[str, float | None]

    @model_validator(mode="after")
    def validate_membership(self) -> Self:
        """Disallow backdating a future membership set."""
        if self.effective > self.session or not self.members:
            raise ValueError(
                "Breadth requires effective membership on the observation session"
            )
        if (
            self.universe == "NIFTY 100"
            and len(self.members) != _NIFTY_100_MEMBER_COUNT
        ):
            raise ValueError(
                "NIFTY 100 requires 100 member identifiers, with null for missing prices"
            )
        return self


class Prices(ObservationBase):
    """One captured panel series with normalized daily close values."""

    kind: Literal["prices"]
    symbol: str = Field(min_length=1)
    adjustment: str = Field(min_length=1)
    closes: dict[date, Positive]

    @model_validator(mode="after")
    def validate_closes(self) -> Self:
        """Require final session provenance to match the stored bars."""
        if (
            len(self.closes) < _MINIMUM_PRICE_SESSIONS
            or max(self.closes) != self.session
        ):
            raise ValueError(
                "Price series requires at least two closes ending on its session"
            )
        return self


class ExchangeBreadth(ObservationBase):
    """Exchange-wide completed-session counts published by NSE."""

    kind: Literal["exchange_breadth"]
    advances: int = Field(ge=0)
    declines: int = Field(ge=0)
    unchanged: int = Field(ge=0)
    total_stocks: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_counts(self) -> Self:
        """Reject mismatched totals before archiving."""
        if self.advances + self.declines + self.unchanged != self.total_stocks:
            raise ValueError("NSE breadth counts do not reconcile")
        return self


Observation = Annotated[
    Options | Flows | Breadth | Prices | ExchangeBreadth, Field(discriminator="kind")
]
_ARRAY = TypeAdapter(list[Observation])
_RECORD = TypeAdapter(Observation)


def parse_import(data: object) -> list[Observation]:
    """Validate a complete import array before any rows are written."""
    return _ARRAY.validate_python(data)


class ContextStore:
    """Immutable archive supporting idempotent import and offline as-of reads."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(connect(path, timeout=15)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS context_observations (
                id TEXT PRIMARY KEY, observed_at TEXT NOT NULL, synthetic INTEGER NOT NULL,
                payload TEXT NOT NULL
            )""")
            db.execute(
                "CREATE INDEX IF NOT EXISTS context_as_of ON context_observations (synthetic, observed_at)"
            )

    def insert(self, observations: list[Observation]) -> int:
        """Insert observations atomically, ignoring identical duplicates."""
        with closing(connect(self.path, timeout=15)) as db, db:
            for obs in observations:
                payload = obs.model_dump_json()
                key = sha256(payload.encode()).hexdigest()
                db.execute(
                    "INSERT OR IGNORE INTO context_observations VALUES (?, ?, ?, ?)",
                    (key, utc_key(obs.observed_at), obs.synthetic, payload),
                )
            return db.total_changes

    def as_of(self, cutoff: datetime, *, synthetic: bool = False) -> list[Observation]:
        """Load only observations available by the cutoff and in the chosen provenance mode."""
        with closing(connect(self.path, timeout=15)) as db:
            return [
                _RECORD.validate_json(payload)
                for (payload,) in db.execute(
                    "SELECT payload FROM context_observations WHERE synthetic = ? AND observed_at <= ? "
                    "ORDER BY observed_at, id",
                    (synthetic, utc_key(cutoff)),
                )
            ]
