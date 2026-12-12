"""Cursor-based NSE history and stock research widgets."""

from asyncio import gather
from calendar import monthrange
from datetime import date, timedelta
from statistics import fmean
from typing import Any

from research_engine.mcp_client import MCPFailure, NSEClient, Observation
from research_engine.services.dashboard import (
    Cell,
    Row,
    Widget,
    Widgets,
    list_widget,
    table,
)

_MIN_ALPHA_CLOSES = 3


def months_before(day: date, months: int) -> date:
    """Subtract calendar months, clamping at month end."""
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def _store_chunk(
    records: dict[str, dict[str, Any]],
    chunk: list[dict[str, Any]],
    start: date,
    end: date,
) -> None:
    for row in chunk:
        day = str(row["date"])
        if str(start) <= day <= str(end):
            records.setdefault(day, row)


def _history_cursor(
    payload: dict[str, Any], cursor: date, start: date, tool: str
) -> date | None:
    chunk = payload["data"]
    if not chunk or min(row["date"] for row in chunk) <= str(start):
        return None
    earliest = date.fromisoformat(min(row["date"] for row in chunk))
    next_date = str(payload.get("next_end_date") or earliest - timedelta(days=1))
    following = min(date.fromisoformat(next_date), earliest - timedelta(days=1))
    if following >= cursor:
        raise MCPFailure(tool, "The history cursor did not advance")
    if following < start - timedelta(days=7):
        return None
    return following


_SUMMARY_MAX_MONTHS = 24
_HISTORY_PAGE_MONTHS = 3
_HISTORY_COLUMNS = {
    key: key for key in ("date", "open", "high", "low", "close", "volume")
}


