"""Exercise release verification commands with local files and fake responses."""

import os
import subprocess
import sys
from email.message import Message
from io import BytesIO
from json import dumps, loads
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest

from scripts import check_links, commit_index, indicator_docs, secret_scan, smoke_live
from scripts import submission_check as submission

_SMOKE_CASES = [
    ("healthy", 0, 0),
    ("cold start", 0, 1),
    ("timeout", 2, 1),
    ("unreachable", 2, 1),
    ("not found", 1, 0),
    ("live health", 1, 0),
    ("bad JSON", 1, 0),
    ("no downloads", 1, 0),
]


def _assert_synthetic_request(request: Request) -> None:
    assert request.get_method() == "POST"
    assert request.get_header("Content-type") == "application/json"
    assert isinstance(request.data, bytes)
    assert loads(request.data) == {
        "idea": "EMA50 > EMA200",
        "asset": "NIFTY",
        "seed": 42,
    }


def _simulate_connection(request: Request, case: str, attempts: int) -> None:
    if case == "timeout":
        raise TimeoutError
    if case == "unreachable":
        raise URLError("offline fixture")
    if case == "not found" or (case == "cold start" and attempts == 1):
        code = 404 if case == "not found" else 503
        raise HTTPError(request.full_url, code, "fixture", Message(), None)


def _deployment_reply(request: Request, path: str, case: str) -> BytesIO:
    if path == "/healthz":
        if case == "bad JSON":
            return BytesIO(b"<!doctype html>")
        mode = "live" if case == "live health" else "synthetic"
        return BytesIO(dumps({"status": "ok", "data_mode": mode}).encode())
    if path == "/api/research":
        _assert_synthetic_request(request)
        downloads = {} if case == "no downloads" else {"html": "/report"}
        return BytesIO(dumps({"synthetic": True, "downloads": downloads}).encode())
    return BytesIO(b"fixture page")


