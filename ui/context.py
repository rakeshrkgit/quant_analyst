"""Local FastAPI routes for the market context monitor."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date, datetime, timezone
from importlib import import_module
from logging import getLogger
from pathlib import Path
from sqlite3 import OperationalError
from threading import Event, Thread
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from research_engine.context_data import ContextStore
from research_engine.context_refresh import refresh_live_context
from research_engine.market_context import build_context
from research_engine.nse_data import Server, run_tool, tool_catalog
from research_engine.research_desk import DeskJournal

_REFRESH_INTERVAL_SECONDS = 6 * 60 * 60
_LOG = getLogger(__name__)


def _refresh_hosted_archive(database: Path, stop: Event) -> None:
    while not stop.is_set():
        try:
            refresh_live_context(ContextStore(database), datetime.now(timezone.utc))
        except (OSError, OperationalError, ValueError) as error:
            _LOG.warning("Hosted context refresh failed (%s)", type(error).__name__)
        stop.wait(_REFRESH_INTERVAL_SECONDS)


@asynccontextmanager
async def hosted_context(app: FastAPI) -> AsyncIterator[None]:
    """Populate the hosted archive without delaying web startup."""
    stop = Event()
    if app.state.refresh_context:
        Thread(
            target=_refresh_hosted_archive,
            args=(app.state.context_database, stop),
            name="market-context-refresh",
            daemon=True,
        ).start()
    try:
        yield
    finally:
        stop.set()


class ContextHypothesis(BaseModel):
    """A monitor observation to follow up through the desk journal."""

    session: date
    asset: str = Field(default="NIFTY", min_length=1, max_length=40)
    question: str = Field(min_length=1, max_length=2000)
    due: date


class NSEQuery(BaseModel):
    """Arguments for one explicitly selected NSE market-data tool."""

    arguments: dict[str, Any] = Field(max_length=20)


def _catalog(server: Server) -> tuple[dict[str, Any], ...]:
    try:
        return tool_catalog(server)
    except (OSError, ValueError) as error:
        raise HTTPException(
            502, "NSE tool catalog is temporarily unavailable"
        ) from error


def _query(server: Server, name: str, request: NSEQuery) -> dict[str, Any]:
    try:
        data = run_tool(server, name, request.arguments)
    except OSError as error:
        raise HTTPException(502, "NSE data is temporarily unavailable") from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {
        "source": server,
        "tool": name,
        "retrieved_at": datetime.now(timezone.utc),
        "result": data,
    }


def _explorer() -> FileResponse:
    return FileResponse(Path(__file__).with_name("nse.html"), media_type="text/html")


def _require_provider(disabled: bool) -> None:
    if disabled:
        raise HTTPException(503, "Live NSE providers are disabled in this deployment")


def _nse_routes(disabled: bool) -> APIRouter:
    router = APIRouter()

    router.add_api_route(
        "/market-context/nse",
        _explorer,
        methods=["GET"],
        include_in_schema=False,
        name="explorer",
    )

    @router.get("/api/nse/{server}/tools")
    def catalog(server: Server) -> tuple[dict[str, Any], ...]:
        _require_provider(disabled)
        return _catalog(server)

    @router.post("/api/nse/{server}/tools/{name}")
    def query(server: Server, name: str, request: NSEQuery) -> dict[str, Any]:
        _require_provider(disabled)
        return _query(server, name, request)

    return router


def context_routes(storage: Path, *, disable_providers: bool = False) -> APIRouter:
    """Create page, offline diagnostics and journal routes."""
    router = APIRouter()
    router.include_router(_nse_routes(disable_providers))
    _mount_context_pages(router)
    _mount_brief(router, storage, disable_providers)
    _mount_journal(router, storage)
    return router


def _mount_context_pages(router: APIRouter) -> None:
    @router.get("/market-context", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(
            Path(__file__).with_name("context.html"), media_type="text/html"
        )

    @router.get("/market-context/plotly.js", include_in_schema=False)
    def chart_script() -> Response:
        get_plotlyjs = import_module("plotly.offline").get_plotlyjs
        return Response(
            get_plotlyjs(),
            media_type="text/javascript",
            headers={"Cache-Control": "public, max-age=86400"},
        )


def _mount_brief(router: APIRouter, storage: Path, disable_providers: bool) -> None:
    @router.get("/api/market-context")
    def brief(
        as_of: datetime | None = None,
        expiry: date | None = None,
        synthetic: bool | None = None,
        include_options: bool = True,
    ) -> dict[str, Any]:
        if disable_providers and synthetic is False:
            raise HTTPException(
                403, "Real observations are unavailable in synthetic mode"
            )
        use_synthetic = disable_providers if synthetic is None else synthetic
        cutoff = as_of if as_of is not None else datetime.now(timezone.utc)
        try:
            inputs = ContextStore(storage).as_of(cutoff, synthetic=use_synthetic)
            return build_context(
                inputs,
                cutoff,
                expiry,
                synthetic=use_synthetic,
                include_options=include_options,
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error


def _mount_journal(router: APIRouter, storage: Path) -> None:
    @router.post("/api/market-context/hypotheses", status_code=201)
    def hypothesis(item: ContextHypothesis) -> dict[str, Any]:
        try:
            with DeskJournal(storage) as journal:
                return asdict(
                    journal.record(item.session, item.asset, item.question, item.due)
                )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
