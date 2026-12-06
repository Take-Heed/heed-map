# Changelog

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
