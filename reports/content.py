"""Build all report sections from measured pipeline outputs."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import fields
from statistics import fmean, stdev

from backtest.engine import Trade
from backtest.options import OPTION_ALLOCATION, OPTION_EXPIRY_SESSIONS, RISK_FREE_RATE
from backtest.statistics import SESSIONS_PER_YEAR, Metrics, daily_returns, drawdowns
from codegen.signals import SignalTrace
from dsl.risk import Risk as RiskSettings
from dsl.rules import Strategy
from reports.integrity import audit_sections, development_equity, development_trace
from reports.model import Chart as Chart
from reports.model import Section as Section
from reports.model import interval as _interval
from reports.model import number as _number
from reports.validation_content import validation_sections
from research_engine.market_data import SYNTHETIC_BANNER
from research_engine.pipeline import Research
from research_engine.regimes import TREND_DESCRIPTION
from risk.analysis import Risk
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


def markdown_heading(
    title: str, heading: str, *, kind: str = "Research Report"
) -> tuple[str, ...]:
    """Build the shared Markdown frontmatter, title and research notice."""
    return (
        "---",
        f"type: {kind}",
        f"title: {title}",
        "---",
        f"# {heading}",
        "",
        NOTICE,
        "",
    )


def _metrics(metrics: Metrics, intervals: dict[str, Interval | None]) -> Section:
    rows = [("Metric", "Estimate", "95% bootstrap interval")]
    rows.extend(
        (
            "MAR (full-window Calmar-style)"
            if key.name == "mar"
            else key.name.replace("_", " ").capitalize(),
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
    path = development_equity(result)
    rolling = _roll(daily_returns(path))
    return (
        Section("Equity Curve", chart=Chart(x, (equity,), "Growth of one unit")),
        Section(
            "Drawdown Analysis",
            chart=Chart(x, (tuple(drawdowns(path)[-len(x) :]),), "Drawdown", True),
        ),
        Section(
            "Trade Distribution",
            chart=Chart((), (returns,), "Trade return", True, True),
        ),
        Section(
            "Rolling Sharpe",
            ("Trailing 63-session estimate.",),
            chart=Chart(x[len(x) - len(rolling) :], (rolling,), "Sharpe"),
        ),
    )


def _benchmark_rows(result: Research, random_label: str) -> tuple[tuple[str, ...], ...]:
    b = result.benchmarks
    underlying_label = (
        "Buy-and-hold (not like-for-like)" if b.buy_and_hold_context else "Buy-and-hold"
    )
    ema = (
        (_number(b.ema.cagr, percent=True), _number(b.ema.sharpe))
        if b.ema
        else ("—", "—")
    )
    return (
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
    )


def _benchmark(result: Research) -> Section:
    b = result.benchmarks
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
        _benchmark_rows(result, random_label),
    )


def _regime_rows(risk: Risk) -> tuple[tuple[str, ...], ...]:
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
    return tuple(table)


def _entry_filter_note(result: Research) -> tuple[str, ...]:
    if result.strategy.avoid_adverse_regime:
        excluded = (
            "Bull short"
            if result.strategy.strategy_type == "SHORT_EQUITY"
            else "Bear long"
        )
        return (
            f"Entry filter active: skips new {excluded} entries. Existing positions use their exit rules. "
            "Sideways and Warm-up entries remain eligible. Benchmarks use their own unfiltered entry rules.",
        )
    return ()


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
    lines.extend(_entry_filter_note(result))
    lines.extend(
        f"Stress {row.start} to {row.end}: underlying {_number(row.market_return, percent=True)}, "
        f"strategy {_number(row.strategy_return, percent=True)}."
        for row in risk.stress_periods
    )
    return Section("Risk Analysis", tuple(lines), _regime_rows(risk))


def _exit_breakdown(trades: Sequence[Trade]) -> tuple[tuple[str, ...], ...]:
    pnl: dict[str, list[float]] = defaultdict(list)
    for trade in trades:
        for fill in trade.fills:
            pnl[fill.reason].append(fill.pnl)
    return tuple(
        (
            reason,
            str(len(values)),
            _number(sum(item > 0 for item in values) / len(values), percent=True),
            _number(fmean(values)),
        )
        for reason, values in sorted(pnl.items())
    )


def _management_notes(
    result: Research, settings: RiskSettings, trades: Sequence[Trade]
) -> tuple[str, ...]:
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
    return tuple(notes)


def _risk_configuration(settings: RiskSettings) -> Section:
    values = settings.model_dump(mode="json", exclude_none=True)
    lines = tuple(
        f"{name.replace('_', ' ').title()} — {value}" for name, value in values.items()
    )
    return Section("Risk Configuration", lines)


def _management(result: Research) -> tuple[Section, ...]:
    settings = result.strategy.risk
    if settings is None:
        return ()
    trades = result.development.trades
    return (
        Section(
            "Risk and Exit Management",
            _management_notes(result, settings, trades),
            (
                ("Exit reason", "Orders", "Win rate", "Avg P&L (INR)"),
                *_exit_breakdown(trades),
            ),
        ),
        _managed_comparison(result),
        _managed_orders(result),
        _risk_configuration(settings),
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


def _limitations(result: Research, modeled: bool) -> Section:
    limits = [
        "Daily bars omit order-book depth, market impact and short borrow costs. Exit orders assume execution at the modeled price.",
        "Comparisons use development data and model assumptions. Repeated hypothesis search makes unadjusted results optimistic.",
        "Selection uses development data. Final holdout results are released once for each lineage.",
    ]
    if result.market.current_constituents:
        limits.append(
            "Survivorship bias applies because the sample uses current index constituents."
        )
    if modeled:
        limits.append(
            f"European Black-Scholes proxy, at-the-money at entry, {OPTION_EXPIRY_SESSIONS} sessions to expiry, "
            f"{RISK_FREE_RATE:.0%} rate, zero dividends, trailing realized volatility, "
            f"and {OPTION_ALLOCATION:.0%} maximum premium allocation per position."
        )
    return Section("Limitations", tuple(limits))


def _managed_execution(strategy: Strategy) -> str:
    risk = strategy.risk
    assert risk is not None
    ex = risk.execution
    liquidity = (
        f"Entries capped at {ex.entry_volume_pct:g}% of prior-session volume."
        if ex.entry_volume_pct is not None
        else "Entry volume cap off."
    )
    return (
        f"{risk.summary()} Slippage {ex.slippage:g} {ex.slippage_unit}, "
        f"brokerage INR {ex.brokerage:g}, and aggregate charges {ex.transaction_pct:g}% per fill. "
        + liquidity
    )


def _trading_rules(strategy: Strategy) -> Section:
    execution = (
        _managed_execution(strategy)
        if strategy.risk
        else (
            f"Next open. Fees {strategy.parameters.costs_bps:g} bps. "
            f"Slippage {strategy.parameters.slippage_bps:g} bps per fill. "
            "One unlevered long or one 50% notional collateralized short. Terminal liquidation at the close."
        )
    )
    return Section(
        "Trading Rules",
        (
            "Entry — "
            + " OR ".join(
                " AND ".join(branch) for branch in strategy.branches("entry")
            ),
            "Exit — "
            + " OR ".join(" AND ".join(branch) for branch in strategy.branches("exit")),
            execution,
        ),
    )


def _data_sources(result: Research) -> Section:
    market = result.market
    return Section(
        "Data Sources",
        (
            f"{market.provider} · {market.asset} · {market.dates[0]} to {market.dates[-1]}.",
            f"Adjustments — {market.adjustment}. Seed — {result.development.seed}.",
            f"Development ends {market.dates[result.development_end - 1]}. Remaining sessions form final holdout.",
        ),
    )


def _overview(result: Research, modeled: bool) -> tuple[Section, ...]:
    strategy, market = result.strategy, result.market
    banners = tuple(
        text
        for applies, text in (
            (market.synthetic, SYNTHETIC_BANNER),
            (modeled, MODELED_BANNER),
            (result.holdout.contaminated, OOS_CONTAMINATED),
        )
        if applies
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
        _trading_rules(strategy),
        _data_sources(result),
    )


def _assessment_sections(result: Research, modeled: bool) -> tuple[Section, ...]:
    return (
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
        _limitations(result, modeled),
    )


def sections(result: Research, trace: SignalTrace | None = None) -> tuple[Section, ...]:
    """Build the full section list shared by all export paths."""
    modeled = result.strategy.strategy_type.startswith("OPTIONS_")
    return (
        *_overview(result, modeled),
        _metrics(result.development.metrics, result.intervals),
        _benchmark(result),
        *_management(result),
        *audit_sections(
            result, trace if trace is not None else development_trace(result)
        ),
        *_portfolio_charts(result),
        _risk(result),
        *validation_sections(result),
        *_assessment_sections(result, modeled),
    )
