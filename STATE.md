---
type: Handoff
title: Build state
---
# Build State

- Judging artifacts (2026-12-12) — the submission guide links the two successful scheduled workflows, clean-ZIP grading run and results from the Render computer-use and document review work.

- Automated grading release check (2026-12-12) — the README and submission guide expose a one-command Compose check and Python fallback. The check runs a synthetic research request on an isolated loopback server, downloads all four report formats and returns a JSON result. The Python fallback passed twice from an extracted ZIP in a fresh pinned environment. Linux CI runs the exact Compose command from an extracted source ZIP. The final Windows suite passed with 339 tests, 20 opt-in skips and 91% combined coverage.

- Submission attribution update (2026-12-12) — the evidence pack records the project owner's GPT-6.2 Sol Light attribution and uses linked outputs for the eight lifecycle stages. Exact-commit CI and the public Render brief were reverified for `f95cc58`.

- Render Market Context refresh (2026-12-12) — live Render startup and periodic refresh populate the hosted archive directly from Yahoo Finance and NSE, with provider timestamps and replay cutoffs preserved. A fresh local archive using the Render startup path produced 21 real observations. Synthetic deployments skip the refresh.

- Competition submission documents (2026-12-12) — the README and evidence pack link to the [submission guide](docs/SUBMISSION.md), which collects the public walkthrough, source archive, reproduction steps, latest verification and data limitations. Local links, evidence references and the public demo and source URLs were verified.

- Final submission UI audit (2026-12-12) — seven screens checked in Firefox at 1440 and 390 pixels using real NSE and Yahoo Finance data. Live exports, Market Context filters and both NSE Explorer sources passed. The live monitor no longer offers synthetic observations, lagged basket breadth keeps its actual session, and dashboard retrieval times are labeled explicitly. The WCAG A/AA automated scan found no violations in either theme. Windows verification passed with 335 tests, 20 opt-in skips and 92% coverage.

- Senior review follow-up (2026-12-12) — the public health probe sits outside the protected application router, and the market loader validates provider bars before using or caching them. Regression tests cover malformed Basic headers, the OpenAPI security boundary and invalid provider OHLCV. An isolated Windows rerun passed with 334 tests, 20 opt-in skips and 92% coverage after an earlier demo smoke timeout. Ruff, strict mypy, the link check, evidence audit and secret scan passed.

- Maintenance audit follow-up (2026-12-12) — all 783 Python and 270 JavaScript production functions are shorter than 30 physical lines. Ruff reports zero `PLR2004` findings in Python source. The market loader logs recoverable failure categories, and Edge verified the shared dashboard CSV and Explorer JSON download paths. Windows verification passed with 332 tests, 20 opt-in skips and 91% combined coverage. Ruff lint and formatting, strict mypy, local links and the evidence audit passed.

- UAT corrections — all five reported defects reproduced before the changes and passed after the changes in the Edge and Firefox regression suite. NSE boundary tests cover empty and Unicode-whitespace required strings and retained optional input behavior.

