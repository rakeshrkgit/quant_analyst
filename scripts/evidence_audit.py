"""Verify repository references and explicit provenance gaps in submission evidence."""

import re
import subprocess
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\]\(([^)#]+)(?:#[^)]*)?\)")
COMMIT = re.compile(r"`([\da-f]{7,40})`")
GAP = re.compile(r"\|\s*not recorded\s*\|", re.I)


def _unknown_commits(content: str, root: Path) -> list[str]:
    missing: list[str] = []
    for oid in set(COMMIT.findall(content)):
        result = subprocess.run(
            ["git", "cat-file", "-e", f"{oid}^{{commit}}"],
            cwd=root,
            capture_output=True,
            check=False,
        )
        if result.returncode:
            missing.append(oid)

    return missing


def audit(path: Path, root: Path = ROOT) -> list[str]:
    """Return unresolved references and unattributed evidence rows."""
    if not path.is_file():
        return [f"{path.name}: evidence file missing"]
    content = path.read_text(encoding="utf-8")
    issues = []
    for target in set(LINK.findall(content)):
        if "://" not in target and not (path.parent / unquote(target)).exists():
            issues.append(f"{path.name}: missing path {target}")
    issues.extend(
        f"{path.name}: unknown commit {oid}" for oid in _unknown_commits(content, root)
    )
    for number, line in enumerate(content.splitlines(), 1):
        if GAP.search(line) and "Gap reason:" not in line:
            issues.append(f"{path.name}:{number}: provenance gap needs a Gap reason")
    return sorted(issues)


def main() -> int:
    """Verify the final submission, lifecycle and session attribution."""
    files = (
        "evidence_pack/final_submission.md",
        "evidence_pack/session_log.md",
        "docs/LIFECYCLE.md",
    )
    issues = [issue for name in files for issue in audit(ROOT / name)]
    print(
        "\n".join(issues)
        if issues
        else "Evidence references and provenance gaps verified."
    )
    return int(bool(issues))


if __name__ == "__main__":
    raise SystemExit(main())
