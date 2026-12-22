# heed-map

**See what your AI agents actually do, as a transit map.** One command reads the logs your agents
already keep on this computer and draws every run as a train through stations: read a file, run
the tests, push to git, refund an order, send an email. It shows where the work goes, where it
fails, what it costs, and which calls a person should have looked at.

```bash
uvx heed-map            # or: pipx run heed-map  ·  pip install heed-map && heed-map
```

That finds your logs, writes the map to your temp folder (`heed-map/heed-line-map.html`; the exact
path is printed) and opens it. It goes there, not into the folder you're in, because the page holds
your real prompts and you don't want it committed to a repo by accident. Nothing is uploaded: the
page is one file that makes no network requests, and the fonts are embedded in it.

## What it reads

| Agent | Where | What you get |
|---|---|---|
| Claude Code | `~/.claude/projects` | Prompts, every tool call, errors, sub-agents, cost estimated at API list prices |
| Claude Code via OpenTelemetry | `~/.heed/otel` (see `heed-map listen`) | The same, with the **cost Claude Code reports**, and across a team |
| Codex | `~/.codex/sessions` | Prompts, tool calls (including the ones inside `exec` cells), exit codes |
| Cursor | `~/.cursor/projects/*/agent-transcripts` | Prompts and tool calls (Cursor doesn't log results or tokens) |
| Heed plugin | `~/.heed/logs/heed_audit.jsonl` | Every call the hook saw, with its decision and risk class |

## Windows

Claude Code, Codex and Cursor keep their logs in your user folder on Windows too
(`%USERPROFILE%\.claude\projects`, `%USERPROFILE%\.codex\sessions`, `%USERPROFILE%\.cursor\projects`),
so `heed-map` finds them the same way. If you moved them (for example with `CLAUDE_CONFIG_DIR` or
`CODEX_HOME`), point at the folder:

```powershell
heed-map --claude $env:USERPROFILE\.claude\projects
```

Home folder paths (`C:\Users\…`) are scrubbed to `~`.

`heed-map sources` shows what was found. Point at other files with `--claude`, `--codex`, `--cursor`,
`--audit` or `--otel` (each repeats; using any of them turns off auto-detection).

## Reading the map

- **Train** = one run (a prompt and everything it caused). **Station** = a kind of action.
  **Line** = an area: Look things up, Change things, Run and test, Send and ship, The web, Agents and tools.
- It works for non-coding agents too. MCP tools are sorted by their verb, so a support or finance
  agent gets stations like `Zendesk: look up`, `Stripe: move money`, `Gmail: send`.
- **The red lamp means a person should look:** open **Recommended reviews** to see records grouped
  by station, source and finding. Select a run and choose **Inspect run** to see its trace.
  Unknown coverage means the log lacks policy evidence. Only an explicit miss is labeled
  “no policy match”. A policy match alone does not establish human approval.
- **Cost coverage** counts runs with cost data in the selected range. Missing costs are excluded.
  Station and area fractions count calls with attributed cost. A partially priced run can omit
  unpriced work. Sources may overlap, so totals count records across logs.
- **Risk classification.** High-risk is a first guess
  for logs with no policy engine: destructive shell and SQL, code that writes data, deploys,
  pushes to main or production, moving money, deleting records.
- **Time:** drag across the daily bars, use the presets, or step with ‹ ›. Every number on the page
  recounts for the range. `#days=7` and `#stations` work as links.
- **Crowded lines:** each line names its 8 busiest stations (flagged ones first) and folds the rest
  into a "+N more" stop.

## Options

```text
heed-map --since 7d             only the last 7 days (also 30m, 12h, 2w, "7 days", or a date: 2026-11-01)
heed-map --redact               hide prompts, commands, file paths and project names
heed-map --no-cost              hide costs (for example on a Claude subscription)
heed-map --prices my.json       use your own prices (see Costs below)
heed-map -o team.html --no-open choose the file; don't open a browser
heed-map --only claude,codex    pick sources: claude, codex, cursor, heed, otel
heed-map prices                 show the prices used, where they come from, and how to change them
heed-map listen                 receive Claude Code's OpenTelemetry events on 127.0.0.1:4318
```

`--since` units are the usual ones (as in `docker logs --since`): `s`, `m` (minutes), `h`, `d`, `w`.
A date or time with no timezone means your local time.

## Costs

- **Claude Code logs** record tokens, not money. heed-map prices them at
  [Anthropic's API list prices](https://platform.claude.com/docs/en/about-claude/pricing)
  (checked 2026-12-09; `heed-map prices` prints the table), including cache reads and writes, fast mode,
  and Claude Haiku 5.5's higher rate for prompts over 100,000 tokens. Batch, data-residency and
  negotiated discounts are not applied.
- **Over OpenTelemetry**, Claude Code reports its own cost, and heed-map uses that figure as is.
- **Codex and Cursor** logs carry no cost.

Your bill can differ. On a Claude subscription (Pro, Max, Team) you aren't billed per token, so the
figure is what the same work would cost on the API; use `--no-cost` to hide it. If you pay a
different rate, put your prices in `~/.heed/prices.json` (read automatically) or pass a file with
`--prices`. Prices are USD per million tokens; fields you leave out keep the published price, and
`"*"` prices any model that has no published price:

```json
{
  "claude-opus-5-5": {"input": 3.2, "output": 16, "cache_read": 0.16},
  "*": {"input": 1, "output": 5}
}
```

Fields: `input`, `output`, `cache_read`, `cache_write_5m`, `cache_write_1h`. The page says which
prices it used.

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
uvx heed-map --no-open --since 7d     # then tell the user the path it prints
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
