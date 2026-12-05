"""NSE market pulse widgets."""

from research_engine.mcp_client import NSEClient
from research_engine.services.dashboard import Widget, Widgets, list_widget, table


async def _breadth(client: NSEClient, day: str, mood: bool) -> Widget:
    item = await client.call(
        "get_market_mood" if mood else "get_market_breadth", date=day
    )
    data = item.data["stock_breadth"] if mood else item.data
    return Widget(
        rows=table([data]),
        as_of=item.data["date"],
        chart="mood" if mood else "breadth",
        note="Gauge shows the percentage of mainboard stocks that advanced."
        if mood
        else "",
    )


async def _indices(client: NSEClient, day: str) -> Widget:
    item = await client.call("get_index_snapshot", date=day, filter="")
    major = {
        "nifty 50",
        "nifty bank",
        "nifty it",
        "nifty next 50",
        "nifty 500",
        "india vix",
    }
    rows = [row for row in item.data["indices"] if row["indexName"].lower() in major]
    return Widget(
        rows=table(
            rows, {"indexName": "Index", "close": "Close", "pctChange": "Change %"}
        ),
        as_of=item.data["date"],
    )


def widgets(client: NSEClient, day: str) -> Widgets:
    """Construct independent market-wide widgets."""
    return {
        "breadth": _breadth(client, day, False),
        "mood": _breadth(client, day, True),
        "indices": _indices(client, day),
        "gainers": list_widget(
            client, "get_top_movers", "stocks", date=day, n=10, direction="gain"
        ),
        "losers": list_widget(
            client, "get_top_movers", "stocks", date=day, n=10, direction="loss"
        ),
        "turnover": list_widget(
            client, "get_top_by_volume", "stocks", date=day, n=10, sortBy="value"
        ),
    }
