"""Run the preregistered swing entry and exit ablation."""

from argparse import ArgumentParser
from bisect import bisect_left
from collections import defaultdict
from csv import writer
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path
from statistics import fmean, median

from backtest.store import connect
from reports.content import NOTICE
from research_engine.catalog_rules import Daily
from research_engine.major_swings import CONTROL
from research_engine.market_data import SYNTHETIC_BANNER, MarketData, YahooProvider
from research_engine.service import DEFAULT_OUTPUT, research_storage
from research_engine.swing_ablation import (
    BUY_HOLD,
    FAILED,
    VARIANTS,
    StudyResult,
    evaluate,
)
from scripts.universe_study import UNIVERSE, _common
from validation.ledger import init_ledger

BOUNDARIES = (date(2012, 1, 1), date(2015, 1, 1), date(2018, 1, 1), date(2021, 3, 1))
BASELINE = CONTROL, "Original"


@dataclass(frozen=True)
class Row:
    """One measured variant and stock in one fold and cost scenario."""

    fold: str
    asset: str
    side: int
    rule: tuple[str, str]
    case: str
    result: StudyResult


def _stock_metrics(rows: list[Row]) -> dict[str, tuple[float, float, float, int]]:
    groups = defaultdict(list)
    for row in rows:
        groups[row.asset].append(row.result.result.metrics)
    return {
        asset: (
            median(m.cagr for m in group),
            median(m.sharpe for m in group),
            median(m.max_drawdown for m in group),
            sum(m.trade_count for m in group),
        )
        for asset, group in groups.items()
    }


def _gates(base: list[Row], control: list[Row], stress: list[Row]) -> tuple[str, ...]:
    current, comparator = _stock_metrics(base), _stock_metrics(control)
    top = max(current, key=lambda asset: current[asset][0])
    a, b = list(current.values()), list(comparator.values())
    wins = sum(
        median(r.result.result.metrics.sharpe for r in base if r.fold == fold)
        > median(r.result.result.metrics.sharpe for r in control if r.fold == fold)
        for fold in sorted({r.fold for r in base})
    )
    checks = (
        (
            median(v[0] for v in a) > max(0, median(v[0] for v in b)),
            "positive and better CAGR",
        ),
        (median(v[1] for v in a) > median(v[1] for v in b), "better Sharpe"),
        (median(v[2] for v in a) <= median(v[2] for v in b) + 0.02, "drawdown limit"),
        (median(v[3] for v in a) >= 30, "30 trades"),
        (wins >= 2, "two winning folds"),
        (
            median(v[0] for v in _stock_metrics(stress).values()) > 0,
            "positive stressed CAGR",
        ),
        (
            median(v[1] for asset, v in current.items() if asset != top)
            > median(v[1] for asset, v in comparator.items() if asset != top),
            "remove best stock",
        ),
    )
    return tuple(name for passed, name in checks if not passed)


def _partition(
    models: list[Daily],
    side: int,
    rules: tuple[tuple[str, str], ...],
    start: int,
    end: int,
    fold: str,
) -> list[Row]:
    cases: tuple[tuple[str, int, float], ...] = (
        ("Base", 10, 0.02),
        ("Stress", 25, 0.05),
    )
    if side < 0:
        cases += (("Zero borrow", 10, 0),)
    return [
        Row(
            fold,
            daily.market.asset,
            side,
            rule,
            name,
            evaluate(daily, rule, side, start, end, bps, borrow),
        )
        for rule in rules
        for name, bps, borrow in cases
        for daily in models
    ]


def _select(
    rows: list[Row], side: int
) -> tuple[tuple[str, str], dict[tuple[str, str], tuple[str, ...]]]:
    def group(rule: tuple[str, str], case: str) -> list[Row]:
        return [r for r in rows if r.side == side and r.rule == rule and r.case == case]

    candidates = [rule for rule in VARIANTS if rule != BASELINE]
    gates = {
        rule: _gates(
            group(rule, "Base"), group(BASELINE, "Base"), group(rule, "Stress")
        )
        for rule in candidates
    }
    eligible = [rule for rule in candidates if not gates[rule]]
    chosen = max(
        eligible or candidates,
        key=lambda rule: median(
            value[1] for value in _stock_metrics(group(rule, "Base")).values()
        ),
    )
    return chosen, gates


