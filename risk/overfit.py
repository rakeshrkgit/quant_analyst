"""Explain heuristic overfit risk and enforce evidence thresholds."""

from dataclasses import dataclass

from backtest.statistics import Metrics
from validation.ledger import OOS_CONTAMINATED

MINIMUM_TRADES = 30
HIGH_RISK_SCORE = 60


@dataclass(frozen=True)
class Evidence:
    """Independent inputs to the overfit heuristic."""

    oos: Metrics | None = None
    sensitivity: float = 0.0
    regimes: int = 3
    variants: int = 1
    synthetic: bool = False
    modeled: bool = False
    survivorship: bool = False
    contaminated: bool = False
    risk_parameters: int = 0


@dataclass(frozen=True)
class Overfit:
    """Bounded risk score and human-readable contributing findings."""

    score: int
    reasons: tuple[str, ...]


def _performance_flags(
    metrics: Metrics, evidence: Evidence
) -> tuple[tuple[bool, int, str], ...]:
    factor = metrics.profit_factor
    outlier = factor >= 3 if factor is not None else metrics.win_rate > 0
    oos = evidence.oos
    degradation = oos is not None and metrics.sharpe - oos.sharpe >= 1
    return (
        (metrics.trade_count < MINIMUM_TRADES, 30, "Low sample size"),
        (metrics.trade_count < 10, 15, "Very sparse trading evidence"),
        (outlier, 35, "Profit-factor outlier"),
        (degradation, 25, "Out-of-sample degradation"),
        (evidence.sensitivity >= 0.75, 15, "Parameter sensitivity"),
        (evidence.regimes < 2, 10, "Narrow market regime participation"),
    )


def assess_overfit(metrics: Metrics, evidence: Evidence) -> Overfit:
    """Score observable warning signs without interpreting the score as a probability."""
    flags = (
        *_performance_flags(metrics, evidence),
        (evidence.variants >= 10, 10, "Many evaluated variants"),
        (evidence.risk_parameters >= 5, 10, "Multiple configurable risk parameters"),
        (evidence.synthetic, 15, "Synthetic evidence only"),
        (evidence.modeled, 10, "Modeled option prices lower confidence"),
        (evidence.survivorship, 15, "Survivorship bias from current constituents"),
        (evidence.contaminated, 40, OOS_CONTAMINATED),
    )
    return Overfit(
        min(100, sum(weight for present, weight, _ in flags if present)),
        tuple(reason for present, _, reason in flags if present),
    )


def research_grade(
    metrics: Metrics, assessment: Overfit, *, passes_validation: bool
) -> str:
    """Withhold a grade on sparse evidence and require both gates for a pass."""
    if metrics.trade_count < MINIMUM_TRADES:
        return "insufficient evidence"
    if passes_validation and assessment.score < 40:
        return "Screening passed"
    return "Further validation warranted"
