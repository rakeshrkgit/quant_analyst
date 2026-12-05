"""Cover evidence structure and commit grouping used by the submission gate."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import submission_check
from scripts.check_links import check_local
from scripts.commit_index import stage


def test_windows_type_gate_requires_successful_ci_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Windows runtime failure is acceptable only if CI proves the current commit."""
    monkeypatch.setattr(submission_check, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(submission_check, "command", lambda *_: False)
    monkeypatch.setattr(submission_check, "verified_ci_types", lambda: True)
    assert submission_check.type_gate(False)
    monkeypatch.setattr(submission_check, "verified_ci_types", lambda: False)
    assert not submission_check.type_gate(False)


def test_lifecycle_rejects_missing_stage_artifacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stage requires two different existing artifacts."""
    monkeypatch.setattr(submission_check, "ROOT", tmp_path)
    docs = tmp_path / "docs"
    docs.mkdir()
    path = docs / "LIFECYCLE.md"
    for name in ("one.md", "two.md"):
        (docs / name).touch()
    path.write_text(
        "\n".join(
            f"## {name}\n[a](one.md) [b](two.md)" for name in submission_check.STAGES
        ),
        encoding="utf-8",
    )
    assert submission_check.lifecycle_valid()
    (docs / "two.md").unlink()
    assert not submission_check.lifecycle_valid()


def test_relative_links_and_commit_classification(tmp_path: Path) -> None:
    """Check anchors and distinguish an explicit stage from inferred legacy history."""
    path = tmp_path / "target.md"
    path.write_text("# Exact Heading\n", encoding="utf-8")
    assert check_local(path, "#exact-heading")
    assert not check_local(path, "#missing")
    assert stage("[Automate] schedule checks", []) == ("Automate", False)
    assert stage("fix: retry", ["ui/app.py"]) == ("Debug", True)
