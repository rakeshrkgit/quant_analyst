"""Build all report sections from measured pipeline outputs."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, fields
from statistics import fmean, stdev

from backtest.options import OPTION_ALLOCATION, OPTION_EXPIRY_SESSIONS, RISK_FREE_RATE
from backtest.statistics import SESSIONS_PER_YEAR, Metrics, daily_returns, drawdowns
from research_engine.market_data import SYNTHETIC_BANNER
from research_engine.pipeline import Research
from research_engine.regimes import TREND_DESCRIPTION
from risk.overfit import HIGH_RISK_SCORE, MINIMUM_TRADES
from validation.ledger import OOS_CONTAMINATED
from validation.resampling import Interval

TITLE = "Quantitative Research Report"
NOTICE = "Research output only. Not investment advice."
MODELED_BANNER = "MODELED OPTION PRICES - not historical quotes"
_PERCENT = {
    "cagr",
    "total_return",
    "annual_return",
    "win_rate",
    "max_drawdown",
    "average_trade",
}


@dataclass(frozen=True)
class Chart:
    """Data and axis format shared by HTML and PDF charts."""

    x: tuple[str | int, ...]
    paths: tuple[tuple[float, ...], ...]
    y_axis: str
    percent: bool = False
    histogram: bool = False


@dataclass(frozen=True)
class Section:
    """One report section with text, an optional table and an optional chart."""

    title: str
    text: tuple[str, ...] = ()
    table: tuple[tuple[str, ...], ...] = ()
    chart: Chart | None = None


def _number(value: float | None, *, percent: bool = False) -> str:
    if value is None:
        return "Unavailable"
    return f"{value:.2%}" if percent else f"{value:.4g}"


def _interval(value: Interval | None, *, percent: bool = False) -> str:
    return (
        f"{_number(value.low, percent=percent)} to {_number(value.high, percent=percent)}"
        if value is not None
        else "Unavailable"
    )


def _metrics(metrics: Metrics, intervals: dict[str, Interval | None]) -> Section:
    rows = [("Metric", "Estimate", "95% bootstrap interval")]
    rows.extend(
        (
            key.name.replace("_", " ").capitalize(),
            _number(getattr(metrics, key.name), percent=key.name in _PERCENT),
            _interval(intervals.get(key.name), percent=key.name in _PERCENT),
        )
        for key in fields(Metrics)
    )
    return Section("Performance Metrics", table=tuple(rows))


def _roll(values: Sequence[float]) -> tuple[float, ...]:
    estimates = []
    for end in range(63, len(values) + 1):
        window = values[end - 63 : end]
        deviation = stdev(window)
        estimates.append(
            fmean(window) / deviation * SESSIONS_PER_YEAR**0.5 if deviation else 0.0
        )
    return tuple(estimates)


def _portfolio_charts(result: Research) -> tuple[Section, ...]:
    x: tuple[str | int, ...] = tuple(
        day.isoformat() for day in result.market.dates[: result.development_end]
    )
    equity = result.development.equity
    returns = tuple(trade.net_return for trade in result.development.trades)
    rolling = _roll(daily_returns(equity))
    return (
        Section("Equity Curve", chart=Chart(x, (equity,), "Growth of one unit")),
        Section(
            "Drawdown Analysis",
            chart=Chart(x, (tuple(drawdowns(equity)),), "Drawdown", True),
        ),
        Section(
            "Trade Distribution",
            chart=Chart((), (returns,), "Trade return", True, True),
        ),
        Section(
            "Rolling Sharpe",
            ("Trailing 63-session estimate.",),
            chart=Chart(x[63:], (rolling,), "Sharpe"),
        ),
    )


def _benchmark(result: Research) -> Section:
    b = result.benchmarks
    underlying_label = (
        "Buy-and-hold (not like-for-like)" if b.buy_and_hold_context else "Buy-and-hold"
    )
    ema = (
        (_number(b.ema.cagr, percent=True), _number(b.ema.sharpe))
        if b.ema
        else ("—", "—")
    )
    random_label = (
        "Shuffled entry signals"
        if result.strategy.risk
        else "Matched random strategies"
    )
    return Section(
        "Benchmark Comparison",
        (
            f"Verdict — {b.verdict}. CAGR improvement: {'yes' if b.assessment.return_improved else 'no'}. "
            f"Risk-adjusted improvement: {'yes' if b.assessment.risk_adjusted_improved else 'no'}.",
            f"{random_label}: {b.random_runs:,}. CAGR percentile: {b.cagr_percentile:.1f}. "
            f"Sharpe percentile: {b.sharpe_percentile:.1f}.",
            f"Empirical upper-tail p: {b.random_p:.4g}. Bonferroni-adjusted p: {result.adjusted_p:.4g}. "
            "The unadjusted figure is optimistic when selecting among evaluated variants.",
        ),
        (
            ("Comparator", "CAGR", "Sharpe"),
            (
                underlying_label,
                _number(b.buy_and_hold.cagr, percent=True),
                _number(b.buy_and_hold.sharpe),
            ),
            (b.ema_note, *ema),
            (
                f"{random_label} median",
                _number(b.random_median_cagr, percent=True),
                _number(b.random_median_sharpe),
            ),
        ),
    )


def _validation(result: Research) -> tuple[Section, ...]:
    days = result.market.dates
    walks = tuple(
        (
            str(days[row.train_start]),
            str(days[row.test_start - 1]),
            str(days[row.test_start]),
            str(days[row.test_end - 1]),
            _number(row.metrics.cagr, percent=True),
            _number(row.metrics.sharpe),
        )
        for row in result.walk
    )
    oos = result.holdout.metrics
    holdout: tuple[str, ...]
    if result.holdout.contaminated:
        holdout = (OOS_CONTAMINATED, "Final holdout metrics were withheld.")
    elif oos is None:
        holdout = ("Final holdout metrics are unavailable.",)
    else:
        holdout = (
            f"{days[result.development_end]} to {days[-1]} · {oos.trade_count} trades.",
            f"CAGR: {_number(oos.cagr, percent=True)}. Sharpe: {_number(oos.sharpe)}.",
            "Replayed stored holdout."
            if result.holdout.reused
            else "First protected holdout release.",
        )
    mc = result.monte_carlo
    paths = mc.curves[:80]
    unit = "sessions" if result.strategy.risk else "trades"
    sample = (
        "five-session portfolio blocks and independently sampled lots"
        if result.strategy.risk
        else "completed trade blocks"
    )
    return (
        Section(
            "Walk-Forward Results",
            () if walks else ("Insufficient history for a complete rolling window.",),
            (
                (
                    "Train start",
                    "Train end",
                    "Test start",
                    "Test end",
                    "Test CAGR",
                    "Test Sharpe",
                ),
                *walks,
            )
            if walks
            else (),
        ),
        Section("Out-of-Sample Results", holdout),
        Section(
            "Monte Carlo Results",
            (
                f"Permuted paths by {unit}: {len(mc.curves):,}. 95% maximum drawdown interval: "
                f"{_interval(mc.drawdown, percent=True)}.",
                f"95% losing-streak interval: {_interval(mc.losing_streak)} {unit}.",
            ),
            chart=Chart(tuple(range(len(paths[0]))), paths, "Growth of one unit")
            if paths
            else None,
        ),
        Section(
            "Bootstrap Results",
            (
                f"Performance Metrics shows 95% equal-tail intervals from resampled {sample}.",
                "Sparse trades and dependence limit the precision of these intervals.",
            ),
        ),
    )


def _risk(result: Research) -> Section:
    risk = result.risk
    lines = [
        TREND_DESCRIPTION,
        "Volatility uses the prior 20 daily returns. Annualized volatility of at least 20% is High. "
        "Decades use the session date. Conditional CAGR compounds the returns in each segment "
        "and annualizes them using that segment’s session count.",
        f"Top three winning trades' share of gross gains: {_number(risk.top_trade_share, percent=True)}.",
        f"Worst losing streak: {risk.worst_losing_streak} trades. Sector analysis: {risk.sector}.",
        "Largest trade losses: "
        + (
            ", ".join(_number(loss, percent=True) for loss in risk.worst_losses)
            if risk.worst_losses
            else "None observed"
        )
        + ".",
    ]
    if result.strategy.avoid_adverse_regime:
        excluded = (
            "Bull short"
            if result.strategy.strategy_type == "SHORT_EQUITY"
            else "Bear long"
        )
        lines.append(
            f"Entry filter active: skips new {excluded} entries. Existing positions use their exit rules. "
            "Sideways and Warm-up entries remain eligible. Benchmarks use their own unfiltered entry rules."
        )
    lines.extend(
        f"Stress {row.start} to {row.end}: underlying {_number(row.market_return, percent=True)}, "
        f"strategy {_number(row.strategy_return, percent=True)}."
        for row in risk.stress_periods
    )
    table = [("Dimension", "Segment", "Sessions", "Conditional CAGR")]
    for dimension, rows in (
        ("Market regime", risk.by_regime),
        ("Volatility", risk.by_volatility),
        ("Decade", risk.by_decade),
    ):
        table.extend(
            (dimension, row.label, str(row.sessions), _number(row.cagr, percent=True))
            for row in rows
        )
    return Section("Risk Analysis", tuple(lines), tuple(table))


def _management(result: Research) -> tuple[Section, ...]:
    settings = result.strategy.risk
    if settings is None:
        return ()
    trades = result.development.trades
    pnl: dict[str, list[float]] = defaultdict(list)
    for trade in trades:
        for fill in trade.fills:
            pnl[fill.reason].append(fill.pnl)
    multiples = [trade.r_multiple for trade in trades if trade.r_multiple is not None]
    held = [
        trade.exit_bar
        - trade.entry_bar
        + (settings.execution.entry_fill == "next_bar_open")
        for trade in trades
    ]
    notes = [
        settings.summary(),
        f"Risk schema v{settings.version}. Risk parameter count: {settings.parameter_count()}.",
        "Gaps through resting levels fill at the open. Stops ratchet after the close for the following session.",
        "Exit orders include partial fills. Average exit P&L excludes entry fees. R uses net trade P&L.",
        f"Average R {_number(fmean(multiples) if multiples else None)}. "
        f"Average holding period {_number(fmean(held) if held else None)} trading sessions.",
        *settings.warnings(),
        *result.development.risk_notes,
    ]
    if result.development.ambiguous_bars:
        notes.append(
            f"Daily OHLC ambiguity affected {result.development.ambiguous_bars} lot-bar events. "
            f"Priority: {settings.execution.ambiguity}."
        )
    breakdown = tuple(
        (
            reason,
            str(len(values)),
            _number(sum(item > 0 for item in values) / len(values), percent=True),
            _number(fmean(values)),
        )
        for reason, values in sorted(pnl.items())
    )
    return (
        Section(
            "Risk and Exit Management",
            tuple(notes),
            (("Exit reason", "Orders", "Win rate", "Avg P&L (INR)"), *breakdown),
        ),
        _managed_comparison(result),
        _managed_orders(result),
        Section(
            "Risk Configuration",
            tuple(
                f"{name.replace('_', ' ').title()} — {value}"
                for name, value in settings.model_dump(
                    mode="json", exclude_none=True
                ).items()
            ),
        ),
    )


def _managed_comparison(result: Research) -> Section:
    base, control = result.development.metrics, result.rules_only
    candidates = [("With management", base)]
    if control is not None:
        candidates.append(("Rules only", control))
    candidates.extend(
        (f"Stop {value:g}", metrics) for value, metrics in result.stop_grid
    )
    rows = tuple(
        (
            name,
            _number(metrics.cagr, percent=True),
            _number(metrics.sharpe),
            _number(metrics.max_drawdown, percent=True),
            str(metrics.trade_count),
        )
        for name, metrics in candidates
    )
    return Section(
        "Development Risk Comparison",
        (
            "Rules-only uses legacy sizing and costs. Nearby stop values are fixed development trials.",
            "Random benchmarks shuffle entry signals with the same management. Realised exposure and durations can differ.",
        ),
        (("Scenario", "CAGR", "Sharpe", "Max drawdown", "Trades"), *rows),
    )


def _managed_orders(result: Research) -> Section:
    dates = result.market.dates
    rows = tuple(
        (
            str(dates[trade.entry_bar]),
            str(dates[fill.bar]),
            fill.reason,
            _number(fill.price),
            _number(fill.quantity),
            _number(trade.mae, percent=True),
            _number(trade.mfe, percent=True),
        )
        for trade in result.development.trades
        for fill in trade.fills
    )
    return Section(
        "Managed Trade Fills",
        (
            "Excursions use observable session extremes while the lot remains open. "
            "For a terminal intraday fill, only the open and known fills count on that session.",
        ),
        (("Entry date", "Exit date", "Reason", "Fill", "Qty", "MAE", "MFE"), *rows),
    )


def sections(result: Research) -> tuple[Section, ...]:
    """Build the full section list shared by all export paths."""
    strategy, market = result.strategy, result.market
    modeled = strategy.strategy_type.startswith("OPTIONS_")
    banners = tuple(
        text
        for applies, text in (
            (market.synthetic, SYNTHETIC_BANNER),
            (modeled, MODELED_BANNER),
            (result.holdout.contaminated, OOS_CONTAMINATED),
        )
        if applies
    )
    limits = [
        "Daily bars omit intraday execution and liquidity constraints. Short borrow availability and fees are unmodeled.",
        "Comparisons use development data and model assumptions. Repeated hypothesis search makes unadjusted results optimistic.",
        "Selection uses development data. Final holdout results are released once for each lineage.",
    ]
    if market.current_constituents:
        limits.append(
            "Survivorship bias applies because the sample uses current index constituents."
        )
    if modeled:
        limits.append(
            f"European Black-Scholes proxy, at-the-money at entry, {OPTION_EXPIRY_SESSIONS} sessions to expiry, "
            f"{RISK_FREE_RATE:.0%} rate, zero dividends, trailing realized volatility, "
            f"and {OPTION_ALLOCATION:.0%} maximum premium allocation per position."
        )
    execution = (
        strategy.risk.summary()
        if strategy.risk
        else (
            f"Next open. Fees {strategy.parameters.costs_bps:g} bps. "
            f"Slippage {strategy.parameters.slippage_bps:g} bps per fill. "
            "One unlevered long or one 50% notional collateralized short. Terminal liquidation at the close."
        )
    )
    return (
        Section(
            "Executive Summary",
            (
                *banners,
                f"Research grade — {result.grade}.",
                f"Benchmark verdict — {result.benchmarks.verdict}. Overfit risk — {result.overfit.score}/100.",
            ),
        ),
        Section(
            "Strategy Description",
            (result.idea, f"{strategy.asset} · {strategy.strategy_type}."),
        ),
        Section(
            "Trading Rules",
            (
                "Entry — "
                + " OR ".join(
                    " AND ".join(branch) for branch in strategy.branches("entry")
                ),
                "Exit — "
                + " OR ".join(
                    " AND ".join(branch) for branch in strategy.branches("exit")
                ),
                execution,
            ),
        ),
        Section(
            "Data Sources",
            (
                f"{market.provider} · {market.asset} · {market.dates[0]} to {market.dates[-1]}.",
                f"Adjustments — {market.adjustment}. Seed — {result.development.seed}.",
                f"Development ends {market.dates[result.development_end - 1]}. Remaining sessions form final holdout.",
            ),
        ),
        _metrics(result.development.metrics, result.intervals),
        _benchmark(result),
        *_management(result),
        *_portfolio_charts(result),
        _risk(result),
        *_validation(result),
        Section(
            "Overfitting Assessment",
            (
                f"Heuristic score {result.overfit.score}/100. High-risk threshold {HIGH_RISK_SCORE}.",
                f"Trials logged: {result.attempt_count}. Distinct hypotheses: {result.variant_count}. "
                f"Nearby-parameter Sharpe sensitivity: {result.sensitivity:.3f}.",
                *(result.overfit.reasons or ("No heuristic warning triggered.",)),
            ),
        ),
        Section(
            "Suggested Improvements",
            result.suggestions or ("No rule-based research change triggered.",),
        ),
        Section(
            "Final Recommendation",
            (
                f"{result.grade}. Minimum evidence before grading: {MINIMUM_TRADES} completed trades.",
                "Use these findings to inform further research and independent validation.",
            ),
        ),
        Section("Limitations", tuple(limits)),
    )
