---
type: Guide
title: Risk and exit management
---
# Risk and Exit Management

On the Research tab, choose an example or complete both rule tabs. Open **Risk & Exit Management**, choose **Conservative (1R stop, 2R target)** and select **Run research**. Expand the generated report to see exit attribution, excursion and holding statistics, trade fills, and the development comparison. **Save strategy** stores one draft per browser and origin, including the rules, risk, seed, and regime filter. **Reset** clears the working draft. **Load strategy** restores the saved draft.

## Defaults and presets

| Setting | Default |
|---|---|
| Risk management | Off. The legacy path uses next-open rule orders and legacy sizing and costs. |
| Optional exits and limits | Stops, targets, trailing, breakeven, time exits, daily loss and drawdown limits, losing-streak pause, and sensitivity all off |
| Managed starting capital and sizing | INR 1,000,000, 100% equity requested, one-unit lots, gross entry exposure limited to 1× equity |
| Managed concurrency and re-entry | One open lot, zero adds, immediate re-entry |
| Managed fills | Next bar open, gap orders at the open, stop first for ambiguous intraday touches |
| Managed charges | 0.05% adverse slippage, INR 0 fixed brokerage, 0.10% of notional transaction charge per fill |
| Prior-session volume cap | Off. When enabled, each entry is limited to a percentage of the previous completed session's volume. |
| Controls when enabled | 1% stop, 2% first target, 2 ATR trail with 14 sessions and high/low basis, 1% breakeven trigger with zero offset |
| Conservative | 1% stop, 2R target, 1% of equity risk budget |
| Trend follower | 2× 14-session ATR trail using high/low, no target |
| Swing | 1.5× 14-session ATR stop, 50% at 1R and 50% at 2R, move remaining stop to entry after first fill |
| None | Rules only |

One R is the initial entry-to-stop distance. The combined charge is a model allowance for STT, exchange charges, GST and stamp duty. Charges depend on the instrument and the transaction. [NSE levies](https://www.nseindia.com/static/invest/first-time-investor-sebi-turnover-fees-stt-other-levies)

## Daily execution assumptions

- Managed runs simulate a single equity or the selected index as a research proxy. Concurrent positions are independently managed entry lots in the same scrip. An add requires a fresh entry signal and room under the order-time exposure limit.
- Brackets are resting orders after entry. Gaps fill at the open with adverse slippage. The ambiguity setting orders daily touches and cannot recover intraday chronology. Trailing and breakeven levels update at close and apply the following session.
- An open fill uses ATR and swing history through the previous close. A modeled same-close entry uses that close and has no exposure to earlier extremes on its entry day. Rule exits still fill at the next open.
- The entry-volume cap applies before lot rounding and reduces or skips entries when prior volume is low. Zero volume or missing prior history allows zero entry quantity. Set it for instruments with meaningful unit volume. The model assumes exits can execute and does not estimate market impact.
- A prior-swing stop uses the extreme of the completed lookback. If the stop or target cannot be placed on the correct side of the fill or lacks warm-up history, the entry is skipped and counted. Profit targets fill nearest first, round down to full lots, and close any rounding residual at the final target when allocations total 100%.
- Time exits use the held-session close. A daily loss breach flattens at the close and permits re-entry the next session. A maximum drawdown breach flattens at the close and disables further entries. These close transactions are modeled. The simulation omits order-book liquidity, borrowing and exchange margin rules.
- The rules-only control uses legacy sizing and costs. The managed random benchmark shuffles entry signal dates while preserving signal count, management and exit rules. Actual duration and exposure can change. The stop grid uses 80% and 120% of the configured distance, bounded by the schema. Each valid candidate is logged and evaluated on development data. An invalid candidate, such as a capped 100% long stop, is omitted from the comparison and trial count. Only the submitted strategy requests the protected holdout.
- Excursions use fully held bars and known open or fill prices on an intraday exit bar. Daily OHLC cannot tell which unfilled extremes occurred before an intraday exit. Exit win rates are per order. Average R and holding period are per completed lot.

## Reproduction

Run the repository test suite using the local Python environment. Run the optional Edge workflow with Playwright available on Python's import path and the repository root on that path.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_risk_management.py tests/test_api.py
.\.venv\Scripts\python.exe -m tests.browser_risk_management
```

Three fills use the captured adjusted NIFTY OHLC in the repository fixture, with costs set to zero for comparison.

| Session | Observed price and expected fill |
|---|---|
| 2025-09-02 | Enter at 24,653.00. Low reached 24,522.35, through the 100-point stop. Fill at 24,553.00. |
| 2025-09-04 | Prior entry at 24,616.50. The prior high of 24,737.05 stayed below the 24,816.50 target. The next open at 24,980.75 crossed it and is the fill. |
| 2025-09-05 | Enter at 24,818.85 and complete a one-session time exit at the close, 24,741.00. |
