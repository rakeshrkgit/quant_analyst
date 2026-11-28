# AI Quant Research Analyst: Vision and Technical Spec

> Version 2. Source of truth for WHAT the system does. `EXECUTION_PLAN.md` covers HOW it gets built.
> Requirements here may not be changed by an implementing agent. Implementation choices may.

## 1. Vision

Build an AI-powered Quant Research Analyst that converts plain-English trading ideas into validated quantitative research reports.

This is not a trading bot and it does not tell the user what to trade. It automates the quant research lifecycle and answers one question:

> "Is this strategy statistically valid, robust, and likely to survive real markets?"

Lifecycle:

1. Understand the strategy idea
2. Convert it into structured trading rules (DSL)
3. Validate the rules
4. Generate backtest code from the DSL
5. Run the backtest
6. Compare against benchmarks
7. Validate statistically (walk-forward, out-of-sample, Monte Carlo, bootstrap)
8. Detect overfitting and data snooping
9. Analyze risk
10. Suggest improvements (without contaminating validation)
11. Generate a professional research report

### Design principles

1. **Evidence over opinion.** Every number in a report comes from code that ran. Nothing is narrated from memory.
2. **Deterministic core.** The pipeline works offline with no API key. An LLM may assist at the edges (idea parsing, wording) but never produces numbers.
3. **Honest uncertainty.** Point estimates always appear with confidence intervals. Insufficient evidence is reported as such, not graded.
4. **Never generate code from raw user text.** Text becomes a validated DSL, and only the DSL becomes code.
5. **Simplicity.** Prefer few files, few abstractions, few dependencies.

---

## 2. Scope

Avoid supporting every asset class and strategy initially.

### Assets
- NIFTY (index)
- NSE stocks

### Strategy types
- Long equity
- Short equity
- Long put options (modeled)
- Long call options (modeled)

### Supported indicators
- EMA, SMA, RSI, ATR
- Volume
- Donchian channels
- Price breakouts (rolling highs and lows)

### Out of scope for v1
Intraday data, multi-leg option structures, portfolio-level optimization, live trading, and any buy/sell recommendations.

---

## 3. Internal Strategy DSL

Never generate backtest code directly from user prompts. Convert every strategy into a structured intermediate representation first.

### Example

User input:

```text
Buy NIFTY puts when:

EMA50 < EMA200
EMA200 falling
Fresh 120-day low
```

Internal DSL:

```json
{
  "asset": "NIFTY",
  "strategy_type": "OPTIONS_PUT",
  "entry_conditions": [
    "ema50 < ema200",
    "ema200_slope < 0",
    "close < rolling_low_120"
  ],
  "exit_conditions": [
    "ema50 > ema200"
  ],
  "parameters": {
    "execution": "next_bar_open",
    "costs_bps": 5,
    "slippage_bps": 5
  }
}
```

### Benefits
- Fewer hallucinations
- Easier validation
- Easier code generation and debugging
- Repeatable workflow
- A grammar that can be tested exhaustively

### Execution convention
A signal computed on bar `t` can only be acted on at bar `t+1` or later. This is part of the DSL contract, not an option.

---

## 4. Pipeline Architecture

The pipeline is a plain, linear, testable sequence of stages. Each stage is an independent module with typed inputs and outputs. They are called "agents" in conversation but are implemented as ordinary functions or small classes. A graph-orchestration framework (e.g. LangGraph) is optional and only justified if it reduces code.

```text
User idea
   |
Idea Parser          (intent extraction)
   |
Rule Extractor       (DSL generation)
   |
Strategy Validator   (reject invalid or contradictory rules)
   |
Backtest Generator   (DSL -> restricted Python)
   |
Backtest Runner      (metrics, trades, equity curve)
   |
Benchmark Module     (buy-and-hold, random entry, EMA50/200)
   |
Validation Module    (walk-forward, OOS, Monte Carlo, bootstrap)
   |
Overfit Detector     (score 0-100 with reasons)
   |
Risk Analyzer
   |
Improvement Module   (suggestions, trials ledger)
   |
Report Generator     (MD, HTML, PDF)
```

---

## 5. Stage Specifications

### 5.1 Idea Parser
Understands what the user wants. Intent extraction only: no code, no indicators, no calculations.

Input: `Test buying puts during major bear markets`
Output: `{"intent": "bearish options strategy", "asset": "NIFTY"}`

