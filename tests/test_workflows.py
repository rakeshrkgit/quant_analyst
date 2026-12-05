"""Validate Actions configuration and offline schedules."""

from pathlib import Path

import yaml  # type: ignore[import-untyped]

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"


def test_workflows_use_linux_and_offline_schedules() -> None:
    """Check YAML syntax, triggers, required commands and upload steps."""
    workflows = {
        path.stem: yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        for path in WORKFLOWS.glob("*.yml")
    }
    ci = workflows["ci"]
    assert set(ci["on"]) == {"push", "pull_request"}
    assert ci["jobs"]["verify"]["runs-on"] == "ubuntu-latest"
    steps = ci["jobs"]["verify"]["steps"]
    assert any(step.get("with", {}).get("cache") == "pip" for step in steps)
    commands = "\n".join(step.get("run", "") for step in steps)
    assert all(
        command in commands
        for command in ("ruff check", "mypy", "pytest", "--fail-under=80")
    )
    for name, cron, command in (
        ("daily-research", "15 11 * * 1-5", "scripts.research_desk"),
        ("weekly-catalog-audit", "30 12 * * 5", "scripts.catalog_study"),
    ):
        workflow = workflows[name]
        assert workflow["on"]["schedule"] == [{"cron": cron}]
        assert "workflow_dispatch" in workflow["on"]
        steps = next(iter(workflow["jobs"].values()))["steps"]
        assert any(
            command in step.get("run", "") and "--offline" in step["run"]
            for step in steps
        )
        assert any(
            step.get("uses", "").startswith("actions/upload-artifact@")
            for step in steps
        )
    assert workflows["pages"]["jobs"]["deploy"]["needs"] == "build"
