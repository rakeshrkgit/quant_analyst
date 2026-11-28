---
type: Engineering Notes
title: Strategy Builder
---
# Strategy Builder

## Baseline audit

The daily engine computes open, high, low, close, volume, SMA, EMA, EMA slope, RSI, ATR, prior rolling highs/lows and Donchian bounds. The breakout bounds exclude the signal bar. The parser accepts strict and inclusive comparisons and equality, with conjunctions, numeric thresholds and indicator comparisons. It takes NIFTY and NSE equity symbols ending in `.NS`, long and short equity, and modeled long calls and puts. Standard daily execution uses next-open fills and suppresses invalid warm-up comparisons.

The screenshot's `EMA9 > EMA25` rejection reproduces against commit `5fda047` with the message “Idea does not match the supported daily strategy grammar”. The starting checkout accepts it as a long with the reverse exit. Explicit syntax is `Buy NIFTY when RSI < 30; exit when RSI > 65`. The baseline parser has no generic OR or crossover operator.

## Design and follow-ups

The builder uses the daily indicator registry and sends compiled text through the existing research endpoint. The editor supports one level of groups and up to eight authored rules per side. The compiler expands groups into at most 48 comparisons per side. Crossovers require both current and previous completed-bar operands. Existing comparison timing and execution remain in place. Invalid conjunctions block execution, while duplicate rules, unlike units and unusually ordered crossover periods produce warnings.

The scrip field offers searchable suggestions for common symbols and accepts other NSE symbols. The optional browser acceptance uses Playwright with Microsoft Edge and an already running app. Run `python tests/browser_strategy_builder.py` in an environment with Playwright installed. It writes screenshots under `reports_output/strategy-builder/`.

The strategy backtester does not provide MACD, Bollinger Bands, Stochastic, ADX, or N-day percentage return through this DSL. A 52-week high or low can be approximated by a prior 252-session high or low. Configurable stop loss, target and holding limit are follow-ups. The builder offers long and short equity. Modeled options remain available in advanced text.

## Changelog

- Added the click-based Strategy Builder with executable presets, grouped entry and exit rules, live summaries, and an Advanced text editor.
- Added causal crossing operators and bounded OR alternatives to the daily comparison compiler. Signals still execute at the next session's open.
