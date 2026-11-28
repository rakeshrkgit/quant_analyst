"""Local FastAPI routes for the market context monitor."""

from dataclasses import asdict
from datetime import date, datetime, timezone
from importlib import import_module
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from research_engine.context_data import ContextStore
from research_engine.market_context import build_context
from research_engine.research_desk import DeskJournal


class ContextHypothesis(BaseModel):
    """A monitor observation to follow up through the desk journal."""

    session: date
    asset: str = Field(default="NIFTY", min_length=1, max_length=40)
    question: str = Field(min_length=1, max_length=2000)
    due: date


def context_routes(storage: Path) -> APIRouter:
    """Create page, offline diagnostics and journal routes."""
    router = APIRouter()

    @router.get("/market-context", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(Path(__file__).with_name("context.html"), media_type="text/html")

    @router.get("/market-context/plotly.js", include_in_schema=False)
    def chart_script() -> Response:
        get_plotlyjs = import_module("plotly.offline").get_plotlyjs
        return Response(get_plotlyjs(), media_type="text/javascript",
                        headers={"Cache-Control": "public, max-age=86400"})

    @router.get("/api/market-context")
    def brief(as_of: datetime | None = None, expiry: date | None = None,
              synthetic: bool = False) -> dict[str, Any]:
        cutoff = as_of if as_of is not None else datetime.now(timezone.utc)
        try:
            inputs = ContextStore(storage).as_of(cutoff, synthetic=synthetic)
            return build_context(inputs, cutoff, expiry, synthetic=synthetic)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @router.post("/api/market-context/hypotheses", status_code=201)
    def hypothesis(item: ContextHypothesis) -> dict[str, Any]:
        try:
            with DeskJournal(storage) as journal:
                return asdict(journal.record(item.session, item.asset, item.question, item.due))
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    return router
