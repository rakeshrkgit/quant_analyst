"""Load authorized daily market data or a reproducible synthetic fallback."""

import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
from importlib import import_module
from logging import getLogger
from math import exp, isclose, isfinite, sqrt
from pathlib import Path
from random import Random
from re import fullmatch
from tempfile import NamedTemporaryFile
from typing import Any, Protocol

from pydantic import TypeAdapter

from research_engine.indicators import Bar

_WEEKDAY_COUNT = 5
_SYNTHETIC_REGIME_SWITCH_PROBABILITY = 0.03

SYNTHETIC_BANNER = (
    "SYNTHETIC DATA - results are not evidence of real-market performance."
)
_DEFAULT_ADJUSTMENT = "No corporate actions in synthetic input"
_HISTORY_SLACK = timedelta(days=14)
_MIN_SESSIONS = 2
_HISTORY_TIMEOUT = 15
_RECENT_TIMEOUT = 5
_LOG = getLogger(__name__)


@dataclass(frozen=True)
class MarketData:
    """Daily bars and provenance for a single NIFTY or NSE asset."""

    asset: str
    dates: tuple[date, ...]
    bars: tuple[Bar, ...]
    provider: str
    adjustment: str
    synthetic: bool
    current_constituents: bool = False

    def __post_init__(self) -> None:
        if len(self.dates) != len(self.bars) or len(self.bars) < _MIN_SESSIONS:
            raise ValueError(
                "Market dates and OHLCV must align across at least two sessions"
            )
        if tuple(sorted(set(self.dates))) != self.dates:
            raise ValueError("Market dates must be unique and chronological")


class DataProvider(Protocol):
    """Supply daily bars for an asset through the requested end date."""

    def fetch(self, asset: str, end: date, sessions: int) -> MarketData:
        """Fetch the latest requested sessions, with provenance."""
        ...


_ADAPTER = TypeAdapter(MarketData)


def _sessions(end: date, count: int) -> tuple[date, ...]:
    days: list[date] = []
    current = end
    while len(days) < count:
        if current.weekday() < _WEEKDAY_COUNT:
            days.append(current)
        current -= timedelta(days=1)
    return tuple(reversed(days))


def _synthetic_bars(rng: Random, count: int) -> tuple[Bar, ...]:
    price, variance, regime = 100.0, 0.0001, 1
    bars: list[Bar] = []
    for _ in range(count):
        if rng.random() < _SYNTHETIC_REGIME_SWITCH_PROBABILITY:
            regime = rng.choice((-1, 0, 1))
        shock = rng.gauss(0, 1) / sqrt(rng.gammavariate(2.5, 0.4))
        move = max(-0.2, min(0.2, 0.0008 * regime + sqrt(variance) * shock))
        open_ = price * exp(rng.gauss(0, sqrt(variance) / 4))
        close = open_ * exp(move)
        gap = min(0.2, abs(rng.gauss(0, sqrt(variance) / 2)))
        bars.append(
            Bar(
                open_,
                max(open_, close) * exp(gap),
                min(open_, close) * exp(-gap),
                close,
                exp(rng.gauss(14, 0.25) + min(2, abs(shock) / 2)),
            )
        )
        variance = 0.000004 + 0.85 * variance + 0.1 * move**2
        price = close
    return tuple(bars)


def synthetic_market(asset: str, end: date, sessions: int, seed: int) -> MarketData:
    """Generate weekday prices with regimes, clustered volatility and fat-tailed shocks."""
    if sessions < _MIN_SESSIONS:
        raise ValueError("At least two market sessions are required")
    rng = Random(f"{asset}:{seed}")
    return MarketData(
        asset,
        _sessions(end, sessions),
        _synthetic_bars(rng, sessions),
        "Synthetic daily OHLCV",
        _DEFAULT_ADJUSTMENT,
        True,
    )


def _cache_key(asset: str, end: date, sessions: int) -> str:
    return sha256(f"1:{asset}:{end}:{sessions}".encode()).hexdigest() + ".json"


def _validate_bars(bars: Sequence[Bar]) -> None:
    for bar in bars:
        prices = (bar.open, bar.high, bar.low, bar.close, bar.volume)
        if _provider_bar(prices) != bar:
            raise ValueError("Market bars contain inconsistent daily prices")


def read_market_snapshot(path: Path) -> MarketData:
    """Replay an archived market cache file without a provider or fallback."""
    try:
        market = _ADAPTER.validate_json(path.read_bytes())
        _validate_bars(market.bars)
    except ValueError as error:
        raise ValueError(f"Invalid market snapshot: {path}") from error
    return market


def _write_cache(path: Path, data: MarketData) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as file:
        temporary = Path(file.name)
    try:
        temporary.write_bytes(_ADAPTER.dump_json(data))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _matches(data: MarketData, asset: str, end: date, sessions: int) -> bool:
    age = end - data.dates[-1]
    return (
        data.asset == asset
        and timedelta(0) <= age <= _HISTORY_SLACK
        and len(data.bars) == sessions
    )


def _fetch(
    provider: DataProvider, asset: str, end: date, sessions: int
) -> MarketData | None:
    try:
        result = provider.fetch(asset, end, sessions)
        _validate_bars(result.bars)
    except (ImportError, KeyError, OSError, ValueError) as error:
        _LOG.warning(
            "Market provider unavailable (%s); using synthetic data",
            type(error).__name__,
        )
        return None
    if not _matches(result, asset, end, sessions):
        _LOG.warning(
            "Market provider returned a mismatched window; using synthetic data"
        )
        return None
    return result


