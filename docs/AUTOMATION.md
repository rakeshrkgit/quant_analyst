---
type: Runbook
title: Repository automation
---
# Repository Automation

[Successful scheduled runs and grader CI evidence](../evidence_pack/session_log.md#judging-artifacts)

| Workflow | Trigger | Output | Rerun |
|---|---|---|---|
| Quality checks | Push or pull request | Linux Ruff, mypy, pytest, 80% coverage gate and metrics | Rerun in Actions or use the contributor guide commands. |
| Clean clone | Push or pull request | Linux install and offline demo from a fresh clone and virtual environment | Rerun the clean-clone job. |
| Synthetic daily research brief | Weekdays at 16:45 India time or manual dispatch | Dated Markdown and stock diagnostics CSV | Dispatch the workflow or run `python -m scripts.research_desk brief --offline`. |
| Synthetic weekly catalog audit | Fridays at 18:00 India time or manual dispatch | Markdown report and pair-level CSV | Dispatch the workflow or run `python -m scripts.catalog_study --offline`. |
| Pages | Push to `codex/main-build` or manual dispatch | Public static page and synthetic sample reports | Dispatch the workflow or rerun the build and dependent deployment jobs. |

Scheduled workflows run on the repository default branch. GitHub may delay scheduled runs. Both jobs use synthetic prices and isolated runner databases. Uploaded artifacts omit those databases. The catalog reports missing feed types and leaves the holdout reserved. Pages generates an EMA example and an engineered overfit example with separate lineages, then deploys after the build artifact is available.
