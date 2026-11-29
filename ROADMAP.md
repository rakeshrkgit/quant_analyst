---
type: Roadmap
title: Build phases
---
# Build Phases

| Phase | Exit criterion |
|---|---|
| 1. Project brain and CI | Complete locally. Requirements, handoff, workflow and local quality gate exist. |
| 2. Vertical slice | Complete. Fixed EMA strategy crosses DSL, code generation, next-open execution and closed-trade return in an end-to-end test. |
| 3. Rule layer | Complete. The daily comparison grammar, supported indicators and restricted execution pass local tests. |
| 4. Backtest | Complete. Equity and modeled options use documented fills, costs and sizing, and runs persist in SQLite. |
| 5. Validation | Complete at component level. Walk-forward, protected holdout, trial ledger, Monte Carlo and bootstrap pass integrity tests. |
| 6. Benchmarks | Complete. Same-period comparisons and matched seeded baselines pass arithmetic and ranking tests. |
| 7. Intelligence | Complete at pipeline level. Overfit, risk and improvement stages consume measured development and protected holdout evidence. |
| 8. Reports | Complete. Markdown, offline HTML and paginated PDF render verified metrics, disclosures and charts. |
| 9. Demo, API and UI | Complete. Timed demos, fixture batch and browser report downloads work through normal entry points. |
| 10. Evidence and audit | Complete locally. The final submission maps the acceptance checks to reproducible evidence and documents limitations. |
| 11. Equity risk and exit management | Managed Strategy Builder runs execute through reports and protected chronological validation, with legacy parity when off. |
