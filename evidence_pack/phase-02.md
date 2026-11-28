---
type: Milestone Evidence
title: Fixed EMA vertical slice
---
# Phase 2 Vertical Slice

The fixed EMA idea produces a typed strategy, an executable comparison template, next-open fills and closed-trade returns. The [end-to-end test](../tests/test_vertical_slice.py) independently checks both fill bars and net return. Other tests verify warm-up suppression, causality, costs and input rejection.

[Local verification output](phase-02-checks.txt) records the actual test and quality gate results. This synthetic test fixture provides evidence about execution mechanics.
