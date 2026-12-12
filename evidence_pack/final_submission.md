---
type: Evidence Pack
title: AI Quant Research Analyst final submission
---
# Final Submission

AI Quant Research Analyst answers whether a daily strategy survives reproducible research checks. It converts an idea into typed rules, compiles restricted signals, measures a causal backtest, and reports benchmark comparisons, holdout results, uncertainty, and limitations.

Research output only. Not investment advice.

**SYNTHETIC DATA - results are not evidence of real-market performance.**

The [submission guide](../docs/SUBMISSION.md) records the December 12 Windows, Linux, and live browser verification and links to the judge walkthrough and release documents. The lifecycle evidence below records the original acceptance runs.

## Lifecycle attribution

| Stage | Codex capability used | Model | Reasoning effort | Why this model or effort | Output | What was corrected or rejected |
|---|---|---|---|---|---|---|
| Understand | not recorded | not recorded | not recorded | Gap reason: no historical session metadata | [Requirements](../REQUIREMENTS.md) | Scope bounded to supported daily research. |
| Plan | not recorded | not recorded | not recorded | Gap reason: no historical session metadata | [Roadmap](../ROADMAP.md) | The fixed vertical slice came before broader rules. |
| Set Up | not recorded | not recorded | not recorded | Gap reason: no historical session metadata | `bec1915` | Windows runtime limitations were documented. |
| Build | not recorded | not recorded | not recorded | Gap reason: no historical session metadata | `644efc7`, `955d326` | Restricted compilation and bounded accounting. |
| Test | not recorded | not recorded | not recorded | Gap reason: no historical session metadata | `86f2449`, `cf41095` | The four-bar split expectation was corrected. |
| Debug | not recorded | not recorded | not recorded | Gap reason: no historical session metadata | `39620cd`, `9b0f342` | Export-path holdout reset and Pages artifact race. |
| Review | AGENTS.md guidance, sandboxed checks and Git evidence review in the finishing run | not recorded | not recorded | Gap reason: no verifiable runtime metadata | [Lifecycle](../docs/LIFECYCLE.md), [session log](session_log.md) | Generated fallback files distorted the initial lint and metrics. |
| Ship | Codex implementation and local checks of requested Actions workflows | not recorded | not recorded | Gap reason: no verifiable runtime metadata | [Automation](../docs/AUTOMATION.md) | Scheduled jobs use synthetic inputs and isolate databases. |

## Model and reasoning effort discipline

The available historical artifacts support a contrast in task risk, from formatting to holdout integrity. They do not support a comparison of actual model or effort settings. The finishing policy assigns low effort to mechanical edits and high effort to validation, holdout, evidence and CI design, with escalation if a change affects an invariant or evidentiary claim. [Contributor guide](../AGENTS.md)

## Human direction

The user set the scope freeze, protected research invariants and required verifiable attribution. Codex was delegated the competition finishing work. Older records document the decision to defer optional LLM parsing, automated variant selection and advanced options. The records establish the decisions. Individual decision authorship is not recorded. [Decision log](../DECISIONS.md)

## Corrections and failures

The original split test incorrectly rejected four bars and was corrected to verify the actual two-by-two split. An export destination could have reopened holdout state before `39620cd`. The Pages artifact race was corrected by deploying only after the build job completed in `9b0f342`. [Decision log](../DECISIONS.md) · [Window tests](../tests/test_windows.py) · [Pipeline tests](../tests/test_pipeline.py)

The first Linux Compose check built the image and failed during startup. The image context had omitted the scripts package needed by the Market Context Monitor. The packaging fix includes that package and preserves failure logs before cleanup. [Docker context](../.dockerignore) · [CI workflow](../.github/workflows/ci.yml)

## Finishing verification

The December 5 baseline passed 213 tests with 20 opt-in skips and 87% coverage. The final gate at `b003a60` exited 0 with `NSE_LIVE_TESTS=1`. It passed all 239 tests and measured 84% branch coverage against the 80% threshold. Ruff, evidence, documentation and secret checks passed. Windows Application Control blocked the local pinned mypy runtime, so the gate verified Linux CI mypy for that exact commit. Linux clean-clone and Compose checks passed. The scheduled Actions artifacts contained the expected Markdown and CSV files. Pages served all six report exports. The existing Render health check returned 404 and remains a human-owned dashboard update. [Competition ledger](../COMPETITION_TASKS.md) · [CI](../.github/workflows/ci.yml)

## Headline run

The public comparison uses the engineered fixture and a separate EMA 9/25 run. A clean offline build reproduced 18 development trades, an Outperforms benchmark verdict, a 100/100 overfit score and zero holdout trades for the engineered case. The EMA sample recorded 52 development trades, an Inconclusive benchmark verdict, a 15/100 risk score and 24 holdout trades with −20.59% CAGR. The Pages build checks these values against the report exports. The walkthrough shows both reports and an actual run in an isolated synthetic web app. [Demo guide](../docs/DEMO_SCRIPT.md) · [Captioned walkthrough](competition-demo.webm)

On December 6, anonymous requests returned the public repository metadata, raw README, source ZIP and the deployed Pages content. The Linux run on the CI repair commit passed mypy, all test lanes, coverage, security and the clean-clone Compose smoke. The separate Render health endpoint reported live mode. [Competition verification ledger](../COMPETITION_TASKS.md) · [Public entry points](../README.md)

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

[Local verification commands](../README.md#verification) reproduce the [original acceptance checks](final-checks.txt). The [commit index](../docs/COMMIT_INDEX.md) traces the historical changes.

For the finishing gate, run `python scripts/submission_check.py`. The Windows fallback verifies the exact clean commit's Linux CI result. Run `python scripts/metrics.py` to regenerate the size and complexity snapshot. Add `NSE_LIVE_TESTS=1` to the local environment before starting the same coverage commands to reproduce the opt-in live checks.


REQ-025 is exercised by [risk execution and observed NIFTY fill tests](../tests/test_risk_management.py), the [research API and persistence test](../tests/test_api.py), and the [offline Edge workflow](../tests/browser_risk_management.py).
