from dataclasses import replace
from datetime import date, timedelta
from json import dumps
from pathlib import Path
from types import SimpleNamespace

import pytest

from research_engine import market_data
from research_engine.market_data import (
    MarketData,
    YahooProvider,
    load_market,
    synthetic_market,
)

END = date(2025, 12, 31)


class MockProvider:
    def __init__(self) -> None:
        self.requests = 0

    def fetch(self, asset: str, end: date, sessions: int) -> MarketData:
        self.requests += 1
        sample = synthetic_market(asset, end, sessions, seed=11)
        return MarketData(
            asset, sample.dates, sample.bars, "test provider", "adjusted OHLC", False
        )


class UnavailableProvider:
    def fetch(self, asset: str, end: date, sessions: int) -> MarketData:
        raise OSError("network unavailable")


class StaleProvider(MockProvider):
    def fetch(self, asset: str, end: date, sessions: int) -> MarketData:
        return super().fetch(asset, end - timedelta(days=30), sessions)


def test_synthetic_seed_price_schema_and_session_order() -> None:
    sample = synthetic_market("NIFTY", END, 512, seed=42)
    assert sample == synthetic_market("NIFTY", END, 512, seed=42)
    assert sample.bars != synthetic_market("NIFTY", END, 512, seed=43).bars
    assert sample.synthetic
    assert sample.dates[-1] == END and len(sample.dates) == 512
    assert all(day.weekday() < 5 for day in sample.dates)
    assert sorted(set(sample.dates)) == list(sample.dates)
    assert all(
        0 < bar.low <= min(bar.open, bar.close) <= max(bar.open, bar.close) <= bar.high
        and bar.volume > 0
        for bar in sample.bars
    )


def test_cache_replays_real_provenance_offline(tmp_path: Path) -> None:
    online = MockProvider()
    live = load_market("RELIANCE.NS", END, 40, 42, tmp_path, online)
    assert online.requests == 1
    assert live.provider == "test provider"
    assert live.adjustment == "adjusted OHLC"
    assert not live.synthetic
    offline = load_market("RELIANCE.NS", END, 40, 99, tmp_path)
    assert offline == live
    assert load_market("RELIANCE.NS", END, 40, 99, tmp_path, online) == live
    assert online.requests == 1


