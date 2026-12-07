"""Audit development decisions and make data and execution assumptions visible."""

from csv import writer
from math import ceil
from pathlib import Path
from statistics import fmean

from backtest.statistics import daily_returns
from codegen.signals import SignalTrace, compile_strategy, trace_signals
from reports.model import Section, number
from research_engine.pipeline import Research


def development_trace(result: Research) -> SignalTrace:
    """Trace only development sessions, including input warm-up rows."""
    bars = result.market.bars[: result.development_end]
    return trace_signals(compile_strategy(result.strategy), bars)


def development_equity(result: Research) -> tuple[float, ...]:
    """Use the same opening capital mark as the execution metrics."""
    risk = result.strategy.risk
    equity = result.development.equity
    if risk is not None and risk.execution.entry_fill == "same_bar_close":
        return (1.0, *equity)
    return equity


def write_signal_audit(path: Path, result: Research, trace: SignalTrace) -> None:
    """Write one decision per development session with full-precision inputs."""
    days = result.market.dates[: result.development_end]
    with path.open("w", encoding="utf-8", newline="") as file:
        csv = writer(file)
        csv.writerow(
            (
                "session",
                "raw_entry",
                "raw_exit",
                "eligible_entry",
                "exit",
                *trace.operands,
            )
        )
        csv.writerows(
            (day.isoformat(), *raw, *effective, *values)
            for day, raw, effective, values in zip(
                days, trace.raw, trace.effective, trace.inputs, strict=True
            )
        )


def _prefix_status(result: Research, trace: SignalTrace) -> str:
    bars = result.market.bars[: result.development_end]
    if len(bars) <= 2:
        return "Insufficient development history for a truncation check."
    program = compile_strategy(result.strategy)
    for end in sorted({max(2, len(bars) // 2), len(bars) - 1}):
        prefix = trace_signals(program, bars[:end])
        if not _matches_prefix(trace, prefix, end):
            return "Warning: signal inputs or decisions changed when later development bars were removed."
    return "Passed sampled development truncation checks."


def _matches_prefix(trace: SignalTrace, prefix: SignalTrace, end: int) -> bool:
    # The truncated final bar has no next-session regime label.
    return (
        prefix.inputs == trace.inputs[:end]
        and prefix.raw == trace.raw[:end]
        and prefix.effective[:-1] == trace.effective[: end - 1]
    )


def _membership_status(result: Research) -> str:
    market = result.market
    if market.current_constituents:
        return "Current-constituent selection can omit delisted or departed names."
    if market.synthetic:
        return "Synthetic fixture. Historical membership is inapplicable."
    return "Single series. Point-in-time universe membership was not evaluated."


def _integrity(result: Research, trace: SignalTrace) -> Section:
    market = result.market
    risk = result.strategy.risk
    same_close = risk is not None and risk.execution.entry_fill == "same_bar_close"
    return Section(
        "Backtest Integrity",
        table=(
            ("Check", "Evidence"),
            ("Chronology", "Unique, chronologically ordered OHLCV sessions."),
            ("Look-ahead diagnostic", _prefix_status(result, trace)),
            (
                "Rule entry timing",
                "Modeled same-close execution"
                if same_close
                else "Signal at close, fill at next open",
            ),
            ("Survivorship", _membership_status(result)),
            (
                "Point-in-time prices",
                "Synthetic fixture."
                if market.synthetic
                else "Provider-adjusted history. Historical data vintages and corporate-action availability are unverified.",
            ),
            (
                "Costs",
                "See Trading Rules for configured friction. Market-specific statutory taxes and exchange charges are not independently verified.",
            ),
            (
                "Volume coverage",
                f"{sum(bar.volume <= 0 for bar in market.bars[: result.development_end]):,} development sessions with zero volume.",
            ),
        ),
    )


def _tail_risk(result: Research) -> Section:
    returns = sorted(daily_returns(development_equity(result)))
    count = ceil(len(returns) * 0.05)
    loss = -fmean(returns[:count]) if len(returns) >= 20 else None
    return Section(
        "Historical Tail Risk",
        (
            f"Historical expected shortfall (95%, daily): {number(loss, percent=True)}.",
            "This is the negative mean of the worst 5% of development session returns, rounded up to whole observations. At least 20 returns are required.",
        ),
    )


def audit_sections(result: Research, trace: SignalTrace) -> tuple[Section, ...]:
    """Summarize integrity, tail risk and the downloadable decision audit."""
    conflicts = trace.raw.count((True, True))
    blocked = sum(
        raw[0] and not effective[0]
        for raw, effective in zip(trace.raw, trace.effective, strict=True)
    )
    return (
        _integrity(result, trace),
        _tail_risk(result),
        Section(
            "Signal Audit",
            (
                f"Conflicting rule flags: {conflicts:,} development sessions. Entry flags blocked by the regime filter: {blocked:,}.",
                "The CSV records each development session, full-precision rule operands, and flags before and after regime filtering. A flag does not imply a fill.",
                "Trading Rules shows the original expressions. Suggested Improvements is derived from the reported research checks.",
            ),
        ),
    )
