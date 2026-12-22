"""Heed plugin audit logs (heed_audit.jsonl): every tool call the hook saw, with a decision and a risk class.

No prompts or tokens, so a train is a burst of calls in one session (a new train after
30 idle minutes), named after the files it touched. Rows that say "fail open" are
calls the plugin could not check in time and let through: flagged as unchecked.
"""
from __future__ import annotations
import os

import json
from collections import Counter
from pathlib import Path

from ..classify import make_stop
from ..util import iso, project_of, read_jsonl, scrub, try_epoch

NAME = "Heed plugin"
GAP = 30 * 60
STATUS = {
    "allow": "ok", "approved": "ok", "grace": "ok", "shadow": "ok", "gate": "pending",
    "deny": "blocked", "block": "blocked", "denied": "denied", "blocked": "blocked",
    "hold": "pending", "require_approval": "pending", "pending": "pending",
}
CANDIDATES = ["~/.heed/logs/heed_audit.jsonl", "~/.hermes/logs/heed_audit.jsonl", "%APPDATA%/Heed/logs/heed_audit.jsonl", "%LOCALAPPDATA%/Heed/logs/heed_audit.jsonl"]


def detect() -> list:
    found = [p for p in (Path(c).expanduser() for c in CANDIDATES) if p.is_file()]
    if found:
        return found
    # Windows fallbacks
    if os.name == "nt":
        for candidate in [
            Path(os.environ.get("APPDATA", "~")).expanduser() / "Heed" / "logs" / "heed_audit.jsonl",
            Path(os.environ.get("LOCALAPPDATA", "~")).expanduser() / "Heed" / "logs" / "heed_audit.jsonl",
        ]:
            if candidate.is_file():
                return [candidate]
    return []


def norm(r: dict):
    tc = r.get("tool_call") or {}
    name, args = tc.get("tool_name") or "unknown", tc.get("args") or {}
    if not isinstance(args, dict):
        args = {"command": str(args)} if name in ("Shell", "Bash") else {"value": str(args)}
    if name in ("Shell", "unknown") and (args.get("command") or tc.get("command")):
        return "Bash", {"command": args.get("command") or tc.get("command")}
    if name == "unknown":
        return None  # hook test pings
    if name.startswith("browser_"):
        return "mcp__browser__" + name, args
    if name.startswith("MCP:"):
        tool = name[4:]
        return ("mcp__browser__" + tool) if tool.startswith("browser_") else ("mcp__" + tool.replace(":", "__")), args
    return name, args


def paths_of(args: dict) -> list:
    import re
    out = [str(args[k]) for k in ("file_path", "path", "target_file") if args.get(k)]
    m = re.match(r"\s*cd\s+(\S+)", str(args.get("command", "")))
    if m:
        out.append(m.group(1))
    return out


def name_train(calls: list) -> str:
    for name, args in calls:
        if name in ("Task", "Agent") and args.get("description"):
            return scrub("Sub-agent: " + str(args["description"]), 90)

    def tops(names):
        c = Counter(Path(str(a.get("file_path") or a.get("path"))).name for n, a in calls if n in names and (a.get("file_path") or a.get("path")))
        return [k for k, _ in c.most_common(3)]
    wrote, read = tops({"Write", "Edit", "MultiEdit", "StrReplace"}), tops({"Read"})
    cmds = [scrub(a.get("command", ""), 60) for n, a in calls if n == "Bash"]
    if wrote:
        return scrub("Wrote " + ", ".join(wrote), 90)
    if read:
        return scrub("Read " + ", ".join(read) + (f"; ran {cmds[0]}" if cmds else ""), 90)
    if cmds:
        return scrub("Ran " + Counter(cmds).most_common(1)[0][0], 90)
    return f"{len(calls)} tool calls"


def stop(r: dict, name: str, args: dict) -> dict:
    decision = str(r.get("decision", "")).lower()
    st = STATUS.get(decision, "unclear")
    reason = str(r.get("reason", ""))
    detail = reason.strip().lower()
    # classification.rule_id identifies a classifier pattern, not a policy.
    match = r.get("policy_match")
    matched = bool(r.get("policy_id") or match is True or (isinstance(match, dict) and
                   any(match.get(k) for k in ("policy_id", "policy_name", "mode"))))
    policy = "unknown"
    if decision == "grace":
        policy = "grace"
    elif matched:
        policy = "matched"
    elif detail == "no policy match" or match is False:
        policy = "unmatched"
    reviewer_reasons = {"human approved", "approved by reviewer"}
    if r.get("rule_id"):
        reviewer_reasons.add("approved by reviewer under rule " + str(r["rule_id"]).lower())
    if st == "ok":
        if "fail open" in detail:
            st = "unchecked"
        elif decision == "approved" or detail in reviewer_reasons:
            policy = "approved"
        elif detail == "auto-approved by policy":
            policy = "matched"
        elif decision == "shadow" or detail.startswith("shadow mode") or (isinstance(match, dict) and match.get("mode") == "shadow"):
            policy = "shadow"
        elif detail.startswith("unknown policy mode"):
            st = "unclear"

    high = (r.get("classification") or {}).get("risk_level") in ("high", "critical")
    stop = make_stop(name, args, st, reason, None, "High risk" if high else "")
    stop["policy"] = policy
    return stop


def load(paths: list, since: float = 0, where: str = "") -> dict:
    rows = []
    for p in paths:
        rows += read_jsonl(Path(p))
    for r in rows:  # the plugin writes epoch seconds; older or hand-made logs may use ISO text
        r["_ts"] = try_epoch(r.get("timestamp"))
    rows = [r for r in rows if r["_ts"] is not None and r["_ts"] >= since]
    rows.sort(key=lambda r: r["_ts"])
    seen, kept = {}, []
    for r in rows:  # Cursor logs MCP calls twice: "MCP:x" then "x"
        tc = r.get("tool_call") or {}
        name, key = tc.get("tool_name") or "", json.dumps(tc.get("args"), sort_keys=True, default=str)
        if name.startswith("MCP:"):
            seen[(name[4:], key)] = r["_ts"]
        elif (name, key) in seen and r["_ts"] - seen[(name, key)] < 10:
            continue
        kept.append(r)
    by_sess = {}
    for r in kept:
        na = norm(r)
        if na is not None:
            tc = r.get("tool_call") or {}
            by_sess.setdefault(tc.get("session_id") or tc.get("agent_id") or "-", []).append((r, na))
    trains = []

    def flush(cur):
        if not cur:
            return
        calls = [c for _, c in cur]
        votes = Counter(p for p in (project_of(x) for _, a in calls for x in paths_of(a)) if p)
        agent = ((cur[0][0].get("tool_call") or {}).get("agent_id") or "agent")
        agent = "agent" if agent == "unknown" else agent
        trains.append({"id": "", "source": f"{agent.title()} via Heed plugin" + (f" · {where}" if where else ""),
                       "project": votes.most_common(1)[0][0] if votes else "unknown project",
                       "when": iso(cur[0][0]["_ts"]), "prompt": name_train(calls), "cost": None, "replyCost": 0,
                       "stops": [stop(r, n, a) for r, (n, a) in cur], "branches": []})

    for calls in by_sess.values():
        cur, last = [], None
        for r, na in calls:
            ts = r["_ts"]
            if cur and ts - last > GAP:
                flush(cur)
                cur = []
            cur.append((r, na))
            last = ts
        flush(cur)
    trains.sort(key=lambda t: t["when"])
    for i, t in enumerate(trains):
        t["id"] = f"heed-{i + 1}"
    return {"source": NAME, "hasCost": False, "trains": trains}