A deterministic, rule-based parser handles the supported grammar and is what tests use. An optional LLM-backed parser may be used only when an API key is present and must emit the same typed output.

### 5.2 Rule Extractor
Converts natural language into DSL entry and exit conditions. Produces DSL only.

### 5.3 Strategy Validator
Detects invalid or contradictory rules.

Invalid examples:
- `RSI > 70 AND RSI < 30`
- `EMA50 > EMA200 AND EMA50 < EMA200`
- unknown indicators, impossible parameters (negative windows), missing exit conditions

Output: `{"valid": false, "reason": "contradictory conditions"}`

### 5.4 Backtest Generator
Converts the DSL into executable Python.

```python
entry_signal = (df["EMA50"] < df["EMA200"])
```

Generated code runs in a restricted sandbox: an operation whitelist, no imports, no file or network access, no arbitrary `eval`.

### 5.5 Backtest Runner
Executes the strategy and stores all outputs (SQLite) for downstream stages.

Metrics: CAGR, total return, annual return, win rate, profit factor, Sharpe, Sortino, max drawdown, MAR ratio, average trade, number of trades.

Backtest assumptions that are always applied and always reported:
- Next-bar execution (no look-ahead)
- Transaction costs and slippage (configurable defaults)
- Documented short-selling and position sizing rules, no unlimited leverage
- Seeded randomness, with the seed printed in the report

### 5.6 Benchmark Module
Every strategy is compared on the same data, period, costs, and direction against:

1. **Buy-and-hold** of the same underlying.
2. **Random-entry baseline:** at least 1,000 seeded random strategies matched on number of trades, average holding period, direction, and exposure. The report shows the percentile of the strategy's Sharpe and CAGR within that distribution.
3. **EMA50/EMA200 reference.** Marked "N/A (same strategy)" if the strategy is that rule.

Allowed verdicts: `Outperforms`, `Inconclusive`, `Underperforms`, computed by code from documented thresholds. For options strategies, buy-and-hold is shown for context only and labeled not like-for-like.

No report may call a strategy "good", "strong", or "robust" unless benchmark and validation checks both pass.

### 5.7 Validation Module

**A. Walk-forward testing**

```text
2010-2016 Train -> 2017 Test
2011-2017 Train -> 2018 Test
2012-2018 Train -> 2019 Test
```

Test windows always start after train windows end. If a strategy has fitted parameters, they are fitted on train data only. If rules are fixed, walk-forward measures stability across windows.

**B. Out-of-sample testing**

```text
70% train / 30% test
```

The final OOS segment is evaluated once per strategy lineage (see section 6).

**C. Monte Carlo simulation**
Randomize trade order and resample to estimate the distribution of drawdowns and equity paths. Note: shuffling trade order does not change total return, so it is used for path-dependent risk (drawdown, losing streaks), not for return confidence.

**D. Bootstrap analysis**
Resample trades with replacement to produce confidence intervals for headline metrics (Sharpe, profit factor, average trade).

### 5.8 Overfit Detector
Detects likely overfitting and data snooping and produces a 0-100 risk score with stated reasons.

Inputs include: trade count, profit-factor outliers, parameter sensitivity, in-sample vs out-of-sample degradation, regime narrowness, number of trials evaluated, data quality limitations (synthetic data, modeled options, survivorship bias).

Example:

```text
Input:  Profit Factor = 3.5, Trades = 18
Output: Warning: Likely Overfit (78 / 100)
        - Low sample size
        - Excessive profitability
        - Narrow market regime
```

### 5.9 Risk Analyzer
- **Concentration:** share of returns from the top N trades (e.g. "80% of returns from 3 trades")
- **Tail risk:** worst losing streak, largest losses, historical stress periods
- **Regime analysis:** bull, bear, sideways CAGR
- **Robustness:** performance by decade, volatility regime, and sector where applicable

### 5.10 Improvement Module
Suggests improvements tied to specific weak metrics.

```text
Input:  Sharpe = 0.3, Max Drawdown = 42%
Output: Add ATR filter, volume filter, trend filter,
        volatility regime filter, market breadth confirmation
```

Advanced version: generate strategy variants and run them through the same pipeline. Every variant is logged in the trials ledger (section 6) and counts toward the overfit assessment.

### 5.11 Report Generator
Produces a professional research report.

```text
Executive Summary
Strategy Description
Trading Rules
Data Sources
Performance Metrics (with confidence intervals)
Benchmark Comparison
Equity Curve
Drawdown Analysis
Risk Analysis
Walk-Forward Results
Out-of-Sample Results
Monte Carlo Results
Bootstrap Results
Overfitting Assessment
Suggested Improvements
Final Recommendation
Limitations
```

