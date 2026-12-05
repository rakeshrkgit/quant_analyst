---
type: Guide
title: Competition commit conventions
---
# Competition Commit Conventions

Use one logical change per commit and a subject such as `[Automate] schedule offline research briefs`. Use Understand, Plan, Set Up, Build, Test, Debug, Review, Ship or Automate as applicable. Run the quality gate before each commit and add a reason for the simplest acceptable design when required by the contributor guide.

Run `python scripts/commit_index.py` to refresh the [commit index](COMMIT_INDEX.md). The script uses explicit stage tags when present and labels older path and subject classifications as inferred. Preserve published history.
