---
type: Project Guide
title: AI Quant Research Analyst
---
# AI Quant Research Analyst

Backtests can look convincing after repeated tuning. Quant Analyst reserves a protected 30% holdout, records trials with a Bonferroni adjustment, compares against seeded random schedules, and reports uncertainty intervals.

[Submission guide](docs/SUBMISSION.md) · [Captioned demo](https://rakeshrkgit.github.io/quant_analyst/#review-title) · [Download source ZIP](https://codeload.github.com/rakeshrkgit/quant_analyst/zip/refs/heads/codex/main-build) · [Codex evidence pack](evidence_pack/final_submission.md)

## Run the release check

Extract the source ZIP and run this command from its root with Docker Engine and Docker Compose v2 available. The first build needs internet access to fetch the pinned image and dependencies. Verification uses synthetic observations and needs no credentials or market-data access.

```sh
docker compose run --build --rm --no-deps research python -m scripts.grade_release
```

The check starts an isolated local app, submits one research run, and downloads HTML, Markdown, PDF, and CSV. Exit code `0` and a final JSON line containing `"status": "pass"` indicate success. If Docker is unavailable, create the [Python 3.13 environment](#run-the-offline-demo) and run `python -m scripts.grade_release` with that environment's interpreter.

## Explore the demo

Start with the two public reports. The engineered fixture beats its development benchmark on 18 trades and has zero holdout trades. The EMA 9/25 case has 24 holdout trades and a −20.59% holdout CAGR. Both cases use synthetic data to illustrate how the validation works. [Compare the reports](https://rakeshrkgit.github.io/quant_analyst/#sample-title)

Run `docker compose up --build` and open `http://localhost:8000` for the synthetic web app.

The separate hosted app reported live mode during the December 6 check. Use the public reports or the offline app for the reproducible submission examples. [Hosted live app](https://quant-analyst-eeym.onrender.com/)

The synthetic deployment serves synthetic Market Context observations and published synthetic research reports. Regenerate older synthetic reports if they predate the publication marker.

Hosted deployments can protect application and report requests with a shared password behind HTTPS. [Hosted release configuration](docs/RELEASE_STEPS.md#hosted-service)

| Stage | Evidence |
|---|---|
| Understand | [Requirements](REQUIREMENTS.md) |
| Plan | [Roadmap](ROADMAP.md) |
| Set up | [Quality workflow](.github/workflows/ci.yml) |
| Build | [Research pipeline](research_engine/pipeline.py) |
| Test | [Holdout tests](tests/test_ledger.py) |
| Debug | [Corrections and failures](evidence_pack/final_submission.md#corrections-and-failures) |
| Review | [Lifecycle and commit evidence](docs/LIFECYCLE.md) |
| Ship and automate | [Automation](docs/AUTOMATION.md) and [release steps](docs/RELEASE_STEPS.md) |

Codex was used in the build process. The product is deterministic, and optional LLM parsing was deferred by design.

Research output only. Not investment advice.

## Run the offline demo

Use Python 3.11 or newer. The locked environment was verified on Windows with Python 3.13. Run from the repository root.

```powershell
python -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python demo.py --offline
```

If the Windows `python` launcher is unavailable, use the full path to your Python installation to create the virtual environment. For another supported Python version or platform, install the compatible dependencies from `requirements.in`. Each analysis prints its Markdown, HTML, and PDF paths under `reports_output/`. The HTML includes the Plotly runtime and works offline.

On Linux and macOS, from the repository root with Python 3.13 installed:

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python demo.py --offline
```

```powershell
& $python demo.py --offline --idea "Buy NIFTY when RSI < 30; exit when RSI > 65"
& $python demo.py --offline --bad
& $python -m scripts.batch
& $python -m uvicorn ui.app:app --host 127.0.0.1 --port 8000
```

Explore the [public GitHub Pages demo](https://rakeshrkgit.github.io/quant_analyst/) or open the sample in [interactive HTML](https://rakeshrkgit.github.io/quant_analyst/sample/report.html), [Markdown](https://rakeshrkgit.github.io/quant_analyst/sample/report.md), or [PDF](https://rakeshrkgit.github.io/quant_analyst/sample/report.pdf). The Pages workflow generates these exports from an isolated offline run with synthetic data.

After starting FastAPI, open `http://127.0.0.1:8000` for the Strategy Builder or visit `/docs` for the API schema. The [daily OHLCV indicator reference](docs/indicators.md) lists lookbacks, outputs and causal transforms. Set `QUANT_WEB_DATA_MODE=synthetic` before starting bare Uvicorn for a provider-free backtest. The Compose and Render configurations select that mode by default. In live mode the builder requests up to 20 years of adjusted daily Yahoo Finance data and shows the actual session range or a source error.

## Judging criteria map

| Criterion | Evidence |
|---|---|
| Lifecycle coverage and depth | [Lifecycle map](docs/LIFECYCLE.md), [automation](docs/AUTOMATION.md), [commit index](docs/COMMIT_INDEX.md) |
| Codex capability use and fit | [Contributor rules](AGENTS.md), [evidence pack](evidence_pack/final_submission.md), [session log](evidence_pack/session_log.md) |
| Model and reasoning-effort discipline | [Provenance and policy](evidence_pack/final_submission.md#model-and-reasoning-effort-discipline), [session log](evidence_pack/session_log.md) |
| Working result and engineering craft | [Offline release](docs/RELEASE_STEPS.md), [CI](.github/workflows/ci.yml), [fill tests](tests/test_backtest.py) |
| Problem worth solving and originality | [Requirements](REQUIREMENTS.md), [holdout regression](tests/test_pipeline.py), [demo storyboard](docs/DEMO_SCRIPT.md) |

For `POST /api/research`, send `idea`, `asset`, and optionally `seed`. Existing callers can omit `asset` to use the symbol in the idea, or NIFTY for an EMA shorthand. Use the returned links to download the reports.

The Strategy Input checkbox sends `avoid_adverse_regime: true` to block new long entries in Bear sessions and short entries in Bull sessions. This optional equity filter uses the selected scrip's trailing 63-session closing return available before the next open. Bull is above +5%, Bear is below −5%, and both thresholds fall inside Sideways. Warm-up sessions remain eligible. Existing positions retain their exit rules.

## Run with real market data

Request 20 calendar years of adjusted daily Yahoo Finance history for Reliance.

```powershell
& $python demo.py --years 20 --idea "Buy RELIANCE.NS when EMA50 > EMA200; exit when EMA50 < EMA200"
```

`--years` explicitly selects Yahoo Finance and stops if the source cannot cover the requested window. Use `--end-date 2026-11-28` to reproduce the window ending November 27, 2026. The end date is exclusive. Check **Data Sources** for the actual dates returned.

`& $python -m scripts.swing_study --end-date 2026-11-28` runs the confirmed-swing EMA9/EMA25 study on Reliance. The study logs the window search, compares it with ungated crossovers, and writes a Markdown report and development signal CSV under `reports_output/swing-reliance/`.

For the available NIFTY 50 Yahoo history in that window, run `& $python -m scripts.swing_study --asset NIFTY --start-date 2007-09-17 --end-date 2026-11-28`. Outputs are under `reports_output/swing-nifty/`.

Run `& $python -m scripts.universe_study --end-date 2026-11-28` for the ten-stock strategy screen. It compares three fixed candidates and two controls on a shared trading calendar. The report and per-stock CSV are under `reports_output/nse-strategy-screen/`.

Run `& $python -m scripts.major_swing_study --end-date 2026-11-28` for the mirrored long and short swing-timing study. The report and per-stock CSV are under `reports_output/major-swings/`. The later-period comparison reuses a period examined earlier in the project.

Run `& $python -m scripts.major_swing_ablation --end-date 2026-11-28` to isolate entry filters and exits under the [frozen swing protocol](docs/major-swing-v2.md). Outputs are under `reports_output/major-swing-ablation/`.

Run `& $python -m scripts.catalog_study --end-date 2026-11-28` to audit the 1,000-strategy catalog against the same ten-stock panel. The development screen logs evaluated pairs, reports unavailable inputs or unsupported primitives, and leaves the holdout reserved. The Markdown report and pair-level CSV are under `reports_output/catalog-study/`.

The catalog interpreter supports daily swing structures, classical chart patterns, harmonic ratios, mechanical Elliott patterns, Ichimoku, Supertrend, and breakout and oscillator signals. Chart patterns use confirmed pivots with three bars on each side where the rule omits a window. Strategy rows that require intraday, option-chain or volume-at-price inputs remain feed-dependent.

## Daily research desk

### Four-page NSE dashboard

Start the existing FastAPI server with `python -m uvicorn ui.app:app --host 127.0.0.1 --port 8000`, then open `/nse-dashboard`. All widget data comes from the official NSE MCP Bhavcopy and cash-market services. The browser stores the watchlist locally and caps it at 50 symbols. Failed widgets have their own retry action and tables export to CSV.

```mermaid
flowchart LR
    UI[Dashboard pages] --> API[FastAPI widgets]
    API --> S[Typed transforms]
    S --> C[Async NSE client]
    C --> DB[(SQLite cache)]
    C --> NSE[NSE MCP servers]
```

| Page | NSE MCP data |
|---|---|
| Market Pulse | Market breadth, market mood, index snapshot, top movers and turnover |
| Watchlist | Bulk Bhavcopy quotes, delayed cash-market quotes, 52-week range, moving averages, volume analysis |
| Stock Research | Symbol search, cursor-based stock history, moving averages, volume analysis, corporate actions, stock vs index, and index history |
| Sector Rotation | Index performance, valuations, index movers, comparison and index history |

`config.yaml` contains a JSON-compatible YAML mapping for cache intervals, concurrency and timeout. Use `NSE_DASHBOARD_CONFIG` to select another configuration. Older completed history chunks remain in the cache. To run the opt-in live tool smoke tests in PowerShell, set `$env:NSE_LIVE_TESTS = "1"` and run `python -m pytest tests/test_nse_dashboard.py`.

The status badge estimates the regular India market schedule. Exchange holidays and special sessions can differ. The pulse shows the latest available completed session. Cash-market quotes can be delayed. Index movers live in their own units, so constituent contributions to NIFTY points remain unavailable. Charted historical prices are as published by NSE and can have corporate-action discontinuities. See the [captured tool contract](docs/mcp_tool_contract.md) and [dashboard decisions](docs/decisions.md).

The desk writes a dated market brief and stock diagnostics CSV under `reports_output/research-desk/`. It uses NIFTY 50 and the ten-stock research universe. The brief requires all histories to agree on the latest session and rejects data older than seven calendar days relative to the exclusive cutoff. `--offline` produces a separately labeled synthetic brief. Use `--database` before the subcommand to keep a fixture journal isolated.

```powershell
& $python -m scripts.research_desk brief --end-date 2026-11-28
& $python -m scripts.research_desk --database reports_output/desk-demo.sqlite3 brief --offline --end-date 2026-11-28
& $python -m scripts.research_desk note INFY.NS "Check whether unusual volume persists" --session 2026-11-27 --due 2026-11-30
& $python -m scripts.research_desk journal
& $python -m scripts.research_desk resolve 1 "Volume normalized after reviewing the next session" --reviewed 2026-11-30
```

Use the identifier returned by `note` when recording an outcome. Omit the brief's `--end-date` to use today as the exclusive cutoff. Historical briefs show the reviews outstanding on their session date and hide later outcomes.

### NIFTY Market Context Monitor

The monitor shares the desk's SQLite journal. On Windows, run `powershell -NoProfile -File .\scripts\start_market_context.ps1` from the repository and open `/market-context` on the local FastAPI server. The launcher uses the verified local archive when present and honors an explicit `QUANT_RESEARCH_DB`. Select an as-of timestamp to review adjusted NIFTY returns and drawdown, exchange and tracked-universe participation, and sector rotation. The chart window controls how much archived history appears. Use the journal to record a hypothesis for review.

```powershell
$env:QUANT_RESEARCH_DB = "reports_output/market-context/archive.sqlite3"
& $python -m scripts.market_context refresh-prices --end-date 2026-11-28
& $python -m scripts.market_context refresh-nse --session 2026-11-27
& $python -m scripts.market_context brief --as-of ([DateTimeOffset]::UtcNow.ToString("o")) --output reports_output/market-context/real
& $python -m scripts.market_context import examples/market_context.json
& $python -m scripts.market_context brief --as-of 2026-11-28T14:00:00Z --synthetic --output reports_output/market-context/synthetic
& $python -m scripts.market_context replay reports_output/market-context/synthetic/context.json --output reports_output/market-context/replay
& $python -m pytest tests/test_market_context.py tests/test_nse_data.py tests/test_api.py
& $python -m uvicorn ui.app:app
```

Refresh captures adjusted daily Yahoo closes through an exclusive end date. Use the timestamp printed after refresh or a later cutoff. The archive records when prices were collected, even when the underlying bars are older. Briefs and replay run offline. Each brief writes `brief.md` and `context.json`, which includes the exact observations used.

`refresh-nse` uses the [official NSE Bhavcopy MCP API](https://www.nseindia.in/nse-mcp) for informational, noncommercial research. Request a completed session explicitly. The desk reports exchange-wide breadth separately from the ten-stock or imported NIFTY 100 breadth. It rejects fallback dates returned by the API and leaves archived data intact if a refresh fails.

To include the same archived observation in the Daily Research Desk brief, run
`& $python -m scripts.research_desk brief --end-date 2026-11-28 --context-as-of ([DateTimeOffset]::UtcNow.ToString("o"))`
with the same database. The NSE section requires an exact session match and an observation available by the supplied cutoff.

Open **NSE Data Explorer** from the monitor or visit `/market-context/nse` on the local FastAPI server to query Bhavcopy and cash-market tools. The explorer uses the live tool schemas to build forms for historical prices, stock and index comparisons, valuations, corporate actions, market movers, breadth, quotes, and instrument lists. It shows provider dates and a separate retrieval timestamp, renders comparable dated close series when available, and lets you download the original result as JSON. Queries run on demand and stay separate from archived as-of briefs. The provider's cache administration functions are outside the research interface.

For an offline options brief, use an authorized CSV from the NSE Option Chain page. Keep the displayed timestamp and underlying value. [NSE Option Chain](https://www.nseindia.in/option-chain)

```powershell
& $python -m scripts.market_context --database reports_output/market-context/archive.sqlite3 import-option-csv option-chain.csv --expiry YYYY-MM-DD --observed-at "YYYY-MM-DDTHH:MM:SS+05:30" --spot UNDERLYING_VALUE
```

Use the actual expiry, snapshot time, and NIFTY spot from the download. The export is treated as one NIFTY expiry. Rows missing open interest on either side are omitted, and unavailable IV and premiums stay blank. Generate the CLI brief with an as-of time at or after the snapshot time.

Import a JSON array following the [working fixture](examples/market_context.json). Supply data you are authorized to store and use.

| Record kind | Required payload beyond common fields |
|---|---|
| `options` | `expiry`, `spot`, and unique `strikes` with `strike`, `call_oi`, `put_oi`. Optional `call_iv` and `put_iv` use percent units (e.g. 20 for 20%). Optional `call_price` and `put_price` are comparable premiums. Use consistent OI and premium units from the provider. |
| `flows` | `segment`, `unit`, `publication` (`provisional` or `final`), signed net `fii` and `dii`. |
| `breadth` | `universe` (`NIFTY 100` or `Research basket`), `effective` membership date, and `members` mapping symbols to decimal returns or null. Include all 100 symbols for NIFTY 100. |
| `prices` | `symbol` (`NIFTY` for the benchmark), `adjustment`, and `closes` mapping ISO session dates to adjusted closing values. |

Each record also requires `kind`, `provider`, `session`, offset-aware `observed_at`, and a `synthetic` boolean. Use the original documented availability time for imported historical releases and preserve revisions as separate observations. Use consistent source definitions over time.

Option comparisons require the same provider, expiry and complete strike set. The PCR percentile compares the current ratio with at least five earlier valid ratios. ATM IV averages the call and put IV at the strike nearest spot. Flow totals and streaks use reported sessions within one provider, segment and unit. Sector returns subtract the benchmark return over identical dates. During weekdays the weekly comparison uses the previous Monday–Sunday week, and on weekends it includes the week just ended. A snapshot is stale after seven calendar days. The desk uses its ten-stock basket when no breadth file is available. Live option chains, institutional flows and NIFTY 100 membership require authorized input files.

## How it works

The deterministic parser produces typed DSL rules. Validation checks the comparison grammar before code generation compiles a fixed template containing numeric inputs and approved operations. The daily engine applies next-open fills and costs. The first portion of the sample supports benchmarks, walk-forward tests, and recorded sensitivity trials. SQLite releases the final 30% once per lineage and replays stored metrics for identical requests. A shared report model produces the three formats.

The default research database is `reports_output/runs.sqlite3`. Choosing another report destination with `--output` preserves that database. The optional `QUANT_RESEARCH_DB` setting selects a separate workspace database. Retain the same database for an ongoing research lineage.

See [architecture](ARCHITECTURE.md), [requirements](REQUIREMENTS.md), [model and workflow decisions](DECISIONS.md), and the [evidence pack](evidence_pack/final_submission.md).

## Verification

```powershell
& $python -m ruff check .
& $python -m ruff format --check .
& $python -m mypy .
& $python -m coverage run -m pytest
& $python -m coverage combine
& $python -m coverage report --fail-under=80
& $python scripts/metrics.py
```

## Limitations

NSE and Yahoo Finance data are for informational, noncommercial research in this project. Use provider data only where authorized and follow its terms. The software license does not grant rights to third-party market data. The [data hygiene record](docs/DATA_HYGIENE.md) identifies the legacy test fixture excerpts and verification scope.

- Synthetic prices model regimes, fat tails, and clustered volatility. They use weekday sessions and provide no evidence of real-market performance.
- Use the Yahoo adapter where authorized. `--years` explicitly enables the date-range workflow. The default cache-backed workflow uses `QUANT_ENABLE_ONLINE_DATA=1` to enable downloads.
- Options use a European pricing proxy, observed volatility, and assumed execution. Option-chain quotes, short borrow costs, liquidity, and intraday execution are outside the modeled scope.
- A universe built from current index constituents has survivorship bias. Historical point-in-time membership is unavailable in the supplied data. Reports disclose that limitation when present.
- Adjusted price history can contain later revisions. The truncated-signal check tests calculator behavior on the supplied series. Historical data vintages and publication timing require separately archived point-in-time inputs.
- A trial ledger and Bonferroni adjustment address the recorded search, while unrecorded prior exploration remains outside the correction. Bootstrap intervals can be imprecise when trades are sparse or dependent.

Research output only. Not investment advice.

See the [Risk & Exit Management guide](docs/risk-management.md) for the builder workflow, execution defaults, and replayable NIFTY fill checks.

## Reproduce the research evidence

The report puts the integrity checks, 95% historical daily expected shortfall, development parameter-sensitivity plot, walk-forward results, and final holdout alongside Sharpe, Sortino, MAR and maximum drawdown. The **Signal CSV** contains one row per development session with indicator values and pre-filter and post-filter flags. Report suggestions cite the measured triggers and thresholds.

Replay an existing authorized market cache JSON from `data/cache` using the same idea and research database. The replay validates the archived bars and keeps their dates and provenance. The command uses the supplied file directly and fails clearly when it is missing or invalid.

```powershell
& $python demo.py --replay-market 'data/cache/<snapshot>.json' --idea 'EMA9 > EMA25'
```

Research replays simulate daily fills. The project does not route paper or live orders.
