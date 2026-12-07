"""Run the verified research stages without leaking final holdout into selection."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from sqlite3 import Connection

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
    for scale in (0.9, 1.1):
        candidate = vary_windows(strategy, scale)
        key = _strategy_key(candidate)
        if key in seen or not validate(candidate).valid:
            continue
        seen.add(key)
        latest = record_trial(db, lineage, f"{sample}:{key}")
        result = run_backtest(candidate, market.bars, base.seed)
        save_result(db, candidate, market, result)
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
        and corrected <= 0.05
        and oos is not None
        and oos.cagr > 0
        and oos.trade_count >= 5
        and sum(item.metrics.cagr > 0 for item in walk) > len(walk) / 2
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
    counts = record_trial(db, lineage, f"{sample}:{_strategy_key(control)}")
    rules_only = run_backtest(control, market.bars, base.seed)
    save_result(db, control, market, rules_only)
    stop = risk.stop
    if not risk.sensitivity or stop is None:
        return rules_only.metrics, (), counts
    grid = [(stop.value, base.metrics)]
    for value in sorted({stop.value * 0.8, min(100, stop.value * 1.2)} - {stop.value}):
        candidate = strategy.model_copy(
            update={
                "risk": risk.model_copy(
                    update={
                        "stop": stop.model_copy(update={"value": value}),
                    }
                )
            }
        )
        if not validate(candidate).valid:
            continue
        counts = record_trial(db, lineage, f"{sample}:{_strategy_key(candidate)}")
        result = run_backtest(candidate, market.bars, base.seed)
        save_result(db, candidate, market, result)
        grid.append((value, result.metrics))
    return rules_only.metrics, tuple(sorted(grid)), counts


@dataclass(frozen=True)
class _Evaluation:
    base: Result
    run_id: int
    benchmarks: Benchmarks
    walk: tuple[WalkResult, ...]
    holdout: Holdout
    counts: Trial
    sensitivity: float
    rules_only: Metrics | None
    stop_grid: tuple[tuple[float, Metrics], ...]
    window_grid: tuple[tuple[float, Metrics], ...]


def _grid_sensitivity(base: Result, grid: tuple[tuple[float, Metrics], ...]) -> float:
    return max(
        *(abs(base.metrics.sharpe - metrics.sharpe) for _, metrics in grid),
        0,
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
        base = run_backtest(strategy, development.bars, seed)
        run_id = save_result(db, strategy, development, base)
        window_grid, counts = _sensitivity(
            db, lineage, sample, trial, strategy, development, base
        )
        rules_only, stop_grid, counts = _stop_comparison(
            db, lineage, sample, strategy, development, base, counts
        )
        sensitivity = _grid_sensitivity(base, (*window_grid, *stop_grid))
        benchmarks = compare(strategy, development.bars, base)
        walk = walk_forward(strategy, development.bars, seed)
        holdout = reveal_holdout(
            db,
            trial,
            lambda: (
                run_period(strategy, market.bars, end, len(market.bars), seed).metrics
            ),
        )
    return _Evaluation(
        base=base,
        run_id=run_id,
        benchmarks=benchmarks,
        walk=walk,
        holdout=holdout,
        counts=counts,
        sensitivity=sensitivity,
        rules_only=rules_only,
        stop_grid=stop_grid,
        window_grid=window_grid,
    )


def _grade_evidence(
    strategy: Strategy,
    market: MarketData,
    result: _Evaluation,
    risk: Risk,
    risk_settings: RiskSettings | None,
) -> tuple[Overfit, float, str]:
    base, counts, holdout = result.base, result.counts, result.holdout
    benchmarks, walk = result.benchmarks, result.walk
    modeled = strategy.strategy_type.startswith("OPTIONS_")
    overfit = assess_overfit(
        base.metrics,
        Evidence(
            holdout.metrics,
            result.sensitivity,
            risk.traded_regimes,
            counts.variant_count,
            market.synthetic,
            modeled,
            market.current_constituents,
            holdout.contaminated,
            risk_settings.parameter_count() if risk_settings else 0,
        ),
    )
    corrected = adjusted_probability(benchmarks.random_p, counts.variant_count)
    grade = research_grade(
        base.metrics,
        overfit,
        passes_validation=_screened(market, benchmarks, walk, holdout, corrected)
        and not modeled,
    )
    return overfit, corrected, grade


def _assemble_research(
    idea: str,
    strategy: Strategy,
    source: str,
    market: MarketData,
    development: MarketData,
    result: _Evaluation,
    risk_settings: RiskSettings | None,
) -> Research:
    base = result.base
    holdout, counts = result.holdout, result.counts
    benchmarks, walk = result.benchmarks, result.walk
    risk = analyze_risk(base, development.bars, development.dates)
    overfit, corrected, grade = _grade_evidence(
        strategy, market, result, risk, risk_settings
    )
    moves = (
        daily_returns((1.0, *base.equity))
        if risk_settings
        else [trade.net_return for trade in base.trades]
    )
    intervals = bootstrap_portfolio(base) if risk_settings else bootstrap(base)
    return Research(
        idea=idea,
        strategy=strategy,
        source=source,
        market=market,
        development_end=len(development.bars),
        development=base,
        run_id=result.run_id,
        benchmarks=benchmarks,
        walk=walk,
        holdout=holdout,
        monte_carlo=monte_carlo(moves, seed=base.seed),
        intervals=intervals,
        risk=risk,
        overfit=overfit,
        suggestions=suggestions(base.metrics, risk),
        grade=grade,
        attempt_count=counts.attempt_count,
        variant_count=counts.variant_count,
        adjusted_p=corrected,
        sensitivity=result.sensitivity,
        rules_only=result.rules_only,
        stop_grid=result.stop_grid,
        window_grid=result.window_grid,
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
