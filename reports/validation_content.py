"""Present chronological and resampling validation evidence."""

from reports.model import Chart, Section, interval, number
from research_engine.pipeline import Research
from validation.ledger import OOS_CONTAMINATED

_MINIMUM_COMPARABLE_TRIALS = 2

_WALK_COLUMNS = (
    "Train start",
    "Train end",
    "Test start",
    "Test end",
    "Test CAGR",
    "Test Sharpe",
)
_MONTE_CARLO_CHART_PATHS = 80


def _holdout_lines(result: Research) -> tuple[str, ...]:
    days = result.market.dates
    oos = result.holdout.metrics
    if result.holdout.contaminated:
        return (OOS_CONTAMINATED, "Final holdout metrics were withheld.")
    if oos is None:
        return ("Final holdout metrics are unavailable.",)
    return (
        f"{days[result.development_end]} to {days[-1]} · {oos.trade_count} trades.",
        f"CAGR: {number(oos.cagr, percent=True)}. Sharpe: {number(oos.sharpe)}.",
        "Replayed stored holdout."
        if result.holdout.reused
        else "First protected holdout release.",
    )


def _walk_section(result: Research) -> Section:
    days = result.market.dates
    walks = tuple(
        (
            str(days[row.train_start]),
            str(days[row.test_start - 1]),
            str(days[row.test_start]),
            str(days[row.test_end - 1]),
            number(row.metrics.cagr, percent=True),
            number(row.metrics.sharpe),
        )
        for row in result.walk
    )
    return Section(
        "Walk-Forward Results",
        () if walks else ("Insufficient history for a complete rolling window.",),
        (_WALK_COLUMNS, *walks) if walks else (),
    )


def _monte_carlo_section(result: Research) -> Section:
    mc = result.monte_carlo
    paths = mc.curves[:_MONTE_CARLO_CHART_PATHS]
    unit = "sessions" if result.strategy.risk else "trades"
    return Section(
        "Monte Carlo Results",
        (
            f"Permuted paths by {unit}: {len(mc.curves):,}. 95% maximum drawdown interval: "
            f"{interval(mc.drawdown, percent=True)}.",
            f"95% losing-streak interval: {interval(mc.losing_streak)} {unit}.",
        ),
        chart=Chart(tuple(range(len(paths[0]))), paths, "Growth of one unit")
        if paths
        else None,
    )


def validation_sections(result: Research) -> tuple[Section, ...]:
    """Describe the walk-forward, holdout and resampling evidence."""
    sample = (
        "five-session portfolio blocks and independently sampled lots"
        if result.strategy.risk
        else "completed trade blocks"
    )
    return (
        _walk_section(result),
        _sensitivity_section(result),
        Section("Out-of-Sample Results", _holdout_lines(result)),
        _monte_carlo_section(result),
        Section(
            "Bootstrap Results",
            (
                f"Performance Metrics shows 95% equal-tail intervals from resampled {sample}.",
                "Sparse trades and dependence limit the precision of these intervals.",
            ),
        ),
    )


def _sensitivity_section(result: Research) -> Section:
    grid = result.window_grid
    if len(grid) < _MINIMUM_COMPARABLE_TRIALS:
        return Section(
            "Parameter Sensitivity",
            ("No distinct valid neighboring rule windows were available.",),
        )
    scales = tuple(f"{scale:g}x" for scale, _ in grid)
    rows = tuple(
        (
            label,
            number(metrics.sharpe),
            number(metrics.cagr, percent=True),
            str(metrics.trade_count),
        )
        for label, (_, metrics) in zip(scales, grid, strict=True)
    )
    return Section(
        "Parameter Sensitivity",
        (
            "Development only. 1x is the submitted strategy. Nearby indicator windows are rounded to whole sessions. These trials do not select a new strategy.",
        ),
        (("Rule window scale", "Sharpe", "CAGR", "Trades"), *rows),
        Chart(
            scales,
            (tuple(metrics.sharpe for _, metrics in grid),),
            "Development Sharpe",
        ),
    )
