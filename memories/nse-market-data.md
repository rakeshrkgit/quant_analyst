---
type: Engineering Memory
title: NSE data for the Research Desk
---
# NSE data for the Research Desk

The documented NSE Bhavcopy MCP endpoint returned exact-date exchange breadth for 2026-11-27. The tool can return a neighboring date for a market holiday. Always validate the returned date before storing it as the requested session.

Keep exchange-wide counts, the ten-stock watchlist and imported point-in-time NIFTY 100 breadth separate. Record the collection timestamp independently of the market date so fetching a historical session today cannot affect an older replay.

For exchange advance share, divide advances by all reported stocks, including unchanged stocks. A chart point uses the latest visible revision for its session. The tracked-universe chart uses the actual universe name from the brief.
