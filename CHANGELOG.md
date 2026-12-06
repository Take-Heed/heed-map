# Changelog

## 0.1.0 (2026-12-06)

First release.

- Reads Claude Code session logs, Codex sessions, Cursor agent transcripts, Heed plugin audit
  logs, and Claude Code OpenTelemetry events (`heed-map listen` is a built-in OTLP/http-json receiver).
- One self-contained HTML Line Map: written summary, overview by kind of work, stations with zoom,
  time filter, and a departures board of runs.
- The red lamp marks calls that need a person: high-risk with no rule, blocked or turned down, unchecked.
- MCP tools are grouped by verb, so non-coding agents read sensibly (`Stripe: move money`).
- `--redact` hides prompts, commands, paths and project names; `--since` limits the range.
