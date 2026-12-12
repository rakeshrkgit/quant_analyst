"""Run the verified research stages without leaking final holdout into selection."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from sqlite3 import Connection
from typing import TypedDict

from backtest.engine import Result, run_backtest
from backtest.statistics import Metrics, daily_returns
from backtest.store import connect, save_result
from benchmarks.comparison import Benchmarks, compare
from codegen.signals import generate
from dsl.risk import Risk as RiskSettings
from dsl.rules import Strategy, parse_comparison, parse_idea, validate, vary_windows
from research_engine.market_data import MarketData
from risk.analysis import Risk, analyze_risk, suggestions
from risk.overfit import Evidence, Overfit, assess_overfit, research_grade
from validation.ledger import Holdout, Trial, init_ledger, record_trial, reveal_holdout
from validation.resampling import (
    Interval,
    MonteCarlo,
    adjusted_probability,
    bootstrap,
    bootstrap_portfolio,
    monte_carlo,
)
from validation.windows import WalkResult, run_period, split_index, walk_forward

_SCREENING_ADJUSTED_P_MAX = 0.05
_MINIMUM_OOS_TRADES = 5
_NEARBY_WINDOW_SCALES = (0.9, 1.1)
_STOP_DISTANCE_SCALES = (0.8, 1.2)
_MAX_STOP_DISTANCE_PERCENT = 100


@dataclass(frozen=True)
class Research:
    """One complete pipeline evaluation with isolated development evidence."""

    idea: str
    strategy: Strategy
    source: str
    market: MarketData
    development_end: int
    development: Result
    run_id: int
    benchmarks: Benchmarks
    walk: tuple[WalkResult, ...]
    holdout: Holdout
    monte_carlo: MonteCarlo
    intervals: dict[str, Interval | None]
    risk: Risk
    overfit: Overfit
    suggestions: tuple[str, ...]
    grade: str
    attempt_count: int
    variant_count: int
    adjusted_p: float
    sensitivity: float
    rules_only: Metrics | None = None
    stop_grid: tuple[tuple[float, Metrics], ...] = ()
    window_grid: tuple[tuple[float, Metrics], ...] = ()


def _ordered_rules(group: Sequence[str]) -> tuple[str, ...]:
    return tuple(sorted(repr(parse_comparison(rule)) for rule in group))


def _strategy_key(strategy: Strategy) -> str:
    groups: object = tuple(
        _ordered_rules(group)
        for group in (strategy.entry_conditions, strategy.exit_conditions)
    )
    if strategy.entry_alternatives or strategy.exit_alternatives:
        branches = tuple(
            tuple(sorted(_ordered_rules(branch) for branch in strategy.branches(side)))
            for side in ("entry", "exit")
        )
        groups = branches
    key = repr((strategy.parameters.model_dump_json(), groups))
    if strategy.risk is not None:
        key += ":risk:" + strategy.risk.model_dump_json(
            exclude={
                "sensitivity": True,
                # Keep historical identities for risk settings with capacity disabled.
                "execution": {"entry_volume_pct"}
                if strategy.risk.execution.entry_volume_pct is None
                else set(),
            }
        )
    return key + ":regime-filter" if strategy.avoid_adverse_regime else key


def _trial_identity(
    strategy: Strategy, market: MarketData, end: int
) -> tuple[str, str]:
    quality = "synthetic" if market.synthetic else "market"
    lineage = f"{market.asset}:{strategy.strategy_type}:{quality}"
    sample = (market.provider, market.dates, market.bars[:end])
    return lineage, sha256(repr(sample).encode()).hexdigest()


def _record_evaluation(
    db: Connection,
    lineage: str,
    sample: str,
    strategy: Strategy,
    market: MarketData,
    seed: int,
) -> tuple[Result, Trial]:
    counts = record_trial(db, lineage, f"{sample}:{_strategy_key(strategy)}")
    result = run_backtest(strategy, market.bars, seed)
    save_result(db, strategy, market, result)
    return result, counts


def _sensitivity(
    db: Connection,
    lineage: str,
    sample: str,
    trial: Trial,
    strategy: Strategy,
    market: MarketData,
    base: Result,
) -> tuple[tuple[tuple[float, Metrics], ...], Trial]:
    seen = {_strategy_key(strategy)}
    grid = [(1.0, base.metrics)]
    latest = trial
    for scale in _NEARBY_WINDOW_SCALES:
        candidate = vary_windows(strategy, scale)
        key = _strategy_key(candidate)
        if key in seen or not validate(candidate).valid:
            continue
        seen.add(key)
        result, latest = _record_evaluation(
            db, lineage, sample, candidate, market, base.seed
        )
        grid.append((scale, result.metrics))
    return tuple(sorted(grid)), latest


def _eligible_evidence(market: MarketData, holdout: Holdout) -> bool:
    return not (market.synthetic or market.current_constituents or holdout.contaminated)


def _screened(
    market: MarketData,
    benchmarks: Benchmarks,
    walk: tuple[WalkResult, ...],
    holdout: Holdout,
    corrected: float,
) -> bool:
    oos = holdout.metrics
    if not _eligible_evidence(market, holdout):
        return False
    return (
        benchmarks.verdict == "Outperforms"
        and corrected <= _SCREENING_ADJUSTED_P_MAX
        and oos is not None
        and oos.cagr > 0
        and oos.trade_count >= _MINIMUM_OOS_TRADES
        and sum(item.metrics.cagr > 0 for item in walk) > len(walk) / 2
    )


def _scaled_stops(
    strategy: Strategy, risk: RiskSettings
) -> tuple[tuple[float, Strategy], ...]:
    stop = risk.stop
    if stop is None:
        return ()
    low, high = (stop.value * scale for scale in _STOP_DISTANCE_SCALES)
    values = sorted({low, min(_MAX_STOP_DISTANCE_PERCENT, high)} - {stop.value})
    return tuple(
        (
            value,
            strategy.model_copy(
                update={
                    "risk": risk.model_copy(
                        update={"stop": stop.model_copy(update={"value": value})}
                    )
                }
            ),
        )
        for value in values
    )


def _stop_comparison(
    db: Connection,
    lineage: str,
    sample: str,
    strategy: Strategy,
    market: MarketData,
    base: Result,
    counts: Trial,
) -> tuple[Metrics | None, tuple[tuple[float, Metrics], ...], Trial]:
    risk = strategy.risk
    if risk is None:
        return None, (), counts
    control = strategy.model_copy(update={"risk": None})
    rules_only, counts = _record_evaluation(
        db, lineage, sample, control, market, base.seed
    )
    stop = risk.stop
    if not risk.sensitivity or stop is None:
        return rules_only.metrics, (), counts
    grid = [(stop.value, base.metrics)]
    for value, candidate in _scaled_stops(strategy, risk):
        if not validate(candidate).valid:
            continue
        result, counts = _record_evaluation(
            db, lineage, sample, candidate, market, base.seed
        )
        grid.append((value, result.metrics))
    return rules_only.metrics, tuple(sorted(grid)), counts


@dataclass(frozen=True)
class _Development:
    base: Result
    run_id: int
    benchmarks: Benchmarks
    walk: tuple[WalkResult, ...]
    counts: Trial
    sensitivity: float
    rules_only: Metrics | None
    stop_grid: tuple[tuple[float, Metrics], ...]
    window_grid: tuple[tuple[float, Metrics], ...]


@dataclass(frozen=True)
class _Evaluation:
    development: _Development
    holdout: Holdout


def _grid_sensitivity(base: Result, grid: tuple[tuple[float, Metrics], ...]) -> float:
    return max(
        *(abs(base.metrics.sharpe - metrics.sharpe) for _, metrics in grid),
        0,
    )


def _measure_development(
    db: Connection,
    lineage: str,
    sample: str,
    trial: Trial,
    strategy: Strategy,
    development: MarketData,
    seed: int,
) -> _Development:
    base = run_backtest(strategy, development.bars, seed)
    run_id = save_result(db, strategy, development, base)
    window_grid, counts = _sensitivity(
        db, lineage, sample, trial, strategy, development, base
    )
    rules_only, stop_grid, counts = _stop_comparison(
        db, lineage, sample, strategy, development, base, counts
    )
    return _Development(
        base=base,
        run_id=run_id,
        benchmarks=compare(strategy, development.bars, base),
        walk=walk_forward(strategy, development.bars, seed),
        counts=counts,
        sensitivity=_grid_sensitivity(base, (*window_grid, *stop_grid)),
        rules_only=rules_only,
        stop_grid=stop_grid,
        window_grid=window_grid,
    )


def _evaluate_development(
    strategy: Strategy,
    market: MarketData,
    development: MarketData,
    storage: Path,
    seed: int,
    selection_touched_oos: bool,
) -> _Evaluation:
    end = len(development.bars)
    lineage, sample = _trial_identity(strategy, market, end)
    with connect(storage) as db:
        init_ledger(db)
        trial = record_trial(
            db,
            lineage,
            f"{sample}:{_strategy_key(strategy)}",
            selection_touched_oos=selection_touched_oos,
        )
        measured = _measure_development(
            db, lineage, sample, trial, strategy, development, seed
        )
        holdout = reveal_holdout(
            db,
            trial,
            lambda: (
                run_period(strategy, market.bars, end, len(market.bars), seed).metrics
            ),
        )
    return _Evaluation(measured, holdout)


def _overfit_evidence(
    strategy: Strategy,
    market: MarketData,
    result: _Evaluation,
    risk: Risk,
    risk_settings: RiskSettings | None,
) -> Overfit:
    measured = result.development
    base, counts, holdout = measured.base, measured.counts, result.holdout
    modeled = strategy.strategy_type.startswith("OPTIONS_")
    return assess_overfit(
        base.metrics,
        Evidence(
            holdout.metrics,
            measured.sensitivity,
            risk.traded_regimes,
            counts.variant_count,
            market.synthetic,
            modeled,
            market.current_constituents,
            holdout.contaminated,
            risk_settings.parameter_count() if risk_settings else 0,
        ),
    )


def _grade_evidence(
    strategy: Strategy,
    market: MarketData,
    result: _Evaluation,
    risk: Risk,
    risk_settings: RiskSettings | None,
) -> tuple[Overfit, float, str]:
    measured = result.development
    base, counts, holdout = measured.base, measured.counts, result.holdout
    benchmarks, walk = measured.benchmarks, measured.walk
    overfit = _overfit_evidence(strategy, market, result, risk, risk_settings)
    corrected = adjusted_probability(benchmarks.random_p, counts.variant_count)
    grade = research_grade(
        base.metrics,
        overfit,
        passes_validation=_screened(market, benchmarks, walk, holdout, corrected)
        and not strategy.strategy_type.startswith("OPTIONS_"),
    )
    return overfit, corrected, grade


class _RiskOutput(TypedDict):
    monte_carlo: MonteCarlo
    intervals: dict[str, Interval | None]
    risk: Risk
    overfit: Overfit
    suggestions: tuple[str, ...]
    grade: str
    adjusted_p: float


class _TrialOutput(TypedDict):
    attempt_count: int
    variant_count: int
    sensitivity: float
    rules_only: Metrics | None
    stop_grid: tuple[tuple[float, Metrics], ...]
    window_grid: tuple[tuple[float, Metrics], ...]


def _trial_output(measured: _Development) -> _TrialOutput:
    return {
        "attempt_count": measured.counts.attempt_count,
        "variant_count": measured.counts.variant_count,
        "sensitivity": measured.sensitivity,
        "rules_only": measured.rules_only,
        "stop_grid": measured.stop_grid,
        "window_grid": measured.window_grid,
    }


def _risk_output(
    strategy: Strategy,
    market: MarketData,
    development: MarketData,
    result: _Evaluation,
    risk_settings: RiskSettings | None,
) -> _RiskOutput:
    base = result.development.base
    risk = analyze_risk(base, development.bars, development.dates)
    overfit, corrected, grade = _grade_evidence(
        strategy, market, result, risk, risk_settings
    )
    moves = (
        daily_returns((1.0, *base.equity))
        if risk_settings
        else [trade.net_return for trade in base.trades]
    )
    return {
        "risk": risk,
        "overfit": overfit,
        "adjusted_p": corrected,
        "grade": grade,
        "monte_carlo": monte_carlo(moves, seed=base.seed),
        "intervals": bootstrap_portfolio(base) if risk_settings else bootstrap(base),
        "suggestions": suggestions(base.metrics, risk),
    }


def _assemble_research(
    idea: str,
    strategy: Strategy,
    source: str,
    market: MarketData,
    development: MarketData,
    result: _Evaluation,
    risk_settings: RiskSettings | None,
) -> Research:
    measured = result.development
    return Research(
        idea=idea,
        strategy=strategy,
        source=source,
        market=market,
        development_end=len(development.bars),
        development=measured.base,
        run_id=measured.run_id,
        benchmarks=measured.benchmarks,
        walk=measured.walk,
        holdout=result.holdout,
        **_risk_output(strategy, market, development, result, risk_settings),
        **_trial_output(measured),
    )


def run_research(
    idea: str,
    market: MarketData,
    storage: Path,
    *,
    seed: int = 42,
    selection_touched_oos: bool = False,
    asset_override: str | None = None,
    avoid_adverse_regime: bool = False,
    risk_settings: RiskSettings | None = None,
) -> Research:
    """Evaluate the fixed submitted idea, logging nearby development-only trials."""
    strategy = parse_idea(idea, asset_override=asset_override)
    if risk_settings is not None:
        strategy = strategy.model_copy(update={"risk": risk_settings})
    if avoid_adverse_regime:
        strategy = strategy.model_copy(update={"avoid_adverse_regime": True})
    if strategy.asset != market.asset:
        raise ValueError("The idea's asset must match the supplied market")
    source = generate(strategy)
    end = split_index(len(market.bars))
    development = replace(market, bars=market.bars[:end], dates=market.dates[:end])
    result = _evaluate_development(
        strategy, market, development, storage, seed, selection_touched_oos
    )
    return _assemble_research(
        idea, strategy, source, market, development, result, risk_settings
    )
