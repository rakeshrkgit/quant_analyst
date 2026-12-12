"""Audit and backtest the CSV catalog on the ten-stock development sample."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from collections.abc import Sequence
from csv import DictReader, writer
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path
from statistics import median

from backtest.catalog import HOLD, confirmations, run
from backtest.engine import execute_reversals
from backtest.statistics import Metrics
from backtest.store import connect
from reports.content import markdown_heading
from research_engine.catalog_rules import ENTRY, Daily, Unsupported
from research_engine.market_data import (
    SYNTHETIC_BANNER,
    MarketData,
    YahooProvider,
    synthetic_market,
)
from research_engine.service import DEFAULT_OUTPUT, ROOT, research_storage
from scripts.universe_study import UNIVERSE, _common
from validation.ledger import init_ledger
from validation.windows import split_index

_MIN_MEDIAN_TRADE_COUNT = 30
_EXPECTED_CATALOG_COUNT = 1000

CATALOG = ROOT / "outputs/strategy-catalog/trading_strategies.csv"


@dataclass(frozen=True)
class Outcome:
    """One observed result or explicit coverage gap."""

    rule: dict[str, str]
    asset: str
    metrics: Metrics | None
    status: str
    reason: str = ""


def assess(row: dict[str, str], daily: Daily, end: int) -> Metrics:
    """Evaluate a supported row with its catalog profile and original polarity."""
    if row["strategy_family"] == "Options-Inspired":
        raise Unsupported("Historical option-chain IV/skew unavailable")
    if row["timeframe"] != "1D":
        raise Unsupported(
            f"Historical {row['timeframe']} bars unavailable in the daily dataset"
        )
    if row["strategy_family"] == "Volume Profile":
        raise Unsupported(
            "Only daily total volume available, volume-at-price unavailable"
        )
    parts = ENTRY.fullmatch(row["entry_rule"])
    _, profile, _ = row["strategy_name"].split(" / ")
    if parts is None or profile not in HOLD:
        raise Unsupported("Entry or execution profile unavailable")
    side = int(parts[1])
    trigger = daily.trigger(parts[2], side)[:end]
    opposite = daily.trigger(parts[2], -side)[:end]
    bars = daily.market.bars[:end]
    weekly = list(daily.weekly[:end])
    atr = list(daily.indicator("atr", 14)[:end])
    entries = confirmations(bars, trigger, opposite, weekly, side, profile)
    return run(bars, entries, opposite, weekly, atr, side, profile)


def _evaluate(rows: Sequence[dict[str, str]], daily: Daily, end: int) -> list[Outcome]:
    outcomes = []
    for row in rows:
        try:
            metrics = assess(row, daily, end)
            item = Outcome(
                row,
                daily.market.asset,
                metrics,
                "ran" if metrics.trade_count else "zero_trades",
            )
        except Unsupported as error:
            item = Outcome(row, daily.market.asset, None, "blocked", str(error))
        except (
            ValueError,
            TypeError,
            AttributeError,
            ZeroDivisionError,
            OverflowError,
        ) as error:
            item = Outcome(
                row,
                daily.market.asset,
                None,
                "error",
                f"{type(error).__name__}: {error}",
            )
        outcomes.append(item)
    return outcomes


_CATALOG_COLUMNS = (
    "strategy_id",
    "strategy_name",
    "strategy_family",
    "market_bias",
    "timeframe",
)


_RESULT_COLUMNS = (
    *_CATALOG_COLUMNS,
    "asset",
    "status",
    "reason",
    "cagr",
    "sharpe",
    "max_drawdown",
    "trades",
)


def _write_csv(output: Path, outcomes: Sequence[Outcome]) -> None:
    with (output / "results.csv").open("w", encoding="utf-8", newline="") as handle:
        csv = writer(handle)
        csv.writerow(_RESULT_COLUMNS)
        for item in outcomes:
            m = item.metrics
            values = (
                (m.cagr, m.sharpe, m.max_drawdown, m.trade_count) if m else ("",) * 4
            )
            csv.writerow(
                (
                    *[item.rule[column] for column in _CATALOG_COLUMNS],
                    item.asset,
                    item.status,
                    item.reason,
                    *values,
                )
            )


def _rank_row(
    identifier: str, group: list[Outcome]
) -> tuple[float, str, str, float, float, int] | None:
    metrics = [item.metrics for item in group if item.metrics is not None]
    if (
        len(metrics) != len(UNIVERSE)
        or median(m.trade_count for m in metrics) < _MIN_MEDIAN_TRADE_COUNT
    ):
        return None
    return (
        median(m.sharpe for m in metrics),
        identifier,
        group[0].rule["strategy_name"],
        median(m.cagr for m in metrics),
        median(m.max_drawdown for m in metrics),
        sum(m.cagr > 0 for m in metrics),
    )


def _rank(
    outcomes: Sequence[Outcome],
) -> list[tuple[float, str, str, float, float, int]]:
    by_id: dict[str, list[Outcome]] = defaultdict(list)
    for item in outcomes:
        by_id[item.rule["strategy_id"]].append(item)
    ranked = [
        row
        for identifier, group in by_id.items()
        if (row := _rank_row(identifier, group)) is not None
    ]
    return sorted(ranked, reverse=True)


_EXECUTION_NOTES = (
    "## Execution Assumptions",
    "",
    "Next-open entries and scheduled exits. Daily bracket checks use the opening price after gaps "
    "and assume stop first if both prices touch. Fees and slippage total 10 bps per fill. "
    "Long exposure is 100%, short exposure is 50%, and the adjusted-price tick proxy is INR 0.05.",
    "Completed weekly bars inform the higher-timeframe profile. Positions are independent by stock. "
    "These medians are not portfolio returns. The selected universe has survivorship bias. "
    "Short borrow costs are unmodeled. Development ranks are exploratory after searching this catalog.",
    "Daily pivots use the prior session. Pullback reclaim requires a preceding favorable close "
    "before the adverse excursion. VWAP bands use daily volume-weighted typical prices.",
    "Chart patterns use strict confirmed price pivots. Where the catalog omits a pivot window, "
    "the primary pattern uses three bars on either side. Harmonic and Elliott rules are "
    "mechanical tests of catalog ratios and confirmed swing sequences.",
    "",
    "[All per-stock outcomes](results.csv)",
)


_DISPLAYED_RANKS = 10


def _coverage_ranking(
    ranked: list[tuple[float, str, str, float, float, int]], reasons: Counter[str]
) -> list[str]:
    table = [
        f"| {identifier} | {name.replace('|', '/')} | {sharpe:.3f} | {cagr:.2%} | {dd:.2%} | {positive} |"
        for sharpe, identifier, name, cagr, dd, positive in ranked[:_DISPLAYED_RANKS]
    ]
    return [
        "",
        "## Development Ranking",
        "",
        "| ID | Rule | Median Sharpe | Median CAGR | Median drawdown | Positive stocks |",
        "|---|---|---:|---:|---:|---:|",
        *table,
        "",
        "## Coverage Gaps",
        "",
        *(f"- {reason}: {count:,} pairs" for reason, count in reasons.most_common()),
        "",
        *_EXECUTION_NOTES,
    ]


_COVERAGE_HEADING = markdown_heading(
    "Strategy catalog coverage and development screen",
    "Strategy Catalog Coverage and Development Screen",
)


def _report(
    output: Path,
    outcomes: Sequence[Outcome],
    market: MarketData,
    end: int,
    benchmark: float,
) -> Path:
    dates = market.dates
    counts = Counter(item.status for item in outcomes)
    reasons = Counter(item.reason for item in outcomes if item.reason)
    ranked = _rank(outcomes)
    lines = [
        *_COVERAGE_HEADING,
        *([f"**{SYNTHETIC_BANNER}**", ""] if market.synthetic else []),
        "Universe: " + ", ".join(UNIVERSE) + ".",
        f"{market.provider}, {dates[0]} to {dates[-1]}. Development ends {dates[end - 1]}.",
        "Later sessions were excluded from ranking and no holdout was evaluated in this screen.",
        f"Audit: {len(outcomes):,} pairs. "
        + "; ".join(f"{key}: {value:,}" for key, value in sorted(counts.items())),
        f"Completed strategies: {len({x.rule['strategy_id'] for x in outcomes if x.metrics is not None}):,}.",
        f"Candidates meeting the median {_MIN_MEDIAN_TRADE_COUNT}-trade screen: {len(ranked):,}. "
        f"Median buy-and-hold CAGR on the same development dates: {benchmark:.2%}.",
        *_coverage_ranking(ranked, reasons),
    ]
    path = output / "report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _panel(end: date, offline: bool) -> list[MarketData]:
    if offline:
        return _common(
            [
                synthetic_market(asset, end - date.resolution, 520, 42 + i)
                for i, asset in enumerate(UNIVERSE)
            ]
        )
    provider = YahooProvider()
    return _common(
        [provider.fetch_range(asset, date(2007, 9, 17), end) for asset in UNIVERSE]
    )


def _parser() -> ArgumentParser:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    parser.add_argument(
        "--end-date", type=date.fromisoformat, default=date(2026, 11, 28)
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT / "catalog-study")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Audit execution on labeled synthetic prices.",
    )

    return parser


def _record_screen(
    panel: Sequence[MarketData], end: int, outcomes: Sequence[Outcome], offline: bool
) -> None:
    snapshot = sha256(
        repr(
            [(market.asset, market.dates[:end], market.bars[:end]) for market in panel]
        ).encode()
    ).hexdigest()
    with connect(research_storage()) as db:
        init_ledger(db)
        with db:
            db.executemany(
                "INSERT INTO trials (lineage, variant) VALUES (?, ?)",
                [
                    (
                        f"catalog-screen-v1:{item.asset}"
                        + (":synthetic" if offline else ""),
                        f"{snapshot}:{item.rule['strategy_id']}",
                    )
                    for item in outcomes
                    if item.metrics is not None
                ],
            )


def main() -> None:
    """Load a common daily panel and account for every catalog pair."""
    parser = _parser()
    args = parser.parse_args()
    with args.catalog.open(encoding="utf-8", newline="") as handle:
        rows = list(DictReader(handle))
    if (
        len(rows) != _EXPECTED_CATALOG_COUNT
        or len({row["strategy_id"] for row in rows}) != _EXPECTED_CATALOG_COUNT
    ):
        parser.error(
            f"Expected the catalog of {_EXPECTED_CATALOG_COUNT:,} unique strategies"
        )
    panel = _panel(args.end_date, args.offline)
    dates = panel[0].dates
    end = split_index(len(dates))
    outcomes, benchmarks = [], []
    for market in panel:
        outcomes.extend(_evaluate(rows, Daily(market), end))
        benchmarks.append(
            execute_reversals(market.bars[:end], [1] + [0] * (end - 1)).metrics.cagr
        )
        print(f"{market.asset}: assessed {len(rows)} catalog rows", flush=True)
    args.output.mkdir(parents=True, exist_ok=True)
    _record_screen(panel, end, outcomes, args.offline)
    _write_csv(args.output, outcomes)
    print(_report(args.output, outcomes, panel[0], end, median(benchmarks)).resolve())


if __name__ == "__main__":
    main()
