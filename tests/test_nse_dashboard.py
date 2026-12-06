import asyncio
import json
import os
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException

from research_engine.mcp_client import MCPFailure, NSEClient, Observation
from research_engine.nse_data import run_tool
from research_engine.services import deep_dive, pulse, rotation, watchlist
from ui.dashboard import symbols

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures/nse_dashboard_contract.json").read_text(
        encoding="utf-8"
    )
)


class RecordedClient(NSEClient):
    """Replay captured NSE payloads in offline transform tests."""

    async def call(
        self, tool: str, *, ttl: str = "live", **arguments: Any
    ) -> Observation:
        if tool == "get_volume_analysis":
            raise MCPFailure(tool, "Example outage")
        return Observation(FIXTURE[tool]["response"], "2026-11-29T00:00:00Z")


def test_recorded_pulse_and_partial_watchlist(tmp_path: Path) -> None:
    async def check() -> None:
        client = RecordedClient(tmp_path / "recorded.sqlite3")
        results = await asyncio.gather(*pulse.widgets(client, "2026-11-27").values())
        assert (
            results[0].rows[0]["advances"]
            == FIXTURE["get_market_breadth"]["response"]["advances"]
        )
        assert results[1].chart == "mood"
        quotes = await watchlist.quotes(client, ["RELIANCE", "TCS"])
        assert len(quotes.rows) == 2 and quotes.rows[0]["50 DMA"] == "Above"
        assert quotes.rows[0]["Volume spike"] is None and quotes.failures

    asyncio.run(check())


def test_major_indices_accepts_provider_empty_filter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshot = FIXTURE["get_index_snapshot"]
    monkeypatch.setattr(
        "research_engine.nse_data.tool_catalog", lambda server: [snapshot["contract"]]
    )

    def rpc(method: str, params: dict[str, Any], server: str) -> dict[str, Any]:
        assert params["arguments"] == {"date": "2026-11-27", "filter": ""}
        return {"content": [{"type": "text", "text": json.dumps(snapshot["response"])}]}

    monkeypatch.setattr("research_engine.nse_data._rpc", rpc)

    async def check() -> None:
        client = NSEClient(tmp_path / "indices.sqlite3")
        pending = pulse.widgets(client, "2026-11-27")
        for name, request in pending.items():
            if name != "indices":
                request.close()
        widget = await pending["indices"]
        assert widget.as_of == "2026-11-27"
        assert {row["Index"].casefold() for row in widget.rows} == {
            "nifty 50",
            "nifty next 50",
        }

    asyncio.run(check())


def test_watchlist_retains_delayed_quote_when_bulk_fails(tmp_path: Path) -> None:
    class CashOnly(RecordedClient):
        async def call(
            self, tool: str, *, ttl: str = "live", **arguments: Any
        ) -> Observation:
            if tool == "get_bulk_quote":
                raise MCPFailure(tool, "Bulk unavailable")
            return await super().call(tool, ttl=ttl, **arguments)

    result = asyncio.run(
        watchlist.quotes(CashOnly(tmp_path / "cache.sqlite3"), ["RELIANCE"])
    )
    assert (
        result.rows[0]["Quote ₹"]
        == FIXTURE["cm_get_stock_quote"]["response"]["stock"]["lastTradedPrice"]
    )
    assert "Bulk unavailable" in result.failures[0]


def test_cap_and_calendar() -> None:
    assert symbols("abc, ABC, nse") == ["ABC", "NSE"]
    with pytest.raises(HTTPException, match="50"):
        symbols(",".join(f"S{i}" for i in range(51)))
    assert deep_dive.months_before(date(2024, 3, 31), 1) == date(2024, 2, 29)


def test_cache_keeps_original_timestamp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def fetch(server: str, name: str, args: dict[str, Any]) -> dict[str, Any]:
        calls.append((server, name, args))
        return {
            "content": [{"type": "text", "text": json.dumps(FIXTURE[name]["response"])}]
        }

    monkeypatch.setattr("research_engine.mcp_client.run_tool", fetch)

    async def check() -> None:
        client = NSEClient(tmp_path / "cache.sqlite3")
        first = await client.call("get_market_breadth", date="2026-11-27")
        assert first == await client.call("get_market_breadth", date="2026-11-27")
        assert len(calls) == 1

    asyncio.run(check())


