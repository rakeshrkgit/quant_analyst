import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from research_engine.context_data import ContextStore, parse_import
from research_engine.market_context import build_context
from scripts import market_context

SESSION = date(2026, 11, 26)


def test_nifty_trend_uses_completed_closes() -> None:
    closes = {
        str(SESSION - timedelta(days=20 - offset)): 100 + offset for offset in range(21)
    }
    closes[str(SESSION)] = 114
    prices = {
        "kind": "prices",
        "provider": "fixture",
        "session": str(SESSION),
        "observed_at": "2026-11-26T11:00:00Z",
        "synthetic": False,
        "symbol": "NIFTY",
        "adjustment": "Adjusted",
        "closes": closes,
    }
    report = build_context(
        parse_import([prices, _options("2026-11-26T11:00:00Z")]),
        datetime(2026, 11, 26, 12, tzinfo=timezone.utc),
        include_options=False,
    )
    assert "options" not in report and "requested_expiry" not in report
    assert [item["kind"] for item in report["inputs"]] == ["prices"]
    data = report["nifty"]["data"]
    assert data["five_session_return"] == pytest.approx(114 / 115 - 1)
    assert data["twenty_session_return"] == pytest.approx(0.14)
    assert data["drawdown_from_20_session_high"] == pytest.approx(114 / 119 - 1)


def test_basket_keeps_latest_covered_session_when_stock_closes_lag() -> None:
    prior = str(SESSION - timedelta(days=1))
    earlier = str(SESSION - timedelta(days=2))
    prices = {
        "kind": "prices",
        "provider": "fixture",
        "synthetic": False,
        "adjustment": "Adjusted",
        "observed_at": "2026-11-26T11:00:00Z",
    }
    observations = parse_import(
        [
            {
                **prices,
                "symbol": "NIFTY",
                "session": str(SESSION),
                "closes": {earlier: 100, prior: 101, str(SESSION): 102},
            },
            {
                **prices,
                "symbol": "TCS.NS",
                "session": prior,
                "closes": {earlier: 50, prior: 55},
            },
        ]
    )
    brief = build_context(observations, datetime(2026, 11, 26, 12, tzinfo=timezone.utc))
    assert brief["breadth"]["source"]["session"] == prior
    assert brief["breadth"]["status"] == "insufficient history"
    assert brief["breadth"]["data"]["covered"] == 1
    assert brief["breadth"]["data"]["up"] == 1
    assert not brief["alerts"]


def test_exchange_advance_share_uses_latest_visible_revision() -> None:
    record = {
        "kind": "exchange_breadth",
        "provider": "fixture",
        "session": str(SESSION),
        "synthetic": False,
        "unchanged": 10,
        "total_stocks": 100,
    }
    observations = parse_import(
        [
            {
                **record,
                "observed_at": "2026-11-26T11:00:00Z",
                "advances": 40,
                "declines": 50,
            },
            {
                **record,
                "observed_at": "2026-11-26T10:00:00Z",
                "advances": 20,
                "declines": 70,
            },
            {
                **record,
                "observed_at": "2026-11-26T13:00:00Z",
                "advances": 70,
                "declines": 20,
            },
        ]
    )
    data = build_context(observations, datetime(2026, 11, 26, 12, tzinfo=timezone.utc))[
        "exchange_breadth"
    ]["data"]
    assert data["advance_share"] == pytest.approx(0.4)
    assert data["history"] == [{"session": str(SESSION), "advance_share": 0.4}]


def _options(
    observed: str, expiry: str = "2026-12-01", call_oi: int = 100
) -> dict[str, object]:
    return {
        "kind": "options",
        "provider": "fixture",
        "session": "2026-11-26",
        "observed_at": observed,
        "synthetic": False,
        "expiry": expiry,
        "spot": 100,
        "strikes": [
            {
                "strike": 95,
                "call_oi": call_oi,
                "put_oi": 80,
                "call_iv": 18,
                "put_iv": 20,
            },
            {
                "strike": 100,
                "call_oi": call_oi,
                "put_oi": 120,
                "call_iv": 19,
                "put_iv": 22,
            },
            {
                "strike": 105,
                "call_oi": call_oi,
                "put_oi": 100,
                "call_iv": 20,
                "put_iv": 24,
            },
        ],
    }


