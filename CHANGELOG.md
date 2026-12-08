# Changelog

## 0.1.3 (2026-12-08)

- Fixes 0.1.2, which would not start (an IndentationError in `cli.py`). Don't use 0.1.2.
- Windows: home folder paths (`C:\Users\name`, either slash) are now scrubbed, and Windows paths get project names.
- Windows: PowerShell and cmd commands get real stations (`Get-Content` → Peek, `Select-String` → Search),
  and recursive deletes (`Remove-Item -Recurse`, `rd /s`) get the red lamp like `rm -rf`.
- README: the Windows section gives the real log folders (`%USERPROFILE%\.claude`, `.codex`, `.cursor`).
- The version that `heed-map --version` prints now matches the package version.

## 0.1.1 (2026-12-06)

- For AI agents: a README section on when and how to run heed-map, and a ready-made skill in
  `skills/agent-activity-map/SKILL.md` for Claude Code and other agents.
- The map's footer shows the command (`uvx heed-map`), so a shared map tells people how to make their own.
- PyPI: more keywords, plus Documentation (takeheed.ai/map) and "For AI agents" (takeheed.ai/llms.txt) links.

## 0.1.0 (2026-12-06)

First release.

- Reads Claude Code session logs, Codex sessions, Cursor agent transcripts, Heed plugin audit
  logs, and Claude Code OpenTelemetry events (`heed-map listen` is a built-in OTLP/http-json receiver).
- One self-contained HTML Line Map: written summary, overview by kind of work, stations with zoom,
  time filter, and a departures board of runs.
- The red lamp marks calls that need a person: high-risk with no rule, blocked or turned down, unchecked.
- MCP tools are grouped by verb, so non-coding agents read sensibly (`Stripe: move money`).
- `--redact` hides prompts, commands, paths and project names; `--since` limits the range.
