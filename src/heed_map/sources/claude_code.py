"""Claude Code session logs: ~/.claude/projects/<project>/<session>.jsonl (+ <session>/subagents/*.jsonl).

Train = one prompt, from the person's message through every tool call to the reply.
Cost = API list price of each model response's tokens, split across the tool calls it made.
Claude Code deletes these logs after 30 days unless `cleanupPeriodDays` is raised.
"""
from __future__ import annotations

import os
from collections import defaultdict
from pathlib import Path

from ..classify import make_stop
from ..util import project_of, read_jsonl, scrub

NAME = "Claude Code"
DEFAULT = Path(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")).expanduser() / "projects"

# Anthropic API list prices, USD per million tokens: (input, output, cache read).
# Cache writes cost 1.25x input (5-minute cache) or 2x input (1-hour cache); fast mode costs 2x.
# Checked against PRICE_SOURCE on PRICES_CHECKED. Override with --prices or ~/.heed/prices.json.
PRICE_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"
PRICES_CHECKED = "2026-12-09"
PRICES = {
    "claude-fable-5-2": (8, 40, 0.20), "claude-mythos-5-2": (8, 40, 0.20),
    "claude-fable-5-1": (10, 50, 0.25), "claude-mythos-5-1": (10, 50, 0.25),
    "claude-fable-5": (10, 50, 1.00), "claude-mythos-5": (10, 50, 1.00),
    "claude-opus-5-5": (4, 20, 0.20), "claude-opus-5": (5, 25, 0.50),
    "claude-opus-4-8": (5, 25, 0.50), "claude-opus-4-7": (5, 25, 0.50), "claude-opus-4-6": (5, 25, 0.50),
    "claude-opus-4-5": (5, 25, 0.50), "claude-opus-4-1": (15, 75, 1.50), "claude-opus-4": (15, 75, 1.50),
    "claude-sonnet-5-5": (2, 10, 0.10), "claude-sonnet-5": (2, 10, 0.20), "claude-sonnet-4-6": (3, 15, 0.30),
    "claude-sonnet-4-5": (3, 15, 0.30), "claude-sonnet-4": (3, 15, 0.30),
    "claude-haiku-5-5": (0.10, 0.50, 0.01), "claude-haiku-4-5": (1, 5, 0.10),
}
# Prompts over this many tokens (input + cache reads + cache writes) pay the second set of prices.
LONG_PROMPT = {"claude-haiku-5-5": (100_000, (0.50, 2.50, 0.05))}
PRICE_FIELDS = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")
_custom: dict | None = None  # model prefix -> {field: USD per million tokens}, from the user's prices file

DENY_MARKERS = ("doesn't want to proceed", "user rejected", "was rejected", "permission to use", "denied")


def load_prices(path) -> dict:
    """Read a prices file: {"claude-opus-5-5": {"input": 4, "output": 20, "cache_read": 0.2}, "*": {...}}.
    Fields are USD per million tokens; any left out keep the published price. "*" prices models not listed."""
    import json
    path = Path(path).expanduser()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as e:
        raise SystemExit(f"--prices: can't read {path} ({e.strerror})")
    except ValueError as e:
        raise SystemExit(f"--prices: {path} is not valid JSON ({e})")
    if not isinstance(data, dict):
        raise SystemExit(f"--prices: {path} should hold an object of model names, like {{\"claude-opus-5-5\": {{\"input\": 4, \"output\": 20}}}}")
    out = {}
    for model, fields in data.items():
        if model.startswith("_"):  # room for notes, e.g. "_source"
            continue
        if not isinstance(fields, dict):
            raise SystemExit(f"--prices: {model} should be an object of prices, like {{\"input\": 4, \"output\": 20}}")
        for k, v in fields.items():
            if k not in PRICE_FIELDS:
                raise SystemExit(f"--prices: {model}.{k} is not a price field; use {', '.join(PRICE_FIELDS)}")
            if not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0:
                raise SystemExit(f"--prices: {model}.{k} should be a number of USD per million tokens (got {v!r})")
        if model not in PRICES and model != "*" and not {"input", "output"} <= set(fields):
            raise SystemExit(f"--prices: {model} has no published price, so give at least input and output")
        out[model] = fields
    return out


def set_prices(custom: dict | None):
    global _custom
    _custom = custom or None


def _match(model: str, table) -> str | None:
    return next((k for k in sorted(table, key=len, reverse=True) if k != "*" and model.startswith(k)), None)


def price_for(model: str, prompt_tokens: int = 0):
    """(input, output, cache read, 5-minute cache write, 1-hour cache write), USD per million tokens; None if unknown."""
    if not model:
        return None
    custom = _custom or {}
    ckey, key = _match(model, custom), _match(model, PRICES)
    if key is None and ckey is None and "*" not in custom:
        return None
    if key is not None:
        i, o, r = PRICES[key]
        if key in LONG_PROMPT and prompt_tokens > LONG_PROMPT[key][0]:
            i, o, r = LONG_PROMPT[key][1]
        base = {"input": i, "output": o, "cache_read": r}
    else:
        base = {}
    over = custom.get(ckey) if ckey is not None else (custom.get("*") if key is None else None)
    p = {**base, **(over or {})}
    i = p.get("input", 0)
    return (i, p.get("output", 0), p.get("cache_read", i * 0.1), p.get("cache_write_5m", i * 1.25), p.get("cache_write_1h", i * 2))


def message_cost(model: str, u: dict):
    cc = u.get("cache_creation") or {}
    w5 = (cc.get("ephemeral_5m_input_tokens", 0) if cc else (u.get("cache_creation_input_tokens", 0) or 0)) or 0
    w1 = cc.get("ephemeral_1h_input_tokens", 0) or 0
    inp, read, out = u.get("input_tokens") or 0, u.get("cache_read_input_tokens") or 0, u.get("output_tokens") or 0
    p = price_for(model, inp + read + w5 + w1)
    if p is None:
        return None
    i, o, r, pw5, pw1 = p
    usd = (inp * i + w5 * pw5 + w1 * pw1 + read * r + out * o) / 1e6
    return usd * (2 if u.get("speed") == "fast" else 1)


def result_text(block: dict) -> str:
    c = block.get("content")
    if isinstance(c, list):
        return " ".join(x.get("text", "") for x in c if isinstance(x, dict))
    return str(c or "")


def is_prompt(entry: dict):
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isCompactSummary"):
        return None
    c = (entry.get("message") or {}).get("content")
    if isinstance(c, str):
        text = c
    elif isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            return None
        text = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    else:
        return None
    t = text.strip()
    if not t or t.startswith(("<command-", "<local-command", "<system-reminder", "[Request interrupted", "Caveat:", "<task-notification")):
        return None
    return t


def calls_and_results(rows: list):
    results = {}
    for e in rows:
        c = (e.get("message") or {}).get("content") if isinstance(e.get("message"), dict) else None
        if e.get("type") == "user" and isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    text = result_text(b)
                    low = text.lower()
                    if b.get("is_error") and "classifier" in low:
                        status = "blocked"
                    elif b.get("is_error") and any(m in low for m in DENY_MARKERS):
                        status = "denied"
                    elif b.get("is_error"):
                        status = "error"
                    else:
                        status = "ok"
                    results[b.get("tool_use_id", "")] = (status, text.splitlines()[0] if text else "")
    msg_cost, msg_tools, unpriced = {}, defaultdict(list), set()
    for e in rows:
        if e.get("type") != "assistant":
            continue
        m = e.get("message") or {}
        mid = m.get("id") or e.get("uuid")
        if mid not in msg_cost and m.get("usage"):
            cost = message_cost(m.get("model", ""), m["usage"])
            msg_cost[mid] = cost
            if cost is None and m.get("model") not in (None, "<synthetic>"):
                unpriced.add(m.get("model"))
        for b in m.get("content") or []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                msg_tools[mid].append(b.get("id", ""))
    tool_cost = {tid: msg_cost[mid] / len(tids) if msg_cost.get(mid) is not None else None for mid, tids in msg_tools.items() for tid in tids}
    events, seen = [], set()
    for e in rows:
        ts = e.get("timestamp", "")
        p = is_prompt(e)
        if p is not None:
            events.append(("prompt", p, ts))
            continue
        if e.get("type") != "assistant":
            continue
        m = e.get("message") or {}
        mid = m.get("id") or e.get("uuid")
        if mid not in seen:
            seen.add(mid)
            if mid in msg_cost and not msg_tools.get(mid):
                events.append(("reply", msg_cost[mid], ts))
        for b in m.get("content") or []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                events.append(("call", b.get("id", ""), b.get("name", ""), b.get("input") or {}, ts))
    return events, results, tool_cost, unpriced


def make_stops(evs, results, tool_cost):
    out = []
    for (_, cid, name, inp, _ts) in evs:
        status, msg = results.get(cid, ("ok", ""))
        out.append(make_stop(name, inp, status, msg, round(tool_cost[cid], 5) if tool_cost.get(cid) is not None else None))
    return out


def project_name(rows: list, folder: Path) -> str:
    for e in rows:
        if e.get("cwd"):
            return project_of(e["cwd"]) or Path(e["cwd"]).name or folder.name
    return folder.name.lstrip("-").split("-")[-1] or folder.name


def detect(root: Path = DEFAULT) -> list:
    if root.is_dir() and any(root.glob("*/*.jsonl")):
        return [root]
    # Windows fallbacks
    if os.name == "nt":
        for candidate in [
            Path(os.environ.get("APPDATA", "~")).expanduser() / "Claude" / "projects",
            Path(os.environ.get("LOCALAPPDATA", "~")).expanduser() / "Claude" / "projects",
        ]:
            if candidate.is_dir() and any(candidate.glob("*/*.jsonl")):
                return [candidate]
    return []


def load(roots: list, since: float = 0) -> dict:
    trains, unpriced_models = [], set()
    for root in roots:
        for project in sorted(p for p in Path(root).iterdir() if p.is_dir()):
            for sess in sorted(project.glob("*.jsonl")):
                if sess.stat().st_mtime < since:
                    continue
                rows = read_jsonl(sess)
                proj = project_name(rows, project)
                events, results, tool_cost, unpriced = calls_and_results(rows)
                unpriced_models |= unpriced
                subs = []
                for sub in sorted((project / sess.stem / "subagents").glob("*.jsonl")):
                    srows = read_jsonl(sub)
                    sev, sres, scost, sun = calls_and_results(srows)
                    unpriced_models |= sun
                    scalls = [e for e in sev if e[0] == "call"]
                    start = scalls[0][4] if scalls else next((r.get("timestamp") for r in srows if r.get("timestamp")), "")
                    # Keep sub-agents that made no tool calls too: they still answer one "Start a sub-agent"
                    # call each, and dropping them shifted every later sub-agent onto the wrong call.
                    subs.append({"start": start or "", "evs": scalls, "res": sres, "cost": scost,
                                 "extra": sum(e[1] or 0 for e in sev if e[0] == "reply")})
                subs.sort(key=lambda s: s["start"])
                state = {"turn": [], "prompt": None, "reply": 0.0, "idx": 0}

                def flush():
                    turn = state["turn"]
                    if turn:
                        state["idx"] += 1
                        stops = make_stops(turn, results, tool_cost)
                        branches, quiet_subs = [], 0.0
                        for k, stop in enumerate(stops):
                            if stop["s"] == "start-a-sub-agent" and subs:
                                sub = subs.pop(0)
                                if not sub["evs"]:  # answered without tool calls: no branch to draw, but it still cost something
                                    quiet_subs += sub["extra"]
                                    continue
                                bstops = make_stops(sub["evs"], sub["res"], sub["cost"])
                                branches.append({"at": k, "stops": bstops, "cost": round(sum(x["c"] or 0 for x in bstops) + sub["extra"], 5)})
                        cost = sum(x["c"] or 0 for x in stops) + state["reply"] + quiet_subs + sum(b["cost"] for b in branches)
                        trains.append({"id": f"cc-{sess.stem[:6]}-{state['idx']}", "source": NAME, "project": proj,
                                       "when": turn[0][4], "prompt": scrub(state["prompt"] or "(continued)", 140),
                                       "cost": round(cost, 4) if cost or any(x["c"] is not None for x in stops) else None, "replyCost": round(state["reply"], 5), "stops": stops, "branches": branches})
                    state.update(turn=[], prompt=None, reply=0.0)

                for ev in events:
                    if ev[0] == "prompt":
                        flush()
                        state["prompt"] = ev[1]
                    elif ev[0] == "reply":
                        state["reply"] += ev[1] or 0
                    else:
                        state["turn"].append(ev)
                flush()
    return {"source": NAME, "hasCost": True, "costKind": "estimate", "unpricedModels": sorted(m for m in unpriced_models if m), "trains": trains}
