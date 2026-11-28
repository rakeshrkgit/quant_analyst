from asyncio import run
from datetime import date
from json import dumps, loads
from pathlib import Path

import pytest
from starlette.types import ASGIApp, Message

from research_engine import service
from research_engine.service import Sample
from ui.app import create_app


async def _request(
    app: ASGIApp, path: str, method: str = "GET", payload: dict[str, object] | None = None,
) -> tuple[int, bytes]:
    messages: list[Message] = []

    async def receive() -> Message:
        return {"type": "http.request", "body": dumps(payload).encode(), "more_body": False}

    async def send(message: Message) -> None:
        messages.append(message)

    await app({
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
        "method": method, "headers": [(b"content-type", b"application/json")],
        "path": path, "raw_path": path.encode(), "query_string": b"",
        "server": ("local", 80), "scheme": "http",
    }, receive, send)
    return int(messages[0]["status"]), b"".join(
        msg.get("body", b"") for msg in messages if msg["type"] == "http.response.body"
    )


def test_ui_can_submit_and_retrieve_all_formats(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "sample_settings", lambda: Sample("NIFTY", date(2025, 12, 31), 320, 42))
    app = create_app(tmp_path / "out", tmp_path / "cache", offline=True,
                     storage=tmp_path / "runs.sqlite3")
    status, page = run(_request(app, "/"))
    assert status == 200 and b'<form id="research-form">' in page
    assert b"/api/research" in page and b"Research output only. Not investment advice." in page

    status, payload = run(_request(app, "/api/research", "POST", {"idea": "EMA50 > EMA200"}))
    result = loads(payload)
    assert status == 200 and result["synthetic"] is True
    assert result["grade"] == "insufficient evidence"
    assert set(result["downloads"]) == {"html", "pdf", "md"}
    for fmt, link in result["downloads"].items():
        code, content = run(_request(app, link))
        assert code == 200 and content
        if fmt == "pdf":
            assert content.startswith(b"%PDF-")
        else:
            assert b"SYNTHETIC DATA" in content

    status, _ = run(_request(app, "/reports/999/pdf"))
    assert status == 404


def test_api_rejects_unsupported_ideas_and_formats(tmp_path: Path) -> None:
    app = create_app(tmp_path / "out", tmp_path / "cache", offline=True,
                     storage=tmp_path / "runs.sqlite3")
    code, body = run(_request(app, "/api/research", "POST", {"idea": "trade anything"}))
    assert code == 422 and b"supported" in body
    code, _ = run(_request(app, "/reports/1/sqlite3"))
    assert code == 422