def test_payload_error_is_not_cached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    calls = 0
    upstream_message = "Symbol not found (provider-confidential-fixture)"

    def fetch(server: str, name: str, args: dict[str, Any]) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return {
            "content": [
                {"type": "text", "text": json.dumps({"error": upstream_message})}
            ],
            "isError": False,
        }

    monkeypatch.setattr("research_engine.mcp_client.run_tool", fetch)

    async def check() -> None:
        client = NSEClient(tmp_path / "cache.sqlite3")
        for _ in range(2):
            with pytest.raises(MCPFailure, match="Symbol not found"):
                await client.call("get_stock_history", symbol="MISSING")
        assert calls == 2

    with caplog.at_level("INFO", logger="uvicorn.error.nse_mcp"):
        asyncio.run(check())
    logs = [
        json.loads(record.message)
        for record in caplog.records
        if record.name == "uvicorn.error.nse_mcp"
    ]
    assert [entry["error"] for entry in logs] == ["ValueError", "ValueError"]
    assert upstream_message not in caplog.text


def test_history_follows_real_provider_cursor_and_deduplicates(tmp_path: Path) -> None:
    class HistoryClient(NSEClient):
        async def call(
            self, tool: str, *, ttl: str = "live", **arguments: Any
        ) -> Observation:
            sample = FIXTURE["get_stock_history"]["response"]
            rows = sample["data"]
            if arguments["endDate"] == "2026-10-29":
                return Observation(
                    {"data": rows[1:], "next_end_date": "2026-10-27"}, "example"
                )
            if arguments["endDate"] == "2026-10-27":
                return Observation(
                    {"data": rows[:2], "next_end_date": "2026-10-26"}, "example"
                )
            return Observation({"data": []}, "example")

    client = HistoryClient(tmp_path / "cache.sqlite3")
    assert (
        len(asyncio.run(deep_dive.history(client, "RELIANCE", date(2026, 10, 29), 1)))
        == 3
    )


def test_valuation_uses_reported_ranges(tmp_path: Path) -> None:
    client = RecordedClient(tmp_path / "cache.sqlite3")
    result = asyncio.run(rotation._valuation(client, date(2026, 11, 27), "NIFTY 50"))
    assert result["P/E"] == FIXTURE["get_index_valuation"]["response"]["pe"]["current"]


def test_sector_ranking_keeps_partial_data_and_session_baseline(tmp_path: Path) -> None:
    """Rank present one-month returns, retaining nulls and naming failed sectors."""

    class SectorClient(NSEClient):
        async def call(
            self, tool: str, *, ttl: str = "live", **arguments: Any
        ) -> Observation:
            assert tool == "get_index_performance"
            index = arguments["indexName"]
            monthly = {"NIFTY BANK": 3.0, "NIFTY IT": -2.0, "NIFTY 50": None}
            if index not in monthly:
                raise MCPFailure(tool, "unavailable fixture")
            if ttl == "historical":
                assert arguments["date"] == "2025-12-31"
                return Observation({"close": 100}, "fixture")
            assert arguments["date"] == "2027-01-01"
            return Observation(
                {
                    "date": "2026-12-31",
                    "index": index,
                    "close": 125,
                    "returns": {"1M": {"return_pct": monthly[index]}},
                },
                "fixture",
            )

    result = asyncio.run(
        rotation._sector_table(
            SectorClient(tmp_path / "cache.sqlite3"), date(2027, 1, 1), False
        )
    )
    assert [row["Index"] for row in result.rows] == [
        "NIFTY BANK",
        "NIFTY IT",
        "NIFTY 50",
    ]
    assert [row["YTD"] for row in result.rows] == [25.0, 25.0, 25.0]
    assert result.as_of == "2026-12-31"
    assert any(message.startswith("NIFTY AUTO:") for message in result.failures)


@pytest.mark.live
@pytest.mark.skipif(
    os.environ.get("NSE_LIVE_TESTS") != "1", reason="Live NSE smoke test is opt-in"
)
@pytest.mark.parametrize("tool", FIXTURE)
def test_live_tool_contract(tool: str) -> None:
    row = FIXTURE[tool]
    assert "content" in run_tool(row["server"], tool, row["arguments"])


@pytest.mark.parametrize(
    ("spikes", "note"),
    [
        (2, "Spike observations in provider window: 2."),
        ([], "Spike observations in provider window: 0."),
        (None, "Spike count unavailable."),
    ],
)
def test_volume_widget_renders_provider_spike_count(
    tmp_path: Path,
    spikes: int | list[object] | None,
    note: str,
) -> None:
    response = FIXTURE["get_volume_analysis"]["response"]

    class VolumeClient(RecordedClient):
        async def call(
            self, tool: str, *, ttl: str = "live", **arguments: Any
        ) -> Observation:
            assert tool == "get_volume_analysis"
            return Observation(
                {**response, "volume_spike_days": spikes}, "2026-11-29T00:00:00Z"
            )

    widget = asyncio.run(
        deep_dive.diagnostics(
            VolumeClient(tmp_path / "volume.sqlite3"),
            "TCS",
            "get_volume_analysis",
            days=30,
        )
    )
    assert widget.rows == response["recent_5_days"]
    assert " -37.64%" in widget.note
    assert note in widget.note
