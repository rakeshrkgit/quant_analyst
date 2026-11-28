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

Commit incrementally on `codex/main-build` with conventional subjects. For non-trivial commits, add `Simplest acceptable because: <reason>` to the body. Keep secrets in the environment and preserve Git history.
