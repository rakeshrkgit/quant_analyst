from dataclasses import replace
from datetime import date, timedelta

import pytest

from backtest.engine import Result, Trade
from backtest.statistics import summarize
from research_engine.indicators import Bar
from risk.analysis import analyze_risk, suggestions
from risk.overfit import Evidence, assess_overfit, research_grade


def test_small_profitable_sample_is_flagged_and_not_graded() -> None:
    sample = replace(
        summarize([1, 1.35], ()), trade_count=18, profit_factor=3.5, win_rate=0.5
    )
    assessment = assess_overfit(sample, Evidence())
    assert 60 <= assessment.score <= 100
    assert "Low sample size" in assessment.reasons
    assert "Profit-factor outlier" in assessment.reasons
    assert (
        research_grade(sample, assessment, passes_validation=True)
        == "insufficient evidence"
    )


def test_contamination_degradation_trials_and_data_limits_add_risk() -> None:
    metrics = replace(summarize([1, 1.01, 1.03], ()), trade_count=45)
    data = Evidence(
        oos=replace(metrics, sharpe=metrics.sharpe - 2),
        sensitivity=1.0,
        regimes=1,
        variants=12,
        synthetic=True,
        modeled=True,
        survivorship=True,
        contaminated=True,
    )
    assessment = assess_overfit(metrics, data)
    assert assessment.score == 100
    for phrase in (
        "degradation",
        "sensitivity",
        "regime",
        "variants",
        "Synthetic",
        "Modeled",
        "Survivorship",
        "OOS CONTAMINATED",
    ):
        assert any(phrase in reason for reason in assessment.reasons)
    assert (
        research_grade(metrics, assessment, passes_validation=True)
        == "Further validation warranted"
    )
    clean = assess_overfit(metrics, Evidence())
    assert (
        research_grade(metrics, clean, passes_validation=False)
        == "Further validation warranted"
    )
    assert research_grade(metrics, clean, passes_validation=True) == "Screening passed"


def test_risk_concentration_stress_and_improvements() -> None:
    equity = (1.0, 1.3, 1.17, 1.0, 1.0, 1.01, 1.0, 0.99)
    trades = (Trade(1, 1, 0.3), Trade(2, 2, -0.1), Trade(3, 3, -0.145))
    result = Result(
        equity, trades, summarize(equity, [t.net_return for t in trades]), 42
    )
    spots = [100, 101, 102, 99, 95, 93, 92, 91]
    bars = [Bar(spot, spot, spot, spot, 5) for spot in spots]
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(len(spots))]
    risk = analyze_risk(result, bars, days)
    assert risk.top_trade_share == 1.0
    assert risk.worst_losing_streak == 2
    assert risk.worst_losses == (-0.145, -0.1)
    assert risk.stress_periods[0].market_return == pytest.approx(91 / 102 - 1)
    assert risk.by_decade[0].label == "2020s"
    assert any("concentration" in s.lower() for s in suggestions(result.metrics, risk))
    with pytest.raises(ValueError, match="align"):
        analyze_risk(result, bars, days[:-1])


def test_regime_labels_use_trailing_data_and_capture_direction() -> None:
    prices = [
        100 * 1.002**i if i <= 80 else 100 * 1.002**80 * 0.995 ** (i - 80)
        for i in range(170)
    ]
    equity = tuple(1.001**i for i in range(170))
    result = Result(equity, (), summarize(equity, ()), 42)
    bars = [Bar(price, price, price, price, 5) for price in prices]
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(170)]
    risk = analyze_risk(result, bars, days)
    assert {item.label for item in risk.by_regime} >= {"Bull", "Bear", "Warm-up"}
    assert sum(item.sessions for item in risk.by_regime) == 169
    assert risk.top_trade_share is None
