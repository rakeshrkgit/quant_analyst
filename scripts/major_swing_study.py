"""Test mirrored major-swing entry and exit rules on the ten-stock NSE panel."""

from argparse import ArgumentParser
from collections.abc import Sequence
from csv import writer
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path
from statistics import median

from backtest.engine import prepare_execution
from backtest.statistics import Metrics
from backtest.store import connect
from dsl.rules import Strategy
from reports.content import NOTICE
from research_engine.catalog_rules import Daily
from research_engine.major_swings import (
    CANDIDATES,
    CONTROL,
    Capture,
    label_swings,
    score_swings,
    signals,
)
from research_engine.market_data import MarketData, YahooProvider
from research_engine.service import DEFAULT_OUTPUT, research_storage
from scripts.universe_study import UNIVERSE, _common
from validation.ledger import init_ledger
from validation.windows import split_index


@dataclass(frozen=True)
class Observation:
    """One side, stock, method and date-range result."""

    phase: str
    asset: str
    side: int
    rule: str
    metrics: Metrics
    capture: Capture


def _observe(daily: Daily, rule: str, side: int, start: int, end: int) -> Observation:
    bars = daily.market.bars[start:end]
    strategy = Strategy(
        asset=daily.market.asset,
        strategy_type="LONG_EQUITY" if side == 1 else "SHORT_EQUITY",
    )
    result = prepare_execution(bars, strategy).run(
        signals(daily, rule, side)[start:end], 42
    )
    labels = label_swings([bar.close for bar in bars])
    capture = score_swings(bars, labels, result.trades, side)
    return Observation(
        "Development" if start == 0 else "Later check",
        daily.market.asset,
        side,
        rule,
        result.metrics,
        capture,
    )


def _sum(rows: Sequence[Observation]) -> Capture:
    return Capture(
        sum(r.capture.swings for r in rows),
        sum(r.capture.entries for r in rows),
        sum(r.capture.exits for r in rows),
        sum(r.capture.both for r in rows),
        sum(r.capture.capture for r in rows),
    )


def _select(rows: list[Observation], side: int) -> str:
    def key(rule: str) -> tuple[int, float, float]:
        group = [row for row in rows if row.side == side and row.rule == rule]
        total = _sum(group)
        return total.both, total.capture, median(row.metrics.sharpe for row in group)

    return max(CANDIDATES, key=key)


def _label(side: int) -> str:
    return "LONG" if side == 1 else "SHORT"


def _summary_row(phase: str, side: int, rule: str, group: list[Observation]) -> str:
    m = [row.metrics for row in group]
    c = _sum(group)
    n = max(1, c.swings)
    return (
        f"| {phase} | {_label(side)} | {rule} | {c.swings} | {c.entries / n:.1%} | "
        f"{c.exits / n:.1%} | {c.both}/{c.swings} ({c.both / n:.1%}) | {c.capture / n:.1%} | "
        f"{sum(x.trade_count for x in m)} | {median(x.cagr for x in m):.2%} | "
        f"{median(x.sharpe for x in m):.3f} | {median(x.max_drawdown for x in m):.2%} |"
    )


