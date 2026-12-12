"""Run structural, integrity and engineering checks for the submission."""

import os
import re
import subprocess
import sys
from argparse import ArgumentParser
from collections.abc import Callable
from json import loads
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

_MIN_STAGE_REFERENCES = 2
_MIN_GUIDE_CHARACTERS = 1500

ROOT = Path(__file__).resolve().parents[1]
STAGES = ("Understand", "Plan", "Set Up", "Build", "Test", "Debug", "Review", "Ship")
FILES = (
    "Dockerfile",
    "docker-compose.yml",
    "render.yaml",
    "LICENSE",
    ".github/workflows/ci.yml",
    ".github/workflows/daily-research.yml",
    ".github/workflows/weekly-catalog-audit.yml",
    ".github/workflows/pages.yml",
)
CI_API = "https://api.github.com/repos/rakeshrkgit/quant_analyst/actions"


def lifecycle_valid() -> bool:
    """Require the ordered lifecycle and two existing destinations per stage."""
    path = ROOT / "docs/LIFECYCLE.md"
    if not path.is_file():
        return False
    parts = re.split(r"^## (.+)$", path.read_text(encoding="utf-8"), flags=re.M)
    return tuple(parts[1::2]) == STAGES and all(
        len(
            {
                target
                for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", body)
                if (path.parent / target).is_file()
            }
        )
        >= _MIN_STAGE_REFERENCES
        for body in parts[2::2]
    )


def command(*args: str) -> bool:
    """Run an ordinary repository command and preserve its diagnostic output."""
    return subprocess.call([sys.executable, *args], cwd=ROOT) == 0


def coverage_gate() -> bool:
    """Run the full suite and combine only coverage from this gate."""
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        original = os.environ.get("COVERAGE_FILE")
        os.environ["COVERAGE_FILE"] = str(Path(directory) / ".coverage")
        try:
            return (
                command("-m", "coverage", "run", "-m", "pytest")
                and command("-m", "coverage", "combine")
                and command("-m", "coverage", "report", "--fail-under=80")
            )
        finally:
            if original is None:
                os.environ.pop("COVERAGE_FILE", None)
            else:
                os.environ["COVERAGE_FILE"] = original


def _has_successful_mypy(jobs: list[dict[str, Any]]) -> bool:
    return any(
        step["name"] == "Run python -m mypy ." and step["conclusion"] == "success"
        for job in jobs
        if job["name"] == "verify"
        for step in job["steps"]
    )


def _ci_json(path: str) -> dict[str, Any]:
    request = Request(
        f"{CI_API}{path}", headers={"User-Agent": "quant-analyst-submission"}
    )
    with urlopen(request, timeout=15) as response:
        payload: dict[str, Any] = loads(response.read())
    return payload


def verified_ci_types() -> bool:
    """Accept only a successful mypy step on the exact clean checkout."""
    if subprocess.call(["git", "diff", "--quiet", "HEAD", "--"], cwd=ROOT):
        print("CI proof requires a clean tracked checkout.")
        return False
    sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    try:
        runs = _ci_json(f"/workflows/ci.yml/runs?head_sha={sha}")["workflow_runs"]
        for run in runs:
            if run["head_sha"] != sha or run["conclusion"] != "success":
                continue
            jobs = _ci_json(f"/runs/{int(run['id'])}/jobs")["jobs"]
            if _has_successful_mypy(jobs):
                print(f"Verified GitHub Actions mypy result for {sha}.")
                return True
    except (URLError, TimeoutError, ValueError, KeyError) as error:
        print(f"CI proof unavailable ({type(error).__name__}).")
    return False


def type_gate(prefer_ci: bool) -> bool:
    """Use the local type checker or exact-commit CI proof on Windows."""
    if prefer_ci:
        return verified_ci_types()
    return command("-m", "mypy", ".") or (os.name == "nt" and verified_ci_types())


def _print_publication_blockers() -> None:
    path = ROOT / "COMPETITION_TASKS.md"
    if path.exists():
        print("\nBLOCKED-HUMAN")
        for line in path.read_text(encoding="utf-8").splitlines():
            if "| BLOCKED-HUMAN |" in line:
                print(line)


def _checks(require_ci: bool) -> dict[str, Callable[[], bool]]:
    agents = ROOT / "AGENTS.md"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    checks: dict[str, Callable[[], bool]] = {
        "AGENTS.md operating guide": lambda: (
            agents.is_file()
            and len(agents.read_text(encoding="utf-8")) >= _MIN_GUIDE_CHARACTERS
        ),
        "Evidence audit": lambda: command("scripts/evidence_audit.py"),
        "Eight lifecycle stages": lifecycle_valid,
        "Release, license and workflows": lambda: all(
            (ROOT / file).is_file() for file in FILES
        ),
        "Live URL and disclaimer": lambda: (
            "https://quant-analyst-eeym.onrender.com/" in readme
            and "Research output only. Not investment advice." in readme
        ),
        "Documentation links": lambda: command("scripts/check_links.py"),
        "Ruff": lambda: command("-m", "ruff", "check", "."),
        "Ruff formatting": lambda: command(
            "-m", "ruff", "format", "--check", "--output-format", "concise", "."
        ),
        "Full pytest and coverage": coverage_gate,
        "mypy": lambda: type_gate(require_ci),
        "Secret and protected-file scan": lambda: command("scripts/secret_scan.py"),
    }
    return checks


def main() -> int:
    """Report every mandatory result and human-owned publication step."""
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ci-proof",
        action="store_true",
        help="Verify the current commit's public mypy CI step.",
    )
    args = parser.parse_args()
    checks = _checks(args.ci_proof)
    results = {name: check() for name, check in checks.items()}
    print("\n| Check | Result |\n|---|---|")
    for name, passed in results.items():
        print(f"| {name} | {'PASS' if passed else 'FAIL'} |")
    _print_publication_blockers()
    return int(not all(results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
