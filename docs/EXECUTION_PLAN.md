# AI Quant Research Analyst: AI-First Execution Plan

> Version 2. HOW the system gets built. WHAT it does is defined in `VISION.md`.
> The build runs non-interactively: no human answers questions, so every ambiguity is resolved by the agent and logged in `DECISIONS.md`.

## 1. Core Philosophy

Optimize for **agent autonomy**, not agent count.

```text
Clear requirements
  + self-improvement loop
  + automated tests as the reviewer
  + continuous simplification
  = faster, safer progress
```

The working loop:

```text
Understand -> Plan -> Write tests -> Implement -> Test -> Hostile review -> Refactor -> Commit -> Repeat
```

The planner, implementer, reviewer, tester, and refactorer are **roles within one agent loop**, not separate AI systems.

---

## 2. Architecture of the Build System

```text
Master prompt (SYSTEM_PROMPT.md)
      |
STATE.md (handoff memory)  <->  TASKS.md / ROADMAP.md / DECISIONS.md
      |
Task loop: plan -> tests -> implement -> verify -> review -> commit
      |
CI gate: lint, types, tests, coverage ratchet
```

The repository carries all state between sessions. A fresh session reading `STATE.md` can resume with no human input.

---

## 3. Project Structure

```text
quant-copilot/
├── AGENTS.md
├── REQUIREMENTS.md
├── ARCHITECTURE.md
├── ROADMAP.md
├── TASKS.md
├── DECISIONS.md
├── STATE.md
├── METRICS.md            (auto-generated)
├── SYSTEM_PROMPT.md
├── README.md
├── demo.py
├── docs/                 (VISION.md, EXECUTION_PLAN.md)
├── research_engine/      (pipeline orchestration, idea parser)
├── dsl/
├── codegen/
├── backtest/
├── benchmarks/
├── validation/
├── risk/
├── reports/
├── ui/
├── examples/             (seed and bad-fixture strategies)
├── data/                 (sample data, cache)
├── evidence_pack/
├── scripts/              (metrics.py, batch runs)
└── tests/
```

---

## 4. Timeline (Month Plan)

### Week 1: Build the system that builds the product
Do not start with features. Create the project brain: `AGENTS.md`, `REQUIREMENTS.md` (EARS), `ARCHITECTURE.md`, `ROADMAP.md`, `TASKS.md`, `DECISIONS.md`, `STATE.md`, `SYSTEM_PROMPT.md`, plus CI (lint, types, tests, coverage ratchet starting at 80%).

### Week 2: Vertical Slice #1
A complete path with no UI, dashboards, or validation engine:

```text
"EMA50 > EMA200" -> DSL -> generated Python -> backtest -> metrics
```

Proven by an end-to-end test. Then add the DSL grammar, indicators, strategy validator, and sandboxed codegen.

### Week 3: Validation engine and benchmarks
Walk-forward, out-of-sample, Monte Carlo, bootstrap, trials ledger, protected OOS, and benchmark comparison. Each module is independent, typed, documented, and unit-tested.

### Week 4: Intelligence, reports, demo, evidence
Overfit detector, risk analyzer, improvement module, report generator (MD, HTML, PDF), API and minimal UI, `demo.py`, evidence pack, hardening, final audit.

### Time allocation

```text
10% UI
20% Pipeline / framework
70% Quant research engine
```

### Cut order when behind (log each cut in DECISIONS.md)
1. Next.js UI in favor of server-rendered HTML
2. PDF styling polish
3. LLM-backed parser
4. Variant generation in the improvement module
5. Options beyond a simple modeled long put/call

Never cut: validation, benchmarking, overfit detection, correctness tests, demo mode.

---

## 5. EARS Requirements (seed set)

The agent expands these in `REQUIREMENTS.md` with IDs (REQ-001...) and test-expressible acceptance criteria. It may split and add detail but not remove or weaken them.

**Rules and code**
```text
WHEN a user enters a strategy idea
THE SYSTEM SHALL convert it into DSL

WHEN DSL is generated
THE SYSTEM SHALL validate the rules and reject contradictory or invalid ones with a reason

WHEN rules are valid
THE SYSTEM SHALL generate backtest code from the DSL only, never from raw user text

WHEN generated code is executed
THE SYSTEM SHALL run it in a restricted sandbox
```

**Backtest and correctness**
```text
WHEN a backtest runs
THE SYSTEM SHALL act on signals no earlier than the next bar, apply costs and slippage, and record the random seed

WHEN a backtest completes
THE SYSTEM SHALL compute CAGR, total and annual return, win rate, profit factor, Sharpe, Sortino, max drawdown, MAR, average trade, and trade count
```