@pytest.mark.parametrize(
    ("case", "status", "retries"),
    _SMOKE_CASES,
)
def test_deployment_smoke_contract(
    case: str, status: int, retries: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check retry policy, exit status and the synthetic request sent over HTTP."""
    calls: list[str] = []
    sleeps: list[int] = []
    base = "https://fixture.invalid"

    def open_fixture(request: Request, *, timeout: float) -> BytesIO:
        path = request.full_url.removeprefix(base)
        calls.append(path)
        assert timeout == 3
        _simulate_connection(request, case, len(calls))
        return _deployment_reply(request, path, case)

    monkeypatch.setattr(smoke_live, "urlopen", open_fixture)
    monkeypatch.setattr(smoke_live, "sleep", sleeps.append)
    monkeypatch.setattr(
        sys,
        "argv",
        ["smoke_live", "--url", base + "/", "--attempts", "2", "--timeout", "3"],
    )
    assert smoke_live.main() == status
    assert sleeps == [5] * retries
    if status == 0:
        assert calls[-4:] == ["/", "/docs", "/healthz", "/api/research"]
    if status == 2:
        assert calls == ["/", "/"]


@pytest.mark.parametrize(
    ("status", "expected"), [(200, 0), (404, 1), (410, 1), (503, 0), (0, 0)]
)
def test_link_check_distinguishes_broken_and_unavailable_sites(
    status: int, expected: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check local anchors and only fail online checks for definitive missing URLs."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "Guide Name.md").write_text(
        "# Quick start!\n", encoding="utf-8"
    )
    source = tmp_path / "README.md"
    source.write_text(
        "# Project\n[guide](docs/Guide%20Name.md#quick-start)\n"
        "[line](docs/Guide%20Name.md#L1-L3)\n[more](https://fixture.invalid/)\n",
        encoding="utf-8",
    )
    assert check_links.check_local(source, "#project")
    assert not check_links.check_local(source, "#missing")
    assert not check_links.check_local(source, "missing.md")

    def open_fixture(request: Request, *, timeout: int) -> BytesIO:
        assert (request.full_url, timeout) == ("https://fixture.invalid/", 8)
        if not status:
            raise URLError("fixture unreachable")
        if status != 200:
            raise HTTPError(request.full_url, status, "fixture", Message(), None)
        return BytesIO()

    monkeypatch.setattr(check_links, "ROOT", tmp_path)
    monkeypatch.setattr(check_links, "urlopen", open_fixture)
    monkeypatch.setattr(sys, "argv", ["check_links", "--online"])
    assert check_links.main() == expected
    source.write_text("[missing](no.md)\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["check_links"])
    assert check_links.main() == 1


@pytest.mark.parametrize("initial", [None, "original.coverage"])
@pytest.mark.parametrize("failure", [None, "combine"])
def test_submission_coverage_uses_isolated_data_and_restores_environment(
    initial: str | None, failure: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Use one temporary coverage path and stop when a command fails."""
    if initial is None:
        monkeypatch.delenv("COVERAGE_FILE", raising=False)
    else:
        monkeypatch.setenv("COVERAGE_FILE", initial)
    calls: list[tuple[str, ...]] = []
    locations: set[Path] = set()

    def command(*args: str) -> bool:
        calls.append(args)
        data = Path(os.environ["COVERAGE_FILE"])
        assert data.name == ".coverage" and data.parent.is_dir()
        locations.add(data)
        return args[2] != failure

    monkeypatch.setattr(submission, "command", command)
    assert submission.coverage_gate() is (failure is None)
    assert [args[2] for args in calls] == (
        ["run", "combine", "report"] if failure is None else ["run", "combine"]
    )
    assert len(locations) == 1 and not next(iter(locations)).parent.exists()
    assert os.environ.get("COVERAGE_FILE") == initial


_CI_CASES = [
    "verified",
    "wrong SHA",
    "run failed",
    "wrong job",
    "step failed",
    "dirty",
    "network",
]


@pytest.mark.parametrize(
    "case",
    _CI_CASES,
)
def test_submission_requires_exact_clean_ci_type_proof(
    case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Accept only the successful mypy step from the verify job at this SHA."""
    sha = "a" * 40
    calls: list[str] = []

    def open_fixture(request: Request, *, timeout: int) -> BytesIO:
        calls.append(request.full_url)
        assert timeout == 15
        if case == "network":
            raise URLError("fixture unreachable")
        if request.full_url.endswith(f"head_sha={sha}"):
            body = {
                "workflow_runs": [
                    {
                        "head_sha": "b" * 40 if case == "wrong SHA" else sha,
                        "conclusion": "failure" if case == "run failed" else "success",
                        "id": 23,
                    }
                ]
            }
            return BytesIO(dumps(body).encode())
        assert request.full_url.endswith("/runs/23/jobs")
        step = {
            "name": "Run python -m mypy .",
            "conclusion": "failure" if case == "step failed" else "success",
        }
        job = {"name": "security" if case == "wrong job" else "verify", "steps": [step]}
        return BytesIO(dumps({"jobs": [job]}).encode())

    monkeypatch.setattr(subprocess, "call", lambda *a, **k: int(case == "dirty"))
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: sha + "\n")
    monkeypatch.setattr(submission, "urlopen", open_fixture)
    assert submission.type_gate(prefer_ci=True) is (case == "verified")
    if case == "dirty":
        assert not calls
    if case in {"wrong SHA", "run failed"}:
        assert len(calls) == 1


def test_submission_summary_reports_failed_checks_and_human_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Render check results and publication blockers from a fixture checkout."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "README.md").write_text(
        "https://quant-analyst-eeym.onrender.com/\nResearch output only. Not investment advice.\n",
        encoding="utf-8",
    )
    (tmp_path / "AGENTS.md").write_text(
        "Fixture operating guide.\n" * 100, encoding="utf-8"
    )
    (tmp_path / "docs/LIFECYCLE.md").write_text(
        "".join(
            f"## {stage}\n[readme](../README.md) [guide](../AGENTS.md)\n"
            for stage in submission.STAGES
        ),
        encoding="utf-8",
    )
    (tmp_path / "COMPETITION_TASKS.md").write_text(
        "| publish | BLOCKED-HUMAN |\n", encoding="utf-8"
    )
    monkeypatch.setattr(submission, "ROOT", tmp_path)
    monkeypatch.setattr(submission, "coverage_gate", lambda: True)
    monkeypatch.setattr(submission, "verified_ci_types", lambda: True)
    monkeypatch.setattr(
        submission, "command", lambda *args: args != ("scripts/check_links.py",)
    )
    monkeypatch.setattr(sys, "argv", ["submission_check", "--ci-proof"])
    assert submission.main() == 1
    report = capsys.readouterr().out
    assert "| Eight lifecycle stages | PASS |" in report
    assert "| Release, license and workflows | FAIL |" in report
    assert "| Documentation links | FAIL |" in report
    assert "| publish | BLOCKED-HUMAN |" in report


def test_scanner_lists_paths_and_reports_git_errors(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Show both historical matches and protected files without secret contents."""

    def output(args: list[str], **kwargs: object) -> str:
        return {
            "rev-list": "abc1234\n",
            "log": "old.sqlite3\n.env.example\n",
            "ls-files": "old.sqlite3\ndata/cache/vendor.json\nsafe.md\n",
        }[args[1]]

    def grep(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if args[-1] == "--untracked":
            return subprocess.CompletedProcess(args, 1, "")
        return subprocess.CompletedProcess(args, 0, "abc1234:retired.txt\n")

    monkeypatch.setattr(subprocess, "check_output", output)
    monkeypatch.setattr(subprocess, "run", grep)
    assert secret_scan.main() == 1
    assert capsys.readouterr().out.splitlines() == [
        "Secret and protected-file scan: 3 findings",
        "Review: abc1234:retired.txt",
        "Review: data/cache/vendor.json",
        "Review: old.sqlite3",
    ]
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args, 2),
    )
    with pytest.raises(RuntimeError, match="Git grep failed"):
        secret_scan.scan_git()


@pytest.mark.parametrize(
    ("subject", "paths", "stage"),
    [
        ("fix imports", ["scripts/demo.py"], "Debug"),
        ("bootstrap", [".github/workflows/ci.yml"], "Set Up"),
        ("deploy", [".github/workflows/pages.yml"], "Automate"),
        ("audit", ["evidence_pack/report.md"], "Review"),
        ("export", ["ui/app.py"], "Ship"),
        ("assert", ["tests/test_api.py"], "Test"),
        ("plan", ["ROADMAP.md"], "Plan"),
        ("write", ["README.md"], "Understand"),
        ("implement", [], "Build"),
    ],
)
def test_commit_index_infers_legacy_stages(
    subject: str, paths: list[str], stage: str
) -> None:
    """Check stage inference and precedence of explicit case-insensitive tags."""
    assert commit_index.stage(subject, paths) == (stage, True)
    assert commit_index.stage("[rEvIeW] " + subject, paths) == ("Review", False)


def test_commit_index_preserves_group_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """Render chronological history and disclose which stages were inferred."""
    git_log = (
        "\x1eaaaaaaa\x1f2026-01-01\x1f[Test] first\n\ntests/test_a.py\n"
        "\x1ebbbbbbb\x1f2026-01-02\x1fsecond\n\ntests/test_b.py\n"
    )
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: git_log)
    document = commit_index.generate()
    assert [line for line in document.splitlines() if line.startswith("## ")] == [
        f"## {stage}" for stage in commit_index.STAGES
    ]
    first = "- 2026-01-01 `aaaaaaa` [Test] first"
    second = "- 2026-01-02 `bbbbbbb` second (inferred)"
    assert document.index(first) < document.index(second)


def test_indicator_reference_matches_registry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regenerate the checked-in indicator reference from the current registry."""
    checked_in = (Path(__file__).resolve().parents[1] / "docs/indicators.md").read_text(
        encoding="utf-8"
    )
    (tmp_path / "docs").mkdir()
    monkeypatch.chdir(tmp_path)
    indicator_docs.main()
    assert Path("docs/indicators.md").read_text(encoding="utf-8") == checked_in
