"""Run acceptance examples offline and write a machine-readable outcome ledger."""

from argparse import ArgumentParser
from dataclasses import asdict, dataclass
from json import dumps
from pathlib import Path

from dsl.rules import parse_idea
from examples.fixtures import (
    Fixture,
    caught_cheating_fixture,
    engineered_market,
    load_fixtures,
)
from reports.content import NOTICE
from reports.export import ReportPaths
from research_engine.market_data import MarketData, synthetic_market
from research_engine.pipeline import Research
from research_engine.service import (
    DEFAULT_OUTPUT,
    Sample,
    research_and_export,
    sample_settings,
)
from risk.overfit import HIGH_RISK_SCORE


@dataclass(frozen=True)
class Outcome:
    """Verified fixture status and, when applicable, generated evidence."""

    key: str
    status: str
    report: str | None = None
    trades: int | None = None
    profit_factor: float | None = None
    score: int | None = None
    oos_cagr: float | None = None
    reason: str | None = None


def _status(result: Research) -> str:
    if result.holdout.contaminated:
        return "contaminated"
    if (
        result.holdout.metrics
        and result.holdout.metrics.cagr < 0
        and "Out-of-sample degradation" in result.overfit.reasons
    ):
        if (
            result.market.provider.startswith("Engineered")
            and result.development.metrics.win_rate == 1
        ):
            return "collapsed"
    if (
        result.market.provider.startswith("Engineered")
        and result.overfit.score >= HIGH_RISK_SCORE
    ):
        return "overfit"
    return "accepted"


def _fixture_market(key: str, asset: str, sample: Sample) -> MarketData:
    engineered = key in {"sparse-outlier", "collapse", "contaminated"}
    return (
        engineered_market(sample.end, sample.seed, collapse=key == "collapse")
        if engineered
        else synthetic_market(asset, sample.end, 420, sample.seed)
    )


def _fixture_outcome(
    fixture: Fixture, root: Path, result: Research, paths: ReportPaths
) -> Outcome:
    metrics = result.development.metrics
    oos = result.holdout.metrics
    return Outcome(
        fixture.key,
        _status(result),
        paths.markdown.relative_to(root).as_posix(),
        metrics.trade_count,
        metrics.profit_factor,
        result.overfit.score,
        oos.cagr if oos else None,
    )


def _evaluate(fixture: Fixture, root: Path, sample: Sample) -> Outcome:
    if fixture.key == "lookahead":
        return Outcome(
            fixture.key,
            "caught-lookahead" if caught_cheating_fixture() else "missed-lookahead",
        )
    strategy = parse_idea(fixture.idea)
    if fixture.dsl is not None and strategy != fixture.dsl:
        raise ValueError(f"DSL mismatch in fixture {fixture.key}")
    market = _fixture_market(fixture.key, strategy.asset, sample)
    try:
        result, paths = research_and_export(
            fixture.idea,
            root / fixture.key,
            offline=True,
            market=market,
            selection_touched_oos=fixture.key == "contaminated",
            storage=root / fixture.key / "fixture.sqlite3",
        )
    except ValueError as error:
        if fixture.key != "contradiction" or "contradictory" not in str(error):
            raise
        return Outcome(fixture.key, "rejected", reason=str(error))
    return _fixture_outcome(fixture, root, result, paths)


def run_batch(output: Path) -> tuple[Outcome, ...]:
    """Evaluate all fixtures offline and persist the actual accepted or rejected outcomes."""
    output.mkdir(parents=True, exist_ok=True)
    sample = sample_settings()
    fixtures = load_fixtures()
    outcomes = tuple(_evaluate(fixture, output, sample) for fixture in fixtures)
    (output / "fixtures.json").write_text(
        dumps(
            {
                "notice": NOTICE,
                "seed": sample.seed,
                "outcomes": [asdict(item) for item in outcomes],
            },
            indent=2,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )
    for fixture, outcome in zip(fixtures, outcomes, strict=True):
        if fixture.expected != outcome.status:
            raise ValueError(
                f"{fixture.key}: expected {fixture.expected}, observed {outcome.status}"
            )
    return outcomes


def main() -> None:
    """Run the complete fixture batch with a selectable output directory."""
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT / "fixtures")
    args = parser.parse_args()
    for outcome in run_batch(args.output):
        print(f"{outcome.key}: {outcome.status}")


if __name__ == "__main__":
    main()
