"""NSE watchlist entries and cached diagnostics."""

from asyncio import gather
from collections.abc import Sequence

from research_engine.mcp_client import MCPFailure, NSEClient, Observation
from research_engine.services.dashboard import Row, Widget

_VOLUME_SPIKE_THRESHOLD_PERCENT = 100


def _enriched_row(row: Row, items: Sequence[Observation | BaseException]) -> Row:
    values = [item.data if isinstance(item, Observation) else None for item in items]
    range_, sma50, sma200, volume, quote = values
    cash = quote.get("stock", {}) if quote else {}
    close = cash.get("lastTradedPrice", row.get("close"))
    high, low = (
        (range_.get("52w_high"), range_.get("52w_low")) if range_ else (None, None)
    )
    return {
        **row,
        "Quote ₹": close,
        "Quote change %": cash.get("perChange", row.get("pct_change")),
        "Quote time (IST)": cash.get("latestTimestamp"),
        "From 52W high %": _distance(close, high),
        "From 52W low %": _distance(close, low),
        "52W position %": _range_position(close, high, low),
        "50 DMA": _above(close, sma50),
        "200 DMA": _above(close, sma200),
        "Volume spike": volume["last_vs_avg_pct"] >= _VOLUME_SPIKE_THRESHOLD_PERCENT
        if volume
        else None,
    }


async def _enrich(client: NSEClient, row: Row) -> tuple[Row, list[str]]:
    symbol = str(row["symbol"])
    items = await gather(
        client.call("get_52_week_high_low", ttl="historical", symbol=symbol),
        client.call("moving_average", ttl="historical", symbol=symbol, days=50),
        client.call("moving_average", ttl="historical", symbol=symbol, days=200),
        client.call("get_volume_analysis", ttl="historical", symbol=symbol, days=30),
        client.call("cm_get_stock_quote", symbol=symbol),
        return_exceptions=True,
    )
    errors = [
        f"{symbol}: {item.tool}: {item}"
        for item in items
        if isinstance(item, MCPFailure)
    ]
    return _enriched_row(row, items), errors


def _range_position(
    close: float | None, high: float | None, low: float | None
) -> float | None:
    if close is None or high is None or low is None or high <= low:
        return None
    return max(0, min(100, 100 * (close - low) / (high - low)))


def _distance(close: float | None, limit: float | None) -> float | None:
    return 100 * (close / limit - 1) if close is not None and limit else None


def _above(close: object, average: object) -> str | None:
    if not isinstance(close, (int, float)) or not isinstance(average, (int, float)):
        return None
    return "Above" if close > average else "Below" if close < average else "At"


def _quote_rows(result: Observation | None, symbols: list[str]) -> list[Row]:
    lookup = {row["symbol"]: row for row in result.data["quotes"]} if result else {}
    return [
        {
            "symbol": symbol,
            **{
                key: lookup.get(symbol, {}).get(key)
                for key in ("close", "pct_change", "volume", "date")
            },
        }
        for symbol in symbols
    ]


async def quotes(client: NSEClient, symbols: list[str]) -> Widget:
    """Join completed Bhavcopy quotes to independent per-symbol diagnostics."""
    try:
        result = await client.call("get_bulk_quote", symbols=symbols)
        errors: list[str] = []
    except MCPFailure as error:
        result = None
        errors = [f"Completed-session quotes: {error}"]
    rows = _quote_rows(result, symbols)
    enriched = await gather(*(_enrich(client, row) for row in rows))
    return Widget(
        rows=[row for row, _ in enriched],
        as_of=result.retrieved_at if result else "Unavailable",
        note="Cash-market quotes can be delayed. Bhavcopy columns show completed sessions. "
        "Volume spike means at least 2× its 30-session average.",
        failures=errors + [message for _, failures in enriched for message in failures],
    )
