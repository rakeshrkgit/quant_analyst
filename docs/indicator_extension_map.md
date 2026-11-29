---
type: Engineering Notes
title: Daily indicator extension map
---
# Daily indicator extension map

EMA starts in the daily registry at `dsl/registry.py`, which supplies token spelling, explanations, periods and the builder schema. `dsl/rules.py` validates resolved tokens, comparisons and strategy complexity. `dsl/builder.py` converts typed inputs into DSL and parses DSL back into the editor. `ui/strategy-builder.js` renders the category selector, keyword search, explanations, thresholds and parameters from that schema.

`codegen/signals.py` maps validated operands to numerical columns and handles previous-bar crossover values. `research_engine/indicators.py` supplies causal daily values used by `backtest/engine.py` and `validation/windows.py`. The latter preserves leading history in each window. `ui/app.py` serves the builder schema and invokes the backtest service. No LLM prompt or separate model inventory participates in this path.

When an indicator is added, the registry shall define its DSL lines, metadata and computation binding. When future bars are appended, prior signal inputs shall retain their earlier values. Preserve existing token spellings and EMA, SMA, RSI, ATR and Donchian conventions.

The baseline passed 147 tests with 20 network-dependent smoke tests skipped. The expanded registry retains the legacy calculations and binds new formulas from `research_engine/indicator_math.py`.

The preset test uses a frozen 306-session adjusted NIFTY sample, from 2025-09-01 through 2026-11-27, obtained with the existing Yahoo Finance adapter. A live Edge smoke test exercised Bollinger squeeze and Ichimoku on NIFTY, MACD and CPR on Reliance, and Supertrend on Infosys. The MACD check also opened the recent-values chart.