**Validation and benchmarks**
```text
WHEN results are available
THE SYSTEM SHALL compare them to buy-and-hold, a matched random-entry baseline (at least 1,000 seeded runs), and the EMA50/200 reference

WHEN validation runs
THE SYSTEM SHALL perform walk-forward testing, a 70/30 out-of-sample test, Monte Carlo trade-order simulation, and bootstrap confidence intervals

WHEN any variant is evaluated
THE SYSTEM SHALL record it in the trials ledger and apply a multiple-testing adjustment to selected results

WHEN a variant's selection used out-of-sample data
THE SYSTEM SHALL flag it "OOS CONTAMINATED"

WHEN the trade count is below the documented minimum
THE SYSTEM SHALL report "insufficient evidence" instead of a grade
```

**Intelligence and reporting**
```text
WHEN validation is complete
THE SYSTEM SHALL produce an overfit risk score (0-100) with reasons

WHEN results are available
THE SYSTEM SHALL analyze concentration, tail, regime, and volatility risk

WHEN weak metrics are found
THE SYSTEM SHALL suggest improvements tied to those metrics

WHEN analysis completes
THE SYSTEM SHALL generate a report in Markdown, HTML, and PDF with a Data Sources section, a Limitations section, and the "not investment advice" notice

WHEN data is synthetic
THE SYSTEM SHALL show a "SYNTHETIC DATA" banner in every report

WHEN options are modeled
THE SYSTEM SHALL label results "MODELED OPTION PRICES" and lower confidence accordingly
```

**Operations**
```text
WHEN a user runs `python demo.py`
THE SYSTEM SHALL complete an end-to-end example within 2 minutes, offline

WHEN a milestone completes
THE SYSTEM SHALL update the evidence pack from real artifacts
```

---

## 6. AGENTS.md (recommended contents)

```text
You are the principal engineer. No human will answer questions.

Rules:
1. Record assumptions in DECISIONS.md and proceed. Never stop to ask.
2. Prefer simple solutions.
3. Write tests first, from acceptance criteria.
4. Implement one task at a time.
5. Verify task completion with passing tests.
6. Update ROADMAP.md, TASKS.md, STATE.md.
7. Run linter, type checker, and tests before every commit.
8. Reduce unnecessary code. Prefer deleting over adding.
9. No duplicate logic.
10. Keep functions under 50 lines.
11. Prefer composition over inheritance.
12. Every feature must be measurable and have acceptance criteria.
13. Never fabricate data or results. Label synthetic or modeled data.
14. Never delete, skip, or weaken tests. Never reduce coverage.
15. Never commit secrets. Never force-push.
16. Maintain architecture documents.
```

### Hostile review (before every commit)
Review your own diff as a skeptical principal engineer: unnecessary complexity, duplication, unclear naming, needless abstraction, premature optimization, dead code, low cohesion, oversized functions, incorrect assumptions, untested statistical claims. If a simpler design exists, refactor first. For non-trivial commits add: `Simplest acceptable because: <reason>`.

### Complexity budget
- Before adding an abstraction: identify existing duplication, show two consumers, justify it in DECISIONS.md.
- `scripts/metrics.py` writes `METRICS.md`: source LOC (excluding tests), test LOC, dependency count, ten most complex functions.
- Targets: source under about 6,000 LOC, cyclomatic complexity of 10 or less per function unless justified, no dependency without a DECISIONS.md entry.
- LOC growth must match new requirements. Unexplained growth triggers simplification in the next session.

---

## 7. Self-Building Mode

The agent MAY: create, split, and reprioritize tasks; update the roadmap; create documentation and tests; refactor architecture; add justified dependencies; commit to a working branch (`codex/main-build`).

The agent may NOT: change requirements; remove tests or coverage; add unjustified dependencies or complexity; fabricate results; present synthetic or modeled data as real; force-push or commit secrets.

---

## 8. Correctness Test Suite (required)

1. **No look-ahead:** changing future data does not change past signals.
2. **Costs:** results degrade as costs and slippage rise.
3. **Indicators:** only use past data, no centered windows, warm-up emits no signals.
4. **Walk-forward leakage:** test windows start after train windows end; fitted parameters use only train data.
5. **Options:** modeled with documented Black-Scholes assumptions and labeled as such.
6. **Reproducibility:** all randomness seeded, seed in report.
7. **Sanity suite:** random entries show about zero edge after costs; buy-and-hold matches known return math; a deliberately cheating fixture is caught.

