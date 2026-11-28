---
type: Handoff
title: Build state
---
# Build State

- Status — IN PROGRESS, phase 4.
- Last completed task — validated strategy rules compile to an allowlisted template and all supported indicators have causal and warm-up checks.
- Next task — implement full equity accounting and headline metrics, then add modeled options, persistence and data fallback.
- Coverage threshold — 80%.
- Checks — use the repository Python to run `python -m ruff check .`, `python -m mypy .`, `python -m coverage run -m pytest`, `python -m coverage report --fail-under=80`, and `python scripts/metrics.py`.
- Demo — `python demo.py` is tracked in phase 9.
- Open risks — no GitHub remote for hosted CI, Yahoo automated data access remains unverified, and the final holdout must persist across runs.
