"""Compare confirmed swings against ungated 9/25 EMA reversals on Yahoo daily data."""

from argparse import ArgumentParser
from csv import writer
from datetime import date
from hashlib import sha256
from pathlib import Path

from backtest.engine import Result, execute_reversals
from backtest.statistics import Metrics
from backtest.store import connect
from reports.content import markdown_heading
from research_engine.market_data import MarketData, YahooProvider
from research_engine.service import DEFAULT_OUTPUT, research_storage
from research_engine.swing import swing_crossings
from validation.ledger import Holdout, init_ledger, record_trial, reveal_holdout
from validation.windows import split_index

_FEBRUARY = 2
_NON_LEAP_FEBRUARY_LAST_DAY = 28

WINDOWS = (1, 2, 3, 5, 8)


def evaluate(market: MarketData, start: int, end: int, right: int | None) -> Result:
    """Warm the signals causally and start the evaluated partition flat."""
    signals = swing_crossings(market.bars[:end], right)
    return execute_reversals(
        market.bars[start:end], [side for side, _ in signals[start:]]
    )


def _line(label: str, metrics: Metrics | None) -> str:
    if metrics is None:
        return f"| {label} | Withheld | — | — | — |"
    return (
        f"| {label} | {metrics.cagr:.2%} | {metrics.sharpe:.3f} | "
        f"{metrics.max_drawdown:.2%} | {metrics.trade_count} |"
    )


def study(market: MarketData, output: Path, storage: Path) -> Path:
    """Log each tested variant, release the selected holdout, and write the results."""
    end = split_index(len(market.bars))
    identity = sha256(repr((market.dates, market.bars)).encode()).hexdigest()
    lineage = f"{market.asset}:ema9-25-swing-reversal-v1"
    development: dict[int, Result] = {}
    with connect(storage) as db:
        init_ledger(db)
        trials = {}
        for right in WINDOWS:
            trials[right] = record_trial(db, lineage, f"{identity}:{right}")
            development[right] = evaluate(market, 0, end, right)
        selected = max(WINDOWS, key=lambda right: development[right].metrics.sharpe)
        control = record_trial(db, lineage + ":control", identity)
        baseline = evaluate(market, 0, end, None)
        tested = reveal_holdout(
            db,
            trials[selected],
            lambda: evaluate(market, end, len(market.bars), selected).metrics,
        )
        control_test = reveal_holdout(
            db, control, lambda: evaluate(market, end, len(market.bars), None).metrics
        )
    return _write(
        market, output, end, selected, development, baseline, tested, control_test
    )


def _write_signals(path: Path, market: MarketData, end: int, selected: int) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        csv = writer(stream)
        csv.writerow(
            (
                "signal_date",
                "direction",
                "interpolated_ema",
                "next_open_date",
                "next_open",
            )
        )
        for i, (side, level) in enumerate(
            swing_crossings(market.bars[:end], selected)[:-1]
        ):
            if side:
                csv.writerow(
                    (
                        market.dates[i],
                        side,
                        level,
                        market.dates[i + 1],
                        market.bars[i + 1].open,
                    )
                )


_METHOD = (
    "## Method",
    "",
    "Strict pivots use three times as many left bars as right bars. The latest confirmation "
    "arms one matching crossover, including on the confirmation bar. Double pivots are ignored.",
    "Signals execute at the next open. Each fill pays 5 bps fees and 5 bps slippage. "
    "Long exposure is 100% and short exposure is 50% of entry equity. Terminal positions "
    "close at the last close. The interpolated EMA is recorded as a signal level.",
)


def _limitations(tested: Holdout, control: Holdout, asset: str) -> list[str]:
    lines: list[str] = []
    if tested.contaminated or control.contaminated:
        lines.append(
            "OOS CONTAMINATED — the ledger withheld a changed holdout request."
        )
    if asset == "NIFTY":
        lines.append(
            "NIFTY 50 index levels are a research proxy. An ETF or futures contract adds tracking, basis and execution effects."
        )
    return lines


_COMPARISON_HEADER = (
    "| Rule | CAGR | Sharpe | Max drawdown | Trades |\n|---|---:|---:|---:|---:|"
)


def _comparison_lines(
    market: MarketData,
    end: int,
    selected: int,
    development: dict[int, Result],
    baseline: Result,
    tested: Holdout,
    control: Holdout,
) -> list[str]:
    return [
        "## Development",
        "",
        _COMPARISON_HEADER,
        _line("EMA crossover only", baseline.metrics),
        *(_line(f"Swing r={right}", run.metrics) for right, run in development.items()),
        "",
        f"## Final Holdout ({market.dates[end]} to {market.dates[-1]})",
        "",
        _COMPARISON_HEADER,
        _line("EMA crossover only", control.metrics),
        _line(f"Swing r={selected}", tested.metrics),
        "",
    ]


def _study_overview(market: MarketData, end: int, selected: int) -> list[str]:
    return [
        *markdown_heading(
            "Swing and EMA crossover study", "Swing and EMA Crossover Study"
        ),
        f"{market.provider} · {market.asset} · {len(market.bars):,} bars · "
        f"{market.dates[0]} to {market.dates[-1]}. {market.adjustment}.",
        "",
        *_METHOD,
        f"Development ends {market.dates[end - 1]}. Window {selected} had the highest development "
        "Sharpe among the logged candidates. Search makes its development Sharpe optimistic.",
        "",
    ]


def _write(
    market: MarketData,
    output: Path,
    end: int,
    selected: int,
    development: dict[int, Result],
    baseline: Result,
    tested: Holdout,
    control: Holdout,
) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    lines = [
        *_study_overview(market, end, selected),
        *_comparison_lines(
            market, end, selected, development, baseline, tested, control
        ),
        "These are descriptive results for one underlying. Short borrow costs and availability "
        "are unmodeled. The interpolated signal level does not establish an executable price.",
    ]
    lines.extend(_limitations(tested, control, market.asset))
    report = output / "report.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _write_signals(output / "development-signals.csv", market, end, selected)
    return report


def main() -> None:
    """Run the predeclared 20-year swing study for the selected asset."""
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--asset", choices=("NIFTY", "RELIANCE.NS"), default="RELIANCE.NS"
    )
    parser.add_argument(
        "--start-date", type=date.fromisoformat, help="Override the 20-year start date."
    )
    parser.add_argument("--end-date", type=date.fromisoformat, default=date.today())
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    end = args.end_date
    day = (
        min(end.day, _NON_LEAP_FEBRUARY_LAST_DAY) if end.month == _FEBRUARY else end.day
    )
    start = args.start_date or date(end.year - 20, end.month, day)
    try:
        market = YahooProvider().fetch_range(args.asset, start, end)
    except ValueError as error:
        parser.error(str(error))
    default_output = "swing-nifty" if args.asset == "NIFTY" else "swing-reliance"
    print(
        study(
            market, args.output or DEFAULT_OUTPUT / default_output, research_storage()
        ).resolve()
    )


if __name__ == "__main__":
    main()
