"""Capture both themes and verify responsive research and report interactions."""

import os
from importlib import import_module
from pathlib import Path
from typing import Any

SIZES = ((1920, 1080), (1440, 900), (1024, 768), (390, 844))


def _audit(page: Any, axe: str) -> None:
    if axe:
        page.add_script_tag(path=axe)
        issues = page.evaluate("""async () => (await axe.run({runOnly:['color-contrast']})).violations
                                 .map(rule => rule.nodes.map(node => node.target))""")
        assert not issues, issues


def _research(page: Any, base: str) -> dict[str, Any]:
    page.goto(base)
    page.get_by_role("button", name="RSI oversold bounce", exact=True).click()
    with page.expect_response(
        lambda response: response.url.endswith("/api/research"), timeout=100_000
    ) as pending:
        page.get_by_test_id("run-research").click()
    assert pending.value.ok, pending.value.text()
    result: dict[str, Any] = pending.value.json()
    page.get_by_text("Report ready.", exact=True).wait_for()
    for url in result["downloads"].values():
        assert page.request.get(base + url).ok
    page.get_by_role("button", name="Risk", exact=True).click()
    page.frame_locator("#report-preview").get_by_role(
        "heading", name="Risk Analysis"
    ).wait_for()
    return result


def _secondary_pages(browser: Any, base: str, axe: str) -> None:
    page = browser.new_page(viewport={"width": 1024, "height": 768})
    page.goto(base)
    page.get_by_role("button", name="RSI oversold bounce", exact=True).wait_for()
    page.get_by_text("Advanced: type it instead", exact=True).click()
    page.locator("#idea").fill("Buy NIFTY when RSI < 30; exit when RSI > 65")
    page.get_by_role("link", name="Open the Strategy Builder", exact=True).click()
    page.wait_for_function(
        "document.querySelector('#builder-summary').textContent.includes('RSI')"
    )
    assert page.get_by_test_id("run-research").is_enabled()
    page.locator("#asset").fill("ß")
    page.wait_for_function(
        "document.querySelector('#builder-summary').textContent.includes('match pattern')"
    )
    assert page.get_by_test_id("run-research").is_disabled()
    page.locator("#asset").fill("m&m")
    page.wait_for_function(
        "document.querySelector('#builder-summary').textContent.includes('M&M.NS')"
    )
    assert page.get_by_test_id("run-research").is_enabled()
    page.close()
    for theme in ("light", "dark"):
        for path in ("/market-context", "/market-context/nse"):
            page = browser.new_page(
                viewport={"width": 390, "height": 844}, color_scheme=theme
            )
            page.goto(base + path)
            page.get_by_test_id("theme-toggle").wait_for()
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            ), path
            assert page.locator(".site-nav").evaluate(
                "nav => nav.scrollWidth <= nav.clientWidth"
            ), path
            if path == "/market-context":
                assert page.locator("#synthetic").evaluate("""checkbox => {
                    const input = checkbox.getBoundingClientRect();
                    const label = checkbox.closest('label').getBoundingClientRect();
                    return label.height >= 44 && input.height < label.height / 2 && input.left > label.left;
                }""")
            _audit(page, axe)
            page.close()


def _mobile_stock_layout(browser: Any, base: str) -> None:
    page = browser.new_page(viewport={"width": 390, "height": 900})
    page.goto(base + "/nse-dashboard/research")
    page.get_by_role("heading", name="Stock Research", exact=True).wait_for()
    gap, expected = page.locator(".market-workspace").evaluate("""workspace => {
        const [sidebar, content] = workspace.children;
        return [content.getBoundingClientRect().top - sidebar.getBoundingClientRect().bottom,
                parseFloat(getComputedStyle(workspace).rowGap)];
    }""")
    assert abs(gap - expected) < 1, (gap, expected)
    page.close()


