---
type: Handoff
title: Build state
---
# Build State

- Status — IN PROGRESS, phase 7.
- Last completed task — matched random entries with observed durations, same-period buy-and-hold and directional EMA, with tested comparative verdicts.
- Next task — implement overfit, research evidence gates, risk dimensions and metric-tied research suggestions.
- Coverage threshold — 80%.
- Checks — use the repository Python to run `python -m ruff check .`, `python -m mypy .`, `python -m coverage run -m pytest`, `python -m coverage report --fail-under=80`, and `python scripts/metrics.py`.
- Demo — `python demo.py` is tracked in phase 9.
- Open risks — no GitHub remote for hosted CI, Yahoo automated data access remains unverified, and the final holdout must persist across runs.
