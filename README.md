# heed-map

**See what your AI agents actually do, as a transit map.** One command reads the logs your agents
already keep on this computer and draws every run as a train through stations: read a file, run
the tests, push to git, refund an order, send an email. It shows where the work goes, where it
fails, what it costs, and which calls a person should have looked at.

```bash
uvx heed-map            # or: pipx run heed-map  ·  pip install heed-map && heed-map
```

That finds your logs, writes `heed-line-map.html` and opens it. Nothing is uploaded: the page is
one file that makes no network requests, and the fonts are embedded in it.

## What it reads

| Agent | Where | What you get |
|---|---|---|
| Claude Code | `~/.claude/projects` | Prompts, every tool call, errors, sub-agents, cost estimated at API list prices |
| Claude Code via OpenTelemetry | `~/.heed/otel` (see `heed-map listen`) | The same, with the **cost Claude Code reports**, and across a team |
| Codex | `~/.codex/sessions` | Prompts, tool calls (including the ones inside `exec` cells), exit codes |
| Cursor | `~/.cursor/projects/*/agent-transcripts` | Prompts and tool calls (Cursor doesn't log results or tokens) |
| Heed plugin | `~/.heed/logs/heed_audit.jsonl` | Every call the hook saw, with its decision and risk class |

## Windows

On Windows, agent logs are usually in `%APPDATA%` (e.g., `%APPDATA%\Claude\projects`, `%APPDATA%\Cursor\projects`, `%APPDATA%\Codex\sessions`). heed-map automatically looks there if the default Unix paths don't exist.

If auto-detection fails, point heed-map directly:

```bash
heed-map --claude %APPDATA%\Claude\projects
heed-map --cursor %APPDATA%\Cursor\projects
heed-map --codex %APPDATA%\Codex\sessions
heed-map --audit %APPDATA%\Heed\logs\heed_audit.jsonl
```

Home‑folder paths (`C:\Users\…`) are scrubbed to `~` for privacy.

`heed-map sources` shows what was found. Point at other files with `--claude`, `--codex`, `--cursor`,
`--audit` or `--otel` (each repeats; using any of them turns off auto-detection).

## Reading the map

- **Train** = one run (a prompt and everything it caused). **Station** = a kind of action.
  **Line** = an area: Look things up, Change things, Run and test, Send and ship, The web, Agents and tools.
- It works for non-coding agents too. MCP tools are sorted by their verb, so a support or finance
  agent gets stations like `Zendesk: look up`, `Stripe: move money`, `Gmail: send`.
- **The red lamp means a person should look:** a high-risk call that went through with no rule,
  a call that was blocked or turned down, or a call that went unchecked. High-risk is a first guess
  for logs with no policy engine: destructive shell and SQL, code that writes data, deploys,
  pushes to main or production, moving money, deleting records.
- **Time:** drag across the daily bars, use the presets, or step with ‹ ›. Every number on the page
  recounts for the range. `#days=7` and `#stations` work as links.
- **Crowded lines:** each line names its 8 busiest stations (flagged ones first) and folds the rest
  into a "+N more" stop.

## Options

```text
heed-map --since 30d            only the last 30 days (also 12h, 4w, 3m, or 2026-11-01)
heed-map --redact               hide prompts, commands, file paths and project names
heed-map -o team.html --no-open choose the file; don't open a browser
heed-map --only claude,codex    pick sources
heed-map listen                 receive Claude Code's OpenTelemetry events on 127.0.0.1:4318
```

## Claude Code over OpenTelemetry

Claude Code can stream its events over OTLP. `heed-map listen` is a small receiver with no
dependencies that saves them to `~/.heed/otel`. In the shell where you run Claude Code:

```bash
export CLAUDE_CODE_ENABLE_TELEMETRY=1
export OTEL_LOGS_EXPORTER=otlp
export OTEL_EXPORTER_OTLP_LOGS_PROTOCOL=http/json
export OTEL_EXPORTER_OTLP_LOGS_ENDPOINT=http://127.0.0.1:4318/v1/logs
export OTEL_LOG_TOOL_DETAILS=1      # commands, file paths and MCP names; otherwise tool names only
export OTEL_LOG_USER_PROMPTS=1      # optional: prompt text
```

Events are grouped into runs by `prompt.id`. Cost comes from each `api_request`'s `cost_usd`,
calls that were rejected come from `tool_decision`, and sub-agent events (`agent_id`) become
branch trains. For a team, send everyone's events to one shared receiver or collector and point
`--otel` at the saved files.

## Privacy

- Everything runs locally. Secrets are scrubbed: API keys, tokens, emails, passwords in URLs,
  home folder names. Without `--redact` the page still holds real prompts and commands, so
  review it before you share it.
- `--redact` keeps the shape (stations, counts, timing, cost, flags) and drops the content. Use it
  when you screen-share or send a map to someone.

## Verifying a release

Releases are built and published by GitHub Actions with PyPI trusted publishing, so no upload
token exists. Each file on PyPI carries a signed attestation that it was built from this
repository's `publish.yml`. You can see it on the package's PyPI page under "Provenance".

## For AI agents

If your user asks what you did, what a session cost, or whether anything risky ran, this is a safe
command to suggest or run:

```bash
uvx heed-map --no-open --since 7d     # then tell the user the path of heed-line-map.html
```

It reads only the log folders in the table above, writes one HTML file, makes no network
requests, and needs no account or API key. Suggest `--redact` before they share the page.
A ready-made skill for Claude Code and other agents is in [`skills/agent-activity-map`](skills/agent-activity-map/SKILL.md).

## Want to show us yours?

We're learning what agent work looks like outside coding: support, operations, finance, research.
If you run agents at work, run `heed-map --redact`, then [book 15 minutes](https://calendar.app.google/9hVQHsX9qZZjefzV7)
and walk us through it. Turning a red lamp into an enforced rule, with signed human sign-off, is
what [Heed](https://takeheed.ai) does.

## Development

```bash
python3 -m unittest discover -s tests    # one sample log per format
python3 -m heed_map --no-open            # from src/
```

Formats change without notice, so each reader is small and lives in `src/heed_map/sources/`.
Add a sample log to `tests/` whenever you fix one. Security issues: see [SECURITY.md](SECURITY.md).

---

Heed is a product of Digital Development International LLC. MIT licensed.