---

## 9. Seed Strategies and Fixtures (the agent generates all inputs)

`examples/` contains plain-English ideas and their expected DSL.

**Reasonable:** EMA50/200 trend following; RSI mean reversion; Donchian breakout; ATR trend filter; long NIFTY puts (EMA50 < EMA200, EMA200 falling, fresh 120-day low); a short-equity variant; a long-call variant.

**Deliberately bad (must be caught):**
- Contradictory rules (validator rejects)
- Profit factor 3.5 on 18 trades (overfit detector scores high, with reasons)
- Look-ahead cheat (look-ahead test fails it)
- Heavily tuned strategy that collapses out of sample
- OOS-contaminated variant (flagged)

These double as acceptance tests. A batch command runs every fixture through the full pipeline into `reports_output/`.

---

## 10. Demo Mode

`python demo.py` runs: idea -> DSL -> validation -> codegen -> backtest -> benchmarks -> walk-forward/OOS -> Monte Carlo/bootstrap -> overfit score -> risk analysis -> report, in under 2 minutes, offline (cached or synthetic data with banner, real data automatically when reachable). `python demo.py --bad` runs an overfit fixture and shows it being flagged. A test enforces the time limit. This is the primary judging workflow.

---

## 11. Evidence Pack

`evidence_pack/` is updated at every milestone with: architecture snapshot, implementation summary, test evidence (saved command output), validation evidence (actual metrics), and key decisions with tradeoffs from DECISIONS.md. Everything comes from real repo artifacts. At the end, generate `evidence_pack/final_submission.md` containing: problem and positioning, architecture, lifecycle coverage mapped to REQ IDs, headline results (with seeds and data provenance), tradeoffs, limitations, and exact reproduction commands.

---

## 12. Handoff and Memory

`STATE.md` is updated after every task and before context runs out. It contains: current phase, last completed task, next task, coverage threshold, how to run tests and the demo, known issues, open risks. Near the context limit the agent stops starting new tasks, finishes or cleanly reverts the current one, makes tests green, commits, and ends with a one-paragraph summary.

Because a single session cannot finish the project, re-run the master prompt in repeated sessions or on a schedule. Each run resumes from `STATE.md`.

---

## 13. Master Prompt (every session)

```text
Read, in order:
1. AGENTS.md
2. STATE.md
3. ROADMAP.md
4. TASKS.md
5. DECISIONS.md

Run tests, lint, and type checks. Fix anything red first.

Pick the highest-priority unfinished task. Implement only that task:
write failing tests, implement, verify, hostile review, update docs, commit.

Never ask questions. Record assumptions in DECISIONS.md and proceed.
Repeat until the stop conditions are met or the context limit is reached,
then update STATE.md and commit.
```

The full first-run prompt lives in `SYSTEM_PROMPT.md`.

---

## 14. Stop Conditions (all must be true)

- Every requirement is implemented with a passing test, or logged as deliberately cut under the cut order.
- Lint, type check, tests, and coverage threshold are green.
- One documented command turns a plain-English idea into MD, HTML, and PDF reports with real computed metrics, benchmarks, walk-forward, OOS, Monte Carlo, bootstrap, overfit score, risk analysis, and suggestions.
- All fixtures behave as specified.
- `python demo.py` works offline within the time limit.
- API runs and the UI can run the pipeline and download a report.
- `evidence_pack/final_submission.md` exists and is accurate.
- `README.md` contains setup, the one-command demo, architecture, the pitch, and an honest Limitations section (synthetic data, modeled options, survivorship bias, trial-count caveats).
- `STATE.md` says COMPLETE with a final summary and any deferred items.

---

## 15. Competitive Advantage and Pitch

Most competitors will build:

```text
Trading strategy -> Backtest
```

This project delivers:

```text
Idea -> DSL -> Validation -> Code -> Backtest -> Benchmarks
     -> Walk-forward -> OOS -> Monte Carlo -> Bootstrap
     -> Overfit detection -> Risk analysis -> Improvements -> Report
```

Winning pitch:

> Most AI trading tools answer "What should I trade?"
> This project answers "Is this strategy statistically valid, robust, and likely to survive real-world markets?"

Judging alignment: lifecycle coverage and depth, Codex capability use and fit, model reasoning discipline, engineering craft, originality.

The innovation is not generating signals. It is an automated **Quant Due Diligence System** that applies a professional researcher's skepticism: benchmark everything, count every trial, protect the out-of-sample data, show the uncertainty, and say "insufficient evidence" when that is the truth.