def _table(rows: list[Observation]) -> list[str]:
    lines = [
        "| Period | Side | Rule | Swings | Entry near start | Exit near end | Both, same trade | "
        "Mean capture | Trades | Median CAGR | Median Sharpe | Median max drawdown |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    groups = dict.fromkeys((row.phase, row.side, row.rule) for row in rows)
    for phase, side, rule in groups:
        group = [
            row
            for row in rows
            if (row.phase, row.side, row.rule) == (phase, side, rule)
        ]
        lines.append(_summary_row(phase, side, rule, group))
    return lines


def _write_results(path: Path, rows: list[Observation]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv = writer(handle)
        csv.writerow(
            (
                "period",
                "side",
                "strategy",
                "asset",
                "swings",
                "entries_near_start",
                "exits_near_end",
                "both_same_trade",
                "mean_swing_capture",
                "trades",
                "cagr",
                "sharpe",
                "max_drawdown",
            )
        )
        for row in rows:
            c, m = row.capture, row.metrics
            csv.writerow(
                (
                    row.phase,
                    _label(row.side),
                    row.rule,
                    row.asset,
                    c.swings,
                    c.entries,
                    c.exits,
                    c.both,
                    c.capture / max(1, c.swings),
                    m.trade_count,
                    m.cagr,
                    m.sharpe,
                    m.max_drawdown,
                )
            )


_MEASUREMENT_NOTES = (
    "## Rules and measurement",
    "",
    "- Confirmed pivot reclaim. Confirm a 3-left/3-right pivot and break the prior candle's opposite edge "
    "within 10 sessions. Exit on the opposite pivot confirmation.",
    "- RSI stretch recovery. Cross out of RSI14 oversold/overbought. Exit when RSI fades from the opposite extreme.",
    "- Failed breakout reversal. Sweep a prior 20-session extreme and close back across it. Exit on an opposite sweep.",
    "- All candidates also exit on a close beyond a prior 10-session adverse extreme. The EMA9/25 control exits at the opposite crossover.",
    "- Major legs are labeled from adjusted closes with a 1.10 high-to-low ratio and only counted after "
    "a reversal of the same ratio. Labels never feed trading decisions.",
    "- A near-end fill must be within 25% of the realized swing's price range from the endpoint. Entry must occur "
    "on the leg and exit can be up to five sessions after the end. Both hits require the same trade.",
    "- Mean capture measures the best single trade's favorable price fraction within each leg, capped at 100%. "
    "Uncaptured legs count zero. This timing measure is gross. CAGR and drawdown include friction.",
    "- Use next-open fills, 5 bps fees and 5 bps slippage each fill. Long uses 100% exposure and short uses 50%. "
    "Daily borrow costs and short availability are unmodeled. This present-day sample has survivorship bias.",
    "- Counts are pooled across stocks. CAGR, Sharpe and drawdown are medians of independent stock backtests.",
    "",
    "[Per-stock results](results.csv)",
)


def _write(
    output: Path,
    markets: list[MarketData],
    end: int,
    chosen: dict[int, str],
    rows: list[Observation],
) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    _write_results(output / "results.csv", rows)
    dates = markets[0].dates
    content = [
        "---",
        "type: Research Report",
        "title: Major swing capture study",
        "---",
        "# Major Swing Capture Study",
        "",
        NOTICE,
        "",
        f"Yahoo Finance adjusted daily OHLCV. {len(dates):,} common sessions from {dates[0]} to {dates[-1]}.",
        "Stocks: " + ", ".join(market.asset for market in markets) + ".",
        f"Development ends {dates[end - 1]}. The historical later-period check begins {dates[end]}.",
        "The later dates have been examined in earlier project work. This comparison is not fresh holdout evidence.",
        f"Development selected **{chosen[1]}** for long and **{chosen[-1]}** for short. "
        "Selection used same-trade endpoint hits, then mean capture, then median Sharpe.",
        "",
        *_table(rows),
        "",
        *_MEASUREMENT_NOTES,
    ]
    path = output / "report.md"
    path.write_text("\n".join(content) + "\n", encoding="utf-8")
    return path


def _record_study(
    storage: Path, panel: list[MarketData], rows: list[Observation]
) -> None:
    snapshot = sha256(repr(panel).encode()).hexdigest()
    with connect(storage) as db:
        init_ledger(db)
        with db:
            db.executemany(
                "INSERT INTO trials (lineage, variant) VALUES (?, ?)",
                [
                    (
                        f"major-swing-v1:{row.asset}:{row.side}:{row.phase}",
                        f"{snapshot}:{row.rule}",
                    )
                    for row in rows
                ],
            )


def study(markets: Sequence[MarketData], output: Path, storage: Path) -> Path:
    """Measure candidates, choose separately by side, then check later dates."""
    panel = _common(markets)
    end = split_index(len(panel[0].bars))
    models = [Daily(market) for market in panel]
    rows = [
        _observe(daily, rule, side, 0, end)
        for side in (1, -1)
        for rule in (*CANDIDATES, CONTROL)
        for daily in models
    ]
    chosen = {side: _select(rows, side) for side in (1, -1)}
    rows.extend(
        _observe(daily, rule, side, end, len(daily.market.bars))
        for side in (1, -1)
        for rule in (chosen[side], CONTROL)
        for daily in models
    )
    _record_study(storage, panel, rows)
    return _write(output, panel, end, chosen, rows)


def main() -> None:
    """Download the real adjusted panel and run the documented experiment."""
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--end-date", type=date.fromisoformat, default=date(2026, 11, 28)
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT / "major-swings")
    args = parser.parse_args()
    provider = YahooProvider()
    try:
        panel = [
            provider.fetch_range(asset, date(2007, 9, 17), args.end_date)
            for asset in UNIVERSE
        ]
    except ValueError as error:
        parser.error(str(error))
    print(study(panel, args.output, research_storage()).resolve())


if __name__ == "__main__":
    main()