def _cached_market(
    path: Path, asset: str, end: date, sessions: int
) -> MarketData | None:
    try:
        stored = read_market_snapshot(path)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        _LOG.warning("Market cache unavailable (%s)", type(error).__name__)
        return None
    return stored if _matches(stored, asset, end, sessions) else None


def load_market(
    asset: str,
    end: date,
    sessions: int,
    seed: int,
    cache: Path,
    provider: DataProvider | None = None,
) -> MarketData:
    """Prefer a matching authorized cache or provider and otherwise generate local data."""
    if sessions < _MIN_SESSIONS:
        raise ValueError("At least two market sessions are required")
    path = cache / _cache_key(asset, end, sessions)
    stored = _cached_market(path, asset, end, sessions)
    if stored is not None:
        return stored
    if provider is not None:
        data = _fetch(provider, asset, end, sessions)
        if data is not None:
            try:
                _write_cache(path, data)
            except OSError as error:
                _LOG.warning("Market cache write failed (%s)", type(error).__name__)
            return data
    return synthetic_market(asset, end, sessions, seed)


class YahooProvider:
    """Fetch Yahoo daily adjusted OHLCV when explicitly enabled for authorized use."""

    def fetch(self, asset: str, end: date, sessions: int) -> MarketData:
        """Download recent daily bars using explicitly adjusted OHLC."""
        return self._download(
            asset,
            end - timedelta(days=2 * sessions + 20),
            end + timedelta(days=1),
            sessions,
        )

    def fetch_range(
        self, asset: str, start: date, end: date, *, require_full_history: bool = True
    ) -> MarketData:
        """Require adjusted daily data covering a requested calendar window."""
        if start >= end:
            raise ValueError("Start date must precede the exclusive end date")
        try:
            market = self._download(asset, start, end)
        except (KeyError, OSError) as error:
            raise ValueError(
                f"Yahoo could not supply adjusted daily prices for {asset}"
            ) from error
        first, last = market.dates[0], market.dates[-1]
        if (
            first < start
            or (require_full_history and first - start > _HISTORY_SLACK)
            or not timedelta(0) < end - last <= _HISTORY_SLACK
        ):
            raise ValueError(
                f"Yahoo did not cover the requested date range for {asset}: {first} to {last}"
            )
        return market

    def _download(
        self,
        asset: str,
        start: date,
        end: date,
        sessions: int | None = None,
    ) -> MarketData:
        api = import_module("yfinance")
        ticker = _yahoo_ticker(asset)
        frame = api.download(
            ticker,
            start=start,
            end=end,
            interval="1d",
            auto_adjust=True,
            multi_level_index=False,
            progress=False,
            threads=False,
            timeout=_HISTORY_TIMEOUT if sessions is None else _RECENT_TIMEOUT,
        )
        return _adjusted_market(asset, frame, sessions)


def _adjusted_market(asset: str, frame: Any, sessions: int | None) -> MarketData:
    if frame is None:
        raise ValueError(f"Yahoo returned no adjusted daily prices for {asset}")
    prices = frame[["Open", "High", "Low", "Close", "Volume"]].dropna()
    if sessions is not None:
        prices = prices.tail(sessions)
    dates = []
    bars = []
    for row in prices.itertuples():
        timestamp, *fields = row
        bars.append(_provider_bar(fields))
        dates.append(date.fromisoformat(str(timestamp)[:10]))
    if len(dates) < _MIN_SESSIONS:
        raise ValueError(
            f"Yahoo returned fewer than two adjusted daily bars for {asset}"
        )
    return MarketData(
        asset,
        tuple(dates),
        tuple(bars),
        "Yahoo Finance via yfinance",
        "Provider adjusted daily OHLC (auto_adjust=True)",
        False,
    )


def _yahoo_ticker(asset: str) -> str:
    if asset == "NIFTY":
        return "^NSEI"
    return f"{asset}.NS" if fullmatch(r"[A-Z0-9&-]+", asset) else asset


def _repair_bounds(
    low: float, high: float, lower: float, upper: float
) -> tuple[float, float]:
    if low > lower and isclose(low, lower, rel_tol=1e-12):
        low = lower
    if high < upper and isclose(high, upper, rel_tol=1e-12):
        high = upper
    return low, high


def _provider_bar(fields: Sequence[object]) -> Bar:
    open_, high, low, close, volume = (float(str(item)) for item in fields)
    if not all(isfinite(value) for value in (open_, high, low, close, volume)):
        raise ValueError("Non-finite provider OHLCV")
    lower, upper = min(open_, close), max(open_, close)
    low, high = _repair_bounds(low, high, lower, upper)
    if not (0 < low <= lower <= upper <= high and volume >= 0):
        raise ValueError("Invalid provider OHLCV")
    return Bar(open_, high, low, close, volume)


def configured_provider() -> DataProvider | None:
    """Use the online adapter only when authorized automated use is enabled."""
    return (
        YahooProvider() if os.environ.get("QUANT_ENABLE_ONLINE_DATA") == "1" else None
    )
