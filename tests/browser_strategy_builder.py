"""Run the click-based browser acceptance against a running Research Desk."""

import os
from importlib import import_module
from pathlib import Path
from typing import Any


def _build(page: Any) -> None:
    page.get_by_role("button", name="RSI oversold bounce", exact=True).click()
    entry = page.get_by_role("group", name="Entry rules", exact=True)
    entry.get_by_role("button", name="Add rule", exact=True).click()
    second = entry.get_by_role("group", name="Rule 2", exact=True)
    second.get_by_label("Left indicator").select_option("close")
    second.get_by_label("Right side").select_option("indicator")
    second.get_by_label("Right indicator").select_option("sma")
    page.get_by_text("Show the strategy text", exact=True).click()
    page.locator("#compiled-text").get_by_text(
        "Buy NIFTY when rsi14 < 30 AND close > sma200; exit when rsi14 > 65", exact=True,
    ).wait_for()


def main() -> None:
    """Verify the compiled click-only strategy and capture both layouts."""
    playwright = import_module("playwright.sync_api")
    output = Path("reports_output/strategy-builder")
    output.mkdir(parents=True, exist_ok=True)
    base = os.environ.get("BUILDER_TEST_URL", "http://127.0.0.1:8000")
    with playwright.sync_playwright() as engine:
        browser = engine.chromium.launch(channel="msedge", headless=True)
        desktop = browser.new_page(viewport={"width": 1440, "height": 1000})
        desktop.goto(base)
        _build(desktop)
        desktop.get_by_role("button", name="Run research").click()
        desktop.get_by_text("Report ready.", exact=True).wait_for(timeout=100_000)
        assert desktop.get_by_role("link", name="PDF", exact=True).is_visible()
        desktop.screenshot(path=output / "desktop.png", full_page=True)
        mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        mobile.goto(base)
        _build(mobile)
        assert mobile.evaluate("document.documentElement.scrollWidth <= innerWidth")
        mobile.screenshot(path=output / "mobile.png", full_page=True)
        browser.close()


if __name__ == "__main__":
    main()
