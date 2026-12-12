---
type: Task Register
title: Competition finishing ledger
---
# Competition Finishing Ledger

## Baseline rubric gaps

- Lifecycle coverage and depth. Milestone evidence exists, but a competition-stage map and recurring workflows are missing.
- Codex capability use and fit. Repository guidance and verification artifacts exist. Session-level attribution still needs an audit.
- Model and reasoning effort discipline. Historical models and effort settings require provenance before they can be credited.
- Working result and engineering craft. The offline demo and Pages workflow exist. Linux verification, runnable container packaging and release checks remain open.
- Problem worth solving and originality. The holdout, trial and uncertainty controls are implemented. The README and demo need to show why they matter.

## December 12 submission package

- [x] When a reviewer opens the repository, the README shall link to a submission guide with the public demo, source archive, reproduction steps, verification results and limitations. [Submission guide](docs/SUBMISSION.md)

## December 6 submission readiness

- [x] When a Linux type check fails, CI shall still run all three test lanes and retain their evidence. The repaired quality run passed mypy, coverage, source scans and the Compose smoke. [Linux run](https://github.com/rakeshrkgit/quant_analyst/actions/runs/47658027484)
- [x] When a judge opens the public demo or repository, the first screen shall link to the source archive, two contrasting reports, and a short guided review that works with the published static artifacts.

| ID | Title | Status | Acceptance check | Evidence |
|---|---|---|---|---|
| T0 | Baseline audit | VERIFIED | 213 passed, 20 opt-in skips, 87% coverage. Ruff and metrics passed after the generated-tree exclusion. | 8c914f6 |
| T1 | Lifecycle map | VERIFIED | Lifecycle gate passed for all eight ordered stages and their artifact links | docs/LIFECYCLE.md |
| T2 | Automation | VERIFIED | YAML and schedule tests pass. GitHub uploaded the brief and catalog artifacts after manual dispatch. The local catalog audited 10,000 pairs. | [Daily](https://github.com/rakeshrkgit/quant_analyst/actions/runs/47520939797), [weekly](https://github.com/rakeshrkgit/quant_analyst/actions/runs/47520941980) |
| T3 | Codex evidence | VERIFIED | Evidence audit and rejection test pass | evidence_pack/final_submission.md, evidence_pack/session_log.md |
| T4 | Agent guidance | VERIFIED | Reviewed scope, next-open, causal input, database, evidence and effort rules | AGENTS.md |
| T5 | Commit history | VERIFIED | Generated and checked the stage-grouped index | docs/COMMIT_INDEX.md |
| T6 | Runnable release | VERIFIED | Linux clean clone, Compose and synthetic HTTP smoke passed. Pages is the judge-facing route. Render reported live mode on December 6. | [Linux run](https://github.com/rakeshrkgit/quant_analyst/actions/runs/47658027484), docs/RELEASE_STEPS.md |
| T7 | Story and demo | VERIFIED | Both report triples generated, Pages deployed, engineered sample URL returned 200 | [Pages](https://github.com/rakeshrkgit/quant_analyst/actions/runs/47520903202), docs/DEMO_SCRIPT.md |
| T8 | Hygiene and compliance | VERIFIED | Regex and protected-path scan returned zero findings. Checked ignore rules and inventoried legacy fixture excerpts. | docs/DATA_HYGIENE.md |
| T9 | Self-score | VERIFIED | Five criteria include evidence and limitations | SUBMISSION_SCORECARD.md |
| T10 | Documentation polish | VERIFIED | Relative links and currently published URLs resolved | README.md, scripts/check_links.py |
| T11 | Final gate | VERIFIED | Exit 0 on b003a60 with all 239 tests passing, 84% branch coverage and Linux mypy proof for the exact commit. | [Linux quality run](https://github.com/rakeshrkgit/quant_analyst/actions/runs/47521508999), scripts/submission_check.py |
| H1 | Record demo video | VERIFIED | Captioned walkthrough shows both reports and an isolated synthetic app run. README and Pages link to the walkthrough. | docs/DEMO_SCRIPT.md |
| H2 | Publish tag and release | BLOCKED-HUMAN | Run the four release commands after verification | docs/RELEASE_STEPS.md |
| H3 | Configure an optional hosted synthetic app | OPTIONAL | Pages serves the walkthrough and reports. A separate synthetic service can be configured if required by contest rules. | docs/RELEASE_STEPS.md |
