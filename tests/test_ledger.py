from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from backtest.statistics import Metrics, summarize
from backtest.store import connect
from validation.ledger import init_ledger, record_trial, reveal_holdout

_METRICS = summarize((1.0, 1.01, 1.0), ())


def test_reveal_is_cached_and_contaminated_variants_cannot_read(tmp_path: Path) -> None:
    path = tmp_path / "test.sqlite3"
    with connect(path) as db:
        init_ledger(db)
        trial = record_trial(db, "lineage", "variant-a")
        assert (trial.attempt_count, trial.variant_count, trial.contaminated) == (
            1,
            1,
            False,
        )
        assert reveal_holdout(db, trial, lambda: _METRICS).metrics == _METRICS

    def unexpected_read() -> Metrics:
        pytest.fail("Holdout calculation must never run again for this lineage")

    with connect(path) as db:
        repeated = record_trial(db, "lineage", "variant-a")
        assert (repeated.attempt_count, repeated.variant_count) == (2, 1)
        replay = reveal_holdout(db, repeated, unexpected_read)
        assert replay.metrics == _METRICS and replay.reused
        changed = record_trial(db, "lineage", "variant-b")
        assert changed.contaminated and changed.variant_count == 2
        blocked = reveal_holdout(db, changed, unexpected_read)
        assert blocked.contaminated and blocked.metrics is None
        explicit = record_trial(db, "fresh", "variant-a", selection_touched_oos=True)
        assert reveal_holdout(db, explicit, unexpected_read).contaminated


def test_concurrent_variants_cannot_both_reveal(tmp_path: Path) -> None:
    path = tmp_path / "test.sqlite3"
    with connect(path) as db:
        init_ledger(db)
        first = record_trial(db, "lineage", "a")
        second = record_trial(db, "lineage", "b")
    barrier = Barrier(2)

    def contender(index: int) -> bool:
        with connect(path) as db:
            barrier.wait(timeout=5)
            outcome = reveal_holdout(db, (first, second)[index], lambda: _METRICS)
            assert outcome.contaminated is (outcome.metrics is None)
            return outcome.metrics is not None

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sum(workers.map(contender, (0, 1))) == 1


def test_failed_reveal_can_be_retried_without_publishing_partial_state(
    tmp_path: Path,
) -> None:
    def failed() -> Metrics:
        raise ValueError("calculation failed")

    with connect(tmp_path / "test.sqlite3") as db:
        init_ledger(db)
        trial = record_trial(db, "lineage", "a")
        with pytest.raises(ValueError, match="failed"):
            reveal_holdout(db, trial, failed)
        assert reveal_holdout(db, trial, lambda: _METRICS).metrics == _METRICS
