import re
from json import loads
from pathlib import Path

from examples.fixtures import load_fixtures


def test_final_submission_maps_every_requirement_and_milestone() -> None:
    root = Path(__file__).resolve().parents[1]
    requirements = (root / "REQUIREMENTS.md").read_text(encoding="utf-8")
    evidence = root / "evidence_pack"
    submission = (evidence / "final_submission.md").read_text(encoding="utf-8")
    ids = set(re.findall(r"\bREQ-\d{3}\b", requirements))
    assert ids and ids == set(re.findall(r"\bREQ-\d{3}\b", submission))
    for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", submission):
        if not target.startswith("https://"):
            assert (evidence / target).is_file(), target
    for phase in range(1, 10):
        assert (evidence / f"phase-{phase:02}.md").is_file()
        assert (
            (evidence / f"phase-{phase:02}-checks.txt")
            .read_text(encoding="utf-8")
            .strip()
        )
    outcomes = loads((evidence / "phase-09-fixtures.json").read_text(encoding="utf-8"))[
        "outcomes"
    ]
    assert {row["key"]: row["status"] for row in outcomes} == {
        fixture.key: fixture.expected for fixture in load_fixtures()
    }
