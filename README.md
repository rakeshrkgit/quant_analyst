---
type: Project Guide
title: AI Quant Research Analyst
---
# AI Quant Research Analyst

Most AI trading tools answer “What should I trade?” This project asks “Is this strategy statistically valid, robust, and likely to survive real-world markets?” It turns supported daily NIFTY and NSE strategy ideas into repeatable research with benchmarks, uncertainty, and held-out validation.

## Run the offline demo

Use Python 3.11 or newer. The locked environment was verified on Windows with Python 3.13. Run from the repository root.

```powershell
python -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python demo.py --offline
```

If the Windows `python` launcher is unavailable, use the full path to your Python installation to create the virtual environment. For another supported Python version or platform, install the compatible dependencies from `requirements.in`. Each analysis prints its Markdown, HTML, and PDF paths under `reports_output/`. The HTML includes the Plotly runtime and works offline.

```powershell
& $python demo.py --offline --idea "Buy NIFTY when RSI < 30; exit when RSI > 65"
& $python demo.py --offline --bad
& $python -m scripts.batch
& $python -m uvicorn ui.app:app --host 127.0.0.1 --port 8000
```

Open the [local research UI](http://127.0.0.1:8000) or the [API schema](http://127.0.0.1:8000/docs). Submit an `idea` and optional `seed` to `POST /api/research`. Use the returned links to open or download the reports.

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

The desk writes a dated market brief and stock diagnostics CSV under `reports_output/research-desk/`. It uses NIFTY 50 and the ten-stock research universe. The brief requires all histories to agree on the latest session and rejects data older than seven calendar days relative to the exclusive cutoff. `--offline` produces a separately labeled synthetic brief. Use `--database` before the subcommand to keep a fixture journal isolated.

```powershell
& $python -m scripts.research_desk brief --end-date 2026-11-28
& $python -m scripts.research_desk --database reports_output/desk-demo.sqlite3 brief --offline --end-date 2026-11-28
& $python -m scripts.research_desk note INFY.NS "Check whether unusual volume persists" --session 2026-11-27 --due 2026-11-30
& $python -m scripts.research_desk journal
& $python -m scripts.research_desk resolve 1 "Volume normalized after reviewing the next session" --reviewed 2026-11-30
```

Use the identifier returned by `note` when recording an outcome. Omit the brief's `--end-date` to use today as the exclusive cutoff. Historical briefs show the reviews outstanding on their session date and hide later outcomes.

## How it works

The deterministic parser produces typed DSL rules. Validation checks the comparison grammar before code generation compiles a fixed template containing numeric inputs and approved operations. The daily engine applies next-open fills and costs. The first portion of the sample supports benchmarks, walk-forward tests, and recorded sensitivity trials. SQLite releases the final 30% once per lineage and replays stored metrics for identical requests. A shared report model produces the three formats.

The default research database is `reports_output/runs.sqlite3`. Choosing another report destination with `--output` preserves that database. The optional `QUANT_RESEARCH_DB` setting selects a separate workspace database. Retain the same database for an ongoing research lineage.

See [architecture](ARCHITECTURE.md), [requirements](REQUIREMENTS.md), [model and workflow decisions](DECISIONS.md), and the [evidence pack](evidence_pack/final_submission.md).

## Verification

```powershell
& $python -m ruff check .
& $python -m mypy .
& $python -m coverage run -m pytest
& $python -m coverage combine
& $python -m coverage report --fail-under=80
& $python scripts/metrics.py
```

## Limitations

- Synthetic prices model regimes, fat tails, and clustered volatility. They use weekday sessions and provide no evidence of real-market performance.
- Use the Yahoo adapter where authorized. `--years` explicitly enables the date-range workflow. The default cache-backed workflow uses `QUANT_ENABLE_ONLINE_DATA=1` to enable downloads.
- Options use a European pricing proxy, observed volatility, and assumed execution. Option-chain quotes, short borrow costs, liquidity, and intraday execution are outside the modeled scope.
- A universe built from current index constituents has survivorship bias. Historical point-in-time membership is unavailable in the supplied data. Reports disclose that limitation when present.
- A trial ledger and Bonferroni adjustment address the recorded search, while unrecorded prior exploration remains outside the correction. Bootstrap intervals can be imprecise when trades are sparse or dependent.

Research output only. Not investment advice.
