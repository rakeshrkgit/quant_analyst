"""Serve the local research UI and exclusively expose completed report artifacts."""

from hashlib import sha256
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from research_engine.service import (
    DEFAULT_CACHE,
    DEFAULT_OUTPUT,
    DEFAULT_STORAGE,
    research_and_export,
    research_storage,
)
from ui.context import context_routes

ReportFormat = Literal["md", "html", "pdf"]
_MEDIA: dict[ReportFormat, str] = {"md": "text/markdown", "html": "text/html", "pdf": "application/pdf"}


class IdeaRequest(BaseModel):
    """A supported research idea and reproducible evaluation seed."""

    idea: str = Field(min_length=1, max_length=2000)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)


class RunSummary(BaseModel):
    """Evidence status and the authorized report URLs for one run."""

    run_id: int
    provider: str
    synthetic: bool
    grade: str
    benchmark: str
    overfit_score: int
    trade_count: int
    downloads: dict[ReportFormat, str]


def create_app(
    output: Path = DEFAULT_OUTPUT, cache: Path = DEFAULT_CACHE, *, offline: bool = False,
    storage: Path | None = None,
) -> FastAPI:
    """Build an app with an isolated output location when used in tests."""
    app = FastAPI(title="AI Quant Research Analyst", version="0.1.0")
    database = (storage or research_storage()).resolve()
    if output == DEFAULT_OUTPUT and database != DEFAULT_STORAGE.resolve():
        output = output / "web-runs" / sha256(str(database).encode()).hexdigest()
    app.include_router(context_routes(database))

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(Path(__file__).with_name("index.html"), media_type="text/html")

    @app.post("/api/research")
    def submit(request: IdeaRequest) -> RunSummary:
        try:
            research, _ = research_and_export(
                request.idea, output, cache=cache, offline=offline, seed=request.seed, storage=database,
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return RunSummary(
            run_id=research.run_id, provider=research.market.provider,
            synthetic=research.market.synthetic, grade=research.grade,
            benchmark=research.benchmarks.verdict, overfit_score=research.overfit.score,
            trade_count=research.development.metrics.trade_count,
            downloads={fmt: f"/reports/{research.run_id}/{fmt}" for fmt in _MEDIA},
        )

    @app.get("/reports/{run_id}/{format_}")
    def report(run_id: int, format_: ReportFormat) -> FileResponse:
        path = output / f"run-{run_id}" / f"report.{format_}"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Report unavailable")
        return FileResponse(path, media_type=_MEDIA[format_],
                            filename=None if format_ == "html" else f"research-{run_id}.{format_}")

    return app


app = create_app()
