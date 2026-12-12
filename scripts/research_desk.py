"""Generate a daily NSE research brief and manage follow-up hypotheses."""

from argparse import ArgumentParser, Namespace
from collections.abc import Sequence
from csv import writer
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path

from reports.content import markdown_heading
from research_engine.context_data import ContextStore, ExchangeBreadth
from research_engine.market_data import (
    SYNTHETIC_BANNER,
    MarketData,
    YahooProvider,
    synthetic_market,
)
from research_engine.research_desk import DeskBrief, DeskJournal, Hypothesis, scan
from research_engine.service import DEFAULT_OUTPUT, research_storage
from scripts.universe_study import UNIVERSE


def _fmt(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}"


_STOCK_COLUMNS = (
    "session",
    "synthetic",
    "asset",
    "daily_return",
    "relative_20",
    "move_z",
    "volume_ratio",
    "above_sma50",
    "flags",
)


def _write_stocks(output: Path, brief: DeskBrief) -> None:
    with (output / "stocks.csv").open("w", newline="", encoding="utf-8") as handle:
        csv = writer(handle)
        csv.writerow(_STOCK_COLUMNS)
        for stock in brief.stocks:
            csv.writerow(
                (
                    brief.session,
                    brief.synthetic,
                    stock.asset,
                    stock.daily_return,
                    stock.relative_20,
                    stock.move_z,
                    stock.volume_ratio,
                    stock.above_sma50,
                    "; ".join(stock.flags),
                )
            )


def _exchange_lines(
    brief: DeskBrief, exchange: ExchangeBreadth | None
) -> tuple[str, ...]:
    if (
        exchange is not None
        and not brief.synthetic
        and exchange.session == brief.session
    ):
        return (
            "## NSE exchange-wide breadth",
            "",
            f"{exchange.advances} up / {exchange.declines} down / {exchange.unchanged} unchanged "
            f"across {exchange.total_stocks} stocks.",
            f"Source: {exchange.provider}, observed {exchange.observed_at.isoformat()}.",
            "",
        )
    return ()


def _review_lines(due: Sequence[Hypothesis]) -> list[str]:
    lines: list[str] = []
    lines.extend(("## Research reviews due", ""))
    lines.extend(
        f"- #{item.id} · {escape(item.asset)} · {item.due} · "
        f"{escape(' '.join(item.question.split()))}"
        for item in due
    )
    if not due:
        lines.append("No research reviews due.")
    lines.extend(("", "[Download stock diagnostics](stocks.csv)"))

    return lines


def _activity_lines(brief: DeskBrief) -> list[str]:
    lines: list[str] = []
    for stock in brief.stocks:
        lines.append(
            f"| {stock.asset} | {stock.daily_return:+.2%} | {stock.relative_20:+.2%} | "
            f"{_fmt(stock.move_z)} | {_fmt(stock.volume_ratio)} | {', '.join(stock.flags) or '—'} |"
        )
    lines.extend(
        (
            "",
            "Relative return divides stock growth by benchmark growth. Move z-scores use "
            "the prior 20 returns and flag absolute values of at least 2. Volume flags start at "
            "twice the median of the previous positive-volume sessions in that window, with "
            "at least 10 observations. Flags identify moves to investigate.",
            "",
        )
    )
    return lines


def _brief_overview(brief: DeskBrief) -> list[str]:
    breadth_total = len(brief.stocks)
    unchanged = breadth_total - brief.advance_count - brief.decline_count
    lines = [
        *markdown_heading(
            f'"NSE Research Desk {brief.session}"',
            f"NSE Research Desk — {brief.session}",
            kind="Research Brief",
        ),
        *([f"**{SYNTHETIC_BANNER}**", ""] if brief.synthetic else []),
        f"Source: {', '.join(brief.providers)}. Latest common completed session: {brief.session}.",
        f"Price adjustments: {', '.join(brief.adjustments)}.",
        f"{brief.benchmark} session return: **{brief.benchmark_return:+.2%}**. "
        f"Benchmark {'above' if brief.benchmark_above_sma50 else 'at or below'} its 50-session average.",
        f"Breadth: **{brief.advance_count} up / {brief.decline_count} down / {unchanged} unchanged**. "
        f"{brief.above_sma50_count} of {breadth_total} above SMA50. "
        f"Cross-stock daily dispersion: {brief.dispersion:.2%}.",
        "",
        "## Relative strength and unusual activity",
        "",
        "| Stock | Session return | 20-session relative | Move z-score | Volume multiple | Flags |",
        "|---|---:|---:|---:|---:|---|",
    ]
    return lines