- Structural follow-up — the audit found zero length, cyclomatic and cognitive violations across 914 Python functions in 129 files. The highest scores were 49 physical lines, 9 cyclomatic and 14 estimated cognitive. JavaScript has zero findings under the same limits. The Edge dashboard and Builder regressions passed. At `5652125`, all Linux jobs passed, with zero mypy errors, 290 tests passed, 20 opt-in skips and 90.82% combined coverage. The deterministic offline Markdown report matched the pre-refactor output byte for byte. [Linux verification](https://github.com/rakeshrkgit/quant_analyst/actions/runs/47650187626)

- First source audit refactor — at `366726c`, all 138 measured source files were below 500 lines. The Python inventory still had 33 function-length, 81 cyclomatic and 68 cognitive findings. Strict Linux mypy passed. Windows Application Control blocks local mypy. [Historical Linux verification](https://github.com/rakeshrkgit/quant_analyst/actions/runs/47633418753)

- Competition finishing gate passed at `b003a60` with 239 tests, 84% branch coverage and exact-commit Linux mypy proof. The Linux clean-clone and Compose smoke checks and both synthetic Actions artifacts passed. The [competition ledger](COMPETITION_TASKS.md) lists the remaining human-owned Render, video and release publication steps.

- Status — phase 11 complete. The quality changes are implemented. Check the [Quality checks workflow](https://github.com/rakeshrkgit/quant_analyst/actions/workflows/ci.yml?query=branch%3Acodex%2Fmain-build) for release verification of this revision.
- Offline coverage task — 280 tests passed and 20 opt-in cases skipped on Windows and Linux. Combined coverage rose from 83.85% to 90.38%. Coverage XML records 5,206 of 5,633 statements (92.42%) and 1,275 of 1,538 branches (82.90%). Windows Application Control blocked local mypy. Strict mypy passed on Linux at `edd3a60`. [Coverage verification](https://github.com/rakeshrkgit/quant_analyst/actions/runs/47629151365)
- The isolated CI correction at `c4f51ba` passed all three Linux jobs, including strict mypy and Compose. Its test archive contains the three JUnit reports, combined coverage XML and repository metrics. [Correction run](https://github.com/rakeshrkgit/quant_analyst/actions/runs/47620371972)
- Next maintenance task — review the fixable findings in the container-security artifact before selecting an image maintenance update.
- Coverage threshold — 80%.
- Checks — use the repository Python to run `python -m ruff check .`, `python -m mypy .`, `python -m coverage run -m pytest`, `python -m coverage combine`, `python -m coverage report --fail-under=80`, and `python scripts/metrics.py`.
- Demo — `python demo.py --offline` writes Markdown, HTML and PDF. Use `python demo.py --bad` for the engineered overfit fixture.
- Final summary — the offline pipeline and local UI produce Markdown, interactive HTML and PDF, with a persistent protected holdout and verified adverse fixtures.
- Known limitations — Yahoo automated data authorization remains unverified. Live data was not used. GitHub Actions is configured and the equivalent checks ran locally. Keep the same SQLite database across related runs.
- Deferred items — optional LLM parsing, automated improvement-variant selection and more advanced options.

## Research Desk extension

- The Market Context Monitor archives adjusted Yahoo closes and derives its diagnostics from point-in-time observations. The official NSE Bhavcopy MCP endpoint supplied exchange-wide breadth for 2026-11-27 in the local verification.
- The Daily Research Desk can join exchange breadth by exact session and an explicit as-of cutoff. See the README for refresh and replay commands.
- Live option chains, FII/DII flows and point-in-time NIFTY 100 membership still require authorized source records.
- The NSE Data Explorer covers the Bhavcopy and cash-market research catalogs with on-demand forms and source-stamped exports. Local live checks returned responses for all 41 allowlisted data tools.
- The four-page NSE dashboard uses the same providers with a bounded async cache, independent widgets, and browser-persisted watchlists. The captured contract documents unavailable constituent point contributions and the estimated session badge.
- The daily indicator registry drives computation and the builder. See `docs/indicators.md` for warm-up, output tokens, formula conventions, and fixed secondary settings.
- The Strategy Builder identifies incomplete entry and exit rules in its summary and tabs. The Edge regression builds an EMA 5/13 crossover and verifies that Run research enables after both sides compile.
- The Research tab has versioned equity risk management. Off selects the existing execution path. The managed path records per-order fills and development-only controls. See docs/risk-management.md for defaults and verification.
- Phase 11 verification passed with 210 tests, 20 skips and 87% coverage. The isolated Edge workflow verified validation, resetting, saving, loading and managed report generation.
- Pages uploads the synthetic demo in a build job before the dependent deployment job starts.
- Stock Research displays NSE volume spike counts and recent rows. Verified through the local TCS endpoint.
- Webapp QA verified the Strategy Builder, managed risk, report downloads and preview, four dashboard views, Market Context and NSE Explorer in Edge. The screenshot sweep covered 28 desktop and mobile light and dark states. Screenshots are under `reports_output/veteran-screenshot-qa/`.
- December 4 verification passed all 233 pytest cases with the live NSE checks enabled and 87% coverage. Ruff, JavaScript syntax and metrics passed. Windows Application Control blocked the pinned mypy runtime. The fallback checker passed the changed browser test and reported diagnostics in six unchanged Python modules during its full scan.
- Major indices accepts the documented empty NSE snapshot filter. The local live dashboard API returned all six tracked indices for the December 4 session. Windows Application Control continued to block the pinned mypy runtime.
- Market Context shows NIFTY session and multi-session returns, trailing drawdown, exchange participation, tracked-universe breadth and sector rotation from the as-of archive. Edge verified the real-data chart and window selector at desktop and mobile widths.
- The competition judge path uses public Pages, six synthetic report exports, a captioned walkthrough and the source ZIP. The December 6 CI repair restored Linux mypy and retained unit evidence on type failures.
- Report exports show nearby development-only window trials, market and execution integrity checks, historical daily expected shortfall, and a development signal CSV. The managed builder supports an optional prior-session volume cap, and the CLI can replay a validated local market snapshot.
- The review aligned report drawdown and tail risk with same-close accounting, verified signal operands during chronology checks, and restricted synthetic demo artifacts to runs with both stored and published synthetic provenance.
- Hosted apps can opt into password protection. Research requests use two in-process slots and handle storage failures with a generic retryable response.
- API and snapshot tests cover null, empty, negative, oversized, duplicate, Unicode and special-character inputs. Invalid nonfinite API values receive JSON validation errors, and NSE ticker validation rejects Unicode before case conversion.
