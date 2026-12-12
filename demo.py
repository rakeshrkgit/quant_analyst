"""Run one fully reproducible quantitative research analysis and export it."""

from argparse import ArgumentParser, Namespace
from datetime import date
from pathlib import Path

from dsl.rules import parse_idea
from examples.fixtures import engineered_market, load_fixtures
from reports.content import NOTICE
from reports.export import ReportPaths
from research_engine.market_data import (
    SYNTHETIC_BANNER,
    MarketData,
    YahooProvider,
    read_market_snapshot,
)
from research_engine.pipeline import Research
from research_engine.service import (
    DEFAULT_CACHE,
    DEFAULT_IDEA,
    DEFAULT_OUTPUT,
    research_and_export,
    research_storage,
    sample_settings,
)
from risk.overfit import HIGH_RISK_SCORE

_FEBRUARY = 2
_NON_LEAP_FEBRUARY_LAST_DAY = 28
_LEAP_DAY = 29


def _market_arguments(parser: ArgumentParser) -> None:
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Use only a local cache or synthetic input.",
    )
    parser.add_argument(
        "--years",
        type=int,
        choices=(10, 20),
        help="Require real daily Yahoo Finance data.",
    )
    parser.add_argument(
        "--end-date",
        type=date.fromisoformat,
        help="Exclusive end for --years (YYYY-MM-DD).",
    )


def _parser() -> ArgumentParser:
    parser = ArgumentParser(description=__doc__)
    ideas = parser.add_mutually_exclusive_group()
    ideas.add_argument(
        "--idea", default=DEFAULT_IDEA, help="Supported plain-English strategy idea."
    )
    ideas.add_argument(
        "--bad", action="store_true", help="Run the deliberately overfit fixture."
    )
    _market_arguments(parser)
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Report and ledger directory.",
    )
    parser.add_argument(
        "--cache",
        type=Path,
        default=DEFAULT_CACHE,
        help="Adjusted-price cache directory.",
    )
    parser.add_argument(
        "--replay-market",
        type=Path,
        help="Evaluate an archived market cache JSON without fetching or fallback.",
    )
    return parser


def _print_result(result: Research, paths: ReportPaths) -> None:
    print(NOTICE)
    if result.market.synthetic:
        print(SYNTHETIC_BANNER)
    label = (
        "Likely Overfit"
        if result.overfit.score >= HIGH_RISK_SCORE
        else "Overfit assessment"
    )
    metrics = result.development.metrics
    print(
        f"{result.grade} | {result.benchmarks.verdict} | {metrics.trade_count} development trades"
    )
    print(f"{label}: {result.overfit.score}/100 | seed {result.development.seed}")
    for path in (paths.markdown, paths.html, paths.pdf, paths.audit):
        print(path.resolve())


def _validate_options(parser: ArgumentParser, args: Namespace) -> None:
    if args.years and (args.offline or args.bad):
        parser.error(
            "--years requires online market data and cannot be combined with --offline or --bad"
        )
    if args.end_date and not args.years:
        parser.error("--end-date requires --years")
    if args.replay_market and (args.years or args.bad):
        parser.error("--replay-market cannot be combined with --years or --bad")


def _demo_inputs(args: Namespace) -> tuple[str, Path, Path | None, MarketData | None]:
    market = None
    idea = args.idea
    output = args.output
    storage = None
    if args.bad:
        fixture = next(item for item in load_fixtures() if item.key == "sparse-outlier")
        config = sample_settings()
        market = engineered_market(config.end, config.seed)
        idea = fixture.idea
        output = output / "demo-bad"
        path = research_storage()
        storage = path.with_name(path.stem + "-demo-bad.sqlite3")
    return idea, output, storage, market


def _fetch_history(idea: str, years: int, end_date: date | None) -> MarketData:
    end = end_date or date.today()
    day = (
        _NON_LEAP_FEBRUARY_LAST_DAY
        if end.month == _FEBRUARY and end.day == _LEAP_DAY
        else end.day
    )
    start = date(end.year - years, end.month, day)
    return YahooProvider().fetch_range(parse_idea(idea).asset, start, end)


def main() -> None:
    """Run the default strategy or the engineered evidence-sparsity fixture."""
    parser = _parser()
    args = parser.parse_args()
    _validate_options(parser, args)
    idea, output, storage, market = _demo_inputs(args)
    try:
        if args.replay_market:
            market = read_market_snapshot(args.replay_market)
        elif args.years:
            market = _fetch_history(idea, args.years, args.end_date)
        result, paths = research_and_export(
            idea,
            output,
            offline=args.offline,
            cache=args.cache,
            market=market,
            storage=storage,
        )
    except ValueError as error:
        parser.error(str(error))
    except OSError as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    _print_result(result, paths)


if __name__ == "__main__":
    main()
