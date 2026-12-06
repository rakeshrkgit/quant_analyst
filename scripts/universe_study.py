"""Screen fixed strategies across ten NSE stocks using one common holdout."""

from argparse import ArgumentParser
from collections.abc import Sequence
from csv import writer
from dataclasses import dataclass, replace
from datetime import date
from hashlib import sha256
from pathlib import Path
from sqlite3 import Connection
from statistics import median

from backtest.engine import execute_reversals
from backtest.statistics import Metrics
from backtest.store import connect
from reports.content import NOTICE
from research_engine.indicators import Bar, indicator_values
from research_engine.market_data import SYNTHETIC_BANNER, MarketData, YahooProvider
from research_engine.service import DEFAULT_OUTPUT, research_storage
from research_engine.swing import swing_crossings
from validation.ledger import Holdout, init_ledger, record_trial, reveal_holdout
from validation.windows import split_index

UNIVERSE = (
    "TCS.NS",
    "INFY.NS",
    "HDFCBANK.NS",
    "ICICIBANK.NS",
    "SBIN.NS",
    "ITC.NS",
    "LT.NS",
    "SUNPHARMA.NS",
    "MARUTI.NS",
    "ONGC.NS",
)
CANDIDATES = ("Swing r=5", "Donchian 55", "RSI 14 reversal")
CONTROLS = ("EMA crossover", "Buy and hold")


@dataclass(frozen=True)
class Row:
    """Metrics and holdout status for one rule, asset and partition."""

    period: str
    asset: str
    rule: str
    metrics: Metrics | None
    status: str = ""


def _donchian_directions(bars: Sequence[Bar]) -> list[int]:
    highs = indicator_values("donchian_upper_55", bars)
    lows = indicator_values("donchian_lower_55", bars)
    return [
        int(upper is not None and bar.close > upper)
        - int(lower is not None and bar.close < lower)
        for bar, upper, lower in zip(bars, highs, lows, strict=True)
    ]


def _rsi_directions(bars: Sequence[Bar]) -> list[int]:
    rsi = indicator_values("rsi14", bars)
    return (
        [0]
        + [
            int(old <= 30 < new) - int(old >= 70 > new)
            if old is not None and new is not None
            else 0
            for old, new in zip(rsi, rsi[1:])
        ]
        if bars
        else []
    )


def directions(bars: Sequence[Bar], rule: str) -> list[int]:
    """Generate next-open signals from fixed daily rules."""
    if rule in ("Swing r=5", "EMA crossover"):
        return [
            side
            for side, _ in swing_crossings(bars, 5 if rule == "Swing r=5" else None)
        ]
    if rule == "Buy and hold":
        return [1] + [0] * (len(bars) - 1) if bars else []
    if rule == "Donchian 55":
        return _donchian_directions(bars)
    if rule != "RSI 14 reversal":
        raise ValueError(f"Unknown study rule: {rule}")
    return _rsi_directions(bars)


def _common(markets: Sequence[MarketData]) -> list[MarketData]:
    traded = [
        {
            day
            for day, bar in zip(market.dates, market.bars, strict=True)
            if bar.volume > 0
        }
        for market in markets
    ]
    dates = tuple(sorted(set.intersection(*traded)))
    aligned = []
    for market in markets:
        dated = dict(zip(market.dates, market.bars, strict=True))
        aligned.append(
            replace(market, dates=dates, bars=tuple(dated[day] for day in dates))
        )
    return aligned


def _evaluate(market: MarketData, start: int, end: int, rule: str) -> Metrics:
    bars = market.bars[:end]
    signals = directions(bars, rule)[start:]
    if rule == "Buy and hold":
        signals[0] = 1
    return execute_reversals(bars[start:], signals).metrics


def _development_rows(
    db: Connection, aligned: list[MarketData], end: int, identity: str, base: str
) -> tuple[list[Row], str]:
    rows: list[Row] = []
    development: dict[str, list[float]] = {rule: [] for rule in CANDIDATES}
    for rule in (*CANDIDATES, *CONTROLS):
        record_trial(db, f"{base}:screen", f"{identity}:{rule}")
        for market in aligned:
            metrics = _evaluate(market, 0, end, rule)
            rows.append(Row("Development", market.asset, rule, metrics))
            if rule in development:
                development[rule].append(metrics.sharpe)
    selected = max(CANDIDATES, key=lambda rule: median(development[rule]))
    return rows, selected


def _release_status(holdout: Holdout) -> str:
    if holdout.contaminated:
        return "Withheld"
    return "Replayed stored holdout" if holdout.reused else "First release"


def _holdout_rows(
    db: Connection,
    aligned: list[MarketData],
    end: int,
    identity: str,
    base: str,
    selected: str,
) -> list[Row]:
    rows: list[Row] = []
    for rule in (selected, *CONTROLS):
        family = "selected" if rule == selected else rule
        for market in aligned:
            trial = record_trial(
                db, f"{base}:{family}:{market.asset}", f"{identity}:{rule}"
            )
            holdout = reveal_holdout(
                db,
                trial,
                lambda: _evaluate(market, end, len(market.dates), rule),
            )
            status = _release_status(holdout)
            rows.append(Row("Holdout", market.asset, rule, holdout.metrics, status))
    return rows


