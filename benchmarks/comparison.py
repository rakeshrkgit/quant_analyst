"""Compare same-period return and risk-adjusted performance against baselines."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from random import Random
from statistics import median
from typing import Literal

from backtest.engine import Result, execute, prepare_execution, run_backtest
from backtest.options import OPTION_EXPIRY_SESSIONS
from backtest.statistics import MINIMUM_BACKTEST_SESSIONS, Metrics
from codegen.signals import Signal, compile_strategy, signals
from dsl.rules import ENTRY, EXIT, Strategy, parse_comparison
from research_engine.indicators import Bar

Verdict = Literal["Outperforms", "Inconclusive", "Underperforms"]
RANDOM_RUNS = 1000


_OUTPERFORMANCE_PERCENTILE = 95
_UNDERPERFORMANCE_PERCENTILE = 5
_RETURN_COMPARISON_TOLERANCE = 1e-12


@dataclass(frozen=True)
class Assessment:
    """Direction of the return and Sharpe comparisons and joint verdict."""

    return_improved: bool
    risk_adjusted_improved: bool
    verdict: Verdict


@dataclass(frozen=True)
class Benchmarks:
    """Comparable results and the empirical random-entry tail probability."""

    buy_and_hold: Metrics
    buy_and_hold_context: bool
    ema: Metrics | None
    ema_note: str
    random_runs: int
    sharpe_percentile: float
    cagr_percentile: float
    random_median_cagr: float
    random_median_sharpe: float
    random_p: float
    assessment: Assessment

    @property
    def verdict(self) -> Verdict:
        """Return the computed joint verdict."""
        return self.assessment.verdict


def assess(
    observed: Metrics,
    reference: Metrics,
    sharpe_percentile: float,
    cagr_percentile: float,
) -> Assessment:
    """Require both comparable metrics and both empirical ranks to agree."""
    returns = observed.cagr - reference.cagr
    risk = observed.sharpe - reference.sharpe
    verdict: Verdict = "Inconclusive"
    if (
        min(returns, risk) > _RETURN_COMPARISON_TOLERANCE
        and min(sharpe_percentile, cagr_percentile) >= _OUTPERFORMANCE_PERCENTILE
    ):
        verdict = "Outperforms"
    if (
        max(returns, risk) < -_RETURN_COMPARISON_TOLERANCE
        and max(sharpe_percentile, cagr_percentile) <= _UNDERPERFORMANCE_PERCENTILE
    ):
        verdict = "Underperforms"
    return Assessment(
        returns > _RETURN_COMPARISON_TOLERANCE,
        risk > _RETURN_COMPARISON_TOLERANCE,
        verdict,
    )


def _sample_intervals(
    spans: list[int], slack: int, rng: Random
) -> list[tuple[int, int]]:
    count = len(spans)
    separators = sorted(rng.sample(range(slack + count), count))
    cursor = 1
    prior = -1
    schedule = []
    for span, separator in zip(spans, separators, strict=True):
        cursor += separator - prior - 1
        schedule.append((cursor, cursor + span - 1))
        cursor += span
        prior = separator
    return schedule


def random_schedule(
    durations: Sequence[int],
    sessions: int,
    rng: Random,
) -> tuple[tuple[int, int], ...]:
    """Shuffle durations and sample an ordered fit over disjoint fill intervals."""
    if (
        sessions < MINIMUM_BACKTEST_SESSIONS
        or any(duration < 0 for duration in durations)
        or durations.count(0) > 1
    ):
        raise ValueError("Trade durations cannot fit in the sample")
    terminal = 0 in durations
    spans = [duration + 1 for duration in durations if duration]
    rng.shuffle(spans)
    slack = sessions - 1 - sum(spans) - terminal
    if slack < 0:
        raise ValueError("Trade durations cannot fit in the sample")
    schedule = _sample_intervals(spans, slack, rng)
    if terminal:
        schedule.append((sessions - 1, sessions - 1))
    return tuple(schedule)


def _flags(
    spans: Sequence[tuple[int, int]], sessions: int, options: bool
) -> list[Signal]:
    flags = [(False, False)] * sessions
    for start, end in spans:
        flags[start - 1] = (True, False)
        if end > start and (not options or end - start != OPTION_EXPIRY_SESSIONS):
            flags[end - 1] = (False, True)
    return flags


def _random_results(
    strategy: Strategy, bars: Sequence[Bar], observed: Result
) -> list[Metrics]:
    rng = Random(observed.seed)
    if strategy.risk is not None:
        return _managed_random(strategy, bars, observed, rng)
    durations = sorted(trade.exit_bar - trade.entry_bar for trade in observed.trades)
    if not durations:
        return [observed.metrics] * RANDOM_RUNS
    options = strategy.strategy_type.startswith("OPTIONS_")
    prepared = prepare_execution(bars, strategy)
    matched = []
    for _ in range(2 * RANDOM_RUNS):
        schedule = random_schedule(durations, len(bars), rng)
        alternative = prepared.run(_flags(schedule, len(bars), options), observed.seed)
        if (
            sorted(trade.exit_bar - trade.entry_bar for trade in alternative.trades)
            == durations
        ):
            matched.append(alternative.metrics)
        if len(matched) == RANDOM_RUNS:
            return matched
    raise ValueError(
        "Could not sample enough matching paths with the same execution constraints"
    )


def _managed_random(
    strategy: Strategy, bars: Sequence[Bar], observed: Result, rng: Random
) -> list[Metrics]:
    from backtest.managed import prepare, run

    assert strategy.risk is not None
    market = prepare(bars, strategy.risk, strategy.strategy_type == "SHORT_EQUITY", ())
    flags = signals(compile_strategy(strategy), bars)
    entries, exits = zip(*flags, strict=True)
    count = sum(entries)
    output = []
    for _ in range(RANDOM_RUNS):
        chosen = set(rng.sample(range(len(flags)), count))
        alternative = [(index in chosen, leave) for index, leave in enumerate(exits)]
        output.append(run(market, alternative, observed.seed, True).metrics)
    return output


def _rank(value: float, alternatives: Sequence[float]) -> tuple[float, float]:
    below = sum(other < value - _RETURN_COMPARISON_TOLERANCE for other in alternatives)
    tied = sum(
        abs(other - value) <= _RETURN_COMPARISON_TOLERANCE for other in alternatives
    )
    count = len(alternatives)
    return 100 * (below + 0.5 * tied) / count, (count - below + 1) / (count + 1)


def _ema(strategy: Strategy, bars: Sequence[Bar], seed: int) -> Metrics | None:
    negative = strategy.strategy_type in {"SHORT_EQUITY", "OPTIONS_PUT"}
    entry, exit_ = (EXIT, ENTRY) if negative else (ENTRY, EXIT)
    pairs = (strategy.entry_conditions, strategy.exit_conditions)
    if (
        not strategy.avoid_adverse_regime
        and not strategy.entry_alternatives
        and not strategy.exit_alternatives
        and tuple(tuple(map(parse_comparison, group)) for group in pairs)
        == (
            (parse_comparison(entry),),
            (parse_comparison(exit_),),
        )
    ):
        return None
    baseline = strategy.model_copy(
        update={
            "entry_conditions": (entry,),
            "exit_conditions": (exit_,),
            "entry_alternatives": (),
            "exit_alternatives": (),
            "avoid_adverse_regime": False,
        }
    )
    return run_backtest(baseline, bars, seed).metrics


def _buy_and_hold(strategy: Strategy, bars: Sequence[Bar], seed: int) -> Metrics:
    holding_flags = [(True, False)] + [(False, False)] * (len(bars) - 1)
    buy = execute(
        bars,
        holding_flags,
        strategy.model_copy(update={"strategy_type": "LONG_EQUITY", "risk": None}),
        seed,
    ).metrics
    return buy


def compare(strategy: Strategy, bars: Sequence[Bar], result: Result) -> Benchmarks:
    """Compare a strategy with unconditional equity, directional EMA and matched entries."""
    buy = _buy_and_hold(strategy, bars, result.seed)
    reference = _ema(strategy, bars, result.seed)
    alternatives = _random_results(strategy, bars, result)
    sharpes = [item.sharpe for item in alternatives]
    cagrs = [item.cagr for item in alternatives]
    sharpe_pct, sharpe_p = _rank(result.metrics.sharpe, sharpes)
    cagr_pct, cagr_p = _rank(result.metrics.cagr, cagrs)
    contextual = strategy.strategy_type != "LONG_EQUITY"
    median_cagr, median_sharpe = median(cagrs), median(sharpes)
    random_reference = replace(buy, cagr=median_cagr, sharpe=median_sharpe)
    primary = (reference or random_reference) if contextual else buy
    return Benchmarks(
        buy,
        contextual,
        reference,
        "N/A (same strategy)" if reference is None else "Directional EMA50/200",
        len(alternatives),
        sharpe_pct,
        cagr_pct,
        median_cagr,
        median_sharpe,
        max(sharpe_p, cagr_p),
        assess(result.metrics, primary, sharpe_pct, cagr_pct),
    )