Export formats: Markdown, HTML, PDF. Every report includes the notice "Research output only. Not investment advice."

---

## 6. Statistical Integrity (data snooping controls)

This is the core differentiator and is required behavior, not a nice-to-have.

1. **Trials ledger.** Every strategy variant, parameter combination, and improvement variant evaluated is recorded. The total trial count feeds the overfit score and appears in the report.
2. **Protected OOS.** The final OOS segment is evaluated once per strategy lineage. Any variant whose selection touched OOS is flagged `OOS CONTAMINATED`.
3. **Multiple-testing adjustment.** When a result is the best of N trials, the report shows an adjustment (deflated Sharpe approximation or a Bonferroni-adjusted p-value) and states that the unadjusted figure is optimistic.
4. **Confidence intervals** accompany headline metrics.
5. **Minimum evidence rule.** Below a documented minimum trade count, the report says "insufficient evidence" instead of issuing a grade.

---

## 7. Data

- A `DataProvider` interface with local caching. Primary: a free provider reachable from the environment (e.g. yfinance for `^NSEI` and `.NS` tickers, adjusted prices).
- **Fallback:** if the network is unavailable, a deterministic synthetic generator (seeded, regime-switching, volatility clustering, fat tails). Reports built on it show a banner: `SYNTHETIC DATA - results are not evidence of real-market performance.`
- Tests never touch the network. A small deterministic sample dataset is committed.
- Reports state provider, tickers, date range, and adjustment method.
- **Survivorship bias:** multi-stock NSE analysis built from today's index constituents is biased. Reports state this and the overfit/risk assessment treats it as a limitation.
- **Options:** without historical option chains, prices come from a documented Black-Scholes model with an assumed volatility proxy (e.g. realized vol), explicit strike and expiry rules, and costs. Reports label this `MODELED OPTION PRICES - not historical quotes`, and options results carry lower confidence.

---

## 8. Technology Stack

Choose the simplest option that works. Defaults:

| Layer | Default | Notes |
|---|---|---|
| Language | Python 3.11+ | |
| Backtest engine | In-house vectorized engine | vectorbt or Backtrader only if install succeeds, tests pass, and complexity decreases |
| API | FastAPI | |
| Orchestration | Plain Python pipeline | LangGraph optional, only if it reduces code |
| Storage | SQLite | PostgreSQL later |
| Charts | Plotly | Equity curve, drawdown, trade distribution, rolling Sharpe, Monte Carlo outcomes |
| UI | Single-page HTML served by FastAPI | Next.js + Tailwind only if the toolchain works without friction |
| Tooling | pytest, coverage, ruff, mypy, pre-commit, GitHub Actions | |

---

## 9. MVP (30-Day Version)

Indicators: EMA, RSI, ATR, Volume.

```text
Idea -> Rules -> DSL -> Validation -> Code -> Backtest -> Benchmarks
     -> Walk-forward / OOS -> Monte Carlo / Bootstrap
     -> Overfit detection -> Risk analysis -> Report
```

### Deliverables
- One-command demo (`python demo.py`, under 2 minutes, works offline)
- Working API and minimal web UI
- Quant research report (MD, HTML, PDF)
- Strategy validation and overfit detection
- Benchmark comparison
- Interactive charts
- Evidence pack for judging

### Cut order if work runs long
1. Next.js UI in favor of server-rendered HTML
2. PDF styling polish
3. LLM-backed parser
4. Variant generation in the improvement module
5. Options strategies beyond a simple modeled long put/call

Never cut: validation, benchmarking, overfit detection, correctness tests, demo mode.

---

## 10. Why This Can Win

Most projects stop at:

```text
Strategy -> Backtest
```

This project covers the full lifecycle:

```text
Idea -> DSL -> Validation -> Code -> Backtest -> Benchmarks
     -> Walk-forward -> OOS -> Monte Carlo -> Bootstrap
     -> Overfit detection -> Risk analysis -> Improvements -> Report
```

It is aligned to the judging criteria:

- Lifecycle coverage and depth
- Codex capability use and fit
- Model reasoning discipline
- Engineering craft
- Originality

The differentiator is not generating trading signals. It is helping traders determine whether a strategy is statistically valid, robust, and likely to survive deployment, and being honest when the evidence is not enough to say.
