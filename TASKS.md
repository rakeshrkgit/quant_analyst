---
type: Task Register
title: Research analyst tasks
---
# Tasks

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
