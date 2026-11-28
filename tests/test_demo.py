import subprocess
import sys
from pathlib import Path

import pytest

from examples.fixtures import load_fixtures
from scripts.batch import run_batch


@pytest.mark.parametrize(("mode", "expected"), [
    ([], "insufficient evidence"), (["--bad"], "Likely Overfit"),
])
def test_offline_demo_completes_within_two_minutes(
    tmp_path: Path, mode: list[str], expected: str,
) -> None:
    out = tmp_path / "out"
    command = [sys.executable, "demo.py", "--offline", "--output", str(out),
               "--cache", str(tmp_path / "cache"), *mode]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    assert expected in proc.stdout
    for ext in ("md", "html", "pdf"):
        assert list(out.rglob(f"report.{ext}")), proc.stdout
    assert "SYNTHETIC DATA" in next(out.rglob("report.md")).read_text(encoding="utf-8")


def test_batch_runs_every_fixture_and_checks_expected_dsl(tmp_path: Path) -> None:
    outcomes = {row.key: row for row in run_batch(tmp_path)}
    expected = load_fixtures()
    assert set(outcomes) == {fixture.key for fixture in expected}
    for fixture in expected:
        outcome = outcomes[fixture.key]
        assert outcome.status == fixture.expected
        if outcome.report:
            assert (tmp_path / outcome.report).is_file()
    bad = outcomes["sparse-outlier"]
    assert bad.profit_factor == pytest.approx(3.5)
    assert bad.trades == 18
    assert bad.score is not None and bad.score >= 60
    assert outcomes["lookahead"].status == "caught-lookahead"
    assert outcomes["contradiction"].status == "rejected"
    assert outcomes["collapse"].oos_cagr is not None and outcomes["collapse"].oos_cagr < 0
    assert outcomes["contaminated"].status == "contaminated"
