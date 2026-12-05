import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from research_engine import nse_data
from research_engine.context_data import ContextStore
from research_engine.market_context import build_context
from research_engine.nse_data import fetch_breadth


def test_nse_breadth_requires_exact_session_and_reconciles_counts() -> None:
    session = date(2026, 11, 27)
    cutoff = datetime(2026, 11, 28, 14, tzinfo=timezone.utc)
    payload = {
        "date": str(session),
        "advances": 2,
        "declines": 1,
        "unchanged": 1,
        "total_stocks": 4,
    }

    def call(day: date) -> dict[str, Any]:
        assert day == session
        return payload

    assert fetch_breadth(session, call, lambda: cutoff).observed_at == cutoff
    payload["date"] = "2026-11-26"
    with pytest.raises(ValueError, match="different session"):
        fetch_breadth(session, call, lambda: cutoff)
    payload.update(date=str(session), total_stocks=5)
    with pytest.raises(ValueError, match="reconcile"):
        fetch_breadth(session, call, lambda: cutoff)


def test_official_mcp_call_reaches_brief_with_cutoff(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = date(2026, 11, 27)
    observed = datetime(2026, 11, 28, 14, tzinfo=timezone.utc)
    methods: list[str] = []

    def post(message: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        method = message["method"]
        methods.append(method)
        if method == "initialize":
            return {"protocolVersion": "2025-03-26"}
        if method == "notifications/initialized":
            return {}
        assert headers["MCP-Protocol-Version"] == "2025-03-26"
        assert message["params"] == {
            "name": "get_market_breadth",
            "arguments": {"date": str(session)},
        }
        data = {
            "date": str(session),
            "advances": 4,
            "declines": 0,
            "unchanged": 0,
            "total_stocks": 4,
        }
        return {"content": [{"type": "text", "text": json.dumps(data)}]}

    monkeypatch.setattr(nse_data, "_post", post)
    store = ContextStore(tmp_path / "research.sqlite3")
    store.insert([fetch_breadth(session, clock=lambda: observed)])
    report = build_context(store.as_of(observed), observed)
    assert methods == ["initialize", "notifications/initialized", "tools/call"]
    assert report["exchange_breadth"]["data"]["ratio"] is None
    assert report["breadth"]["status"] == "missing"
    before = observed - timedelta(seconds=1)
    assert (
        build_context(store.as_of(before), before)["exchange_breadth"]["status"]
        == "missing"
    )


def test_explorer_runs_only_documented_allowlisted_market_tools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, dict[str, Any], str]] = []

    def rpc(
        method: str, params: dict[str, Any], server: nse_data.Server
    ) -> dict[str, Any]:
        calls.append((method, params, server))
        return {"content": []}

    def catalog(server: nse_data.Server) -> tuple[dict[str, Any], ...]:
        assert server == "cash-market"
        return (
            {
                "name": "cm_get_stock_quote",
                "inputSchema": {
                    "properties": {"symbol": {"type": "string"}},
                    "required": ["symbol"],
                },
            },
        )

    monkeypatch.setattr(nse_data, "tool_catalog", catalog)
    monkeypatch.setattr(nse_data, "_rpc", rpc)
    with pytest.raises(ValueError, match="unavailable"):
        nse_data.run_tool("bhavcopy", "force_gc", {})
    with pytest.raises(ValueError, match="fields"):
        nse_data.run_tool("cash-market", "cm_get_stock_quote", {"other": "RELIANCE"})
    with pytest.raises(ValueError, match="Invalid string"):
        nse_data.run_tool("cash-market", "cm_get_stock_quote", {"symbol": ["RELIANCE"]})
    assert calls == []
    assert nse_data.run_tool(
        "cash-market", "cm_get_stock_quote", {"symbol": "RELIANCE"}
    ) == {"content": []}
    assert calls == [
        (
            "tools/call",
            {"name": "cm_get_stock_quote", "arguments": {"symbol": "RELIANCE"}},
            "cash-market",
        )
    ]
