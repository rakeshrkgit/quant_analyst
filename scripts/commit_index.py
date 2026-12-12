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


def _is_ui_path(path: str) -> bool:
    return path.startswith("ui/") or path == "demo.py"


def _is_evidence_audit(subject: str, paths: list[str]) -> bool:
    return (
        any(path.startswith("evidence_pack/") for path in paths) and "audit" in subject
    )


def _infer_stage(subject: str, paths: list[str]) -> str:
    if subject.startswith("fix"):
        return "Debug"
    if any(path.startswith(".github/") for path in paths):
        return "Set Up" if "bootstrap" in subject else "Automate"
    if _is_evidence_audit(subject, paths):
        return "Review"
    if any(map(_is_ui_path, paths)):
        return "Ship"
    return _infer_remaining(paths)


def _infer_remaining(paths: list[str]) -> str:
    if paths and all(path.startswith("tests/") for path in paths):
        return "Test"
    if paths and all(path.endswith(".md") for path in paths):
        return "Plan" if "ROADMAP.md" in paths else "Understand"
    return "Build"


def stage(subject: str, paths: list[str]) -> tuple[str, bool]:
    """Honor stage tags and classify older commits using their paths and subjects."""
    tag = re.match(r"^\[([^\]]+)\]", subject)
    for name in STAGES:
        if tag and tag[1].casefold() == name.casefold():
            return name, False
    return _infer_stage(subject, paths), True


def _render_index(groups: dict[str, list[str]]) -> str:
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
    return _render_index(groups)


if __name__ == "__main__":
    (ROOT / "docs/COMMIT_INDEX.md").write_text(generate(), encoding="utf-8")
