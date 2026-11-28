---
type: Milestone Evidence
title: Daily backtesting and data
---
# Phase 4 Backtest

The daily execution engine handles long and collateralized short equity plus modeled long calls and puts. It consumes the same causal signal program as the initial slice. The data boundary caches authorized adjusted data and reproduces synthetic weekday OHLCV offline. The run store records dated equity, trades, metrics and provenance atomically.

[Local gate output](phase-04-checks.txt) and [computed synthetic metrics](phase-04-metrics.json) record checks from this milestone. The synthetic run is evidence for the accounting workflow.

Run the sample with the parameters in [data/sample.toml](../data/sample.toml) using `synthetic_market`, `Strategy()` and `run_backtest`. The [decision log](../DECISIONS.md) records exposure, execution and pricing assumptions.
