from asyncio import run
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from json import dumps, loads
from pathlib import Path
from threading import Barrier, Event
from urllib.parse import quote

import pytest
from starlette.types import ASGIApp, Message

from backtest.engine import run_backtest
from backtest.store import connect, save_result
from dsl.rules import Strategy
from research_engine import service
from research_engine.market_data import YahooProvider, synthetic_market
from research_engine.mcp_client import MCPFailure, NSEClient, Observation
from research_engine.research_desk import DeskJournal
from research_engine.service import Sample
from ui import app as web_app
from ui import context
from ui.app import create_app


async def _request(
    app: ASGIApp,
    path: str,
    method: str = "GET",
    payload: dict[str, object] | None = None,
    authorization: bytes | None = None,
) -> tuple[int, bytes]:
    messages: list[Message] = []

    async def receive() -> Message:
        return {
            "type": "http.request",
            "body": dumps(payload).encode(),
            "more_body": False,
        }

    async def send(message: Message) -> None:
        messages.append(message)

    path, _, query = path.partition("?")
    await app(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.4"},
            "method": method,
            "headers": [(b"content-type", b"application/json")]
            + ([(b"authorization", authorization)] if authorization else []),
            "path": path,
            "raw_path": path.encode(),
            "query_string": query.encode(),
            "server": ("local", 80),
            "scheme": "http",
        },
        receive,
        send,
    )
    return int(messages[0]["status"]), b"".join(
        msg.get("body", b"") for msg in messages if msg["type"] == "http.response.body"
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"idea": None},
        {"idea": ""},
        {"idea": " \t "},
        {"idea": "x" * 2001},
        {"idea": "EMA9 > EMA25", "seed": -1},
        {"idea": "EMA9 > EMA25", "seed": 2**31},
        {"idea": "EMA9 > EMA25", "seed": 10**100},
        {"idea": "EMA9 > EMA25", "seed": float("inf")},
        {"idea": "EMA9 > EMA25", "seed": float("nan")},
        {"idea": "EMA9 > EMA25", "asset": "ß"},
        {"idea": "EMA9 > EMA25", "asset": "NIFTY?"},
    ],
)
def test_invalid_research_data_returns_json_validation_error(
    tmp_path: Path, payload: dict[str, object]
) -> None:
    app = create_app(
        storage=tmp_path / "runs.sqlite3", offline=True, disable_providers=True
    )
    status, body = run(_request(app, "/api/research", "POST", payload))
    detail = loads(body)["detail"]
    assert status == 422 and detail
    if isinstance(detail, list):
        assert all(set(issue) == {"loc", "msg", "type"} for issue in detail)


def test_unicode_ticker_is_rejected_before_case_conversion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def unexpected_quotes(*args: object) -> None:
        pytest.fail("Invalid symbols must be rejected before fetching quotes")

    monkeypatch.setattr("ui.dashboard.watchlist.quotes", unexpected_quotes)
    app = create_app(storage=tmp_path / "runs.sqlite3")
    path = "/api/nse-dashboard/watchlist/quotes?tickers=" + quote("ß")
    assert run(_request(app, path))[0] == 422


def test_watchlist_normalizes_duplicates_and_preserves_nse_punctuation() -> None:
    from ui.dashboard import symbols

    assert symbols(" , m&m,M&M, bajaj-auto, BAJAJ-AUTO, ") == ["M&M", "BAJAJ-AUTO"]
    assert symbols(" , , ") == []


def test_optional_null_and_maximum_seed_are_valid() -> None:
    request = web_app.IdeaRequest(idea="EMA9 > EMA25", asset=None, seed=2**31 - 1)
    assert request.asset is None and request.seed == 2**31 - 1


@pytest.mark.parametrize("question", [None, "", " \t ", "\ud800"])
def test_invalid_hypothesis_text_never_reaches_journal(
    tmp_path: Path, question: str | None
) -> None:
    storage = tmp_path / "runs.sqlite3"
    app = create_app(storage=storage)
    status, body = run(
        _request(
            app,
            "/api/market-context/hypotheses",
            "POST",
            {"session": "2025-12-29", "due": "2025-12-31", "question": question},
        )
    )
    assert status == 422 and loads(body)["detail"]
    with DeskJournal(storage) as journal:
        assert not journal.list()