def test_as_of_excludes_future_revisions_and_keeps_expiries_separate(
    tmp_path: Path,
) -> None:
    cutoff = datetime(2026, 11, 26, 12, tzinfo=timezone.utc)
    data = parse_import(
        [
            _options("2026-11-26T11:00:00Z"),
            _options("2026-11-26T13:00:00Z", call_oi=0),
            _options("2026-11-26T11:00:00Z", expiry="2026-12-08", call_oi=0),
        ]
    )
    store = ContextStore(tmp_path / "context.sqlite3")
    assert store.insert(data) == 3
    assert store.insert(data) == 0
    report = build_context(store.as_of(cutoff), cutoff, date(2026, 12, 1))
    selected = report["options"]["data"]
    assert selected["pcr"] == pytest.approx(1)
    assert selected["max_pain"] == [100]
    assert selected["skew_pp"] == pytest.approx(3)
    assert report["flows"]["status"] == "missing"
    other = build_context(store.as_of(cutoff), cutoff, date(2026, 12, 8))
    assert other["options"]["data"]["pcr"] is None


def test_import_requires_timezone_and_observation_after_session() -> None:
    with pytest.raises(ValueError, match="timezone"):
        parse_import([_options("2026-11-26T11:00:00")])
    with pytest.raises(ValueError, match="session"):
        parse_import([_options("2026-11-25T11:00:00Z")])


def test_fixture_analytics_and_offline_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "archive.sqlite3"
    prefix = ["market_context", "--database", str(database)]
    cutoff = "2026-11-28T14:00:00Z"
    source = Path(__file__).resolve().parents[1] / "examples" / "market_context.json"
    monkeypatch.setattr("sys.argv", [*prefix, "import", str(source)])
    market_context.main()
    output = tmp_path / "synthetic"
    monkeypatch.setattr(
        "sys.argv",
        [*prefix, "brief", "--as-of", cutoff, "--synthetic", "--output", str(output)],
    )
    market_context.main()
    exported = output / "context.json"
    result = json.loads(exported.read_text(encoding="utf-8"))
    assert "SYNTHETIC DATA" in (output / "brief.md").read_text(encoding="utf-8")
    options = result["options"]["data"]
    assert options["pcr"] == pytest.approx(216 / 207)
    assert options["pcr_5"] == pytest.approx(216 / 207 - 351 / 327)
    assert options["skew_pp"] == 6 and options["term"][1]["skew_pp"] == 7
    assert options["strikes"][0]["call_oi_change"] == -44
    assert options["strikes"][0]["call_position"] == "price up / short covering proxy"
    assert result["flows"]["data"][0]["data"]["fii_5"] == -70
    assert result["flows"]["data"][0]["data"]["fii_streak"] == -7
    assert result["breadth"]["data"]["covered"] == 4
    assert result["rotation"]["data"]["sectors"][0]["five_sessions"] == pytest.approx(
        10 / 102 - 5 / 101
    )
    assert len(result["alerts"]) == 4
    replay = tmp_path / "replay"
    monkeypatch.setattr(
        "sys.argv", ["market_context", "replay", str(exported), "--output", str(replay)]
    )
    market_context.main()
    assert (replay / "context.json").read_bytes() == exported.read_bytes()
    store = ContextStore(database)
    assert store.as_of(datetime.fromisoformat(cutoff)) == []


def test_changed_strike_scope_prevents_oi_and_pcr_comparisons() -> None:
    day = _options("2026-11-26T11:00:00Z")
    previous = dict(
        day,
        session="2026-11-25",
        observed_at="2026-11-25T11:00:00Z",
        strikes=[{"strike": 100, "call_oi": 100, "put_oi": 100}],
    )
    cutoff = datetime.fromisoformat("2026-12-05T12:00:00Z")
    report = build_context(parse_import([previous, day]), cutoff, date(2026, 12, 1))
    assert report["options"]["status"] == "stale"
    assert report["options"]["data"]["pcr_1"] is None
    assert report["options"]["data"]["strikes"][1]["call_oi_change"] is None


def test_nifty100_requires_effective_membership_and_discloses_incomplete_coverage() -> (
    None
):
    members = {f"S{i}": 0.01 if i < 90 else None for i in range(100)}
    item = {
        "kind": "breadth",
        "provider": "fixture",
        "session": "2026-11-26",
        "observed_at": "2026-11-26T11:00:00Z",
        "synthetic": False,
        "universe": "NIFTY 100",
        "effective": "2026-11-26",
        "members": members,
    }
    cutoff = datetime.fromisoformat("2026-11-26T12:00:00Z")
    result = build_context(parse_import([item]), cutoff)["breadth"]
    assert result["status"] == "insufficient history"
    assert result["data"]["covered"] == 90 and result["data"]["ratio"] is None
    with pytest.raises(ValueError, match="effective"):
        parse_import([dict(item, effective="2026-11-27")])
    with pytest.raises(ValueError, match="100 member"):
        parse_import([dict(item, members={"A": 0.01})])
