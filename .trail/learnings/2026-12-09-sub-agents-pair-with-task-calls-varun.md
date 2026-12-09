---
title: "Sub-agents pair with Task calls by order, so call-less ones must be kept; risk rules ignore quoted text unless it is executed"
author: Varun
date: 2026-12-09
branch: audit-fixes
cost: { minutes: 1, tokens: 1474 }
id: l-9adff933
scope: repo
status: active
src: agent
---

## Decided
- `sources/claude_code.py` `load()`: sub-agent transcripts are matched to "Start a sub-agent" stops by position (`subs.pop(0)`). A sub-agent that made no tool calls must still be appended to `subs`, or every later sub-agent (and its red lamps) lands on the wrong stop. Call-less ones add their reply cost to the run but draw no branch.
- `classify.py` `risk_of()`: quoted strings are stripped before the DESTRUCTIVE / DB_CHANGE checks (`acted_on`), unless the command hands them to something that runs them (`EXECUTES_QUOTED`: psql, sqlite3, `bash -c`, eval, drush...). So `grep "delete from"` and commit messages aren't flagged, `psql -c 'DROP TABLE'` still is.
- INSERT is not flagged (routine); UPDATE ... SET and ALTER TABLE are "changes database rows or schema". The user asked for whatever gives users the most useful results.
- `--since` `m` means minutes (docker/kubectl convention), not months; the user asked for conventional syntax.
## Watch out
- Prices in `claude_code.PRICES` drift. `PRICES_CHECKED` and the README date must change together when re-checked; users override with `--prices` / `~/.heed/prices.json`.
