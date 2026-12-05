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

## Security checks

The Linux security job uses the [scanner lock](../requirements-security.txt) to run a complete Git-history secret scan, pip-audit against both locks, Bandit for Python source, and GitHub dependency review on pull requests. The `python-security` artifact keeps dependency and source JSON alongside the secret scan result. Missing evidence, a Python advisory, a scanner error or a high-severity source finding fails the job.

The initial source review checked parameterized SQLite queries, fixed-argument subprocess calls, the workflow test's constructor-free YAML loader, workspace-relative output patterns, restricted strategy compilation, official NSE endpoints and operator-supplied diagnostic URLs. The remaining medium Bandit findings are contextual warnings about validated code generation and URL opening. The NSE operational log records exception classes and hashed arguments.

Trivy scans the same image that passed the synthetic API smoke. Review high and critical findings, affected package versions and available fixes in the `container-security` artifact. Container findings are advisory during baseline collection. Missing output or scanner failure fails CI.
