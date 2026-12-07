---
type: Task Register
title: Research analyst tasks
---
# Tasks

- [x] When brief responses arrive out of order, Market Context shall display the latest submitted cutoff.
- [x] While a hypothesis submission is pending, the journal shall prevent a repeated gesture from creating another entry.
- [x] When the Watchlist is sorted, the active column header shall expose its current sort direction.
- [x] When a required NSE string field is blank after trimming, the Explorer and its API shall reject the request before calling the provider.
- [x] When Market Context moves between empty and populated history, the chart and empty-state message shall be mutually exclusive.

- [x] When the source quality audit runs, it shall enumerate file, function-length, cyclomatic and cognitive complexity violations against the requested limits. The first refactor shall bring every measured source file below 500 physical lines.
- [x] When the JavaScript source audit runs, every function shall have fewer than 50 physical lines, cyclomatic complexity below 10, and cognitive complexity below 15. The three metrics have zero findings. Keep the dashboard and Builder browser regressions passing.
- [x] When the Python source audit runs, every function shall have fewer than 50 physical lines, cyclomatic complexity below 10, and cognitive complexity below 15. The audit found zero violations across 914 functions. Exact-code Linux verification passed with 90.82% combined coverage. [Verification run](https://github.com/rakeshrkgit/quant_analyst/actions/runs/47650187626)

- [x] When the offline suite runs with branch measurement enabled, it shall exercise research report generation, holdout replay, and release verification failures using deterministic fixtures and reach at least 90% combined coverage. Windows verification passed with 280 tests, 20 opt-in skips, and 90.38% combined coverage.

- [x] Phase 1, REQ-024. Bootstrap repo and verify local quality gate with tooling tests.
- [x] Phase 2, REQ-001, REQ-003, REQ-005, REQ-007. Prove the fixed EMA idea, DSL, code, next-open fill, metrics path offline.
- [x] Phase 3a, REQ-001–002. Implement supported idea grammar and typed DSL validation with invalid-rule tests.
- [x] Phase 3b, REQ-003–004. Generalize whitelisted code generation and compute causal indicators with warm-up tests.
- [x] Phase 4a, REQ-005, REQ-007. Verify long and short next-open accounting, bounded exposure and headline metrics.
- [x] Phase 4b, REQ-006. Add causal modeled calls and puts and verify price, expiry and model assumptions.
- [x] Phase 4c, REQ-008. Verify deterministic synthetic OHLCV, authorized online adapter and cache provenance.
- [x] Phase 4d, REQ-007. Persist and reload research outputs in SQLite.
- [x] Phase 5a, REQ-012, REQ-015. Persist trial attempts and protect each lineage's final holdout across concurrent calls.
- [x] Phase 5b, REQ-011–012. Implement rolling training/test windows and reserve the final 30%.
- [x] Phase 5c, REQ-013–015. Verify Monte Carlo, bootstrap intervals, and best-of-N adjustment.
- [x] Phase 6, REQ-009–010. Match benchmark windows, exposure and costs and verify rankings.
- [x] Phase 7a, REQ-016–019. Test evidence gates, risk, overfit reasons and research suggestions.
- [x] Phase 7b, REQ-008–019. Integrate development workflow, logged sensitivity checks and protected holdout.
- [x] Phase 8, REQ-020. Verify report exports and disclosures.
- [x] Phase 9a, REQ-009, REQ-022. Reuse option volatility and validation across matched benchmark paths without changing outputs.
- [x] Phase 9b, REQ-022–023. Add deterministic fixtures, batch evaluation and a timed one-command demo.
- [x] Phase 9c, REQ-021. Verify API submission, minimal UI and downloads.
- [x] Phase 10a, REQ-012. Verify that changing report destinations preserves the final holdout.
- [x] Phase 10b, REQ-002, REQ-024. Verify whole-conjunction rule validation, map every requirement to tests, and finalize the local evidence pack and reproduction guide.
- [x] When an entry or exit rule blocks compilation, the Strategy Builder shall name the affected side in the summary and mark its tab. When both sides compile, the builder shall clear the validation feedback and enable Run research.
- [x] REQ-025. Add and verify the versioned risk schema, causal equity execution, builder round-trip, report attribution, and development-only comparisons in that order.
- [x] When the Pages build uploads its artifact, the workflow shall finish the build job before starting deployment.
- [x] When NSE supplies a volume spike count, the Stock Research widget shall display that count and the recent volume rows.
- [x] When the dashboard stacks its navigation above Stock Research, the workspace shall preserve its configured row gap even when no symbol is selected.
- [x] When a page opens at mobile width, the shell shall display all primary navigation links. When the context filter displays its synthetic-data checkbox, the control shall appear beside its label and remain tappable.
- [x] When the Strategy Builder opens at 1440 × 900 with its initial draft, the validation summary and collapsed options shall fit above the action bar. Expanded or longer drafts shall remain scrollable.
- [x] While dashboard JavaScript initializes, the symbol form shall prevent premature submission. When the theme changes, rendered dashboard charts shall update their background and text colors in place.
- [x] When research results open on a narrow screen, the heading shall scroll below the sticky navigation.
- [x] REQ-025. Reproduce the managed sensitivity failure at the long percentage-stop cap, validate generated candidates before recording trials, and verify valid short and ATR boundary candidates still run.
- [x] Establish a green, enforced Ruff format baseline.
- [x] Reject stale recent-market history and cover duplicate and empty inputs.
- [x] Verify the CLI reports output I/O failure without publishing a partial report.
- [x] Enable passing Ruff checks and enforce strict typing and formatting configuration.
- [x] Keep upstream NSE failure text out of structured application logs.
- [x] Configure pinned dependency, source, secret and container scans with artifact retention.
- [x] When the Linux verification job starts, it shall initialize its evidence directory before running the test lanes and upload three JUnit files, combined coverage XML and repository metrics. [Verified run](https://github.com/rakeshrkgit/quant_analyst/actions/runs/47620371972)
- [x] Pin workflow actions and the container base, restrict the Docker context, and add a Linux release gate. When Linux CI builds the pinned release image, Compose shall run as UID 10001 and pass the offline smoke check. [Release verification workflow](https://github.com/rakeshrkgit/quant_analyst/actions/workflows/ci.yml?query=branch%3Acodex%2Fmain-build)
- [x] When Market Pulse loads Major indices, it shall display the six tracked NSE indices and their returned session date.
- [x] When the Market Context page loads an archived brief, it shall show NIFTY trend and market participation metrics without options controls, charts or alerts.
- [x] When development trials evaluate nearby parameters, reports shall show their Sharpe, CAGR and completed trade counts together with the baseline.
- [x] When a report is exported, it shall disclose execution and data limitations, show historical tail loss, and include a development signal audit with exact indicator operands and conflicts.
- [x] When managed entry sizing hits a configured volume cap, it shall use only completed-session volume and round down to the exchange lot.
- [x] When a historical market snapshot replay is requested, the CLI shall use the exact validated local snapshot or return an explicit error.
- [x] When managed execution enters on the first close, the report shall include the initial capital mark in drawdown and daily tail-risk calculations.
- [x] While the application is in synthetic demo mode, archived real observations and reports shall remain unavailable through its public routes.
- [x] While live providers are explicitly disabled, research requests shall use synthetic data even if offline mode was omitted.
- [x] When a plain NSE equity symbol is supplied to the Yahoo adapter, the adapter shall query the NSE listing and preserve the research asset identity.
- [x] When an empty history is traced, the generated operand names shall remain available and all decision arrays shall be empty.
- [x] When web access credentials are configured, the app shall require them for market, research, and report requests while leaving the health probe accessible.
- [x] When both research slots are occupied or report storage fails, the app shall return a retryable error and release each occupied slot when its request ends.
