"""Local routes for the four NSE dashboard views."""

import re
from datetime import date, datetime, time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from research_engine.context_data import IST
from research_engine.mcp_client import MCPFailure, NSEClient
from research_engine.nse_data import MAX_BULK_SYMBOLS
from research_engine.services import deep_dive, pulse, rotation, watchlist
from research_engine.services.dashboard import Widget, Widgets, list_widget

Page = Literal["pulse", "watchlist", "research", "rotation"]
_TRADING_WEEKDAYS = 5
_REGULAR_OPEN = time(9, 15)
_REGULAR_CLOSE = time(15, 30)


def symbols(value: str) -> list[str]:
    """Normalize and enforce NSE's bulk-quote cap."""
    supplied = [item for part in value.split(",") if (item := part.strip())]
    if any(not item.isascii() for item in supplied):
        raise HTTPException(422, f"Enter up to {MAX_BULK_SYMBOLS} NSE symbols")
    items = list(dict.fromkeys(item.upper() for item in supplied))
    if len(items) > MAX_BULK_SYMBOLS or any(
        not re.fullmatch(r"[A-Z0-9&-]{1,25}", item) for item in items
    ):
        raise HTTPException(422, f"Enter up to {MAX_BULK_SYMBOLS} NSE symbols")
    return items


def _dashboard_views(
    client: NSEClient,
    day: date,
    page: Page,
    widget: str,
    selected: list[str],
    months: int,
    left: str,
    right: str,
) -> Widgets | Widget:
    if page == "watchlist":
        if widget != "quotes":
            raise HTTPException(404, "Unknown dashboard widget")
        if not selected:
            return Widget(rows=[], as_of=str(day))
        return {"quotes": watchlist.quotes(client, selected)}
    if page == "research":
        if len(selected) != 1:
            raise HTTPException(422, "Select one NSE symbol")
        return deep_dive.widgets(client, selected[0], day, months)
    if page == "rotation":
        return rotation.widgets(client, day, left, right)
    return pulse.widgets(client, str(day))


async def _fetch_widget(views: Widgets, widget: str) -> Widget:
    call = views.pop(widget, None)
    for unused in views.values():
        unused.close()
    if call is None:
        raise HTTPException(404, "Unknown dashboard widget")
    try:
        return await call
    except (MCPFailure, KeyError, TypeError, ValueError) as error:
        raise HTTPException(
            502, f"NSE {widget} data is unavailable: {error}"
        ) from error


def _mount_dashboard_session(router: APIRouter, client: NSEClient) -> None:
    @router.get("/api/nse-dashboard/session")
    async def session() -> dict[str, str | bool | None]:
        now = datetime.now(IST)
        regular = (
            now.weekday() < _TRADING_WEEKDAYS
            and _REGULAR_OPEN <= now.time() < _REGULAR_CLOSE
        )
        try:
            feed = await client.call("cm_get_data_status")
            stamps = [
                item.get("lastCrawled")
                for item in feed.data["indices"].values()
                if item.get("lastCrawled")
            ]
            latest = max(stamps, default=None)
        except (MCPFailure, KeyError, TypeError):
            latest = None
        return {
            "timestamp": now.isoformat(),
            "scheduled_open": regular,
            "feed_as_of": latest,
        }


def _mount_dashboard_pages(router: APIRouter, client: NSEClient) -> None:
    @router.get("/nse-dashboard", include_in_schema=False)
    @router.get("/nse-dashboard/{page}", include_in_schema=False)
    def page_file(page: Page = "pulse") -> FileResponse:
        return FileResponse(
            Path(__file__).with_name("dashboard.html"), media_type="text/html"
        )

    _mount_dashboard_session(router, client)

    @router.get("/api/nse-dashboard/search")
    async def search(q: str = Query(min_length=1, max_length=32)) -> Widget:
        try:
            return await list_widget(client, "search_symbols", "results", query=q)
        except MCPFailure as error:
            raise HTTPException(502, str(error)) from error


def _mount_widgets(router: APIRouter, client: NSEClient) -> None:
    @router.get("/api/nse-dashboard/{page}/{widget}")
    async def widget_data(
        page: Page,
        widget: str,
        tickers: str = Query(default="", max_length=1300),
        months: int = 3,
        left: str = Query(default="NIFTY 50", max_length=40),
        right: str = Query(default="NIFTY BANK", max_length=40),
    ) -> Widget:
        day = datetime.now(IST).date()
        if months not in {1, 3, 6, 12, 36}:
            raise HTTPException(422, "Choose a supported history range")
        selected = symbols(tickers)
        views = _dashboard_views(
            client, day, page, widget, selected, months, left, right
        )
        if isinstance(views, Widget):
            return views
        return await _fetch_widget(views, widget)


def routes(database: Path) -> APIRouter:
    """Provide typed, independently retryable widgets."""
    router = APIRouter()
    client = NSEClient(database.with_name("nse-dashboard-cache.sqlite3"))
    _mount_dashboard_pages(router, client)
    _mount_widgets(router, client)
    return router
