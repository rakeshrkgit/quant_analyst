"""Exercise the five UAT regressions without calling live providers."""

from collections.abc import Iterator
from contextlib import contextmanager
from importlib import import_module
from os import getenv
from pathlib import Path
from re import compile as pattern
from socket import AF_INET, SOCK_STREAM, socket
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from typing import Any

import uvicorn

from research_engine.context_data import ContextStore, parse_import
from ui.app import create_app

NEW_CUTOFF = "2026-11-27T12:00:00Z"
OLD_CUTOFF = "2026-11-27T11:00:00Z"
BRIEF = pattern(r"/api/market-context\?")


@contextmanager
def _server() -> Iterator[str]:
    with TemporaryDirectory() as directory, socket(AF_INET, SOCK_STREAM) as listener:
        root = Path(directory)
        database = root / "runs.sqlite3"
        ContextStore(database).insert(
            parse_import(
                [
                    {
                        "kind": "prices",
                        "symbol": "NIFTY",
                        "provider": "UAT fixture",
                        "synthetic": True,
                        "session": "2026-11-26",
                        "observed_at": "2026-11-26T11:00:00Z",
                        "adjustment": "synthetic QA",
                        "closes": {"2026-11-25": 100, "2026-11-26": 105},
                    }
                ]
            )
        )
        listener.bind(("127.0.0.1", 0))
        app = create_app(
            root / "reports", root / "cache", offline=True, storage=database
        )
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = monotonic() + 10
            while not server.started and worker.is_alive() and monotonic() < deadline:
                sleep(0.05)
            assert server.started
            yield f"http://127.0.0.1:{listener.getsockname()[1]}"
        finally:
            server.should_exit = True
            worker.join(timeout=10)


def _load_cutoff(page: Any, cutoff: str) -> None:
    page.locator("#as-of").fill(cutoff)
    page.get_by_role("button", name="Load brief").click()


def _latest_cutoff(page: Any, base: str) -> None:
    page.goto(base + "/market-context")
    page.wait_for_function(
        "document.querySelector('#status').textContent.startsWith('As of ')"
    )
    held: list[Any] = []
    page.route(
        BRIEF,
        lambda route: (
            held.append(route) if "11%3A00" in route.request.url else route.continue_()
        ),
    )
    page.locator("#synthetic").check()
    _load_cutoff(page, OLD_CUTOFF)
    _load_cutoff(page, NEW_CUTOFF)
    status = page.locator("#status")
    page.wait_for_function(
        "document.querySelector('#status').textContent.includes('T12:00:00')"
    )
    assert len(held) == 1
    with page.expect_response(lambda response: "11%3A00" in response.url) as old:
        held.pop().continue_()
    old.value.json()
    page.wait_for_timeout(300)
    assert "T12:00:00" in status.inner_text(), status.inner_text()


def _journal(page: Any, base: str) -> None:
    page.goto(base + "/market-context")
    for name, text in (
        ("session", "2026-11-26"),
        ("due", "2026-11-28"),
        ("question", "One note"),
    ):
        page.locator(f"[name={name}]").fill(text)
    held: list[Any] = []
    page.route("**/api/market-context/hypotheses", lambda route: held.append(route))
    button = page.get_by_role("button", name="Record in Research Desk")
    button.dblclick()
    page.wait_for_timeout(200)
    assert len(held) == 1 and button.is_disabled(), (len(held), button.is_disabled())
    held.pop().fulfill(status=500, json={"detail": "Fixture failure"})
    page.get_by_text("Fixture failure", exact=True).wait_for()
    with page.expect_request("**/api/market-context/hypotheses"):
        button.click()
    page.wait_for_timeout(100)
    held.pop().continue_()
    page.get_by_text("Recorded hypothesis #1", exact=False).wait_for()
    assert button.is_enabled()


def _sort(page: Any, base: str) -> None:
    api = "**/api/nse-dashboard/"
    rows = [{"symbol": "TCS", "close": 10}, {"symbol": "RELIANCE", "close": 20}]
    page.add_init_script(
        "localStorage.setItem('nse-watchlist', '[\"TCS\",\"RELIANCE\"]')"
    )
    page.route(
        api + "session",
        lambda route: route.fulfill(
            json={"timestamp": NEW_CUTOFF, "scheduled_open": False}
        ),
    )
    page.route(
        api + "watchlist/quotes?*",
        lambda route: route.fulfill(
            json={"rows": rows, "as_of": NEW_CUTOFF, "failures": []}
        ),
    )
    page.goto(base + "/nse-dashboard/watchlist")
    symbol = page.get_by_role("button", name="Symbol", exact=True)
    header = symbol.locator("..")
    symbol.press("Enter")
    assert header.get_attribute("aria-sort") == "ascending"
    symbol.press("Enter")
    assert header.get_attribute("aria-sort") == "descending"
    page.get_by_role("button", name="Close", exact=True).press("Enter")
    assert header.get_attribute("aria-sort") is None
    assert page.locator("th[aria-sort=ascending]").count() == 1


def _required_field(page: Any, base: str) -> None:
    path = "**/api/nse/bhavcopy/tools"
    tool = {
        "name": "get_stock_history",
        "inputSchema": {
            "required": ["symbol"],
            "properties": {"symbol": {"type": "string"}},
        },
    }
    calls: list[dict[str, Any]] = []
    page.route(path, lambda route: route.fulfill(json=[tool]))

    def query(route: Any) -> None:
        calls.append(route.request.post_data_json)
        route.fulfill(
            json={"tool": tool["name"], "retrieved_at": NEW_CUTOFF, "result": {}}
        )

    page.route(path + "/get_stock_history", query)
    page.goto(base + "/market-context/nse")
    symbol = page.locator("[name=symbol]")
    symbol.fill("   ")
    button = page.get_by_role("button", name="Fetch NSE data")
    button.click()
    assert not symbol.evaluate("input => input.validity.valid")
    assert not calls
    symbol.fill("TCS")
    button.click()
    page.get_by_text("NSE response received.", exact=True).wait_for()
    assert calls == [{"arguments": {"symbol": "TCS"}}]


def _chart(page: Any, base: str) -> None:
    page.goto(base + "/market-context")
    empty = page.get_by_text("No observations in this window.", exact=True)
    plot = page.locator("#chart.js-plotly-plot")
    empty.wait_for()
    page.locator("#synthetic").check()
    _load_cutoff(page, NEW_CUTOFF)
    plot.wait_for()
    assert not empty.is_visible()
    page.locator("#synthetic").uncheck()
    _load_cutoff(page, NEW_CUTOFF)
    empty.wait_for()
    assert not plot.is_visible()


def main() -> None:
    """Run each regression independently and save the state behind its outcome."""
    output = Path(getenv("UAT_REGRESSION_DIR", "reports_output/uat-fixes"))
    engine = getenv("UAT_BROWSER", "edge")
    api = import_module("playwright.sync_api")
    failed = []
    with _server() as base, api.sync_playwright() as playwright:
        browser = (
            playwright.firefox.launch()
            if engine == "firefox"
            else playwright.chromium.launch(channel="msedge")
        )
        for check in (_latest_cutoff, _journal, _sort, _required_field, _chart):
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(6000)
            try:
                check(page, base)
                print(f"PASS {engine} {check.__name__}")
            except Exception as error:
                failed.append(check.__name__)
                print(f"FAIL {engine} {check.__name__}: {error!r}")
            finally:
                page.screenshot(
                    path=output / f"{engine}-{check.__name__}.png",
                    animations="disabled",
                )
                page.close()
        browser.close()
    if failed:
        raise SystemExit(f"Failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
