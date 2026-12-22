"""Claude Code's OpenTelemetry events (OTLP logs over http/json).

`heed-map listen` runs a small local receiver that appends each export to
~/.heed/otel/YYYY-MM-DD.jsonl. Point Claude Code at it:

    export CLAUDE_CODE_ENABLE_TELEMETRY=1
    export OTEL_LOGS_EXPORTER=otlp
    export OTEL_EXPORTER_OTLP_LOGS_PROTOCOL=http/json
    export OTEL_EXPORTER_OTLP_LOGS_ENDPOINT=http://127.0.0.1:4318/v1/logs
    export OTEL_LOG_TOOL_DETAILS=1      # commands, file paths and MCP names (otherwise tool names only)
    export OTEL_LOG_USER_PROMPTS=1      # optional: prompt text (otherwise "prompt not logged")

Train = everything sharing one `prompt.id`. Stops = `tool_result` events, plus `tool_decision`
events that rejected a call (those never produce a tool_result). Cost is the `cost_usd`
Claude Code reports on each `api_request`, so it is the real figure, not an estimate;
each request's cost is split across the tool calls that share its `request_id`.
Sub-agent events (`agent_id` set) become branch trains.
"""
from __future__ import annotations
import os

import json
import threading
from collections import defaultdict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..classify import make_stop
from ..util import iso, project_of, read_jsonl, scrub

NAME = "Claude Code (OpenTelemetry)"
DEFAULT = Path("~/.heed/otel").expanduser()


def detect(root: Path = DEFAULT) -> list:
    if root.is_dir() and any(root.glob("*.jsonl")):
        return [root]
    # Windows fallbacks
    if os.name == "nt":
        for candidate in [
            Path(os.environ.get("APPDATA", "~")).expanduser() / "Heed" / "otel",
            Path(os.environ.get("LOCALAPPDATA", "~")).expanduser() / "Heed" / "otel",
        ]:
            if candidate.is_dir() and any(candidate.glob("*.jsonl")):
                return [candidate]
    return []


# --- OTLP JSON -> flat events ---------------------------------------------------------
def value(v: dict):
    if not isinstance(v, dict):
        return v
    for k in ("stringValue", "boolValue", "doubleValue"):
        if k in v:
            return v[k]
    if "intValue" in v:
        return int(v["intValue"])
    if "arrayValue" in v:
        return [value(x) for x in v["arrayValue"].get("values", [])]
    if "kvlistValue" in v:
        return {kv["key"]: value(kv.get("value")) for kv in v["kvlistValue"].get("values", [])}
    return None


def attrs(lst) -> dict:
    return {a.get("key"): value(a.get("value")) for a in (lst or []) if isinstance(a, dict)}


def events_of(payload: dict) -> list:
    out = []
    for rl in payload.get("resourceLogs") or []:
        res = attrs((rl.get("resource") or {}).get("attributes"))
        for sl in rl.get("scopeLogs") or []:
            for rec in sl.get("logRecords") or []:
                a = {**res, **attrs(rec.get("attributes"))}
                body = value(rec.get("body") or {})
                name = str(a.get("event.name") or body or "")
                name = name.split(".", 1)[1] if name.startswith("claude_code.") else name
                t = a.get("event.timestamp") or iso(rec.get("timeUnixNano") or rec.get("observedTimeUnixNano"))
                out.append({"name": name, "t": t, **a})
    return out


def as_json(x) -> dict:
    if isinstance(x, dict):
        return x
    try:
        v = json.loads(x) if x else {}
        return v if isinstance(v, dict) else {}
    except (TypeError, ValueError):
        return {}


def tool_call(e: dict) -> tuple:
    """(tool name, input) in Claude Code terms from a tool_result / tool_decision event."""
    name = str(e.get("tool_name") or "unknown")
    params, inp = as_json(e.get("tool_parameters")), as_json(e.get("tool_input"))
    merged = {**inp}
    if params.get("full_command") or params.get("bash_command"):
        merged["command"] = params.get("full_command") or params.get("bash_command")
    if params.get("mcp_server_name") and not name.startswith("mcp__"):
        name = f"mcp__{params['mcp_server_name']}__{params.get('mcp_tool_name') or name}"
    for k in ("skill_name", "subagent_type"):
        if params.get(k):
            merged.setdefault(k.split("_")[0] if k == "skill_name" else k, params[k])
    return name, merged


