"""Read completed-session market breadth from NSE's informational MCP API."""

import json
from collections.abc import Callable
from datetime import date, datetime, timezone
from functools import lru_cache
from time import monotonic
from typing import Any, Literal
from urllib.request import Request, urlopen

from research_engine.context_data import ExchangeBreadth

ENDPOINT = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
PROVIDER = "NSE Bhavcopy MCP"
Server = Literal["bhavcopy", "cash-market"]
ENDPOINTS: dict[Server, str] = {
    "bhavcopy": ENDPOINT,
    "cash-market": "https://mcp.nseindia.in/cmmkt/mcp",
}
MAX_BULK_SYMBOLS = 50
_MAX_RESPONSE_BYTES = 1_000_000
_MAX_SYMBOL_LENGTH = 100
_MAX_QUERY_TEXT = 250
_MAX_QUERY_INTEGER = 500

MARKET_TOOLS = {
    "bhavcopy": frozenset(
        """
        get_top_by_volume get_top_movers nse_lookup_symbol get_market_mood get_index_valuation
        get_market_breadth get_corporate_actions get_index_movers compare_indices get_ltp_by_date
        get_bulk_quote get_volume_analysis get_stock_history get_index_snapshot get_volatility
        get_price_performance search_symbols get_stock_vs_index compare_stocks get_index_history
        moving_average get_52_week_high_low get_index_performance
    """.split()
    ),
    "cash-market": frozenset(
        """
        cm_get_live_market_data cm_get_equity_stocks nse_get_losers cm_get_call_auction_stocks
        cm_get_bond_stocks cm_get_live_gainers nse_get_gainers cm_get_data_status cm_get_stock_quote
        cm_get_closing_bell cm_get_index_quote cm_get_open_bell cm_get_sme_stocks cm_get_market_wrap
        cm_get_live_losers cm_get_live_indices nse_get_market_movers cm_get_allstocks_status
    """.split()
    ),
}


def _post(
    message: dict[str, Any], headers: dict[str, str], endpoint: str = ENDPOINT
) -> dict[str, Any]:
    request = Request(
        endpoint, json.dumps({"jsonrpc": "2.0", **message}).encode(), headers
    )
    with urlopen(request, timeout=12) as response:
        session_id = response.headers.get("Mcp-Session-Id")
        if session_id:
            headers["Mcp-Session-Id"] = session_id
        if "id" not in message:
            return {}
        body = response.read(_MAX_RESPONSE_BYTES + 1)
        if len(body) > _MAX_RESPONSE_BYTES:
            raise ValueError("NSE MCP response exceeded one megabyte")
    reply = json.loads(body)
    if (
        not isinstance(reply, dict)
        or reply.get("id") != message["id"]
        or not isinstance(reply.get("result"), dict)
    ):
        raise ValueError("NSE MCP returned an invalid or failed response")
    result: dict[str, Any] = reply["result"]
    return result


def _rpc(
    method: str, params: dict[str, Any], server: Server = "bhavcopy"
) -> dict[str, Any]:
    post = _post if server == "bhavcopy" else _cash_post
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    initialized = post(
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "quant-analyst", "version": "0.1"},
            },
        },
        headers,
    )
    if initialized.get("protocolVersion") != "2025-03-26":
        raise ValueError("NSE MCP returned an unsupported protocol version")
    headers["MCP-Protocol-Version"] = "2025-03-26"
    post({"method": "notifications/initialized"}, headers)
    return post({"id": 2, "method": method, "params": params}, headers)


def _cash_post(message: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
    return _post(message, headers, ENDPOINTS["cash-market"])


def _call_breadth(session: date) -> dict[str, Any]:
    reply = _rpc(
        "tools/call",
        {"name": "get_market_breadth", "arguments": {"date": session.isoformat()}},
    )
    content = reply.get("content")
    if (
        reply.get("isError")
        or not isinstance(content, list)
        or len(content) != 1
        or not isinstance(content[0], dict)
        or not isinstance(content[0].get("text"), str)
    ):
        raise ValueError("NSE did not publish a breadth record for this session")
    result = json.loads(content[0]["text"])
    if not isinstance(result, dict):
        raise ValueError("NSE returned an invalid market breadth record")
    return result


@lru_cache(maxsize=4)
def _catalog(server: Server, window: int) -> tuple[dict[str, Any], ...]:
    reply = _rpc("tools/list", {}, server)
    items = reply.get("tools")
    if not isinstance(items, list) or reply.get("nextCursor"):
        raise ValueError("NSE returned an incomplete tool catalog")
    return tuple(
        item
        for item in items
        if isinstance(item, dict)
        and isinstance(item.get("name"), str)
        and item["name"] in MARKET_TOOLS[server]
        and isinstance(item.get("inputSchema"), dict)
    )


def tool_catalog(server: Server) -> tuple[dict[str, Any], ...]:
    """Return the current allowlisted schemas, refreshed every ten minutes."""
    return _catalog(server, int(monotonic() // 600))


def _valid_symbols(value: object) -> bool:
    return (
        isinstance(value, list)
        and len(value) <= MAX_BULK_SYMBOLS
        and all(
            isinstance(item, str) and len(item) <= _MAX_SYMBOL_LENGTH for item in value
        )
    )


def _valid_argument(kind: str | None, value: object) -> bool:
    if kind == "string":
        return isinstance(value, str) and len(value) <= _MAX_QUERY_TEXT
    if kind == "integer":
        return type(value) is int and 0 <= value <= _MAX_QUERY_INTEGER
    return kind == "array" and _valid_symbols(value)


def _check_arguments(
    name: str, schema: dict[str, Any], arguments: dict[str, Any]
) -> None:
    properties = schema.get("properties", {})
    required = set(schema.get("required", ()))
    if arguments.keys() - properties.keys() or required - arguments.keys():
        raise ValueError("Provide the fields listed for this tool")
    for key, value in arguments.items():
        kind = properties[key].get("type")
        if not _valid_argument(kind, value):
            raise ValueError(f"Invalid {kind} argument for {key}")
        # NSE documents the empty snapshot filter as selecting all indices.
        if (name, key, value) == ("get_index_snapshot", "filter", ""):
            continue
        if key in required and isinstance(value, str) and not value.strip():
            raise ValueError(f"Required string argument for {key} must not be blank")


def run_tool(server: Server, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Invoke a read-only NSE market data tool with bounded, schema-checked arguments."""
    if name not in MARKET_TOOLS[server]:
        raise ValueError("This NSE tool is unavailable in the dashboard")
    tool = next((item for item in tool_catalog(server) if item["name"] == name), None)
    if tool is None:
        raise ValueError("NSE does not currently list this tool")
    _check_arguments(name, tool["inputSchema"], arguments)
    reply = _rpc("tools/call", {"name": name, "arguments": arguments}, server)
    if reply.get("isError"):
        raise ValueError(
            "NSE rejected this query or has no data for the requested inputs"
        )
    return reply


def fetch_breadth(
    session: date,
    call: Callable[[date], dict[str, Any]] = _call_breadth,
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> ExchangeBreadth:
    """Fetch real completed-session counts and record when they became available locally."""
    data = call(session)
    if data.get("date") != session.isoformat():
        raise ValueError("NSE returned a different session; no breadth was archived")
    keys = ("advances", "declines", "unchanged", "total_stocks")
    if any(type(data.get(key)) is not int for key in keys):
        raise ValueError("NSE breadth response is missing integer counts")
    return ExchangeBreadth(
        kind="exchange_breadth",
        provider=PROVIDER,
        synthetic=False,
        session=session,
        observed_at=clock(),
        **{key: data[key] for key in keys},
    )
