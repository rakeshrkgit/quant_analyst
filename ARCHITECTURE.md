---
type: Architecture
title: Research pipeline
---
# Research Pipeline

The offline-first Python pipeline starts with intent extraction and typed DSL construction. The DSL owns asset, direction or option type, entry and exit expressions, costs, slippage and the next-open execution convention. Validation rejects unsupported combinations before code generation. Code generation emits Python from typed operations and execution accepts only its allowlisted expression grammar.

Data providers return daily OHLCV and provenance. Adjusted provider data is cached locally when permitted. Seeded synthetic data keeps the deterministic path runnable. Backtests expose trades, equity and computed metrics. SQLite owns trial and lineage state, including final holdout access.

The validation stage consumes chronological training and test partitions. The benchmark stage reuses the same execution semantics. Risk, overfit assessment and improvements consume computed results. Reports share a common data model across Markdown, HTML and PDF. The demo and FastAPI UI call the same pipeline.
