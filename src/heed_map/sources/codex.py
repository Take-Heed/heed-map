"""OpenAI Codex session logs: ~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl.

Train = one user message and the tool calls that follow it. Codex often runs tools from
a small JavaScript "exec" cell (tools.exec_command({cmd: ...}), tools.apply_patch(...)),
so each call inside the cell becomes its own stop. Tokens are logged but not priced here.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from ..classify import make_stop
from ..util import project_of, read_jsonl, scrub

NAME = "Codex"
DEFAULT = Path(os.environ.get("CODEX_HOME", "~/.codex")).expanduser() / "sessions"
SKIP = {"write_stdin", "wait", "update_running_summary"}
STR = r"""("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|`[^`]*`)"""


def detect(root: Path = DEFAULT) -> list:
    if root.is_dir() and any(root.glob("**/rollout-*.jsonl")):
        return [root]
    # Windows fallbacks
    if os.name == "nt":
        for candidate in [
            Path(os.environ.get("APPDATA", "~")).expanduser() / "Codex" / "sessions",
            Path(os.environ.get("LOCALAPPDATA", "~")).expanduser() / "Codex" / "sessions",
        ]:
            if candidate.is_dir() and any(candidate.glob("**/rollout-*.jsonl")):
                return [candidate]
    return []


def unquote(s: str) -> str:
    if s.startswith('"'):
        try:
            return json.loads(s)
        except ValueError:
            pass
    return s[1:-1]


def calls_in_cell(src: str) -> list:
    """tools.X({...}) calls inside a JavaScript exec cell -> [(name, input)]."""
    out = []
    for m in re.finditer(r"tools\.([\w.]+)\(", src):
        name = m.group(1)
        if name in SKIP or name.endswith("update_running_summary"):
            continue
        rest = src[m.end(): m.end() + 4000]
        if name == "exec_command":
            c = re.search(r"\bcmd\s*:\s*" + STR, rest)
            out.append(("exec_command", {"command": unquote(c.group(1)) if c else ""}))
        elif name == "apply_patch":
            files = re.findall(r"\*\*\* (Add|Update|Delete) File: ([^\n\\]+)", rest)
            for kind, f in files or [("Update", "")]:
                out.append(("Write" if kind == "Add" else "Delete" if kind == "Delete" else "apply_patch", {"file_path": f.strip()}))
        elif name in ("web__run", "web_search"):
            q = re.search(r"\b(q|query|url)\s*:\s*" + STR, rest)
            out.append(("web__run", {"query": unquote(q.group(2)) if q else ""}))
        else:
            p = re.search(r"\bpath\s*:\s*" + STR, rest)
            out.append((m.group(1), {"path": unquote(p.group(1))} if p else {}))
    return out


def status_of(output) -> tuple:
    text = " ".join(x.get("text", "") for x in output if isinstance(x, dict)) if isinstance(output, list) else str(output or "")
    codes = [int(c) for c in re.findall(r'"exit_code"\s*:\s*(-?\d+)', text)] + [int(c) for c in re.findall(r"(?:Exit code|exited with code):?\s*(-?\d+)", text)]
    bad = [c for c in codes if c != 0]
    if re.search(r"rejected by (the )?user|user (denied|declined)|approval (was )?denied", text, re.I):
        return "denied", text[:140]
    if bad:
        return "error", f"exit code {bad[0]}"
    return "ok", ""


def prompt_text(item: dict) -> str:
    c = item.get("content")
    if isinstance(c, list):
        return " ".join(x.get("text", "") for x in c if isinstance(x, dict))
    return str(c or item.get("text") or "")


def load(roots: list, since: float = 0) -> dict:
    trains = []
    for root in roots:
        for f in sorted(Path(root).glob("**/rollout-*.jsonl")):
            if f.stat().st_mtime < since:
                continue
            rows = read_jsonl(f)
            cwd, project, sess = "", "unknown project", f.stem[-12:]
            results = {}
            for r in rows:
                p = r.get("payload") or {}
                if p.get("type") in ("function_call_output", "custom_tool_call_output"):
                    results[p.get("call_id")] = status_of(p.get("output"))
            cur = {"prompt": None, "when": None, "calls": []}
            n = 0

            def flush():
                nonlocal n
                if cur["calls"]:
                    n += 1
                    trains.append({"id": f"cx-{sess}-{n}", "source": NAME, "project": project, "when": cur["when"],
                                   "prompt": scrub(cur["prompt"] or "(continued)", 140), "cost": None, "replyCost": 0,
                                   "stops": [make_stop(nm, inp, st, msg) for nm, inp, st, msg in cur["calls"]], "branches": []})
                cur.update(prompt=None, when=None, calls=[])

            for r in rows:
                p, typ = r.get("payload") or {}, r.get("type")
                if typ in ("turn_context", "session_meta") and p.get("cwd"):
                    cwd = p["cwd"]
                    project = project_of(cwd) or Path(cwd).name or project
                if typ == "event_msg" and p.get("type") == "item_completed" and (p.get("item") or {}).get("type") == "UserMessage":
                    flush()
                    cur["prompt"], cur["when"] = prompt_text(p["item"]).strip(), r.get("timestamp")
                elif typ == "event_msg" and p.get("type") == "user_message":
                    if not cur["prompt"]:
                        flush()
                        cur["prompt"], cur["when"] = str(p.get("message", "")).strip(), r.get("timestamp")
                elif typ == "response_item" and p.get("type") in ("function_call", "custom_tool_call"):
                    st, msg = results.get(p.get("call_id"), ("ok", ""))
                    name = p.get("name") or ""
                    if p.get("type") == "custom_tool_call" and name == "exec":
                        found = calls_in_cell(p.get("input") or "")
                    elif name in SKIP:
                        found = []
                    else:
                        try:
                            args = json.loads(p.get("arguments") or "{}")
                        except ValueError:
                            args = {"value": p.get("arguments")}
                        ns = p.get("namespace") or ""
                        full = f"{ns}__{name}" if ns.startswith("mcp__") else name
                        if name in ("shell", "local_shell") and isinstance(args.get("command"), list):
                            args = {"command": " ".join(map(str, args["command"]))}
                        found = [(full, args if isinstance(args, dict) else {"value": str(args)})]
                    for nm, inp in found:
                        cur["calls"].append((nm, inp, st, msg))
                    if found and not cur["when"]:
                        cur["when"] = r.get("timestamp")
            flush()
    trains.sort(key=lambda t: t["when"] or "")
    return {"source": NAME, "hasCost": False, "trains": [t for t in trains if t["when"]]}