def test_hosted_access_guard_covers_research_data_and_reports(tmp_path: Path) -> None:
    password = tmp_path.name
    app = create_app(storage=tmp_path / "runs.sqlite3", access_password=password)
    assert run(_request(app, "/healthz"))[0] == 200
    valid = b"Basic " + b64encode(f"quant:{password}".encode())
    invalid = b"Basic " + b64encode(b"quant:wrong")
    for path in ("/", "/api/market-context", "/reports/1/csv"):
        assert run(_request(app, path))[0] == 401
        assert run(_request(app, path, authorization=invalid))[0] == 401
    assert (
        run(_request(app, "/api/research", "POST", {"idea": "EMA9 > EMA25"}))[0] == 401
    )
    assert run(_request(app, "/", authorization=valid))[0] == 200
    assert run(_request(app, "/reports/1/csv", authorization=valid))[0] == 404


def test_health_ignores_malformed_basic_credentials(tmp_path: Path) -> None:
    app = create_app(storage=tmp_path / "runs.sqlite3", access_password=tmp_path.name)
    malformed = b"Basic !!!"
    assert run(_request(app, "/healthz", authorization=malformed))[0] == 200
    assert run(_request(app, "/", authorization=malformed))[0] == 401
    paths = app.openapi()["paths"]
    assert "security" not in paths["/healthz"]["get"]
    assert paths["/api/research"]["post"]["security"]


def test_research_capacity_and_storage_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    active = Barrier(3)
    release = Event()

    def slow_storage(*args: object, **kwargs: object) -> None:
        if not release.is_set():
            active.wait(timeout=5)
            assert release.wait(timeout=5)
        raise OSError("private workspace path")

    monkeypatch.setattr(web_app, "research_and_export", slow_storage)
    app = create_app(storage=tmp_path / "runs.sqlite3", offline=True)

    def submit() -> tuple[int, bytes]:
        return run(_request(app, "/api/research", "POST", {"idea": "EMA9 > EMA25"}))

    with ThreadPoolExecutor(max_workers=2) as pool:
        inflight = [pool.submit(submit), pool.submit(submit)]
        try:
            active.wait(timeout=5)
            status, busy = submit()
            assert status == 503 and b"busy" in busy
        finally:
            release.set()
        for future in inflight:
            status, failure = future.result(timeout=5)
            assert status == 503 and b"private workspace" not in failure
    assert b"busy" not in submit()[1]


def test_offline_deployment_reports_mode_and_blocks_provider_requests(
    tmp_path: Path,
) -> None:
    """An offline deployment can be verified without contacting NSE or Yahoo."""
    app = create_app(
        storage=tmp_path / "runs.sqlite3", offline=True, disable_providers=True
    )
    status, body = run(_request(app, "/healthz"))
    assert status == 200 and loads(body) == {"status": "ok", "data_mode": "synthetic"}
    assert run(_request(app, "/api/nse-dashboard/pulse/mood"))[0] == 503
    assert run(_request(app, "/api/nse/bhavcopy/tools"))[0] == 503
    status, brief = run(_request(app, "/api/market-context"))
    assert status == 200 and loads(brief)["synthetic"] is True
    assert run(_request(app, "/api/market-context?synthetic=false"))[0] == 403


def test_provider_disable_takes_precedence_over_live_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_provider(asset: str) -> None:
        pytest.fail(f"Disabled provider was called for {asset}")

    monkeypatch.setattr(web_app, "_real_market", unexpected_provider)
    _, market = web_app._request_market(
        web_app.IdeaRequest(idea="EMA9 > EMA25"), offline=False, disable_providers=True
    )
    assert market is not None and market.synthetic


def test_synthetic_deployment_does_not_serve_archived_real_report(
    tmp_path: Path,
) -> None:
    storage = tmp_path / "archive.sqlite3"
    output = tmp_path / "exports"
    strategy = Strategy()
    market = replace(
        synthetic_market("NIFTY", date(2025, 12, 31), 40, 42), synthetic=False
    )
    result = run_backtest(strategy, market.bars)
    with connect(storage) as db:
        real_id = save_result(db, strategy, market, result)
        synthetic_id = save_result(
            db, strategy, replace(market, synthetic=True), result
        )
    for identifier in (real_id, synthetic_id):
        run_dir = output / f"run-{identifier}"
        run_dir.mkdir(parents=True)
        (run_dir / "report.md").write_text("Archived report", encoding="utf-8")
    app = create_app(output, storage=storage, offline=True, disable_providers=True)
    assert run(_request(app, f"/reports/{real_id}/md"))[0] == 404
    # A database restored with reused run IDs cannot authorize unmarked artifacts.
    assert run(_request(app, f"/reports/{synthetic_id}/md"))[0] == 404
    (output / f"run-{synthetic_id}" / ".synthetic").touch()
    assert run(_request(app, f"/reports/{synthetic_id}/md"))[0] == 200
    local = create_app(output, storage=storage)
    assert run(_request(local, f"/reports/{real_id}/md"))[0] == 200


