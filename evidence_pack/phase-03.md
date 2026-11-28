---
type: Milestone Evidence
title: Validated daily strategy rules
---
# Phase 3 Rule Layer

The [DSL](../dsl/rules.py) shapes supported idea text into typed rules and reports invalid grammar, parameters and comparison combinations. The [signal generator](../codegen/signals.py) maps validated operands to numeric slots and runs its fixed function shape without built-ins.

[Local check output](phase-03-checks.txt) and the [indicator tests](../tests/test_signals.py) record verification of warm-ups, future-data invariance, breakout timing and rejected operations.
