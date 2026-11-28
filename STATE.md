---
type: Handoff
title: Build state
---
# Build State

- Status — IN PROGRESS, phase 5.
- Last completed task — SQLite trial ledger and serialized final holdout release, with retry and race tests.
- Next task — implement chronological development windows, train-only fit and the final 70/30 partition.
- Coverage threshold — 80%.
- Checks — use the repository Python to run `python -m ruff check .`, `python -m mypy .`, `python -m coverage run -m pytest`, `python -m coverage report --fail-under=80`, and `python scripts/metrics.py`.
- Demo — `python demo.py` is tracked in phase 9.
- Open risks — no GitHub remote for hosted CI, Yahoo automated data access remains unverified, and the final holdout must persist across runs.
