---
type: Integration Contract
title: NSE MCP dashboard tools
---
# NSE MCP dashboard tools

Captured from the live NSE Bhavcopy and cash-market MCP catalogs on 2026-11-29. Timing is one observed call. Array examples are truncated to three records. Required argument names and complete schemas are in the [recorded contract](../tests/fixtures/nse_dashboard_contract.json). Provider tools may resolve holiday dates backward or report a tool error.

| Tool | Arguments | Response | Observed latency |
|---|---|---|---:|
| `get_market_breadth` | date: string (required) | date, total_stocks, advances, declines, unchanged, ad_ratio, total_volume | 320 ms |
| `get_top_movers` | date: string (required), n: integer (required), direction: string (required) | date, requested_date, direction, count, stocks | 281 ms |
| `get_top_by_volume` | date: string (required), n: integer (required), sortBy: string (required) | date, requested_date, sort_by, count, stocks | 332 ms |
| `get_market_mood` | date: string (required) | date, benchmarks, index_breadth, stock_breadth, india_vix, method | 336 ms |
| `get_index_snapshot` | date: string (required), filter: string (required) | date, requested_date, total_indices, count, indices | 348 ms |
| `get_bulk_quote` | symbols: array (required) | quotes, count | 298 ms |
| `get_52_week_high_low` | symbol: string (required) | symbol, last_close, 52w_high, 52w_high_date, 52w_low, 52w_low_date, position_in_range_pct, from_52w_high_pct, from_52w_low_pct, trading_days | 342 ms |
| `moving_average` | symbol: string (required), days: integer (required) | float | 416 ms |
| `get_volume_analysis` | symbol: string (required), days: integer (required) | symbol, days_analysed, avg_volume, max_volume, min_volume, last_volume, last_vs_avg_pct, volume_spike_days, recent_5_days | 332 ms |
| `get_stock_history` | symbol: string (required), months: integer (required), endDate: string (required) | symbol, from_date, to_date, trading_days, source, query_ms, summary, data, chunk_months, next_end_date | 367 ms |
| `get_corporate_actions` | symbol: string (required), fromDate: string (required), toDate: string (required) | symbol, from, to, count, actions | 991 ms |
| `get_stock_vs_index` | symbol: string (required), indexName: string (required), months: integer (required), date: string (required) | date, base_date, months, stock, index, outperformance_pct_points, beta, correlation, daily_observations, method | 319 ms |
| `get_index_performance` | indexName: string (required), date: string (required) | index, date, close, returns, high_low_52w, method | 352 ms |
| `get_index_movers` | date: string (required), period: string (required), n: integer (required), scope: string (required) | date, period, basis, scope, indices_ranked, indices_excluded, gainers, losers | 279 ms |
| `get_index_valuation` | indexName: string (required), months: integer (required), date: string (required) | index, date, close, pe, pb, div_yield_pct, window_from, window_to, trading_days, method | 309 ms |
| `compare_indices` | indexNames: array (required), months: integer (required), date: string (required) | date, base_date, months, indices, best_performer, worst_performer, method | 274 ms |
| `get_index_history` | indexName: string (required), months: integer (required), endDate: string (required) | index, from_date, to_date, trading_days, summary, data, chunk_months, next_end_date | 261 ms |
| `search_symbols` | query: string (required) | results, count, query | 366 ms |
| `cm_get_data_status` |  | indices, crawlIntervalMinutes, redisTtlMinutes | 392 ms |

## Limits and substitutions

- `cm_get_stock_quote` requires a string `symbol` and returns `updatedAt` and `stock`, with separate crawl and exchange quote timestamps. The recorded contract includes its live example and timing.

- Bulk quote accepts up to 50 symbols. Stock history requests span at most three months and supply a prior cursor. Index history allows up to twelve months. Index comparison accepts two to ten names.
- Index movers returns gainers and losers among indices. It does not attribute NIFTY 50 point moves to constituent stocks.
- The provider supplies cash feed health, with market hours interpreted separately.
- A live `get_stock_history` request for an unknown symbol returned `isError: false` with a JSON payload containing `error` and `hint`. Treat a payload-level error as a failure and keep it out of the cache. A clean empty response stays distinct.
