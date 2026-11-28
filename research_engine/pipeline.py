"""Run the verified research stages without leaking final holdout into selection."""

from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from sqlite3 import Connection

from backtest.engine import Result, run_backtest
from backtest.store import connect, save_result
from benchmarks.comparison import Benchmarks, compare
from codegen.signals import generate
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


def _strategy_key(strategy: Strategy) -> str:
    groups: object = tuple(tuple(sorted(repr(parse_comparison(rule)) for rule in group))
                   for group in (strategy.entry_conditions, strategy.exit_conditions))
    if strategy.entry_alternatives or strategy.exit_alternatives:
        branches = tuple(tuple(sorted(tuple(sorted(repr(parse_comparison(rule)) for rule in branch))
                                      for branch in strategy.branches(side))) for side in ("entry", "exit"))
        groups = branches
    key = repr((strategy.parameters.model_dump_json(), groups))
    return key + ":regime-filter" if strategy.avoid_adverse_regime else key


def _trial_identity(strategy: Strategy, market: MarketData, end: int) -> tuple[str, str]:
    quality = "synthetic" if market.synthetic else "market"
    lineage = f"{market.asset}:{strategy.strategy_type}:{quality}"
    sample = (market.provider, market.dates, market.bars[:end])
    return lineage, sha256(repr(sample).encode()).hexdigest()


def _sensitivity(
    db: Connection, lineage: str, sample: str, trial: Trial, strategy: Strategy,
    market: MarketData, base: Result,
) -> tuple[float, Trial]:
    seen = {_strategy_key(strategy)}
    deviations = [0.0]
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
        deviations.append(abs(base.metrics.sharpe - result.metrics.sharpe))
    return max(deviations), latest


def _screened(
    market: MarketData, benchmarks: Benchmarks, walk: tuple[WalkResult, ...],
    holdout: Holdout, corrected: float,
) -> bool:
    oos = holdout.metrics
    return (
        not market.synthetic and not market.current_constituents and not holdout.contaminated
        and benchmarks.verdict == "Outperforms" and corrected <= 0.05
        and oos is not None and oos.cagr > 0 and oos.trade_count >= 5
        and sum(item.metrics.cagr > 0 for item in walk) > len(walk) / 2
    )


def run_research(
    idea: str, market: MarketData, storage: Path, *, seed: int = 42,
    selection_touched_oos: bool = False, asset_override: str | None = None, avoid_adverse_regime: bool = False,
) -> Research:
    """Evaluate the fixed submitted idea, logging nearby development-only trials."""
    strategy = parse_idea(idea, asset_override=asset_override)
    if avoid_adverse_regime:
        strategy = strategy.model_copy(update={"avoid_adverse_regime": True})
    if strategy.asset != market.asset:
        raise ValueError("The idea's asset must match the supplied market")
    source = generate(strategy)
    end = split_index(len(market.bars))
    development = replace(market, bars=market.bars[:end], dates=market.dates[:end])
    lineage, sample = _trial_identity(strategy, market, end)
    with connect(storage) as db:
        init_ledger(db)
        trial = record_trial(db, lineage, f"{sample}:{_strategy_key(strategy)}",
                             selection_touched_oos=selection_touched_oos)
        base = run_backtest(strategy, development.bars, seed)
        run_id = save_result(db, strategy, development, base)
        sensitivity, counts = _sensitivity(db, lineage, sample, trial, strategy, development, base)
        benchmarks = compare(strategy, development.bars, base)
        walk = walk_forward(strategy, development.bars, seed)
        holdout = reveal_holdout(
            db, trial, lambda: run_period(strategy, market.bars, end, len(market.bars), seed).metrics,
        )
    risk = analyze_risk(base, development.bars, development.dates)
    modeled = strategy.strategy_type.startswith("OPTIONS_")
    overfit = assess_overfit(base.metrics, Evidence(
        holdout.metrics, sensitivity, risk.traded_regimes, counts.variant_count,
        market.synthetic, modeled, market.current_constituents, holdout.contaminated,
    ))
    corrected = adjusted_probability(benchmarks.random_p, counts.variant_count)
    grade = research_grade(
        base.metrics, overfit,
        passes_validation=_screened(market, benchmarks, walk, holdout, corrected) and not modeled,
    )
    return Research(
        idea, strategy, source, market, end, base, run_id, benchmarks, walk, holdout,
        monte_carlo([trade.net_return for trade in base.trades], seed=seed), bootstrap(base),
        risk, overfit, suggestions(base.metrics, risk), grade, counts.attempt_count,
        counts.variant_count, corrected, sensitivity,
    )