def test_provider_failure_and_corrupt_cache_fall_back(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    load_market("NIFTY", END, 20, 9, tmp_path, MockProvider())
    next(tmp_path.glob("*.json")).write_text("invalid data")
    fallback = load_market("NIFTY", END, 20, 9, tmp_path, UnavailableProvider())
    assert fallback == synthetic_market("NIFTY", END, 20, seed=9)
    assert "OSError" in caplog.text and "ValueError" in caplog.text
    assert "network unavailable" not in caplog.text
    assert load_market("RELIANCE.NS", END, 20, 9, tmp_path) != fallback


def test_invalid_provider_bars_fall_back_without_poisoning_cache(
    tmp_path: Path,
) -> None:
    class InvalidProvider(MockProvider):
        def fetch(self, asset: str, end: date, sessions: int) -> MarketData:
            sample = super().fetch(asset, end, sessions)
            invalid = replace(sample.bars[0], volume=-1)
            return replace(sample, bars=(invalid, *sample.bars[1:]))

    assert load_market("NIFTY", END, 20, 9, tmp_path, InvalidProvider()).synthetic
    assert not list(tmp_path.glob("*.json"))


def test_unexpected_provider_error_is_not_silently_replaced(tmp_path: Path) -> None:
    class BrokenProvider:
        def fetch(self, asset: str, end: date, sessions: int) -> MarketData:
            raise AssertionError("provider invariant")

    with pytest.raises(AssertionError, match="provider invariant"):
        load_market("NIFTY", END, 20, 9, tmp_path, BrokenProvider())


@pytest.mark.parametrize("cached", [False, True])
def test_stale_provider_history_is_not_used_or_cached(
    tmp_path: Path, cached: bool
) -> None:
    """Apply the requested end-date tolerance to both fresh and cached observations."""
    provider = StaleProvider()
    cache_file = tmp_path / market_data._cache_key("NIFTY", END, 20)
    if cached:
        stale = provider.fetch("NIFTY", END, 20)
        market_data._write_cache(cache_file, stale)

    result = load_market("NIFTY", END, 20, 9, tmp_path, None if cached else provider)

    assert result == synthetic_market("NIFTY", END, 20, seed=9)
    assert cache_file.exists() is cached


def test_yahoo_adapter_maps_adjusted_rows_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Frame:
        def __getitem__(self, columns: list[str]) -> "Frame":
            assert columns == ["Open", "High", "Low", "Close", "Volume"]
            return self

        def dropna(self) -> "Frame":
            return self

        def tail(self, sessions: int) -> "Frame":
            assert sessions == 2
            return self

        def itertuples(self) -> list[tuple[str, int, int, int, int, int]]:
            return [
                ("2025-12-30", 10, 12, 9, 11, 100),
                ("2025-12-31", 11, 12, 10, 12, 120),
            ]

    def download(ticker: str, **kwargs: object) -> Frame:
        assert ticker in {"^NSEI", "RELIANCE.NS"}
        assert kwargs["auto_adjust"] is True and kwargs["interval"] == "1d"
        return Frame()

    monkeypatch.setattr(
        market_data, "import_module", lambda _: SimpleNamespace(download=download)
    )
    monkeypatch.delenv("QUANT_ENABLE_ONLINE_DATA", raising=False)
    assert market_data.configured_provider() is None
    monkeypatch.setenv("QUANT_ENABLE_ONLINE_DATA", "1")
    provider = market_data.configured_provider()
    assert isinstance(provider, YahooProvider)
    market = provider.fetch("NIFTY", END, 2)
    assert (
        not market.synthetic and market.dates[-1] == END and market.bars[0].close == 11
    )
    ranged = provider.fetch_range("NIFTY", date(2025, 12, 30), date(2026, 1, 1))
    assert ranged == market
    assert provider.fetch("RELIANCE", END, 2).asset == "RELIANCE"
    with pytest.raises(ValueError, match="requested date range"):
        provider.fetch_range("NIFTY", date(2006, 1, 1), date(2026, 1, 1))


def test_invalid_market_shape_is_detected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="two"):
        load_market("NIFTY", END, 1, 5, tmp_path)
    with pytest.raises(ValueError, match="two"):
        synthetic_market("NIFTY", END, 1, 5)
    sample = synthetic_market("NIFTY", END, 2, 5)
    with pytest.raises(ValueError, match="at least two"):
        MarketData("NIFTY", (), (), "test", "none", True)
    with pytest.raises(ValueError, match="align"):
        MarketData("NIFTY", (), sample.bars, "test", "none", True)
    with pytest.raises(ValueError, match="chronological"):
        MarketData("NIFTY", sample.dates[::-1], sample.bars, "test", "none", True)
    with pytest.raises(ValueError, match="unique"):
        MarketData("NIFTY", (END, END), sample.bars, "test", "none", True)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("bars", None),
        ("bars", []),
        ("dates", ["2025-12-31", "2025-12-31"]),
        ("close", None),
        ("close", -1),
        ("close", float("inf")),
        ("volume", -1),
    ],
)
def test_snapshot_rejects_invalid_input(
    tmp_path: Path, field: str, value: object
) -> None:
    bar: dict[str, object] = {
        "open": 100,
        "high": 101,
        "low": 99,
        "close": 100,
        "volume": 10,
    }
    document: dict[str, object] = {
        "asset": "NIFTY",
        "dates": ["2025-12-30", "2025-12-31"],
        "bars": [bar, bar.copy()],
        "provider": "test",
        "adjustment": "none",
        "synthetic": True,
    }
    if field in bar:
        bar[field] = value
    else:
        document[field] = value
    path = tmp_path / "snapshot.json"
    path.write_text(dumps(document), encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid market snapshot"):
        market_data.read_market_snapshot(path)


def test_provider_bar_normalizes_only_rounding_noise() -> None:
    assert (
        market_data._provider_bar(
            (
                181.42510986328122,
                181.42510986328122,
                181.42510986328122,
                181.42510986328125,
                0,
            )
        ).high
        == 181.42510986328125
    )
    with pytest.raises(ValueError, match="Invalid provider OHLCV"):
        market_data._provider_bar((100, 101, 99, 120, 10))
