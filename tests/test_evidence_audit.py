"""Check evidence audit diagnostics."""

from pathlib import Path

from scripts.evidence_audit import audit


def test_evidence_audit_checks_references_and_requires_gap_reason(
    tmp_path: Path,
) -> None:
    """Reject dangling claims and require an explanation for missing provenance."""
    evidence = tmp_path / "test.md"
    evidence.write_text(
        "[artifact](test.md) [missing](missing.md) `0000000`\n"
        "| Review | not recorded | unknown |\n",
        encoding="utf-8",
    )
    issues = audit(evidence)
    assert len(issues) == 3
    assert any("missing path" in issue for issue in issues)
    assert any("unknown commit" in issue for issue in issues)
    assert any("Gap reason" in issue for issue in issues)
    evidence.write_text(
        "[artifact](test.md)\n| Review | not recorded | Gap reason: no log |\n",
        encoding="utf-8",
    )
    assert audit(evidence) == []
