"""Scan Git history and repository files without emitting matched values."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = {
    "private-key": r"-----BEGIN ([A-Z0-9]+ )*PRIVATE KEY-----",
    "cloud-access-key": r"(AKIA|ASIA)[A-Z0-9]{16}",
    "github-token": r"(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})",
    "openai-token": r"sk-(proj-|svcacct-|admin-)?[A-Za-z0-9_-]{32,}",
    "slack-token": r"xox[baprs]-[A-Za-z0-9-]{20,}",
    "credential-url": r"https?://[[:alnum:]_.%-]+:[[:alnum:]_.%+-]{8,}@",
}


def git(*args: str) -> str:
    """Read Git metadata from the submission workspace."""
    return subprocess.check_output(["git", *args], cwd=ROOT, encoding="utf-8")


def scan_git() -> set[str]:
    """Print-safe finding labels for tracked files, untracked files and commit trees."""
    refs = git("rev-list", "--all", "HEAD").splitlines()
    findings = set()
    pattern = "|".join(f"({value})" for value in PATTERNS.values())
    for args in (["--untracked"], refs):
        result = subprocess.run(
            ["git", "grep", "-I", "-l", "-E", "-e", pattern, *args],
            cwd=ROOT,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        if result.returncode not in (0, 1):
            raise RuntimeError("Git grep failed to complete")
        findings.update(result.stdout.splitlines())
    return findings


def protected_files() -> list[str]:
    """Find tracked environment files, research databases or cache dumps."""
    pattern = re.compile(
        r"(^|/)(?:\.env(?!\.example$)[^/]*|[^/]+\.(?:sqlite3?|db)(?:-[^/]*)?)$"
        r"|^(?:data/cache|reports_output)/",
        re.I,
    )
    historical = git("log", "--all", "HEAD", "--format=", "--name-only").splitlines()
    indexed = git("ls-files").splitlines()
    return sorted({path for path in [*historical, *indexed] if pattern.search(path)})


def main() -> int:
    """Report finding counts and paths, never secret values."""
    findings = sorted(scan_git()) + protected_files()
    print(f"Secret and protected-file scan: {len(findings)} findings")
    for path in findings:
        print(f"Review: {path}")
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
