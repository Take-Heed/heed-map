---
title: "Windows logs live under %USERPROFILE%; 0.1.2 shipped broken because no test imported cli.py"
author: Varun
date: 2026-12-08
branch: main
cost: { minutes: 1, tokens: 1925 }
id: l-1add084d
scope: repo
status: active
replaces: l-9e94745f
src: agent
touches:
  - tests/test_sources.py
  - pyproject.toml
---

## Decided
- Claude Code, Codex and Cursor keep logs under `%USERPROFILE%\.claude`, `.codex`, `.cursor` on Windows, so the `~/...` defaults in `sources/*.py` `detect()` find them via `Path.expanduser()`. The `%APPDATA%` fallbacks from 0.1.2 came from an unverified guess. Still unverified on a real Windows machine.
- `util.SECRET_PATTERNS` Windows home pattern is `(?i)\b[A-Z]:[\\/]+Users[\\/]+[^\\/\s]+`. Paths arrive after `json.loads` with single backslashes; 0.1.2's `\\\\` pattern only matched JSON-escaped text and leaked user names even with `--redact`.
- `classify_bash` maps PowerShell/cmd verbs and `DESTRUCTIVE` flags `Remove-Item -Recurse` / `rd /s`, because Codex and Cursor on Windows run PowerShell.
- `tests/test_sources.py` `Cli` runs `python -m heed_map --version` and checks `__version__` matches `pyproject.toml`; `publish.yml` installs the built wheel and runs `heed-map --version` before uploading. Reason: the unit tests that `publish.yml` runs before building never imported `cli.py`, which is how 0.1.2 shipped with an IndentationError.
## Tried and ruled out
- Blaming the publish workflow for skipping tests: `publish.yml` already runs `python -m unittest` before `python -m build`. Coverage of `cli.py` was the gap, not the gating.