def load(roots: list, since: float = 0) -> dict:
    events = []
    for root in roots:
        files = [Path(root)] if Path(root).is_file() else sorted(Path(root).glob("*.jsonl"))
        for f in files:
            if f.stat().st_mtime < since:
                continue
            for payload in read_jsonl(f):
                events += events_of(payload)
    events = [e for e in events if e.get("t")]
    events.sort(key=lambda e: (e["t"], e.get("event.sequence") or 0))
    by_prompt = defaultdict(list)
    for e in events:
        pid = e.get("prompt.id") or f"{e.get('session.id', '-')}"
        by_prompt[pid].append(e)

    trains = []
    for pid, evs in by_prompt.items():
        req_cost = defaultdict(float)
        for e in evs:
            if e["name"] == "api_request":
                c = e.get("cost_usd")
                if c is None and e.get("cost_usd_micros") is not None:
                    c = e["cost_usd_micros"] / 1e6
                if c is not None:
                    req_cost[e.get("request_id")] += float(c)
        tools_per_req = defaultdict(int)
        for e in evs:
            if e["name"] == "tool_result":
                tools_per_req[e.get("request_id")] += 1
        prompt, main, subs, paths = None, [], defaultdict(list), []
        for e in evs:
            if e["name"] == "user_prompt":
                p = e.get("prompt_text") or e.get("prompt")
                prompt = p if p and p != "<REDACTED>" else f"(prompt not logged, {e.get('prompt_length', '?')} characters)"
                continue
            if e["name"] == "tool_result":
                ok = str(e.get("success")).lower() == "true"
                status = "ok" if ok else "error"
                msg = "" if ok else str(e.get("error") or e.get("error_type") or "error")
            elif e["name"] == "tool_decision" and str(e.get("decision")).lower() == "reject":
                src = str(e.get("source") or "")
                status = "denied" if src.startswith("user") else "blocked"
                msg = f"rejected ({src or 'policy'})" + (f": {e['classifier_category']}" if e.get("classifier_category") else "")
            else:
                continue
            name, inp = tool_call(e)
            rid = e.get("request_id")
            cost = req_cost[rid] / tools_per_req[rid] if e["name"] == "tool_result" and rid in req_cost else None
            stop = make_stop(name, inp, status, msg, round(cost, 6) if cost is not None else None)
            stop["_t"] = e["t"]
            for k in ("file_path", "path", "notebook_path"):
                if inp.get(k):
                    paths.append(inp[k])
            (subs[e["agent_id"]] if e.get("agent_id") else main).append(stop)
        if not main and not subs:
            continue
        tool_reqs = set(tools_per_req)
        reply = sum(c for r, c in req_cost.items() if r not in tool_reqs)
        branches, starts = [], [k for k, s in enumerate(main) if s["s"] == "start-a-sub-agent"]
        for j, (aid, bst) in enumerate(sorted(subs.items(), key=lambda kv: kv[1][0]["_t"])):
            branches.append({"at": starts[j] if j < len(starts) else max(0, len(main) - 1), "stops": bst})
        for s in main + [x for b in branches for x in b["stops"]]:
            s.pop("_t", None)
        first = evs[0]
        votes = defaultdict(int)
        for p in paths:
            pj = project_of(p)
            if pj:
                votes[pj] += 1
        project = max(votes, key=votes.get) if votes else (first.get("vcs.repository.name") or first.get("service.name") or "unknown project")
        trains.append({"id": f"ot-{str(pid)[:8]}", "source": NAME, "project": project, "when": first["t"],
                       "prompt": scrub(prompt or "(no prompt event)", 140), "cost": round(sum(req_cost.values()), 5) if req_cost else None,
                       "replyCost": round(reply, 5), "stops": main, "branches": branches})
    trains.sort(key=lambda t: t["when"])
    return {"source": NAME, "hasCost": True, "costKind": "reported", "trains": trains}


