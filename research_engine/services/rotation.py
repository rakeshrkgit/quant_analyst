"""Index return rankings, valuations and relative performance."""

from asyncio import gather
from datetime import date

from research_engine.mcp_client import NSEClient
from research_engine.services.dashboard import Row, Widget, Widgets, list_widget
from research_engine.services.deep_dive import relative

SECTORS = (
    "NIFTY BANK",
    "NIFTY IT",
    "NIFTY AUTO",
    "NIFTY PHARMA",
    "NIFTY FMCG",
    "NIFTY METAL",
)


async def _performance(client: NSEClient, end: date, name: str) -> Row:
    item = await client.call(
        "get_index_performance", ttl="analytical", indexName=name, date=str(end)
    )
    payload = item.data
    session = date.fromisoformat(payload["date"])
    previous = date(session.year - 1, 12, 31)
    base = await client.call(
        "get_index_performance", ttl="historical", indexName=name, date=str(previous)
    )
    return {
        "Index": payload["index"],
        **{
            key: payload["returns"].get(key, {}).get("return_pct")
            for key in ("1W", "1M", "1Y")
        },
        "YTD": 100 * (payload["close"] / base.data["close"] - 1),
        "Session": str(session),
    }


async def _valuation(client: NSEClient, end: date, name: str) -> Row:
    item = await client.call(
        "get_index_valuation",
        ttl="analytical",
        indexName=name,
        months=12,
        date=str(end),
    )
    data = item.data
    row: Row = {"Index": data["index"], "Session": data["date"]}
    for key, label in (("pe", "P/E"), ("pb", "P/B"), ("div_yield_pct", "Yield %")):
        metric = data.get(key) or {}
        row[label] = metric.get("current")
        row[f"{label} range"] = (
            f"{metric['min']} to {metric['max']}"
            if metric.get("min") is not None
            else None
        )
    return row


async def _sector_table(client: NSEClient, end: date, valuations: bool) -> Widget:
    fetch = _valuation if valuations else _performance
    names = ("NIFTY 50", *SECTORS)
    outcomes = await gather(
        *(fetch(client, end, name) for name in names), return_exceptions=True
    )
    rows = [row for row in outcomes if isinstance(row, dict)]
    if not valuations:
        rows.sort(
            key=lambda row: (
                float(str(row["1M"])) if row["1M"] is not None else float("-inf")
            ),
            reverse=True,
        )
    return Widget(
        rows=rows,
        as_of=max((str(row["Session"]) for row in rows), default=str(end)),
        failures=[
            f"{name}: {row}"
            for name, row in zip(names, outcomes, strict=True)
            if isinstance(row, BaseException)
        ],
        note="Trailing 12-month ranges."
        if valuations
        else "Ranked by one-month price return.",
    )


def widgets(client: NSEClient, end: date, left: str, right: str) -> Widgets:
    """Construct relative sector and index widgets without conflating index movers and constituents."""
    args = {"date": str(end), "period": "1D", "n": 10, "scope": "equity"}
    return {
        "performance": _sector_table(client, end, False),
        "valuation": _sector_table(client, end, True),
        "rising": list_widget(client, "get_index_movers", "gainers", **args),
        "falling": list_widget(client, "get_index_movers", "losers", **args),
        "compare": relative(client, left, end, 3, right, two_indices=True),
    }
