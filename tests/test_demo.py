import subprocess
import sys
from datetime import date
from os import environ
from pathlib import Path

import pytest

from demo import main as demo_main
from examples.fixtures import load_fixtures
from reports import export
from reports.content import Section
from research_engine import service
from research_engine.service import Sample
from scripts.batch import run_batch


@pytest.mark.smoke
@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ([], "insufficient evidence"),
        (["--bad"], "Likely Overfit"),
    ],
)
def test_offline_demo_completes_within_two_minutes(
    tmp_path: Path,
    mode: list[str],
    expected: str,
) -> None:
    out = tmp_path / "out"
    command = [
        sys.executable,
        "demo.py",
        "--offline",
        "--output",
        str(out),
        "--cache",
        str(tmp_path / "cache"),
        *mode,
    ]
    env = {**environ, "QUANT_RESEARCH_DB": str(tmp_path / "runs.sqlite3")}
    proc = subprocess.run(command, capture_output=True, text=True, timeout=120, env=env)
    assert proc.returncode == 0, proc.stderr
    assert expected in proc.stdout
    for ext in ("md", "html", "pdf"):
        assert list(out.rglob(f"report.{ext}")), proc.stdout
    assert "SYNTHETIC DATA" in next(out.rglob("report.md")).read_text(encoding="utf-8")


def test_cli_fails_cleanly_on_unsupported_idea(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "argv", ["demo.py", "--idea", "unsupported"])
    with pytest.raises(SystemExit) as error:
        demo_main()
    assert error.value.code == 2
    assert "supported" in capsys.readouterr().err


def test_cli_export_failure_leaves_no_partial_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An interrupted PDF export cleans staging and surfaces a concise CLI error."""

    def fail_pdf(path: Path, model: tuple[Section, ...]) -> None:
        path.write_bytes(b"partial")
        raise OSError("test PDF write failed")

    output = tmp_path / "reports"
    monkeypatch.setenv("QUANT_RESEARCH_DB", ":memory:")
    monkeypatch.setattr(
        service, "sample_settings", lambda: Sample("NIFTY", date(2025, 12, 31), 40, 42)
    )
    monkeypatch.setattr(export, "write_pdf", fail_pdf)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "demo.py",
            "--offline",
            "--output",
            str(output),
            "--cache",
            str(tmp_path / "cache"),
        ],
    )

    with pytest.raises(SystemExit) as error:
        demo_main()

    captured = capsys.readouterr()
    assert error.value.code == 1
    assert "test PDF write failed" in captured.err
    assert not captured.out
    assert not list(output.iterdir())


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
    assert (
        outcomes["collapse"].oos_cagr is not None and outcomes["collapse"].oos_cagr < 0
    )
    assert outcomes["contaminated"].status == "contaminated"
