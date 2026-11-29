---
type: Engineering Note
title: Quant research verification
---
# Quant Research Verification

Maintain the final release in the workspace database. Sending reports to a different path must leave the holdout unchanged. Compare changed variants only on development data after release.

Prepare immutable price and volatility inputs once for repeated benchmark paths. Keep all matched paths on the same accounting rules and test prepared runs against their one-off equivalents.

Retain separate evidence for statistical behavior and rendering. Engine tests independently compute expected fills and returns. Confirm the UI in a local browser and inspect rendered PDFs page by page.

When testing a strategy built from scratch, complete entry and exit independently. The compiler numbers rules within each side, so validation feedback outside a tab needs to include the side name.

For daily risk orders, check open gaps separately from intraday touches. Keep entry-time indicator inputs and next-session trailing amendments distinct. Do not resample overlapping trade windows as if they were independent.
