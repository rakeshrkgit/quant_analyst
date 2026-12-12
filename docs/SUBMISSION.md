---
type: Submission Guide
title: Quant Analyst competition submission
---
# Quant Analyst Competition Submission

Quant Analyst evaluates daily NSE trading rules against benchmarks, uncertainty estimates, and a protected chronological holdout. Its reports show the observations and execution assumptions behind each result so reviewers can distinguish a promising development result from evidence that survives validation.

## Two-minute review

1. Open the captioned walkthrough and follow the comparison between the engineered fixture and the EMA 9/25 example. Both reports use labeled synthetic inputs and demonstrate how the system reports sparse trades, benchmark uncertainty, and weak holdout results. [Walkthrough and sample reports](https://rakeshrkgit.github.io/quant_analyst/#review-title)
2. Download the source or browse the pipeline, execution engine, and protected holdout tests. [Source archive](https://codeload.github.com/rakeshrkgit/quant_analyst/zip/refs/heads/codex/main-build) · [Architecture](../ARCHITECTURE.md) · [Holdout tests](../tests/test_ledger.py)
3. Run the [one-command release check](../README.md#run-the-release-check) from the extracted source. It uses synthetic observations and returns a JSON result. For interactive inspection, run `docker compose up --build` and open `http://localhost:8000`. [Runbook](RELEASE_STEPS.md)

## Verification evidence

| Check | Verified result |
|---|---|
| Windows regression suite | 338 passed, 20 opt-in skips, and 92% combined coverage on December 12, 2026. |
| Linux quality workflow | Strict typing, verification, source scanning, clean clone and Compose smoke passed for source revision `f95cc58`. [Quality workflow](https://github.com/rakeshrkgit/quant_analyst/actions/runs/48953451659) |
| Public demo | GitHub Pages deployed the static walkthrough and labeled synthetic reports. [Pages deployment](https://github.com/rakeshrkgit/quant_analyst/actions/runs/48951213217) |
| Live local browser audit | Checked Research, Market Pulse, Watchlist, Stock Research, Sector Rotation, Market Context and NSE Explorer in Firefox at 1440 and 390 pixels. Verified report preview, four research export formats, NSE CSV and JSON, and selected chart and filter controls. Automated WCAG A/AA checks reported zero findings in both themes. |
| Hosted Market Context | Render served 21 real observations after the archive refresh deployment. [Live monitor](https://quant-analyst-eeym.onrender.com/market-context) |
| Live data provenance | Verified adjusted Yahoo Finance data in a local NIFTY backtest, NSE Bhavcopy and cash-market responses, and the Market Context archive. Index and exchange-wide breadth reached December 11. The Yahoo constituent basket reached December 10 and was displayed with its own session date. |

The browser audit exercised representative strategies and NSE tools. Historical membership and data vintages remain limitations, and modeled options use a pricing proxy. Market-data access depends on provider availability and authorization. [Limitations](../README.md#limitations) · [Data hygiene](DATA_HYGIENE.md)

The [judging evidence pull request](https://github.com/rakeshrkgit/quant_analyst/pull/1) documents Codex skill use and carries the review request. The [scheduled daily brief](https://github.com/rakeshrkgit/quant_analyst/actions/runs/48929392672), [scheduled weekly audit](https://github.com/rakeshrkgit/quant_analyst/actions/runs/48939106666), and [clean-ZIP release gate](https://github.com/rakeshrkgit/quant_analyst/actions/runs/48955514560) are available as public run records.

## Supporting documents

- [Final evidence pack and requirements mapping](../evidence_pack/final_submission.md)
- [Lifecycle and Codex usage evidence](LIFECYCLE.md)
- [Submission scorecard](../SUBMISSION_SCORECARD.md)
- [Version 1 release notes](../RELEASE_NOTES_v1.0.0.md)

Research output only. No investment advice.
