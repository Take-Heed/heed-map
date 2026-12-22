# Changelog

## 0.1.5 (2026-12-22)

- Distinguish unknown policy coverage from explicit misses, approvals, shadow checks,
  pending decisions and fail-open events.
- Open Recommended reviews to inspect related runs grouped by station, source and finding.
  Groups include sub-agent calls and follow the selected date range.
- Show how many runs have cost data and exclude missing prices from totals and averages.
- Keep wide tables and the map within scrollable panels on narrow screens.

## 0.1.4 (2026-12-09)

- **The map is written to your temp folder** by default (`heed-map/heed-line-map.html`), not the
  current folder, so a page holding real prompts can't end up committed to a repo. `-o` still works.
- **`--since` uses the usual units:** `m` is now minutes (it was months), with `s`, `h`, `d`, `w` and
  forms like `"7 days"`. A date or time with no timezone means your local time. Use `90d` for 3 months.
- **Costs:** prices checked against Anthropic's pricing page on 2026-12-09, including Claude Haiku 5.5's
  higher rate for prompts over 100,000 tokens. New `heed-map prices` shows the table and its source;
  `--prices FILE` or `~/.heed/prices.json` sets your own rates; `--no-cost` hides costs. The page says
  which prices it used.
- **Secrets:** Stripe (`sk_live_`, `rk_live_`), Google (`AIza`), GitLab (`glpat-`) and Anthropic keys,
  private-key blocks, `Bearer` tokens and passwords in any URL (`postgres://user:pass@`) are now scrubbed.
- **Sub-agents:** a sub-agent that made no tool calls no longer shifts later sub-agents' calls (and
  their red lamps) onto the wrong "Start a sub-agent" stop.
- **Risk:** SQL or `rm -rf` inside quotes (`grep "delete from"`, a commit message) is no longer flagged
  unless the quotes go to a database client or a shell. `UPDATE` and `ALTER TABLE` are flagged as
  "changes database rows or schema"; `INSERT` is no longer flagged.
- **Bad input no longer crashes:** a log line that is JSON but not an object is skipped; Heed audit
  logs may use ISO timestamps; a missing `--claude` path, an unknown `--only` name or an empty folder
  give a clear message instead of a traceback.
- **`heed-map listen`:** accepts chunked and gzip requests (chunked ones were acknowledged and then
  dropped), refuses non-OTLP bodies with a clear 400 and bodies over 32 MB with a 413, explains a port
  that's in use, and prints PowerShell commands on Windows.
- **Map page:** stations are reachable by screen readers, and "Flag this station" says flags aren't saved.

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