async def history(
    client: NSEClient, symbol: str, end: date, months: int, *, index: bool = False
) -> list[Row]:
    """Follow the provider cursor with bounded, non-overlapping history requests."""
    tool = "get_index_history" if index else "get_stock_history"
    key = "indexName" if index else "symbol"
    start = months_before(end, months)
    cursor = end
    records: dict[str, dict[str, Any]] = {}
    for _ in range((months + _HISTORY_PAGE_MONTHS - 1) // _HISTORY_PAGE_MONTHS + 2):
        reply = await client.call(
            tool,
            ttl="historical" if cursor == end else "completed",
            months=min(_HISTORY_PAGE_MONTHS, months),
            endDate=str(cursor),
            **{key: symbol},
        )
        payload = reply.data
        chunk = payload["data"]
        _store_chunk(records, chunk, start, end)
        following = _history_cursor(payload, cursor, start, tool)
        if following is None:
            break
        cursor = following
    else:
        raise MCPFailure(tool, "NSE history did not reach the selected range")
    return table((records[d] for d in sorted(records)), _HISTORY_COLUMNS)


def series(rows: list[Row], name: str) -> list[Row]:
    """Rebase closes to 100 at the first aligned observation."""
    if not rows:
        return []
    base = float(str(rows[0]["close"]))
    return (
        [
            {
                "date": row["date"],
                "Series": name,
                "Value": float(str(row["close"])) / base * 100,
            }
            for row in rows
        ]
        if base
        else []
    )


async def candles(client: NSEClient, symbol: str, end: date, months: int) -> Widget:
    """Return a chronological raw NSE candlestick series."""
    rows = await history(client, symbol, end, months)
    for period in (20, 50, 200):
        closes = [float(str(row["close"])) for row in rows]
        for index, row in enumerate(rows):
            row[f"SMA {period}"] = (
                sum(closes[index + 1 - period : index + 1]) / period
                if index + 1 >= period
                else None
            )
    return Widget(
        rows=rows,
        as_of=str(rows[-1]["date"]) if rows else str(end),
        chart="candles",
        note="NSE as-published prices. Corporate actions can cause discontinuities.",
    )


def _align_series(
    left: list[Row], right: list[Row], symbol: str, index: str
) -> tuple[list[Row], list[Row], set[Cell]]:
    common = {row["date"] for row in left} & {row["date"] for row in right}
    stock = series([row for row in left if row["date"] in common], symbol)
    benchmark = series([row for row in right if row["date"] in common], index)
    return stock, benchmark, common


async def _relative_summary(
    client: NSEClient,
    symbol: str,
    index: str,
    end: date,
    months: int,
    two_indices: bool,
) -> Observation:
    max_months = min(months, _SUMMARY_MAX_MONTHS)
    if two_indices:
        return await client.call(
            "compare_indices",
            ttl="analytical",
            indexNames=[symbol, index],
            months=max_months,
            date=str(end),
        )
    return await client.call(
        "get_stock_vs_index",
        ttl="analytical",
        symbol=symbol,
        indexName=index,
        months=max_months,
        date=str(end),
    )


def _relative_note(
    stock: list[Row], benchmark: list[Row], summary: Observation, two_indices: bool
) -> str:
    detail = summary.data.get("outperformance_pct_points")
    note = "Aligned NSE closing prices rebased to 100."
    if detail is not None:
        note += f" NSE reported relative outperformance: {detail:+g} percentage points over its comparison window."
    if not two_indices and (alpha := daily_alpha(stock, benchmark)) is not None:
        note += (
            f" Raw-price daily regression alpha: {alpha:+.3f}% (zero risk-free rate)."
        )
    return note


async def relative(
    client: NSEClient,
    symbol: str,
    end: date,
    months: int,
    index: str = "NIFTY 50",
    *,
    two_indices: bool = False,
) -> Widget:
    """Align two series on common dates and normalize to a shared starting point."""
    left, right, summary = await gather(
        history(client, symbol, end, months, index=two_indices),
        history(client, index, end, months, index=True),
        _relative_summary(client, symbol, index, end, months, two_indices),
    )
    stock, benchmark, common = _align_series(left, right, symbol, index)
    return Widget(
        rows=stock + benchmark,
        as_of=str(max(common, key=str)) if common else summary.retrieved_at,
        chart="lines",
        note=_relative_note(stock, benchmark, summary, two_indices),
    )


def _simple_returns(rows: list[Row]) -> list[float] | None:
    prices = [float(str(row["Value"])) for row in rows]
    if any(value <= 0 for value in prices):
        return None
    return [b / a - 1 for a, b in zip(prices, prices[1:])]


def daily_alpha(stock: list[Row], index: list[Row]) -> float | None:
    """Return the percentage intercept of aligned daily simple returns."""
    if len(stock) != len(index) or len(stock) < _MIN_ALPHA_CLOSES:
        return None
    left, right = _simple_returns(stock), _simple_returns(index)
    if left is None or right is None:
        return None
    mean_x, mean_y = fmean(right), fmean(left)
    variance = sum((x - mean_x) ** 2 for x in right)
    if variance == 0:
        return None
    beta = (
        sum((x - mean_x) * (y - mean_y) for x, y in zip(right, left, strict=True))
        / variance
    )
    return 100 * (mean_y - beta * mean_x)


async def diagnostics(
    client: NSEClient, symbol: str, tool: str, **params: Any
) -> Widget:
    """Normalize a scalar or scalar-dictionary stock diagnostic."""
    item = await client.call(tool, ttl="historical", symbol=symbol, **params)
    if tool == "get_volume_analysis":
        spikes = item.data.get("volume_spike_days")
        if isinstance(spikes, list):
            spikes = len(spikes)
        spike_note = (
            f"Spike observations in provider window: {spikes}."
            if type(spikes) is int and spikes >= 0
            else "Spike count unavailable."
        )
        return Widget(
            rows=table(item.data.get("recent_5_days", [])),
            as_of=item.retrieved_at,
            note=f"Latest volume vs 30-session average: {item.data['last_vs_avg_pct']:+g}%. "
            + spike_note,
        )
    values = (
        table([item.data]) if isinstance(item.data, dict) else [{"Value": item.data}]
    )
    return Widget(
        rows=values,
        as_of=item.retrieved_at,
        chart="range" if tool == "get_52_week_high_low" else None,
    )


def widgets(client: NSEClient, symbol: str, end: date, months: int) -> Widgets:
    """Build the independent stock research panels."""
    return {
        "history": candles(client, symbol, end, months),
        "volume": diagnostics(client, symbol, "get_volume_analysis", days=30),
        "average": diagnostics(client, symbol, "moving_average", days=50),
        "range": diagnostics(client, symbol, "get_52_week_high_low"),
        "actions": list_widget(
            client,
            "get_corporate_actions",
            "actions",
            ttl="historical",
            symbol=symbol,
            fromDate=str(months_before(end, months)),
            toDate=str(end),
        ),
        "relative": relative(client, symbol, end, months),
    }
