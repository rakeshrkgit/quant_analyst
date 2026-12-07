"""Exercise managed strategy submission through a temporary offline research server."""

from datetime import date
from importlib import import_module
from pathlib import Path
from socket import AF_INET, SOCK_STREAM, socket
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from typing import Any
from unittest.mock import patch

import uvicorn

from research_engine.service import Sample
from ui.app import create_app


def _verify(page: Any, address: str) -> None:
    page.goto(address)
    page.get_by_role("button", name="EMA crossover", exact=True).click()
    page.get_by_text("Risk & Exit Management", exact=True).click()
    page.get_by_role(
        "button", name="Conservative (1R stop, 2R target)", exact=True
    ).click()
    run = page.get_by_role("button", name="Run research", exact=True)
    page.get_by_label("Level or distance").first.fill("0")
    assert run.is_disabled()
    page.get_by_label("Level or distance").first.fill("1")
    page.get_by_label("Prior-session volume cap %").fill("100")
    page.get_by_role("button", name="Save strategy", exact=True).click()
    page.get_by_role("button", name="Reset", exact=True).click()
    page.get_by_text("Risk & Exit Management", exact=True).click()
    assert not page.get_by_label("Risk management on").is_checked()
    page.get_by_role("button", name="Load strategy", exact=True).click()
    assert page.get_by_label("Risk management on").is_checked()
    assert page.get_by_label("Sizing method").input_value() == "risk"
    assert page.get_by_label("Prior-session volume cap %").input_value() == "100"
    with page.expect_response(
        lambda response: response.url.endswith("/api/research"), timeout=60_000
    ) as request:
        run.click()
    response = request.value
    assert response.ok, response.text()
    page.get_by_text("Report ready.", exact=True).wait_for(timeout=10_000)
    assert page.get_by_text("Exit reasons", exact=True).is_visible()
    assert page.get_by_role("link", name="PDF", exact=True).is_visible()
    audit = response.json()["downloads"]["csv"]
    assert (
        page.get_by_role("link", name="Signal CSV", exact=True).get_attribute("href")
        == audit
    )
    assert (
        page.request.get(address + audit)
        .text()
        .startswith("session,raw_entry,raw_exit")
    )


def main() -> None:
    """Verify reset, storage, validation and the complete research API from Edge."""
    playwright = import_module("playwright.sync_api")
    with TemporaryDirectory() as directory, socket(AF_INET, SOCK_STREAM) as listener:
        path = Path(directory)
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        app = create_app(
            path / "reports",
            path / "cache",
            offline=True,
            storage=path / "runs.sqlite3",
        )
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = monotonic() + 10
            while not server.started and worker.is_alive() and monotonic() < deadline:
                sleep(0.05)
            if not server.started:
                raise RuntimeError("The temporary research server did not start")
            sample = Sample("NIFTY", date(2025, 12, 31), 600, 42)
            with (
                patch("research_engine.service.sample_settings", return_value=sample),
                playwright.sync_playwright() as engine,
            ):
                browser = engine.chromium.launch(channel="msedge", headless=True)
                _verify(browser.new_page(), f"http://127.0.0.1:{port}")
                browser.close()
        finally:
            server.should_exit = True
            worker.join(timeout=10)


if __name__ == "__main__":
    main()
