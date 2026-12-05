---
type: Contributor Guide
title: Repository Guidelines
---
# Repository Guidelines

## Clarify, Specify, and Plan

Work non-interactively as sole owner. Record ambiguous questions, options, decisions, and reasons in `DECISIONS.md` and proceed. Plan the next prioritized task before implementation.

Write specifications using the Easy Approach to Requirements Syntax (EARS). Match each requirement to the appropriate pattern and state a testable response. For example, “When a price is missing, the calculator shall report a validation error.” [EARS guide](https://alistairmavin.com/ears/)

Complete one task at a time. Read `STATE.md`, `ROADMAP.md`, `TASKS.md`, and `DECISIONS.md` when resuming. Fix failing quality checks first and update the handoff after each task.

## Implement and Test Incrementally

Use test-driven development. Write and run a failing test before implementing each behavior change. Make the smallest change that passes, refactor, and rerun the relevant tests. For quantitative logic, use reproducible inputs and independently checkable expected results.

Keep functions under 50 lines with type hints and public docstrings. Keep coverage at or above the recorded ratchet. Run tests, lint, types and metrics before commits. Log new dependencies and justify complexity above 10. Review abstractions against two real consumers.

Apply the Unix philosophy by building small, composable functions with explicit inputs and outputs. Design modules and data models like a normalized database schema. Give each fact or rule one authoritative owner and make dependencies explicit. Follow the language’s formatting conventions and name units where they matter, as in `fee_bps`.

## Review Like a Maintainer

Work like a veteran software engineer. Conduct a Linus Torvalds–style design review before implementation and review the final diff. Challenge needless complexity, check invariants and failure paths, and optimize for simplicity, correctness, maintainability, and performance. Measure performance when it drives a design decision.

Test next-open fills, costs, leak-free indicators and chronological validation. Protect final holdout data, log every trial and show confidence intervals. Label synthetic inputs and modeled options. Keep research output free of trading advice.

## Document and Share

Use Google’s Open Knowledge Format (OKF) for repository Markdown files. Give concept documents YAML frontmatter with a `type` field and follow the specification’s conventions for special files. Record task learnings, decisions, and pitfalls in `memories/` and consult them during planning. [OKF specification](https://github.com/open-knowledge-format/open-knowledge-format/blob/main/SPEC.md)

During the competition finishing phase, limit scope to verification fixes, evidence, packaging and automation. Use only observations available at the signal timestamp. Rule orders use next-open fills by default, with modeled risk exceptions documented in the risk guide. Reserve the last 30% for one release per lineage and retain one SQLite database for related variants. Preserve fill arithmetic, causal rules and holdout semantics. Never stage research databases or vendor dumps.

Commit incrementally on `codex/main-build` with subjects in the form `[Stage] summary`. For non-trivial commits, add `Simplest acceptable because: <reason>` to the body. Keep secrets in the environment and preserve Git history.

## Verification commands

Run `python -m ruff check .`, `python -m ruff format --check .`, `python -m mypy .`, `python -m coverage run -m pytest`, `python -m coverage combine`, `python -m coverage report --fail-under=80`, and `python scripts/metrics.py`. Record a Windows runtime blockage and use the Linux CI gate for mypy proof.

## Model and effort policy

Use low effort for mechanical edits and documentation. Use high effort for validation, holdout protection, evidence integrity and CI design. Escalate when a mechanical change affects an invariant or a submission claim. Attribute a model, effort, human decision or Codex capability only with an identifiable source. Record unavailable attribution as “not recorded.”

## Lessons learned

- Keep database identity independent of report folders. Commit `39620cd` tests this holdout regression.
- Deploy Pages after the build job finishes. Commit `9b0f342` corrected an artifact lookup failure.
- Exclude generated tool trees from source discovery. The finishing baseline counted the temporary mypy fallback tree until the output directory was pruned.
- Smoke-test the container, including import-time dependencies. The first Compose build excluded the scripts package needed by the Market Context Monitor.
