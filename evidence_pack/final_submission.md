---
type: Evidence Pack
title: AI Quant Research Analyst final submission
---
# Final Submission

AI Quant Research Analyst answers whether a daily strategy survives reproducible research checks. It converts an idea into typed rules, compiles restricted signals, measures a causal backtest, and reports benchmark comparisons, holdout results, uncertainty, and limitations.

Research output only. Not investment advice.

**SYNTHETIC DATA - results are not evidence of real-market performance.**

## Headline run

The offline EMA50/200 demo used synthetic NIFTY daily bars from 2012-08-02 to 2025-12-31 and seed 42. The development sample produced eight completed trades and a CAGR of 0.95% with a 95% bootstrap interval of -16.24% to 15.93%. Sharpe was 0.2343 with an interval of -0.4904 to 0.5413. The matched-entry benchmark ran 1,000 schedules and returned Inconclusive. The heuristic score was 60/100 and the grade was insufficient evidence. The engineered sparse fixture produced 18 trades and a profit factor of 3.5 and was flagged as overfit. The fixture batch also caught a look-ahead signal, rejected contradictory rules, found holdout collapse, and withheld contaminated holdout metrics. [Validation measures](phase-05-metrics.json) · [Benchmark measures](phase-06-metrics.json) · [Research measures](phase-07-metrics.json) · [Fixture outcomes](phase-09-fixtures.json)

The measured [default demo](phase-09-demo-default.txt) and [engineered overfit demo](phase-09-demo-bad.txt) both completed within the two-minute limit. The [Edge check](phase-09-browser.txt) exercised submission and all report formats, and the [browser capture](phase-09-ui.png) shows the completed run. [PDF rendering evidence](phase-08-pdf.txt) records the inspected export.

## Requirements and checks

| Requirements | Implementation and verification |
|---|---|
| REQ-001, REQ-002 | Typed strategy parsing, contradictions, missing exits, aliases, and unsupported operators. [DSL tests](../tests/test_dsl.py) |
| REQ-003, REQ-004 | Safe code generation, exact indicator arithmetic and warm-up, causal signals, and forward-data rejection. [Signal tests](../tests/test_signals.py) · [Fixture tests](../tests/test_demo.py) |
| REQ-005, REQ-006, REQ-007 | Next-open fills, costs, long/short exposure, option prices and expiry, full statistics and SQLite round-trip. [Backtest tests](../tests/test_backtest.py) · [Options tests](../tests/test_options.py) · [Store tests](../tests/test_run_store.py) |
| REQ-008 | Seeded data generation, adjusted-provider schema, cache replay, and offline failure fallback. [Data tests](../tests/test_market_data.py) |
| REQ-009, REQ-010 | Same-period comparators, matched random entries and documented verdicts. [Benchmark tests](../tests/test_benchmarks.py) · [Pipeline tests](../tests/test_pipeline.py) |
| REQ-011, REQ-012 | Ordered rolling windows, train-only fit, protected holdout, concurrency, and destination-independent state. [Windows tests](../tests/test_windows.py) · [Ledger tests](../tests/test_ledger.py) · [Pipeline tests](../tests/test_pipeline.py) |
| REQ-013, REQ-014, REQ-015 | Seeded path simulations, bootstrap intervals, trials and Bonferroni adjustment. [Resampling tests](../tests/test_resampling.py) · [Pipeline tests](../tests/test_pipeline.py) |
| REQ-016, REQ-017, REQ-018, REQ-019 | Minimum sample gate, heuristic overfit flags, regime/stress risk, and metric-tied suggestions. [Intelligence tests](../tests/test_intelligence.py) · [Fixture tests](../tests/test_demo.py) |
| REQ-020 | Shared Markdown, offline interactive HTML and rendered PDF. [Report tests](../tests/test_reports.py) |
| REQ-021 | Local form, ASGI submission and report downloads. [API tests](../tests/test_api.py) · [Browser evidence](phase-09-browser.txt) |
| REQ-022, REQ-023 | Timed offline demo, deliberate overfit mode and complete fixture batch. [Demo tests](../tests/test_demo.py) |
| REQ-024 | Committed source-to-evidence mapping and reproducible milestone output. [Evidence tests](../tests/test_evidence.py) · [Final checks](final-checks.txt) |

## Architecture and tradeoffs

The linear pipeline reuses the accounting engine for the submitted strategy and every comparator. SQLite stores trials, the protected holdout and dated run outputs. Plotly is embedded in HTML, and ReportLab exports vector charts and embedded fonts. [Architecture](../ARCHITECTURE.md) · [Decisions](../DECISIONS.md) · [Measured complexity](../METRICS.md)

Fallback data and modeled options have limited real-market relevance. Current constituents introduce survivorship bias. Trial adjustments reflect recorded variants, and sparse or dependent trades reduce inferential power. No live provider authorization was verified. [Scope and limitations](../README.md#limitations)

## Reproduce

From the repository root, use the installed environment.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python demo.py --offline
& $python demo.py --offline --bad
& $python -m scripts.batch
& $python -m uvicorn ui.app:app --host 127.0.0.1 --port 8000
```

[Local verification commands](../README.md#verification) reproduce the [final gate](final-checks.txt). Milestone output is retained alongside this submission.


REQ-025 is exercised by [risk execution and observed NIFTY fill tests](../tests/test_risk_management.py), the [research API and persistence test](../tests/test_api.py), and the [offline Edge workflow](../tests/browser_risk_management.py).
