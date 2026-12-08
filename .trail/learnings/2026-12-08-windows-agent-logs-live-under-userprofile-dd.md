---
title: "Windows agent logs live under %USERPROFILE%, and Windows paths need single-backslash patterns"
author: Dd
date: 2026-12-08
branch: main
cost: { minutes: 5, tokens: 79914 }
id: l-9e94745f
scope: repo
status: active
src: agent
---

## Decided
- Claude Code, Codex and Cursor keep logs under `%USERPROFILE%\.claude`, `.codex`, `.cursor` on Windows, so the `~/...` defaults in `sources/*.py` `detect()` already find them via `Path.expanduser()`. The `%APPDATA%\Claude|Cursor|Codex` fallbacks added in 0.1.2 came from an unverified vault guess; they're harmless but not where the logs are. Still unverified on a real Windows machine: confirm with a tester's `heed-map sources` output.
- `util.SECRET_PATTERNS` Windows home pattern is `(?i)\b[A-Z]:[\\/]+Users[\\/]+[^\\/\s]+`. Paths arrive after `json.loads`, so they have single backslashes; the 0.1.2 pattern used `\\\\` in a raw string, matched only JSON-escaped text, and leaked user names even with `--redact`.
- `classify_bash` maps PowerShell/cmd verbs, and `DESTRUCTIVE` flags `Remove-Item -Recurse` / `rd /s`, because Codex and Cursor on Windows run PowerShell.
## Watch out
- 0.1.2 on PyPI is broken (IndentationError in `cli.py`); CI tests run on push but the tag publish doesn't wait for them. Run `python3 -m unittest discover -s tests` before tagging.
