"""Serve the local research UI and exclusively expose completed report artifacts."""

import re
from calendar import monthrange
from collections import Counter
from datetime import date, datetime
from functools import lru_cache
from hashlib import sha256
from logging import getLogger
from os import getenv
from pathlib import Path
from sqlite3 import OperationalError
from threading import BoundedSemaphore
from typing import Any, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backtest.store import connect, is_synthetic_run
from codegen.signals import missing_history
from dsl.builder import (
    Draft,
    OperandInput,
    compile_draft,
    import_text,
    preview_operand,
    schema,
)
from dsl.risk import Risk as RiskSettings
from dsl.rules import MAX_STRATEGY_TEXT, parse_idea, validate
from reports.export import SYNTHETIC_REPORT_MARKER
from research_engine.context_data import IST
from research_engine.indicators import indicator_values
from research_engine.market_data import MarketData, YahooProvider, synthetic_market
from research_engine.pipeline import Research
from research_engine.service import (
    DEFAULT_CACHE,
    DEFAULT_OUTPUT,
    DEFAULT_STORAGE,
    research_and_export,
    research_storage,
    sample_settings,
)
from ui.access import require_password
from ui.context import context_routes, hosted_context
from ui.dashboard import routes as dashboard_routes
from validation.windows import split_index

ReportFormat = Literal["md", "html", "pdf", "csv"]
_LOG = getLogger(__name__)
_RESEARCH_SLOTS = 2
_RESEARCH_RETRY_SECONDS = 5
_RESEARCH_RETRY_HEADER = {"Retry-After": str(_RESEARCH_RETRY_SECONDS)}
_MEDIA: dict[ReportFormat, str] = {
    "md": "text/markdown",
    "html": "text/html",
    "pdf": "application/pdf",
    "csv": "text/csv",
}


class IdeaRequest(BaseModel):
    """A supported research idea and reproducible evaluation seed."""

    idea: str = Field(min_length=1, max_length=MAX_STRATEGY_TEXT)
    asset: str | None = Field(default=None, min_length=1, max_length=32)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)
    avoid_adverse_regime: bool = False
    risk: RiskSettings | None = None


class RunSummary(BaseModel):
    """Evidence status and the authorized report URLs for one run."""

    run_id: int
    asset: str
    first_session: date
    last_session: date
    provider: str
    synthetic: bool
    grade: str
    benchmark: str
    overfit_score: int
    trade_count: int
    downloads: dict[ReportFormat, str]
    exit_reasons: dict[str, int] = Field(default_factory=dict)
    ambiguous_bars: int = 0
    risk_notes: tuple[str, ...] = ()


