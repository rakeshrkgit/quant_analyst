from pathlib import Path

from scripts.metrics import measure, write_metrics


def test_metrics_counts_source_tests_dependencies_and_complexity(
    tmp_path: Path,
) -> None:
    (tmp_path / "sample.py").write_text(
        "def check(value):\n    return 1 if value else 0\n"
    )
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_sample.py").write_text("assert True\n")
    (tmp_path / "requirements.in").write_text("# direct\nnumpy\n\npandas\n")
    generated = tmp_path / "outputs" / "qa-mypy"
    generated.mkdir(parents=True)
    (generated / "generated.py").write_text("def ignored():\n    return False\n")

    result = measure(tmp_path)
    assert (result.source_lines, result.test_lines, result.dependencies) == (2, 1, 2)
    assert result.functions == [(2, "sample.py:1", "check")]
    path = write_metrics(tmp_path)
    assert "Source LOC | 2" in path.read_text(encoding="utf-8")
