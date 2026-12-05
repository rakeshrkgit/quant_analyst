---
type: Verification Record
title: Submission data hygiene
---
# Submission Data Hygiene

Run `python scripts/secret_scan.py` to scan tracked and non-ignored working files and Git commit trees. The scan uses recognizable credential formats and reports paths and counts. It also checks the index and history for database paths, private environment files, price caches and report output. It cannot establish whether a provider grants permission to redistribute data.

The baseline tracked data inventory contains the generated strategy catalog, synthetic examples, derived metrics and two pre-existing test fixtures. [The NIFTY fixture](../tests/fixtures/nifty_daily_indicator_sample.json) contains a bounded adjusted bar sample used by arithmetic tests. [The NSE fixture](../tests/fixtures/nse_dashboard_contract.json) contains tool schemas and truncated examples. Provider redistribution permission for these legacy fixture excerpts is unverified. No newly captured provider observations are included in the finishing changes. No research database or full provider archive was found in the tracked inventory.

NSE and Yahoo Finance data are used for informational, noncommercial research where authorized. [Software license](../LICENSE) · [Ignore rules](../.gitignore)
