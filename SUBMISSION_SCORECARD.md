---
type: Scorecard
title: Competition submission assessment
---
# Competition Submission Assessment

| Criterion | Weight | Evidence and self-assessment | Weakest point and response |
|---|---:|---|---|
| Lifecycle coverage and depth | 30 | [Lifecycle map](docs/LIFECYCLE.md) traces eight stages to commits and tests. [Automation](docs/AUTOMATION.md) adds repeatable outputs. | Scheduled runs need hosted logs from the default branch. Both workflows support manual dispatch. |
| Codex capability use and fit | 25 | [Evidence pack](evidence_pack/final_submission.md) documents contributor rules, sandboxed verification and repository evidence review. | Historical capability attribution is sparse. The [session log](evidence_pack/session_log.md) traces the finishing work and records its provenance gaps. |
| Model and reasoning-effort discipline | 20 | [Contributor policy](AGENTS.md) matches work risk to intended effort. | Historical settings and this turn’s effective settings lack verifiable metadata. The evidence states that gap explicitly. |
| Working result and engineering craft | 15 | The [offline demo](demo.py) and [validation tests](tests/test_pipeline.py) are reproducible. [Release steps](docs/RELEASE_STEPS.md) define container and hosted checks. | Windows blocks the pinned mypy runtime. Linux verification and hosted deployment proof are tracked in the [ledger](COMPETITION_TASKS.md). |
| Problem worth solving and originality | 10 | [Requirements](REQUIREMENTS.md) and the [demo storyboard](docs/DEMO_SCRIPT.md) show how sparse trades, repeated search and withheld results affect the assessment. | The examples are synthetic by design. The comparison describes validation behavior and presents the weak holdout openly. |
