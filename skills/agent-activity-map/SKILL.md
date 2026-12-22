---
name: agent-activity-map
description: Show the user what their coding agent (Claude Code, Codex, Cursor) actually did, what it cost and which calls were risky, as a local transit map. Use when the user asks "what did you do today / this week", "how much did that session cost", "did you run anything risky / push to main / delete anything", "show me my sessions", or wants a record of agent activity to review or share.
---

# Agent activity map (heed-map)

`heed-map` reads the logs Claude Code, Codex and Cursor already keep on this computer and writes one
self-contained HTML page: every run as a train, every kind of action as a station, cost per run, and a
red lamp on calls a person should have looked at.

## Safe to run

- Read-only on `~/.claude/projects`, `~/.codex/sessions`, `~/.cursor/projects/*/agent-transcripts` and `~/.heed/`.
- Writes one file. Makes no network requests. No account, API key or dependencies (Python 3.9+).
- Scrubs secrets. Without `--redact` the page still contains real prompts and commands.

## Steps

1. Pick the window from the user's question: `--since 1d`, `7d`, `30d`, or `90m` for minutes (default is everything found).
2. Run it without opening a browser, so the user decides when to look:
   ```bash
   uvx heed-map --no-open --since 7d
   ```
   It writes the map to the system temp folder and prints the path. Don't write it into the user's
   project with `-o`: the page holds their real prompts and could get committed.
   If `uvx` is missing, use `pipx run heed-map` or `pip install heed-map && heed-map`.
   `uvx heed-map sources` lists what was found if the map looks empty.
3. Tell the user the file path and how to read it: trains are runs, stations are kinds of action,
   open Recommended reviews for grouped findings. Unknown coverage does not prove a missing rule. Red lamps are calls worth a look (high-risk with uncertain coverage, explicit misses, shadow checks or decision flags).
4. Answer their question in a sentence or two from what you know of the session, then point them to
   the map for the full picture. Don't claim exact costs: Claude Code cost is estimated at API list
   prices (not a subscription bill; `--no-cost` hides it, `--prices` sets the user's own rates), and
   Codex and Cursor logs carry no cost.
5. If they want to share it, rerun with `--redact` (it keeps stations, counts, timing, cost and flags,
   and drops prompts, commands, paths and project names).

## Don't

- Don't upload the page or paste its contents anywhere without asking.
- Don't use it for live production tracing or evals. It reads local logs after the fact.

More: https://takeheed.ai/map · Source: https://github.com/Take-Heed/heed-map
