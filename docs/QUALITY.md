---
type: Verification Guide
title: Repository quality baseline
---
# Repository Quality Baseline

Use the locked requirements and the Linux quality workflow as the authoritative environment. Ruff enforces formatting plus the async, bugbear, security and modernization rules listed in `pyproject.toml`. Mypy runs in strict mode against project source and tests with Python 3.11 as the type compatibility target. This includes HTTP request models, CLI functions, persistence and provider adapters. Windows Application Control can prevent the pinned mypy binary from starting. In that case the submission gate requires successful Linux mypy on the exact commit.

The starting run executed 223 of 243 collected cases, with 223 passes, no failures and 20 opt-in live skips. Combined branch coverage was 84% against the 80% threshold. Ruff lint passed and formatting flagged 102 files. Linux mypy, image build and synthetic startup passed. The local synthetic health endpoint returned 200. The baseline secret scan reported zero findings. The initial Python dependency audit found no known advisories. The Bandit audit reported six medium findings and no high findings, with restricted compilation and URL handling reviewed separately from the accounting engine.

| Coverage area | Reference |
|---|---|
| Malformed, unsorted, empty, duplicate and stale data | [Market data tests](../tests/test_market_data.py) |
| Fill timing, costs, sizing and exit arithmetic | [Legacy backtests](../tests/test_backtest.py), [managed execution](../tests/test_risk_management.py) |
| Look-ahead, chronological isolation and modeled option boundaries | [Signals](../tests/test_signals.py), [windows](../tests/test_windows.py), [option pricing](../tests/test_options.py) |
| Holdout reuse, retry, races and lineage | [Ledger](../tests/test_ledger.py), [pipeline](../tests/test_pipeline.py) |
| API validation, CLI errors and atomic report publication | [API](../tests/test_api.py), [CLI](../tests/test_demo.py), [reports](../tests/test_reports.py) |
| Hosted and local browser smoke | [Linux Compose](../.github/workflows/ci.yml), [browser workflow](../tests/browser_ui_redesign.py) |

## Test lanes and evidence

Run the complete suite with `python -m coverage run -m pytest`. For focused runs, use `-m "not integration and not smoke and not live"` for fast tests, `-m "(integration or live) and not smoke"` for integration, or `-m "smoke and not live"` for the offline CLI and ASGI workflows. Browser scripts remain standalone. A container smoke launches Uvicorn and checks health before sending a synthetic strategy request.

Pytest assigns each test a temporary database path and clears inherited provider settings. Report-writing tests supply temporary output and cache paths. CI sets `NSE_LIVE_TESTS=0`. Run `pytest -m live` with `NSE_LIVE_TESTS=1` only when authorized to call NSE. The default CI integration report records those tests as skipped.

The `python-test-evidence` artifact contains `unit.xml`, `integration.xml`, `smoke.xml`, `coverage.xml` and `metrics.md`. JUnit records case outcomes, skip reasons, errors and durations. The job checks all files individually and applies the existing 80% combined branch coverage threshold.

## Security checks

The Linux security job uses the [scanner lock](../requirements-security.txt) to run a complete Git-history secret scan, pip-audit against both locks, Bandit for Python source, and GitHub dependency review on pull requests. The `python-security` artifact keeps dependency and source JSON alongside the secret scan result. Missing evidence, a Python advisory, a scanner error or a high-severity source finding fails the job.

The initial source review checked parameterized SQLite queries, fixed-argument subprocess calls, the workflow test's constructor-free YAML loader, workspace-relative output patterns, restricted strategy compilation, official NSE endpoints and operator-supplied diagnostic URLs. The remaining medium Bandit findings are contextual warnings about validated code generation and URL opening. The NSE operational log records exception classes and hashed arguments.

Trivy scans the same image that passed the synthetic API smoke. Review high and critical findings, affected package versions and available fixes in the `container-security` artifact. Container findings are advisory during baseline collection. Missing output or scanner failure fails CI.

## Reproducible image

Workflow actions are pinned to verified commit SHAs, and the Linux quality jobs and Pages builds use Python 3.13.18. The Dockerfile uses the official Python 3.13.18 slim digest and the existing locked requirements. To refresh it, resolve the replacement patch tag digest, run the full Linux build and smoke checks, and compare Trivy reports before accepting the change.

The Docker context permits application source and the committed synthetic configuration. It excludes generated reports, test files, evidence, caches, local databases and credential files. The `reports` package is runtime source and remains in the context. Linux CI verifies effective UID 10001, startup, `/healthz` and a synthetic report request before scanning the image.

The [first container audit](https://github.com/rakeshrkgit/quant_analyst/actions/runs/47530906713) reported 59 high-severity findings, with fixed versions supplied for 12. The Trivy JSON identifies the affected packages and available fixes for image maintenance.