def write_brief(
    brief: DeskBrief,
    due: Sequence[Hypothesis],
    directory: Path,
    exchange: ExchangeBreadth | None = None,
) -> Path:
    """Write a readable daily briefing and the matching machine-readable universe."""
    mode = "synthetic" if brief.synthetic else "market"
    output = directory / f"{brief.session}-{mode}"
    output.mkdir(parents=True, exist_ok=True)
    _write_stocks(output, brief)
    lines = _brief_overview(brief)
    lines.extend(_activity_lines(brief))
    lines.extend(_exchange_lines(brief, exchange))
    lines.extend(_review_lines(due))
    path = output / "brief.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _load(end: date, offline: bool) -> tuple[MarketData, list[MarketData]]:
    names = ("NIFTY", *UNIVERSE)
    if offline:
        panel = [
            synthetic_market(asset, end - timedelta(days=1), 70, 42) for asset in names
        ]
    else:
        provider = YahooProvider()
        panel = [
            provider.fetch_range(asset, end - timedelta(days=115), end)
            for asset in names
        ]
    return panel[0], panel[1:]


def _brief_arguments(brief: ArgumentParser) -> None:
    brief.add_argument(
        "--end-date",
        type=date.fromisoformat,
        default=date.today(),
        help="Exclusive cutoff, defaults to today.",
    )
    brief.add_argument("--output", type=Path, default=DEFAULT_OUTPUT / "research-desk")
    brief.add_argument("--offline", action="store_true")
    brief.add_argument(
        "--context-as-of",
        type=datetime.fromisoformat,
        help="Include matching archived NSE breadth available by this offset-aware timestamp.",
    )


def _parser() -> ArgumentParser:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=research_storage())
    commands = parser.add_subparsers(dest="command", required=True)
    brief = commands.add_parser("brief")
    _brief_arguments(brief)
    note = commands.add_parser("note")
    note.add_argument("asset")
    note.add_argument("question")
    note.add_argument("--session", type=date.fromisoformat, default=date.today())
    note.add_argument("--due", type=date.fromisoformat, required=True)
    resolve = commands.add_parser("resolve")
    resolve.add_argument("identifier", type=int)
    resolve.add_argument("outcome")
    resolve.add_argument("--reviewed", type=date.fromisoformat, default=date.today())
    commands.add_parser("journal")

    return parser


def _brief_command(args: Namespace, journal: DeskJournal) -> None:
    benchmark, stocks = _load(args.end_date, args.offline)
    result = scan(benchmark, stocks, cutoff=args.end_date)
    exchange = None
    if args.context_as_of and not result.synthetic:
        records = ContextStore(args.database).as_of(args.context_as_of)
        exchange = next(
            (
                item
                for item in reversed(records)
                if isinstance(item, ExchangeBreadth) and item.session == result.session
            ),
            None,
        )
    print(
        write_brief(
            result, journal.due(result.session), args.output, exchange
        ).resolve()
    )


def _print_journal(journal: DeskJournal) -> None:
    for entry in journal.list():
        state = (
            f"reviewed {entry.reviewed}: {entry.outcome}" if entry.reviewed else "open"
        )
        print(
            f"#{entry.id} {entry.asset} | due {entry.due} | {state} | {entry.question}"
        )


def main() -> None:
    """Run the desk briefing or update a persistent research question."""
    parser = _parser()
    args = parser.parse_args()
    try:
        with DeskJournal(args.database) as journal:
            if args.command == "brief":
                _brief_command(args, journal)
            elif args.command == "note":
                print(
                    f"Recorded hypothesis #{journal.record(args.session, args.asset, args.question, args.due).id}"
                )
            elif args.command == "resolve":
                journal.resolve(args.identifier, args.reviewed, args.outcome)
                print(f"Reviewed hypothesis #{args.identifier}")
            else:
                _print_journal(journal)
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
