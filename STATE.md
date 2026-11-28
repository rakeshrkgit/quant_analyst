---
type: Handoff
title: Build state
---
# Build State

- Status — IN PROGRESS, phase 4.
- Last completed task — modeled calls and puts share the next-open engine, with tested pricing, volatility and expiry.
- Next task — implement deterministic offline data and the provider cache, then persist research runs.
- Coverage threshold — 80%.
- Checks — use the repository Python to run `python -m ruff check .`, `python -m mypy .`, `python -m coverage run -m pytest`, `python -m coverage report --fail-under=80`, and `python scripts/metrics.py`.
- Demo — `python demo.py` is tracked in phase 9.
- Open risks — no GitHub remote for hosted CI, Yahoo automated data access remains unverified, and the final holdout must persist across runs.
