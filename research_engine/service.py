"""Configure a research session and export the result for CLI and API."""

from dataclasses import dataclass
from datetime import date
from os import environ
from pathlib import Path
from tomllib import loads

from pydantic import TypeAdapter

from dsl.risk import Risk
from dsl.rules import parse_idea
from reports.export import ReportPaths, write_reports
from research_engine.market_data import MarketData, configured_provider, load_market
from research_engine.pipeline import Research, run_research

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CACHE = ROOT / "data" / "cache"
DEFAULT_OUTPUT = ROOT / "reports_output"
DEFAULT_STORAGE = DEFAULT_OUTPUT / "runs.sqlite3"
DEFAULT_IDEA = "EMA50 > EMA200"


@dataclass(frozen=True)
class Sample:
    """Default replayable data window and seed."""

    asset: str
    end: date
    sessions: int
    seed: int


def sample_settings() -> Sample:
    """Read the committed replay configuration."""
    return TypeAdapter(Sample).validate_python(
        loads((ROOT / "data/sample.toml").read_text(encoding="utf-8"))
    )


def research_storage() -> Path:
    """Resolve persistent research state independently of report delivery."""
    override = environ.get("QUANT_RESEARCH_DB")
    return Path(override) if override else DEFAULT_STORAGE


def _research_input(
    idea: str,
    market: MarketData | None,
    asset_override: str | None,
    seed: int | None,
    cache: Path,
    offline: bool,
) -> tuple[MarketData, int]:
    config = sample_settings()
    chosen_seed = config.seed if seed is None else seed
    if market is None:
        asset = parse_idea(idea, asset_override=asset_override).asset
        market = load_market(
            asset,
            config.end,
            config.sessions,
            chosen_seed,
            cache,
            None if offline else configured_provider(),
        )
    return market, chosen_seed


def research_and_export(
    idea: str,
    output: Path,
    *,
    offline: bool = False,
    cache: Path = DEFAULT_CACHE,
    market: MarketData | None = None,
    seed: int | None = None,
    selection_touched_oos: bool = False,
    storage: Path | None = None,
    asset_override: str | None = None,
    avoid_adverse_regime: bool = False,
    risk: Risk | None = None,
) -> tuple[Research, ReportPaths]:
    """Resolve a daily data input, run research, and export all formats."""
    market, chosen_seed = _research_input(
        idea, market, asset_override, seed, cache, offline
    )
    result = run_research(
        idea,
        market,
        storage or research_storage(),
        seed=chosen_seed,
        selection_touched_oos=selection_touched_oos,
        asset_override=asset_override,
        avoid_adverse_regime=avoid_adverse_regime,
        risk_settings=risk,
    )
    return result, write_reports(result, output)
