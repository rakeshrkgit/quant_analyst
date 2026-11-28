---
type: Handoff
title: Build state
---
# Build State

- Status — IN PROGRESS, phase 10.
- Last completed task — the persistent holdout survives changes to report delivery paths.
- Next task — map every requirement to tests, finish reproduction docs and assemble the final evidence pack.
- Coverage threshold — 80%.
- Checks — use the repository Python to run `python -m ruff check .`, `python -m mypy .`, `python -m coverage run -m pytest`, `python -m coverage combine`, `python -m coverage report --fail-under=80`, and `python scripts/metrics.py`.
- Demo — `python demo.py --offline` writes Markdown, HTML and PDF. Use `python demo.py --bad` for the engineered overfit fixture.
- Open risks — no GitHub remote for hosted CI, Yahoo automated data access remains unverified, and the final holdout must persist across runs.