def test_dashboard_widgets_fail_independently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def call(
        self: NSEClient, tool: str, *, ttl: str = "live", **arguments: object
    ) -> Observation:
        if tool == "get_market_mood":
            raise MCPFailure(tool, "Test outage")
        return Observation(
            {"date": "2026-11-27", "advances": 2, "declines": 1}, "2026-11-29T00:00:00Z"
        )

    monkeypatch.setattr(NSEClient, "call", call)
    app = create_app(storage=tmp_path / "runs.sqlite3")
    status, body = run(_request(app, "/api/nse-dashboard/pulse/mood"))
    assert status == 502 and b"Test outage" in body
    status, body = run(_request(app, "/api/nse-dashboard/pulse/breadth"))
    assert status == 200 and loads(body)["rows"][0]["advances"] == 2
    too_many = ",".join(f"S{i}" for i in range(51))
    assert (
        run(_request(app, f"/api/nse-dashboard/watchlist/quotes?tickers={too_many}"))[0]
        == 422
    )


@pytest.mark.smoke
@pytest.mark.parametrize("idea", ["EMA50 > EMA200", "EMA9 > EMA25"])
def test_ui_can_submit_and_retrieve_all_formats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, idea: str
) -> None:
    monkeypatch.setattr(
        service, "sample_settings", lambda: Sample("NIFTY", date(2025, 12, 31), 320, 42)
    )
    app = create_app(
        tmp_path / "out",
        tmp_path / "cache",
        offline=True,
        storage=tmp_path / "runs.sqlite3",
    )
    status, page = run(_request(app, "/"))
    assert status == 200 and b'<form id="research-form">' in page
    assert b'href="/nse-dashboard">NSE Dashboard</a>' in page
    assert (
        b"/api/research" in page
        and b"Research output only. Not investment advice." in page
    )

    status, payload = run(_request(app, "/api/research", "POST", {"idea": idea}))
    result = loads(payload)
    assert status == 200 and result["synthetic"] is True
    if idea == "EMA50 > EMA200":
        assert result["grade"] == "insufficient evidence"
    assert set(result["downloads"]) == {"html", "pdf", "md", "csv"}
    for fmt, link in result["downloads"].items():
        code, content = run(_request(app, link))
        assert code == 200 and content
        if fmt == "pdf":
            assert content.startswith(b"%PDF-")
        elif fmt == "csv":
            assert content.startswith(b"session,raw_entry,raw_exit,eligible_entry,exit")
        else:
            assert b"SYNTHETIC DATA" in content

    status, _ = run(_request(app, "/reports/999/pdf"))
    assert status == 404


def test_api_rejects_unsupported_ideas_and_formats(tmp_path: Path) -> None:
    app = create_app(
        tmp_path / "out",
        tmp_path / "cache",
        offline=True,
        storage=tmp_path / "runs.sqlite3",
    )
    code, body = run(_request(app, "/api/research", "POST", {"idea": "trade anything"}))
    assert code == 422 and b"supported" in body
    code, _ = run(_request(app, "/reports/1/sqlite3"))
    assert code == 422


def test_selected_symbol_requires_real_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fetch(
        self: YahooProvider,
        asset: str,
        start: date,
        end: date,
        *,
        require_full_history: bool,
    ) -> object:
        assert not require_full_history and start.year == end.year - 20
        if asset == "MISSING.NS":
            raise ValueError("missing")
        assert asset == "RELIANCE.NS"
        return replace(
            synthetic_market(asset, date(2025, 12, 31), 320, 42),
            synthetic=False,
            provider="Yahoo fixture",
        )

    monkeypatch.setattr(YahooProvider, "fetch_range", fetch)
    app = create_app(tmp_path / "out", storage=tmp_path / "runs.sqlite3")
    payload: dict[str, object] = {"idea": "EMA9 > EMA25", "asset": "reliance"}
    status, body = run(_request(app, "/api/research", "POST", payload))
    report = loads(body)
    assert (status, report["asset"], report["synthetic"]) == (200, "RELIANCE.NS", False)
    status, _ = run(
        _request(
            app, "/api/research", "POST", {"idea": "EMA9 > EMA25", "asset": "MISSING"}
        )
    )
    assert status == 503
    status, _ = run(
        _request(
            app,
            "/api/research",
            "POST",
            {
                "idea": "Buy NIFTY when RSI < 30; exit when RSI > 65",
                "asset": "RELIANCE",
            },
        )
    )
    assert status == 422