def _table(rows: list[Row]) -> list[str]:
    lines = [
        "| Side | Entry / exit | Cost | CAGR | Sharpe | Drawdown | Exposure | Giveback | Both ends | Spanned |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for side, rule, case in dict.fromkeys((r.side, r.rule, r.case) for r in rows):
        group = [r for r in rows if (r.side, r.rule, r.case) == (side, rule, case)]
        stats = list(_stock_metrics(group).values())
        gives = [r.result.giveback for r in group if r.result.giveback is not None]
        give = f"{fmean(gives):.1%}" if gives else "—"
        n = sum(r.result.timing.swings for r in group)
        hits = sum(r.result.timing.both for r in group)
        label = "Long" if side == 1 else "Short"
        lines.append(
            f"| {label} | {' / '.join(rule)} | {case} | {median(v[0] for v in stats):.2%} | "
            f"{median(v[1] for v in stats):.3f} | {median(v[2] for v in stats):.2%} | "
            f"{median(r.result.exposure for r in group):.1%} | {give} | "
            f"{hits}/{n} | {sum(r.result.spanning for r in group)} |"
        )
    return lines


def _csv(output: Path, rows: list[Row]) -> None:
    with (output / "results.csv").open("w", newline="", encoding="utf-8") as file:
        csv = writer(file)
        csv.writerow(
            (
                "fold",
                "asset",
                "side",
                "entry",
                "exit",
                "cost_case",
                "cagr",
                "sharpe",
                "max_drawdown",
                "trades",
                "exposure",
                "giveback",
                "swings",
                "entry_hits",
                "exit_hits",
                "both_hits",
                "mean_overlap_capture",
                "spanned_swings",
            )
        )
        for r in rows:
            t, m = r.result.timing, r.result.result.metrics
            csv.writerow(
                (
                    r.fold,
                    r.asset,
                    r.side,
                    *r.rule,
                    r.case,
                    m.cagr,
                    m.sharpe,
                    m.max_drawdown,
                    m.trade_count,
                    r.result.exposure,
                    r.result.giveback,
                    t.swings,
                    t.entries,
                    t.exits,
                    t.both,
                    t.capture / max(1, t.swings),
                    r.result.spanning,
                )
            )


def study(markets: list[MarketData], output: Path, storage: Path) -> Path:
    """Run chronological fixed-rule comparisons and preserve all trials."""
    panel = _common(markets)
    dates = panel[0].dates
    models = [Daily(market) for market in panel]
    cuts = [bisect_left(dates, day) for day in BOUNDARIES]
    development = []
    for start, end in zip(cuts, cuts[1:]):
        for side in (1, -1):
            rules = (*VARIANTS, (BUY_HOLD, "Hold")) if side == 1 else VARIANTS
            development.extend(
                _partition(
                    models, side, rules, start, end, f"{dates[start]}–{dates[end - 1]}"
                )
            )
    long, long_gates = _select(development, 1)
    short, short_gates = _select(development, -1)
    later = _partition(
        models,
        1,
        tuple(
            dict.fromkeys((long, BASELINE, (FAILED, "Original"), (BUY_HOLD, "Hold")))
        ),
        cuts[-1],
        len(dates),
        "Historical check",
    )
    later.extend(
        _partition(
            models,
            -1,
            tuple(dict.fromkeys((short, BASELINE, (FAILED, "Original")))),
            cuts[-1],
            len(dates),
            "Historical check",
        )
    )
    output.mkdir(parents=True, exist_ok=True)
    _csv(output, development + later)
    snapshot = sha256(repr(panel).encode()).hexdigest()
    with connect(storage) as db:
        init_ledger(db)
        with db:
            db.executemany(
                "INSERT INTO trials (lineage, variant) VALUES (?, ?)",
                [
                    (
                        f"swing-ablation-v2:{r.asset}:{r.side}",
                        f"{snapshot}:{r.fold}:{r.rule}:{r.case}",
                    )
                    for r in development + later
                ],
            )
    path = output / "report.md"
    summary = [
        "---",
        "type: Research Report",
        "title: Major swing ablation",
        "---",
        "# Major Swing Ablation",
        "",
        NOTICE,
        "",
        f"{panel[0].provider}, {len(panel)} stocks, {dates[0]} through {dates[-1]}.",
        *([SYNTHETIC_BANNER] if any(market.synthetic for market in panel) else []),
        "The period from March 2021 was previously examined. There is no unused evaluation period in this run.",
        "The protocol and selection gates are in docs/major-swing-v2.md.",
        "Drawdown, CAGR and Sharpe are medians across stocks of within-stock fold medians.",
        "Giveback weights trades by their favorable excursion within each stock-window, then averages those ratios. "
        "It can exceed 100% when favorable trades turn negative. "
        "Exposure is average allocated exposure. Spanned swings are distinct from same-trade endpoint hits.",
        "",
        "## Development ablation",
        "",
        *_table(development),
        "",
        "## Acceptance gates",
        "",
    ]
    for label, chosen, gates in (
        ("Long", long, long_gates),
        ("Short", short, short_gates),
    ):
        summary.append(
            f"### {label}: {' / '.join(chosen)} ({'diagnostic only' if gates[chosen] else 'passed'})"
        )
        summary += [
            f"- {' / '.join(rule)}: {', '.join(failed) if failed else 'Passed all gates'}"
            for rule, failed in gates.items()
        ]
    summary += [
        "",
        "## Historical stress check",
        "",
        *_table(later),
        "",
        "Short financing is hypothetical. Borrow availability is unknown. The current-name sample has survivorship bias.",
        "",
        "Reproduce: python -m scripts.major_swing_ablation --end-date 2026-11-28",
        "",
        "[Per-stock and per-window results](results.csv)",
    ]
    path.write_text("\n".join(summary) + "\n", encoding="utf-8")
    return path


def main() -> None:
    """Download the real panel and run the frozen protocol."""
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--end-date", type=date.fromisoformat, default=date(2026, 11, 28)
    )
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT / "major-swing-ablation"
    )
    args = parser.parse_args()
    provider = YahooProvider()
    try:
        markets = [
            provider.fetch_range(asset, date(2007, 9, 17), args.end_date)
            for asset in UNIVERSE
        ]
    except ValueError as error:
        parser.error(str(error))
    print(study(markets, args.output, research_storage()).resolve())


if __name__ == "__main__":
    main()
