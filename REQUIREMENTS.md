---
type: Specification
title: Research analyst requirements
---
# Requirements

| ID | EARS requirement | Acceptance check |
|---|---|---|
| REQ-001 | WHEN a user submits a supported plain-English idea, THE SYSTEM SHALL extract intent and emit typed asset, strategy, entry, exit, and parameters offline. | Compare each reasonable fixture with its expected DSL. |
| REQ-002 | WHEN validating a DSL, THE SYSTEM SHALL reject unknown operands, contradictory comparisons, invalid windows, missing exits, and unsupported execution modes with a reason. | Run contradictory, unknown, negative-window, and missing-exit cases. |
| REQ-003 | WHEN a DSL is valid, THE SYSTEM SHALL generate executable Python from whitelisted operations without executing prompt text or permitting imports, arbitrary evaluation, file, or network access. | Execute known signals and reject disallowed operations. |
| REQ-004 | WHEN producing daily signals, THE SYSTEM SHALL compute causal EMA, SMA, RSI, ATR, volume, Donchian and rolling breakouts with warm-up suppression. | Check known values and change future bars without changing past signals. Detect the cheating fixture. |
| REQ-005 | WHEN backtesting equity, THE SYSTEM SHALL fill no earlier than the next open, apply configurable fees and slippage, bound exposure, and document shorting, sizing, and seed. | Assert fill dates, cost monotonicity and bounded positions. |
| REQ-006 | WHEN backtesting puts or calls without historical chains, THE SYSTEM SHALL price positions with documented Black–Scholes strike, expiry, volatility and costs, label modeled prices, and lower confidence. | Check call/put math, expiry, and report disclaimer. |
| REQ-007 | WHEN a backtest finishes, THE SYSTEM SHALL persist trades, equity, seed and metrics in SQLite and compute CAGR, total and annual return, win rate, profit factor, Sharpe, Sortino, maximum drawdown, MAR, average trade, and trade count. | Reconcile known paths, returns and persisted output. |
| REQ-008 | WHEN requesting data, THE SYSTEM SHALL prefer authorized adjusted daily NIFTY or NSE prices with local caching, fall back to deterministic regime-switching, fat-tailed clustered-volatility data if unavailable, and disclose provenance and survivorship risk. | Simulate provider failure, repeat seed, and verify cached metadata and caveats offline. |
| REQ-009 | WHEN comparing results, THE SYSTEM SHALL compute buy-and-hold, EMA50/200, and at least 1,000 seeded random entries matched on trade count, duration, direction and exposure on the same data, period and costs. | Check baseline arithmetic, matching, Sharpe/CAGR ranks, same-strategy N/A and option comparability. |
| REQ-010 | WHEN assigning a benchmark verdict, THE SYSTEM SHALL compute Outperforms, Inconclusive or Underperforms from return, risk-adjusted return and random ranks, and reserve positive qualitative claims for passing benchmark and validation checks. | Exercise all thresholds and weak validation. |
| REQ-011 | WHEN validating through time, THE SYSTEM SHALL roll chronological train/test windows and fit parameters only in train. | Assert ordered boundaries and train-only fitting. |
| REQ-012 | WHEN validating a strategy lineage, THE SYSTEM SHALL reserve the final 30% as OOS, evaluate it once, and flag selection touching it as OOS CONTAMINATED. | Check split, concurrency or repeat execution, and contamination. |
| REQ-013 | WHEN simulating trade-order risk, THE SYSTEM SHALL seed thousands of permutations and calculate path-dependent drawdowns and streaks. | Check repeatability and unchanged compounded terminal return. |
| REQ-014 | WHEN estimating headline uncertainty, THE SYSTEM SHALL bootstrap trades and display intervals next to estimates. | Check deterministic intervals and empty/degenerate samples. |
| REQ-015 | WHEN evaluating any strategy or variant, THE SYSTEM SHALL log the trial in SQLite, include trial count in findings, and adjust best-of-N significance with an optimism disclosure. | Check ledger count and corrected probability. |
| REQ-016 | WHEN trade count falls below the documented threshold, THE SYSTEM SHALL report insufficient evidence instead of a grade. | Verify both sides of the threshold. |
| REQ-017 | WHEN validation finishes, THE SYSTEM SHALL score overfit risk from 0–100 with reasons covering sample size, profit-factor anomalies, sensitivity, degradation, regimes, trials and data quality. | Flag profit factor 3.5 on 18 trades and collapsing or contaminated variants. |
| REQ-018 | WHEN results are ready, THE SYSTEM SHALL analyze concentration, losses, worst streak, stress, regimes, decade and applicable sector risk. | Verify known sequences and limited-history handling. |
| REQ-019 | WHEN weak metrics appear, THE SYSTEM SHALL suggest research variants tied to those metrics and record evaluated variants without using final OOS for selection. | Check quantitative trigger and ledger behavior. |
| REQ-020 | WHEN research completes, THE SYSTEM SHALL export Markdown, HTML and PDF with the specified sections, charts, research-only notice, and applicable synthetic and modeled banners. | Verify generated files, provenance, disclosures, confidence intervals and grade gating. |
| REQ-021 | WHEN a user submits an idea through the API or its web UI, THE SYSTEM SHALL run the pipeline and allow report downloads. | Submit a request and download the generated outputs. |
| REQ-022 | WHEN demo.py runs, THE SYSTEM SHALL finish the full offline workflow within two minutes, or select the deliberate overfit fixture with --bad. | Run subprocesses with a deadline and inspect outputs. |
| REQ-023 | WHEN running the fixture batch, THE SYSTEM SHALL verify expected DSL and rejected, overfit, cheating, collapsing and contaminated cases and write reports for executable cases. | Run the batch offline and examine its artifacts. |
| REQ-024 | WHEN a milestone completes, THE SYSTEM SHALL update the evidence pack from actual commands and measured artifacts and provide final coverage and reproduction instructions. | Reproduce a report and trace each evidence claim to a file or command. |
| REQ-025 | WHEN risk management is configured, THE SYSTEM SHALL validate and execute typed risk controls in development, walk-forward and holdout, and report fills and exit attribution. WHEN risk is omitted, THE SYSTEM SHALL preserve legacy execution. | Verify mirrored daily fills, saved drafts, reports and legacy parity. |