def _selected_asset(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text.isascii():
        raise ValueError("Enter NIFTY or an NSE equity symbol such as RELIANCE.NS")
    text = text.upper()
    if text in {"NIFTY", "NIFTY 50", "^NSEI"}:
        return "NIFTY"
    if not re.fullmatch(r"[A-Z0-9&-]+(?:\.NS)?", text):
        raise ValueError("Enter NIFTY or an NSE equity symbol such as RELIANCE.NS")
    return text if text.endswith(".NS") else text + ".NS"


async def _invalid_request(
    request: Request, error: RequestValidationError
) -> JSONResponse:
    """Return field errors without serializing arbitrary rejected input."""
    detail = [
        {"loc": issue["loc"], "msg": issue["msg"], "type": issue["type"]}
        for issue in error.errors()
    ]
    return JSONResponse({"detail": detail}, status_code=422)


@lru_cache(maxsize=8)
def _daily_market(asset: str, end: date) -> MarketData:
    year = end.year - 20
    start = date(year, end.month, min(end.day, monthrange(year, end.month)[1]))
    try:
        market = YahooProvider().fetch_range(
            asset, start, end, require_full_history=False
        )
        if market.synthetic or market.asset != asset:
            raise ValueError("Mismatched market history")
        return market
    except (ValueError, OSError) as error:
        raise HTTPException(
            503,
            f"Adjusted Yahoo Finance history is unavailable for {asset}. "
            "Check the symbol or try again later.",
        ) from error


def _real_market(asset: str) -> MarketData:
    return _daily_market(asset, datetime.now(IST).date())


class IndicatorPreview(BaseModel):
    """Requested scrip and registered chart operand."""

    asset: str = Field(min_length=1, max_length=32)
    operand: OperandInput


def _synthetic(asset: str, seed: int) -> MarketData:
    sample = sample_settings()
    return synthetic_market(asset, sample.end, sample.sessions, seed)


def _mount_pages(router: APIRouter) -> None:
    @router.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(
            Path(__file__).with_name("index.html"), media_type="text/html"
        )

    @router.get("/strategy-builder.js", include_in_schema=False)
    def builder_script() -> FileResponse:
        return FileResponse(
            Path(__file__).with_name("strategy-builder.js"),
            media_type="text/javascript",
        )


def _mount_preview(router: APIRouter, disable_providers: bool) -> None:
    @router.post("/api/strategy-builder/preview")
    def builder_preview(request: IndicatorPreview) -> dict[str, Any]:
        try:
            asset = _selected_asset(request.asset) or "NIFTY"
            token, label = preview_operand(request.operand)
            market = _synthetic(asset, 42) if disable_providers else _real_market(asset)
            values = indicator_values(token, market.bars)
            if not any(value is not None for value in values):
                raise ValueError("Insufficient usable history for this indicator")
            return {
                "label": f"{label} (synthetic)" if market.synthetic else label,
                "dates": market.dates[-180:],
                "values": values[-180:],
            }
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error


def _mount_builder(router: APIRouter, disable_providers: bool) -> None:
    @router.get("/api/strategy-builder/schema")
    def builder_schema() -> dict[str, Any]:
        return schema()

    @router.post("/api/strategy-builder/compile")
    def builder_compile(draft: Draft) -> dict[str, Any]:
        return compile_draft(draft)

    _mount_preview(router, disable_providers)

    @router.post("/api/strategy-builder/import")
    def builder_import(request: IdeaRequest) -> Draft:
        try:
            return import_text(request.idea).model_copy(update={"risk": request.risk})
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error


def _request_market(
    request: IdeaRequest, offline: bool, disable_providers: bool
) -> tuple[str | None, MarketData | None]:
    selected = _selected_asset(request.asset)
    strategy = parse_idea(request.idea, asset_override=selected)
    if request.risk is not None:
        strategy = strategy.model_copy(update={"risk": request.risk})
    if request.avoid_adverse_regime:
        strategy = strategy.model_copy(update={"avoid_adverse_regime": True})
    validity = validate(strategy)
    if not validity.valid:
        raise ValueError(validity.reason)
    market = None
    if disable_providers:
        market = _synthetic(strategy.asset, request.seed)
    elif not offline:
        market = _real_market(strategy.asset)
    if market is not None:
        missing = missing_history(
            strategy, market.bars[: split_index(len(market.bars))]
        )
        if missing:
            raise ValueError(
                "Insufficient usable development history for " + ", ".join(missing)
            )
    return selected, market


def _run_summary(research: Research) -> RunSummary:
    return RunSummary(
        run_id=research.run_id,
        provider=research.market.provider,
        asset=research.market.asset,
        first_session=research.market.dates[0],
        last_session=research.market.dates[-1],
        synthetic=research.market.synthetic,
        grade=research.grade,
        benchmark=research.benchmarks.verdict,
        overfit_score=research.overfit.score,
        trade_count=research.development.metrics.trade_count,
        downloads={fmt: f"/reports/{research.run_id}/{fmt}" for fmt in _MEDIA},
        exit_reasons=dict(
            Counter(
                fill.reason
                for trade in research.development.trades
                for fill in trade.fills
            )
        ),
        ambiguous_bars=research.development.ambiguous_bars,
        risk_notes=research.development.risk_notes,
    )


def _submit_research(
    request: IdeaRequest,
    output: Path,
    cache: Path,
    offline: bool,
    database: Path,
    disable_providers: bool,
) -> RunSummary:
    selected, market = _request_market(request, offline, disable_providers)
    research, _ = research_and_export(
        request.idea,
        output,
        cache=cache,
        offline=offline,
        seed=request.seed,
        storage=database,
        market=market,
        asset_override=selected,
        avoid_adverse_regime=request.avoid_adverse_regime,
        risk=request.risk,
    )
    return _run_summary(research)


def _mount_research(
    router: APIRouter,
    output: Path,
    cache: Path,
    offline: bool,
    database: Path,
    disable_providers: bool,
) -> None:
    slots = BoundedSemaphore(_RESEARCH_SLOTS)

    @router.post("/api/research")
    def submit(request: IdeaRequest) -> RunSummary:
        if not slots.acquire(blocking=False):
            message = "Research is busy. Try again shortly."
            raise HTTPException(503, message, headers=_RESEARCH_RETRY_HEADER)
        try:
            return _submit_research(
                request, output, cache, offline, database, disable_providers
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except (OSError, OperationalError) as error:
            _LOG.warning("Research I/O failure (%s)", type(error).__name__)
            raise HTTPException(
                503, "Research storage is temporarily unavailable"
            ) from error
        finally:
            slots.release()


def _mount_reports(
    router: APIRouter, output: Path, database: Path, synthetic_only: bool
) -> None:
    root = output.resolve()

    @router.get("/reports/{run_id}/{format_}")
    def report(run_id: int, format_: ReportFormat) -> FileResponse:
        path = root / f"run-{run_id}" / f"report.{format_}"
        if path.resolve() != path or not path.is_file():
            raise HTTPException(status_code=404, detail="Report unavailable")
        if synthetic_only and not is_synthetic_artifact(path, run_id):
            raise HTTPException(status_code=404, detail="Report unavailable")
        return FileResponse(
            path,
            media_type=_MEDIA[format_],
            filename=None if format_ == "html" else f"research-{run_id}.{format_}",
        )

    def is_synthetic_artifact(path: Path, run_id: int) -> bool:
        marker = path.with_name(SYNTHETIC_REPORT_MARKER)
        if marker.resolve() == marker and marker.is_file():
            with connect(database) as db:
                return is_synthetic_run(db, run_id)
        return False


def _mount_market_features(
    router: APIRouter, database: Path, disable_providers: bool
) -> None:
    def require_providers() -> None:
        if disable_providers:
            raise HTTPException(
                status_code=503, detail="Live providers are disabled in this deployment"
            )

    router.include_router(context_routes(database, disable_providers=disable_providers))
    dashboard = dashboard_routes(database)
    router.include_router(
        dashboard,
        dependencies=[Depends(require_providers)] if disable_providers else None,
    )


def _public_app(offline: bool, database: Path) -> FastAPI:
    app = FastAPI(
        title="AI Quant Research Analyst", version="0.1.0", lifespan=hosted_context
    )
    app.exception_handler(RequestValidationError)(_invalid_request)
    app.state.refresh_context = getenv("RENDER") == "true" and not offline
    app.state.context_database = database

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok", "data_mode": "synthetic" if offline else "live"}

    app.mount(
        "/ui-assets",
        StaticFiles(directory=Path(__file__).with_name("assets")),
        name="ui-assets",
    )
    return app


def create_app(
    output: Path = DEFAULT_OUTPUT,
    cache: Path = DEFAULT_CACHE,
    *,
    offline: bool = False,
    storage: Path | None = None,
    disable_providers: bool = False,
    access_password: str | None = None,
) -> FastAPI:
    """Build an app with an isolated output location when used in tests."""
    database = (storage or research_storage()).resolve()
    app = _public_app(offline or disable_providers, database)
    dependencies = (
        [Depends(require_password(access_password))]
        if access_password is not None
        else None
    )
    router = APIRouter(dependencies=dependencies)
    if output == DEFAULT_OUTPUT and database != DEFAULT_STORAGE.resolve():
        output = output / "web-runs" / sha256(str(database).encode()).hexdigest()

    _mount_market_features(router, database, disable_providers)
    _mount_pages(router)
    _mount_builder(router, disable_providers)
    _mount_research(router, output, cache, offline, database, disable_providers)
    _mount_reports(router, output, database, disable_providers)
    app.include_router(router)
    return app


_offline = getenv("QUANT_WEB_DATA_MODE", "live") == "synthetic"
app = create_app(
    offline=_offline,
    disable_providers=_offline,
    access_password=getenv("QUANT_WEB_ACCESS_PASSWORD"),
)
