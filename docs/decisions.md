---
type: Decision Log
title: NSE dashboards
---
# NSE dashboard decisions

- Reuse the existing FastAPI service, accessible HTML shell and tested NSE Streamable HTTP transport. The dashboard adds an async boundary, SQLite caching, and Plotly charts. This keeps the existing server and dependency set.
- Bhavcopy bulk quotes represent completed sessions. Label them accordingly. Index movers are index changes. The discovered contract supplies no constituent contribution to NIFTY points, so show index movers with their actual scope.
- Use the India weekday regular session schedule as an estimate and label it explicitly. Feed health timestamps remain separate from exchange session status.
- Historical OHLCV and derived charts use the NSE series as published. The stock comparison displays the provider's relative outperformance separately from the daily regression intercept on aligned raw closing returns. The intercept assumes a zero risk-free rate.

## Acceptance

- When an NSE tool fails, the dashboard shall show the reason on its widget and allow retry while other widgets continue to load.
- When a watchlist exceeds 50 unique symbols, the dashboard shall reject the addition before requesting quotes.
- When a selected range exceeds the provider's stock-history window, the dashboard shall follow older cursors and return chronological, unique sessions.

## Daily indicators

- Use the existing pandas and NumPy dependencies. Legacy EMA, SMA, RSI, ATR and Donchian keep their original values. The new sequential formulas use explicit recurrence where required.
- The visible Ichimoku cloud and current Chikou are causal. Retrospective chart-aligned Chikou exposes future closes and is excluded.
- Configure the primary period where one exists. Fixed secondary parameters and displacement conventions are stated in the formula notes.
