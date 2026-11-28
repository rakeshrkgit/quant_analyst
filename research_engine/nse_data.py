"""Read completed-session market breadth from NSE's informational MCP API."""

import json
from collections.abc import Callable
from datetime import date, datetime, timezone
from typing import Any
from urllib.request import Request, urlopen

from research_engine.context_data import ExchangeBreadth

ENDPOINT = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
PROVIDER = "NSE Bhavcopy MCP"


def _post(message: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
    request = Request(ENDPOINT, json.dumps({"jsonrpc": "2.0", **message}).encode(), headers)
    with urlopen(request, timeout=12) as response:
        session_id = response.headers.get("Mcp-Session-Id")
        if session_id:
            headers["Mcp-Session-Id"] = session_id
        if "id" not in message:
            return {}
        body = response.read(1_000_001)
        if len(body) > 1_000_000:
            raise ValueError("NSE MCP response exceeded one megabyte")
    reply = json.loads(body)
    if not isinstance(reply, dict) or reply.get("id") != message["id"] or not isinstance(reply.get("result"), dict):
        raise ValueError("NSE MCP returned an invalid or failed response")
    result: dict[str, Any] = reply["result"]
    return result


def _call_breadth(session: date) -> dict[str, Any]:
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    initialized = _post({"id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "quant-analyst", "version": "0.1"},
    }}, headers)
    if initialized.get("protocolVersion") != "2025-03-26":
        raise ValueError("NSE MCP returned an unsupported protocol version")
    headers["MCP-Protocol-Version"] = "2025-03-26"
    _post({"method": "notifications/initialized"}, headers)
    reply = _post({"id": 2, "method": "tools/call", "params": {
        "name": "get_market_breadth", "arguments": {"date": session.isoformat()},
    }}, headers)
    content = reply.get("content")
    if (reply.get("isError") or not isinstance(content, list) or len(content) != 1
            or not isinstance(content[0], dict) or not isinstance(content[0].get("text"), str)):
        raise ValueError("NSE did not publish a breadth record for this session")
    result = json.loads(content[0]["text"])
    if not isinstance(result, dict):
        raise ValueError("NSE returned an invalid market breadth record")
    return result


def fetch_breadth(
    session: date, call: Callable[[date], dict[str, Any]] = _call_breadth,
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> ExchangeBreadth:
    """Fetch real completed-session counts and record when they became available locally."""
    data = call(session)
    if data.get("date") != session.isoformat():
        raise ValueError("NSE returned a different session; no breadth was archived")
    keys = ("advances", "declines", "unchanged", "total_stocks")
    if any(type(data.get(key)) is not int for key in keys):
        raise ValueError("NSE breadth response is missing integer counts")
    return ExchangeBreadth(kind="exchange_breadth", provider=PROVIDER, synthetic=False, session=session,
                           observed_at=clock(), **{key: data[key] for key in keys})
