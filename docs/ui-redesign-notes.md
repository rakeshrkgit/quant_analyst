---
type: Engineering Notes
title: Research Desk interface redesign
---
# Research Desk interface redesign

## Audit

- **Research** (`/`) has NSE scrip and suggestions, template buttons and descriptions, direction, entry and exit rules, AND/OR groups, indicator search and explanations, periods and outputs, comparison, threshold chips or a second indicator, add/duplicate/delete/reorder, validation, summary, compiled text, advanced text and return link, regime checkbox, seed and Run. Results show the scrip, evidence verdict, benchmark, overfit score, development trades, source and date range, with a synthetic-data notice and Markdown, HTML and PDF links.
- **Market Context Monitor** (`/market-context`) has as-of date, expiry, history window, synthetic mode, load action, alerts and time-series chart. It shows benchmark, positioning and volatility, flows, basket and exchange breadth, and sector rotation. The journal takes session, ticker, due date and hypothesis.
- **NSE Data Explorer** (`/market-context/nse`) has server and tool selectors, schema-driven argument fields, fetch, result tables or a historical close chart, raw response and JSON download.
- **Generated HTML report** (`/reports/{run_id}/html`) contains executive summary, strategy and rules, data sources, performance and benchmark tables, equity, drawdown, trade-distribution and rolling-Sharpe charts, walk-forward, holdout, Monte Carlo, bootstrap, risk segments, overfit, suggested improvements, final assessment and limitations. OpenAPI documentation is served separately at `/docs`.

## Design

The workspace keeps the same research requests and exports. Report tabs display sections of the existing HTML artifact in a same-origin preview. Mobile and tablet stack the panels. Desktop scrolls each pane independently.

The entry and exit switch changes only the visible editor pane. The seed and regime checkbox live under Run settings, while Advanced opens the text editor. At smaller widths the action bar sticks to the bottom while the strategy is in view, and completed runs scroll to the results. The inline report uses the page theme, while standalone downloads retain their existing appearance.

## Screenshots

Playwright captures the layouts at 1920×1080, 1440×900, 1024×768 and 390×844 under `reports_output/ui-redesign/`.

- Baselines use `before-{width}.png`. Updated default views use `after-{width}-{theme}.png`. Populated dashboard captures use `results-1440-{theme}.png`.
- Run `python tests/browser_ui_redesign.py` with Playwright and Microsoft Edge available. Set `AXE_SCRIPT` to a local `axe.min.js` to check color contrast. The test samples viewport widths from 360 to 2560 pixels, verifies the report tabs and exports, and checks the default desktop viewport and compact results layout.

## Changelog

- Added a shared themed shell, compact strategy workspace and in-page report navigation across the research experience.