def study(markets: Sequence[MarketData], output: Path, storage: Path) -> Path:
    """Select one candidate by median development Sharpe and release its holdout."""
    if not markets or len({market.asset for market in markets}) != len(markets):
        raise ValueError("Provide distinct market histories")
    aligned = _common(markets)
    end = split_index(len(aligned[0].dates))
    identity = sha256(repr(aligned).encode()).hexdigest()
    universe = ",".join(sorted(market.asset for market in aligned))
    base = f"universe-screen-v1:{universe}"
    with connect(storage) as db:
        init_ledger(db)
        rows, selected = _development_rows(db, aligned, end, identity, base)
        rows.extend(_holdout_rows(db, aligned, end, identity, base, selected))
    return _write(output, aligned, end, selected, rows)


def _summary_row(rows: list[Row], period: str, rule: str) -> str:
    values = [
        row.metrics
        for row in rows
        if row.period == period and row.rule == rule and row.metrics is not None
    ]
    if values:
        return (
            f"| {period} | {rule} | {len(values)} | "
            f"{median(m.cagr for m in values):.2%} | "
            f"{median(m.sharpe for m in values):.3f} | "
            f"{median(m.max_drawdown for m in values):.2%} |"
        )
    return f"| {period} | {rule} | 0 | Withheld | — | — |"


def _summary_table(rows: list[Row], selected: str) -> list[str]:
    table = [
        "| Period | Rule | Stocks | Median CAGR | Median Sharpe | Median drawdown |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for period in ("Development", "Holdout"):
        for rule in (
            (*CANDIDATES, *CONTROLS)
            if period == "Development"
            else (selected, *CONTROLS)
        ):
            table.append(_summary_row(rows, period, rule))

    return table


def _write_results(output: Path, rows: list[Row]) -> None:
    with (output / "results.csv").open("w", newline="", encoding="utf-8") as file:
        csv = writer(file)
        csv.writerow(
            (
                "period",
                "asset",
                "rule",
                "cagr",
                "sharpe",
                "max_drawdown",
                "trades",
                "status",
            )
        )
        for row in rows:
            m = row.metrics
            values_row = (
                ("",) * 4
                if m is None
                else (m.cagr, m.sharpe, m.max_drawdown, m.trade_count)
            )
            csv.writerow((row.period, row.asset, row.rule, *values_row, row.status))


def _write(
    output: Path,
    markets: Sequence[MarketData],
    end: int,
    selected: str,
    rows: list[Row],
) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    dates = markets[0].dates
    table = _summary_table(rows, selected)
    _write_results(output, rows)
    statuses = ", ".join(sorted({row.status for row in rows if row.status}))
    lines = [
        "---",
        "type: Research Report",
        "title: NSE strategy screen",
        "---",
        "# NSE Strategy Screen",
        "",
        NOTICE,
        "",
        f"Data: {markets[0].provider}, {markets[0].adjustment}.",
        *([SYNTHETIC_BANNER] if any(market.synthetic for market in markets) else []),
        f"Common positive-volume calendar: {len(dates):,} sessions, {dates[0]} to {dates[-1]}.",
        f"Development ends {dates[end - 1]}. Holdout begins {dates[end]}.",
        "Universe: " + ", ".join(market.asset for market in markets) + ".",
        f"Selected by median development Sharpe: **{selected}**. Holdout: {statuses}.",
        "",
        *table,
        "",
        "Medians describe separate stock backtests and cannot be interpreted as a portfolio.",
        "Fixed rules: confirmed swing r=5 plus EMA9/25, prior 55-session Donchian breakout, "
        "and RSI14 crossing back out of 30/70. EMA9/25 and buy-and-hold are controls.",
        "Next-open fills, 5 bps fees plus 5 bps slippage per fill, 100% long and 50% short sizing.",
        "The current-name sample has survivorship bias. Returns are descriptive and unadjusted "
        "for selection. The strategies can share market exposure. Short availability and borrow costs are unmodeled.",
        "",
        "[Per-stock results](results.csv)",
    ]
    report = output / "report.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def main() -> None:
    """Fetch all ten adjusted histories and run the fixed study."""
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--start-date", type=date.fromisoformat, default=date(2007, 9, 17)
    )
    parser.add_argument("--end-date", type=date.fromisoformat, default=date.today())
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT / "nse-strategy-screen"
    )
    args = parser.parse_args()
    provider = YahooProvider()
    markets = []
    try:
        for asset in UNIVERSE:
            market = provider.fetch_range(asset, args.start_date, args.end_date)
            markets.append(market)
            print(
                f"{asset}: {len(market.bars):,} bars ({market.dates[0]} to {market.dates[-1]})",
                flush=True,
            )
    except ValueError as error:
        parser.error(str(error))
    print(study(markets, args.output, research_storage()).resolve())


if __name__ == "__main__":
    main()
