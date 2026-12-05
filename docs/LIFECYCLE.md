---
type: Lifecycle Map
title: Research analyst build lifecycle
---
# Research Analyst Build Lifecycle

The eight headings follow the supplied stage list. The competition brief also names Automate as the end of the lifecycle, so automation evidence appears under Ship. Historical human and Codex attribution is recorded only where the artifacts identify it.

## Understand

The problem was to identify fragile daily backtests before drawing conclusions. The project required comparison against plausible alternative schedules and explicit limits on the evidence from synthetic prices. [Requirements](../REQUIREMENTS.md) and [project framing](../README.md) record the scope. The bootstrap commit `bec1915` established the project. The [fixture acceptance tests](../tests/test_demo.py) exercise look-ahead and weak-evidence cases. Historical division of work is not recorded.

## Plan

The plan sequenced a working EMA slice before broadening the rule language, statistical checks and reports. [Roadmap](../ROADMAP.md) and [architecture](../ARCHITECTURE.md) describe the dependency order. The decisions behind this split appear in [the decision log](../DECISIONS.md). Commits `bec1915` and `0e959db` establish the plan and prove the first slice. The [vertical slice test](../tests/test_vertical_slice.py) checks the path from rule to fill. Historical division of work is not recorded.

## Set Up

The project set up deterministic fixtures, a Python verification environment and a common quality gate. [Project configuration](../pyproject.toml) and [CI](../.github/workflows/ci.yml) define the checks, while [Windows setup notes](../memories/prerequisite-setup.md) capture environment pitfalls. `bec1915` contains the bootstrap. Run Ruff and the coverage commands in the README. Historical division of work is not recorded.

## Build

The strategy compiler emits restricted expressions and the simulation persists dated results. [Signal compiler](../codegen/signals.py), [equity engine](../backtest/engine.py) and [research pipeline](../research_engine/pipeline.py) show their boundaries. Commits `644efc7`, `955d326` and `cfb5eae` mark the implementations. [Fill tests](../tests/test_backtest.py) and [causal signal tests](../tests/test_signals.py) make the mechanics independently checkable. Historical division of work is not recorded.

## Test

The test strategy checks chronological partitioning, atomic holdout release, reproducible resampling and fixtures with known adverse behavior. [Window tests](../tests/test_windows.py), [ledger tests](../tests/test_ledger.py) and [resampling tests](../tests/test_resampling.py) prove the relevant contracts. Commits `c2ff178`, `86f2449` and `cf41095` introduced them. Historical division of work is not recorded.

## Debug

Changing the report directory once threatened holdout persistence. The correction made storage independent of the export path in `39620cd`. A Pages artifact lookup failure led to an explicit build dependency in `9b0f342`. [Pipeline regression](../tests/test_pipeline.py), [deployment workflow](../.github/workflows/pages.yml) and [decision log](../DECISIONS.md) document those corrections. Historical division of work is not recorded.

## Review

The review mapped requirements to measured evidence and exercised desktop and mobile UI flows. [Final evidence](../evidence_pack/final_submission.md) and [browser QA](../tests/browser_ui_redesign.py) capture the review. `697425d` completes the original audit and `9c7db9b` records responsive and chart corrections. The [handoff](../STATE.md) documents the local type-checker limitation. The user directed this finishing audit. Codex checked the repository history against the lifecycle claims.

## Ship

The [offline demo](../demo.py) produces three reports and the [Pages workflow](../.github/workflows/pages.yml) publishes synthetic artifacts. Commits `9cca358`, `367508a` and `9b0f342` cover the runnable demo and automated publication. [Demo tests](../tests/test_demo.py) exercise the command-line entry point. The user requested weekday and weekly automation, and Codex implemented synthetic scheduled checks in the [automation runbook](AUTOMATION.md). Historical division of work is not recorded.