def test_alternate_database_does_not_serve_default_database_reports(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(web_app, "DEFAULT_OUTPUT", tmp_path)
    monkeypatch.setattr(web_app, "DEFAULT_STORAGE", tmp_path / "runs.sqlite3")
    report = tmp_path / "run-1" / "report.md"
    report.parent.mkdir()
    report.write_text("Default ledger report", encoding="utf-8")
    original = create_app(output=tmp_path, storage=tmp_path / "runs.sqlite3")
    alternate = create_app(output=tmp_path, storage=tmp_path / "archive.sqlite3")
    assert run(_request(original, "/reports/1/md")) == (200, b"Default ledger report")
    assert run(_request(alternate, "/reports/1/md"))[0] == 404


def test_context_page_and_shared_journal(tmp_path: Path) -> None:
    storage = tmp_path / "runs.sqlite3"
    app = create_app(
        tmp_path / "out", tmp_path / "cache", offline=True, storage=storage
    )
    status, page = run(_request(app, "/market-context"))
    assert status == 200 and b"NIFTY Market Context Monitor" in page
    assert b'id="expiry"' not in page and b"Options PCR" not in page
    assert b"20-session drawdown" in page and b"NSE advance share" in page
    assert (
        b'id="local-file-help"' in page
        and b"http://127.0.0.1:8000/market-context" in page
    )
    assert run(_request(app, "/market-context/plotly.js"))[0] == 200
    status, body = run(_request(app, "/api/market-context?as_of=2026-11-26T12:00:00Z"))
    assert status == 200 and loads(body)["options"]["status"] == "missing"
    status, body = run(_request(app, "/api/market-context?include_options=false"))
    assert status == 200 and "options" not in loads(body)
    assert run(_request(app, "/api/market-context?as_of=2026-11-26T12:00:00"))[0] == 422
    entry: dict[str, object] = {
        "asset": "NIFTY",
        "question": "क्या breadth बदली? M&M: 5% > 3% — “check” 📈",
        "session": "2026-11-26",
        "due": "2026-11-30",
    }
    status, body = run(_request(app, "/api/market-context/hypotheses", "POST", entry))
    assert status == 201
    with DeskJournal(storage) as journal:
        assert journal.list()[0].id == loads(body)["id"]
        assert journal.list()[0].question == entry["question"]
    assert (
        run(
            _request(
                app,
                "/api/market-context/hypotheses",
                "POST",
                dict(entry, due="2026-11-25"),
            )
        )[0]
        == 422
    )


def test_nse_explorer_serves_catalog_and_dated_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(storage=tmp_path / "runs.sqlite3")
    monkeypatch.setattr(
        context, "tool_catalog", lambda server: ({"name": "get_market_breadth"},)
    )
    monkeypatch.setattr(
        context,
        "run_tool",
        lambda server, name, arguments: {"structuredContent": arguments},
    )
    status, page = run(_request(app, "/market-context/nse"))
    assert status == 200 and b"NSE Data Explorer" in page
    status, body = run(_request(app, "/api/nse/bhavcopy/tools"))
    assert status == 200 and loads(body)[0]["name"] == "get_market_breadth"
    status, body = run(
        _request(
            app,
            "/api/nse/bhavcopy/tools/get_market_breadth",
            "POST",
            {"arguments": {"date": "2026-11-27"}},
        )
    )
    result = loads(body)
    assert status == 200 and result["source"] == "bhavcopy" and result["retrieved_at"]
    assert result["result"]["structuredContent"] == {"date": "2026-11-27"}
    assert run(_request(app, "/api/nse/another-host/tools"))[0] == 422


def test_managed_research_reports_and_persists_fills(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backtest.store import connect, load_result

    monkeypatch.setattr(
        service, "sample_settings", lambda: Sample("NIFTY", date(2025, 12, 31), 320, 42)
    )
    database = tmp_path / "risk.sqlite3"
    app = create_app(
        tmp_path / "out", tmp_path / "cache", offline=True, storage=database
    )
    request: dict[str, object] = {
        "idea": "Buy NIFTY when close > 0; exit when close < 0",
        "risk": {
            "stop": {"kind": "percent", "value": 2},
            "max_hold": 3,
            "sensitivity": True,
        },
    }
    code, body = run(_request(app, "/api/research", "POST", request))
    result = loads(body)
    assert code == 200 and result["exit_reasons"]["time exit"] > 0
    for format_, url in result["downloads"].items():
        code, report = run(_request(app, url))
        assert code == 200
        if format_ in {"md", "html"}:
            assert (
                b"Managed Trade Fills" in report
                and b"Rules only" in report
                and b"Stop 2.4" in report
            )
    with connect(database) as db:
        managed = load_result(db, result["run_id"])
        assert (
            managed and managed.trades and all(trade.fills for trade in managed.trades)
        )
        assert db.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 4
