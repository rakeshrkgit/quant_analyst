---
type: Decision Log
title: Engineering decisions
---
# Engineering Decisions

| Date | Question | Options | Choice and reason |
|---|---|---|---|
| 2026-11-28 | How to handle ambiguity and review? | Earlier interactive contributor guide with parallel agents, or current sole-owner instruction | Use the current non-interactive single-owner loop. Record decisions here and verify with tests and self-review. |
| 2026-11-28 | Which runtime and packages? | Installed isolated toolchain, or new libraries and services | Use the preverified Windows Python 3.13 environment with a Python 3.11+ floor. NumPy/pandas serve vectorized math and daily frames, Pydantic (already installed via FastAPI) defines the DSL, FastAPI/Uvicorn serve the UI/API, Plotly and ReportLab cover exports, yfinance remains optional, and existing pytest/coverage/Ruff/mypy/pre-commit support verification. SQLite is built in. |
| 2026-11-28 | What to do when provider authorization is unavailable? | Attempt automated requests, or use offline fallback pending authorized provider configuration | Use seeded synthetic data and keep provider activation conditional on permitted access. Clearly label provenance and lack of real-market evidence. |
| 2026-11-28 | Which front end and parser? | Next.js and external LLM, or server HTML and rule parsing | Use FastAPI-served HTML and deterministic parsing. Both satisfy the offline baseline without extra toolchains or credentials. |
| 2026-11-28 | How to archive the request? | Edit for Markdown formatting, or preserve the supplied text | Preserve the source user message in SYSTEM_PROMPT.md. Its exact-text requirement takes precedence over OKF frontmatter. |
| 2026-11-28 | How to validate the first vertical slice? | Build the full grammar first, or restrict generation to one audited template | The slice executes one static comparison template with an empty built-in namespace. It cannot interpolate input expressions. It compounds closed-trade returns, leaving mark-to-market and other strategy types to the full backtest phase. |
| 2026-11-28 | How to parse rule comparisons? | Open-ended grammar, or a deterministic comparison grammar | Accept daily indicator names, fixed numeric literals and conjunctions. Reuse the strategy model across the parser and backtest. List already-installed Pydantic explicitly because the DSL imports it directly. |
| 2026-11-28 | How to execute validated conditions? | Interpret input expressions, or compile structured numeric slots | Emit a fixed function shape with indexed inputs, finite numeric literals and allowlisted operators. Compile only code emitted by that shape. Warm-up uses missing indicators, and breakout thresholds exclude the signal bar. |
| 2026-11-28 | How to size equity and calculate metrics? | Unlimited leverage or bounded independent positions | Use one unlevered long or a fully collateralized short using half of entry equity as notional. Report insolvency as zero equity. System liquidations use the final close to bound comparisons to the same period. Assume zero cash yield and omit borrow costs in the draft model. Annual return is arithmetic daily mean annualized over 252 sessions, and undefined profit factor or MAR is absent. |
| 2026-11-28 | Why permit backtest functions above complexity 10? | Split edge conditions across more state transitions, or keep them together | Keep the execution state and input validation branches cohesive. The position loop covers mutually exclusive entry, signal exit, insolvency and terminal liquidation. Recheck its budget when integrating options. |
