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

Check sticky navigation after links wrap on a phone. Compare the scrolled results heading with the header bottom. On short mobile dashboard pages, compare the space between navigation and content with the configured grid gap.

Use a delayed script response to inspect forms before their handlers attach. Switch the theme after Plotly renders and check both the chart background and text colors against the active CSS theme. Use isolated fixture data for screenshot comparisons.

Run the built Compose image in Linux. A successful image build can hide an omitted import-time module. Capture service logs before CI removes the container. For Windows Application Control failures, require successful mypy evidence for the exact clean commit.

Test generated sensitivity candidates at the direction-specific boundary. A 100% long stop implies a zero price even though the distance model accepts 100%. Validate generated strategies before logging them so the trial count reflects actual evaluations.

Use concise Ruff format output in CI so a formatting regression identifies files without flooding the job log. Compare Python syntax trees for mechanical formatting commits.

Exercise stale live responses and stale cache entries separately. Both must pass the same end-date tolerance before the research pipeline uses their provenance.

Force an exception after a partial PDF write to verify both the CLI exit code and removal of the staging directory.

Assert on captured logs as well as propagated exceptions when mocking upstream failure payloads. The application log needs a failure category and request hash, not provider-controlled text.

Resolve Docker tag digests before converting a working floating tag to a patch pin. Check both the image's effective UID and the synthetic research request in the clean Linux smoke job.

Validate workflow expressions with actionlint before pushing. GitHub Actions evaluates job-level environment values before the runner context is available. Create runner-local evidence directories in a step and publish shared paths via `GITHUB_ENV`.

Distinguish the branch-enabled total from branch-only coverage. Measure the final suite from a fresh coverage data path. Test study reports with deterministic market fixtures and a fresh SQLite ledger so replay and withheld-release assertions remain independent of prior research.

Run a structural audit across the working tree, including new source modules, before staging. Preserve the order of indicator registration, route registration, and managed fill phases when splitting files. Use the existing offline regression suite to verify those contracts together.

When extracting an execution phase, keep entry, marked equity, and settlement in session order. Preserve the original relationship between a pending signal and the next open. Check the catalog stop-first fixture and the protected holdout tests before accepting a structural refactor.

Control response order with browser route interception when testing asynchronous forms. Verify failed submissions restore the control, and verify keyboard sort state on the active table header when the user changes columns.

Check every judge-facing URL anonymously, including the source ZIP and report exports. Keep the public demo usable without the hosted API. Let all CI test lanes run after a type failure so the retained coverage and test evidence still diagnose that commit.

Publish the existing development sensitivity grid and keep signal audits off the final holdout. Optional execution fields may change a serialized evaluation identity. Preserve historical keys when the new control is disabled.

Validate report access against both run metadata and artifact provenance when a restored database can reuse an earlier run ID. Seed same-close risk charts with the same opening capital mark used by the headline metrics.

Exercise optional deployment credentials with an actual browser and report download. Keep service health independent of credentials. Test overload and storage failure together so an error cannot consume a research slot indefinitely.

Test the serialized error response when request validation rejects Infinity or NaN. Validate ASCII ticker characters before uppercasing so Unicode case expansion cannot select a different listing.

Measure Python and both inline and external JavaScript by parsed function spans. Recheck source file lengths after extracting helpers. Verify the dashboard CSV and NSE Explorer JSON through actual browser download events when changing the shared download helper.

Test public health probes with malformed authorization headers. A route exemption after security dependency resolution cannot protect the probe if the parser has already rejected the header. Test provider adapters at the loader boundary as well as testing archived snapshots.

During live UAT, check provider observation dates independently of response retrieval times. Yahoo can return closes from different sessions for an index and its constituent stocks. Capture both ends of the comparison and keep lagged basket readings out of same-session alerts.

Verify hosted context on a fresh database. A live health response can coexist with an empty archive, and a localhost archive does not transfer with a code deployment. Query the hosted brief and check provider dates and actual input count after deploying the refresh worker.
