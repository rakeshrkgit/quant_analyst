---
type: Engineering Note
title: Windows prerequisite setup
---
# Windows prerequisite setup

Use `& .\.venv\Scripts\python.exe -m pip check` from the repository root. The Windows `python`, `py`, and `winget` aliases failed in the sandbox. A signed Python.org installer provided a per-user Python 3.13.17 runtime without modifying PATH. Escalated commands and sandboxed commands may resolve `LOCALAPPDATA` differently.

Keep test fixtures deterministic and offline. Treat `yfinance` installation and permission to retrieve or distribute provider data as separate checks. The Yahoo two-ticker check remains pending confirmation of permitted automated access. [Yahoo Terms of Service](https://legal.yahoo.com/in/en/yahoo/terms/otos/index.html)
