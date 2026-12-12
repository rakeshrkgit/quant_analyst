"""Validate Actions configuration and offline schedules."""

import re
from pathlib import Path
from tomllib import loads

import yaml  # type: ignore[import-untyped]

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"


def test_security_scans_run_and_retain_evidence() -> None:
    """Check job coverage, full secret history and upload on scanner failure."""
    jobs = yaml.load(
        (WORKFLOWS / "ci.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader
    )["jobs"]
    steps = jobs["security"]["steps"]
    assert steps[0]["with"]["fetch-depth"] == "0"
    commands = "\n".join(step.get("run", "") for step in steps)
    assert all(
        command in commands
        for command in ("scripts/secret_scan.py", "pip_audit", "bandit")
    )
    assert any(
        step.get("uses", "").startswith("actions/dependency-review-action@")
        for step in steps
    )
    assert any(
        step.get("if") == "always()"
        and step.get("with", {}).get("name") == "python-security"
        for step in steps
    )
    container = jobs["clean-clone"]["steps"]
    scan = next(
        step
        for step in container
        if step.get("uses", "").startswith("aquasecurity/trivy-action@")
    )
    assert scan["with"]["format"] == "json" and scan["with"]["version"].startswith("v")
    assert any(
        step.get("with", {}).get("name") == "container-security" for step in container
    )


def test_linux_ci_records_each_offline_test_lane() -> None:
    """Require separate JUnit files and combined branch coverage evidence."""
    workflow = yaml.load(
        (WORKFLOWS / "ci.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader
    )
    verify = workflow["jobs"]["verify"]
    steps = verify["steps"]
    assert verify["env"] == {"NSE_LIVE_TESTS": "0"}
    setup = steps[0]["run"]
    assert 'mkdir -p "$RUNNER_TEMP/python-quality"' in setup
    assert "QUALITY_DIR=$RUNNER_TEMP/python-quality" in setup
    assert "COVERAGE_FILE=$RUNNER_TEMP/python-quality/.coverage" in setup
    assert '>> "$GITHUB_ENV"' in setup
    commands = "\n".join(step.get("run", "") for step in steps)
    for report in ("unit.xml", "integration.xml", "smoke.xml"):
        assert f'--junitxml="$QUALITY_DIR/{report}"' in commands
    assert 'coverage xml -o "$QUALITY_DIR/coverage.xml"' in commands
    assert 'test -s "$QUALITY_DIR/$artifact"' in commands
    upload = next(
        step
        for step in steps
        if step.get("with", {}).get("name") == "python-test-evidence"
    )
    assert upload["with"]["path"] == "${{ env.QUALITY_DIR }}"


def test_release_inputs_are_pinned_and_context_excludes_local_artifacts() -> None:
    """Enforce immutable CI actions and the restricted non-root image contract."""
    root = WORKFLOWS.parents[1]
    dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
    assert re.fullmatch(
        r"FROM python:3\.13\.\d+-slim@sha256:[0-9a-f]{64}", dockerfile.splitlines()[0]
    )
    assert "USER research" in dockerfile and "/healthz" in dockerfile
    ignore = (root / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert {
        "**/.env*",
        "**/*.sqlite*",
        "**/*.db*",
        "**/reports_output",
        "**/tests",
    } <= set(ignore)
    for path in WORKFLOWS.glob("*.yml"):
        workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        for job in workflow["jobs"].values():
            assert int(job["timeout-minutes"]) > 0, path.name
            for step in job["steps"]:
                if "uses" in step:
                    assert re.fullmatch(r"[^@]+@[0-9a-f]{40}", step["uses"]), step[
                        "uses"
                    ]


def test_static_checks_enforce_formatter_lint_and_strict_types() -> None:
    """Require the reviewed static checks in local configuration and Linux CI."""
    root = Path(__file__).resolve().parents[1]
    config = loads((root / "pyproject.toml").read_text(encoding="utf-8"))["tool"]
    assert {"ASYNC", "B006", "B018", "B904", "S105", "S307", "S608", "UP035"} <= set(
        config["ruff"]["lint"]["select"]
    )
    assert config["mypy"]["strict"] is True
    commands = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    assert "python -m ruff format --check" in commands
    assert "python -m mypy ." in commands


def test_grader_command_is_documented_and_exercised_from_release_image() -> None:
    root = WORKFLOWS.parents[1]
    command = "docker compose run --build --rm --no-deps research python -m scripts.grade_release"
    assert command in (root / "README.md").read_text(encoding="utf-8")
    assert command in (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    assert "!scripts/grade_release.py" in (root / ".dockerignore").read_text(
        encoding="utf-8"
    )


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