def _dashboard_startup_and_theme(browser: Any, base: str) -> None:
    page = browser.new_page(color_scheme="light")
    held: list[Any] = []
    page.route("**/market-context/plotly.js", lambda route: held.append(route))
    page.goto(base + "/nse-dashboard/watchlist", wait_until="commit")
    search = page.get_by_role("button", name="Search", exact=True)
    symbol = page.locator("#symbol")
    symbol.fill("TCS")
    assert search.is_disabled()
    symbol.press("Enter")
    assert symbol.input_value() == "TCS"
    assert page.url == base + "/nse-dashboard/watchlist"
    assert held
    held.pop().continue_()
    page.wait_for_function("!document.querySelector('#symbol-form button').disabled")
    page.unroute("**/market-context/plotly.js")
    page.route(
        "**/api/nse-dashboard/pulse/breadth?*",
        lambda route: route.fulfill(
            json={
                "rows": [{"advances": 30, "declines": 20}],
                "chart": "breadth",
                "as_of": "2026-11-27",
                "failures": [],
            }
        ),
    )
    page.goto(base + "/nse-dashboard")
    page.wait_for_function("Boolean(document.querySelector('.js-plotly-plot')?.layout)")
    page.get_by_test_id("theme-toggle").click()
    page.wait_for_function(
        """() => {
        const layout = document.querySelector('.js-plotly-plot').layout;
        const theme = getComputedStyle(document.documentElement);
        return layout.paper_bgcolor.trim() === theme.getPropertyValue('--surface').trim() &&
               layout.font.color.trim() === theme.getPropertyValue('--ink').trim();
    }""",
        timeout=3000,
    )
    page.close()


def _results_screen(
    page: Any, width: int, theme: str, output: Path, axe: str, result: dict[str, Any]
) -> None:
    if width in (1440, 1024, 390):
        if width == 390:
            page.set_viewport_size({"width": width, "height": 500})
        page.route("**/api/research", lambda route: route.fulfill(json=result))
        page.get_by_role("button", name="RSI oversold bounce", exact=True).click()
        page.get_by_test_id("run-research").click()
        page.get_by_text("Report ready.", exact=True).wait_for()
        if width != 1440:
            assert page.locator(".jump-results").is_visible()
            assert page.locator("#results-title").evaluate("""el => {
                const title = el.getBoundingClientRect();
                const header = document.querySelector('.topbar').getBoundingClientRect();
                return title.top >= header.bottom && title.bottom < innerHeight;
            }""")
            return
        assert page.locator("#downloads").evaluate(
            "el => el.getBoundingClientRect().bottom < innerHeight"
        )
        assert page.locator("#metrics").evaluate(
            "el => el.getBoundingClientRect().bottom < innerHeight"
        )
        page.frame_locator("#report-preview").get_by_role(
            "heading", name="Executive Summary"
        ).wait_for()
        _audit(page, axe)
        _audit(
            page.locator("#report-preview").element_handle().content_frame(),
            axe,
        )
        page.screenshot(path=output / f"results-{width}-{theme}.png")


def _screens(
    browser: Any, base: str, output: Path, axe: str, result: dict[str, Any]
) -> None:
    for theme in ("light", "dark"):
        for width, height in SIZES:
            page = browser.new_page(
                viewport={"width": width, "height": height}, color_scheme=theme
            )
            page.goto(base)
            page.get_by_role(
                "button", name="RSI oversold bounce", exact=True
            ).wait_for()
            page.wait_for_function(
                "document.querySelector('#builder-summary').textContent.includes('Review rules')"
            )
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if width >= 1280:
                assert page.evaluate(
                    "document.documentElement.scrollHeight <= innerHeight"
                )
                assert page.get_by_test_id("run-research").evaluate(
                    "el => el.getBoundingClientRect().bottom < innerHeight"
                )
                assert page.locator(".strategy-scroll").evaluate(
                    "el => el.scrollHeight <= el.clientHeight"
                )
            page.screenshot(path=output / f"after-{width}-{theme}.png", full_page=True)
            _results_screen(page, width, theme, output, axe, result)
            page.close()


def main() -> None:
    """Run the UI verification using Playwright and an already running app."""
    output = Path("reports_output/ui-redesign")
    output.mkdir(parents=True, exist_ok=True)
    base = os.environ.get("BUILDER_TEST_URL", "http://localhost:8000")
    axe = os.environ.get("AXE_SCRIPT", "")
    playwright = import_module("playwright.sync_api")
    with playwright.sync_playwright() as engine:
        browser = engine.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        result = _research(page, base)
        page.goto(base)
        page.get_by_test_id("theme-toggle").click()
        chosen = page.locator("html").get_attribute("data-theme")
        page.get_by_role("link", name="Market Context Monitor", exact=True).click()
        page.get_by_role(
            "heading", name="Historical observations", exact=True
        ).wait_for()
        assert page.locator("html").get_attribute("data-theme") == chosen
        page.close()
        _screens(browser, base, output, axe, result)
        _secondary_pages(browser, base, axe)
        _mobile_stock_layout(browser, base)
        _dashboard_startup_and_theme(browser, base)
        for width in (360, 767, 768, 1279, 1280, 2560):
            page = browser.new_page(viewport={"width": width, "height": 900})
            page.goto(base)
            page.get_by_role(
                "button", name="RSI oversold bounce", exact=True
            ).wait_for()
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            ), width
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