# --- the local receiver ----------------------------------------------------------------
MAX_BODY = 32 * 1024 * 1024  # one OTLP export; larger requests get 413


class BadRequest(Exception):
    def __init__(self, status: int, text: str):
        super().__init__(text)
        self.status, self.text = status, text


def read_body(rfile, headers) -> bytes:
    """The request body, whether sent with Content-Length or chunked, and gunzipped if it is gzip."""
    if "chunked" in (headers.get("Transfer-Encoding") or "").lower():
        parts, size = [], 0
        while True:
            line = rfile.readline(1024).strip().split(b";")[0]
            try:
                n = int(line, 16)
            except ValueError:
                raise BadRequest(400, "heed-map: malformed chunked body")
            if n == 0:
                rfile.readline(1024)
                break
            size += n
            if size > MAX_BODY:
                raise BadRequest(413, f"heed-map: request over {MAX_BODY // (1024 * 1024)} MB")
            parts.append(rfile.read(n))
            rfile.readline(1024)
        body = b"".join(parts)
    else:
        try:
            n = int(headers.get("Content-Length") or 0)
        except ValueError:
            raise BadRequest(400, "heed-map: bad Content-Length")
        if n > MAX_BODY:
            raise BadRequest(413, f"heed-map: request over {MAX_BODY // (1024 * 1024)} MB")
        body = rfile.read(n) if n > 0 else b""
    enc = (headers.get("Content-Encoding") or "").lower()
    if enc == "gzip":
        import gzip
        try:
            body = gzip.decompress(body)
        except OSError:
            raise BadRequest(400, "heed-map: Content-Encoding says gzip, but the body isn't gzip")
        if len(body) > MAX_BODY:
            raise BadRequest(413, f"heed-map: request over {MAX_BODY // (1024 * 1024)} MB once unzipped")
    elif enc and enc != "identity":
        raise BadRequest(415, f"heed-map: can't read Content-Encoding {enc}; send gzip or nothing")
    return body


def serve(host: str = "127.0.0.1", port: int = 4318, out: Path = DEFAULT, quiet: bool = False):
    out.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    counts = {"logs": 0}

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status: int, body: bytes, ctype: str = "text/plain; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            if status >= 400:
                self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            try:
                is_logs = self.path.rstrip("/").endswith("/v1/logs")
                if is_logs and "json" not in self.headers.get("Content-Type", ""):
                    raise BadRequest(415, "heed-map listens for OTLP http/json: set OTEL_EXPORTER_OTLP_LOGS_PROTOCOL=http/json")
                body = read_body(self.rfile, self.headers)
                if is_logs:
                    try:
                        payload = json.loads(body or b"{}")
                    except ValueError:
                        raise BadRequest(400, "heed-map: the body is not valid JSON")
                    if not isinstance(payload, dict) or not isinstance(payload.get("resourceLogs", []), list):
                        raise BadRequest(400, 'heed-map: expected an OTLP logs export, a JSON object with "resourceLogs"')
                    n = sum(len(sl.get("logRecords") or []) for rl in payload.get("resourceLogs") or [] if isinstance(rl, dict)
                            for sl in rl.get("scopeLogs") or [] if isinstance(sl, dict))
                    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                    with lock, open(out / f"{day}.jsonl", "a", encoding="utf-8") as f:
                        f.write(json.dumps(payload, separators=(",", ":")) + "\n")
                        counts["logs"] += n
                    if not quiet:
                        print(f"  received {n} event{'s' if n != 1 else ''} ({counts['logs']} so far)", flush=True)
                # metrics and traces are accepted and dropped, so a shared endpoint doesn't error
                self.reply(200, b"{}", "application/json")
            except BadRequest as e:
                if not quiet:
                    print(f"  refused a request: {e.text}", flush=True)
                self.reply(e.status, e.text.encode())

        def log_message(self, *a):
            pass

    httpd = ThreadingHTTPServer((host, port), Handler)
    return httpd
