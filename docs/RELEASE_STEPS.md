---
type: Runbook
title: Release and hosted verification
---
# Release and Hosted Verification

## Local distribution

Run `docker compose up --build` from the repository root. Open `http://localhost:8000` and check `http://localhost:8000/healthz`. Run `python scripts/smoke_live.py --url http://localhost:8000` from a host with Python installed. The default mode is synthetic. To use live providers with permission, set `QUANT_WEB_DATA_MODE=live` before starting Compose. The named volume persists reports and holdout state.

## Hosted service

To restrict an HTTPS deployment, set `QUANT_WEB_ACCESS_PASSWORD` as a secret environment variable. Browsers and API clients use HTTP Basic with username `quant` and that password. The health probe stays public. Compose inherits the variable when it is set on the host. This is a shared deployment credential. Use gateway controls for account-level authorization or rate limits across workers.

Each app process admits two concurrent research submissions. A busy process returns HTTP 503 with a `Retry-After` header. Storage errors return HTTP 503 with a generic message. The research jobs still run within the web process.

The judge-facing [Pages demo](https://rakeshrkgit.github.io/quant_analyst/) serves the reports and walkthrough without a backend. The December 6 Render health check returned live mode. Use Compose for a reproducible synthetic app session.

In Render live mode, the server refreshes its Market Context archive at startup and every six hours while the process is running. The first brief can be partial while providers respond. The latest view retries automatically for up to one minute. A historical cutoff only includes prices and exchange breadth collected by that cutoff. Keep the archive across deployments by configuring `QUANT_RESEARCH_DB` under an existing persistent disk mount where available.

Select the submission branch in the existing Render service. Set `QUANT_WEB_DATA_MODE=synthetic` and `PYTHON_VERSION=3.13.17`, the build command `pip install -r requirements.txt`, the start command from [render.yaml](../render.yaml) and the health path `/healthz`. Deploy, then run `python scripts/smoke_live.py`. An unreachable deployment returns exit code 2 after retries, while a reachable service with an incorrect contract returns 1.

## Release publication

**BLOCKED-HUMAN.** After the submission gate passes, push the verified branch, then tag the verified commit and publish its notes.

```bash
git push origin codex/main-build
git tag -a v1.0.0 -m "Quant Analyst 1.0.0"
git push origin v1.0.0
gh release create v1.0.0 --verify-tag --title "Quant Analyst 1.0.0" --notes-file RELEASE_NOTES_v1.0.0.md
```

Confirm Actions and Pages are enabled for the repository. Under Settings → Pages choose GitHub Actions as the source. Dispatch Pages and both scheduled workflows once for a manual acceptance record. Recurring schedules require the workflows on the default branch. In Actions, open the Linux quality job for the exact release commit and retain the mypy result.

On a Docker host, run the Compose and local smoke commands above. In Actions, verify the clean-clone job produced all three report formats in its fresh Linux virtual environment. Run `python scripts/submission_check.py`. If the pinned Windows mypy runtime fails to start, the gate checks the clean commit's exact public CI result. Use `--ci-proof` to go directly to that check.
