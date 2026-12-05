"""Generate a chronological index grouped by lifecycle stage."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGES = (
    "Understand",
    "Plan",
    "Set Up",
    "Build",
    "Test",
    "Debug",
    "Review",
    "Ship",
    "Automate",
)


def stage(subject: str, paths: list[str]) -> tuple[str, bool]:
    """Honor stage tags and classify older commits using their paths and subjects."""
    tag = re.match(r"^\[([^\]]+)\]", subject)
    for name in STAGES:
        if tag and tag[1].casefold() == name.casefold():
            return name, False
    if subject.startswith("fix"):
        return "Debug", True
    if any(path.startswith(".github/") for path in paths):
        return "Set Up" if "bootstrap" in subject else "Automate", True
    if any(path.startswith("evidence_pack/") for path in paths) and "audit" in subject:
        return "Review", True
    if any(path.startswith("ui/") or path == "demo.py" for path in paths):
        return "Ship", True
    if paths and all(path.startswith("tests/") for path in paths):
        return "Test", True
    if paths and all(path.endswith(".md") for path in paths):
        return ("Plan" if "ROADMAP.md" in paths else "Understand"), True
    return "Build", True


def generate() -> str:
    """Read each commit once and render the stage index."""
    raw = subprocess.check_output(
        ["git", "log", "--reverse", "--format=%x1e%h%x1f%as%x1f%s", "--name-only"],
        cwd=ROOT,
        encoding="utf-8",
    )
    groups: dict[str, list[str]] = {name: [] for name in STAGES}
    for record in raw.split("\x1e")[1:]:
        header, *paths = record.strip().splitlines()
        oid, date, subject = header.split("\x1f", 2)
        name, inferred = stage(subject, [path for path in paths if path])
        groups[name].append(
            f"- {date} `{oid}` {subject}" + (" (inferred)" if inferred else "")
        )
    lines = [
        "---",
        "type: Commit Index",
        "title: Lifecycle commit index",
        "---",
        "# Lifecycle Commit Index",
        "",
        "Run `python scripts/commit_index.py` to regenerate.",
        "",
    ]
    for name, rows in groups.items():
        lines.extend(
            (f"## {name}", "", *(rows or ["No commits classified in this stage."]), "")
        )
    return "\n".join(lines)


if __name__ == "__main__":
    (ROOT / "docs/COMMIT_INDEX.md").write_text(generate(), encoding="utf-8")
