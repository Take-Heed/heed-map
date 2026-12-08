"""heed-map: draw your AI agents' work as a transit map, from logs already on this computer.

    heed-map                      find logs, build the map, open it
    heed-map --since 30d          only the last 30 days
    heed-map --redact             hide prompts, commands, paths and project names (for screen-sharing)
    heed-map sources              show which logs were found
    heed-map listen               receive Claude Code's OpenTelemetry events on 127.0.0.1:4318
"""
from __future__ import annotations

import argparse
import re
import sys
import time
import webbrowser
from pathlib import Path
import os

from . import __version__
from .report import build
from .util import epoch
from .sources import claude_code, codex, cursor, heed_audit, otel

SOURCES = {  # name -> (module, how it finds logs)
    "claude": (claude_code, "~/.claude/projects"),
    "codex": (codex, "~/.codex/sessions"),
    "cursor": (cursor, "~/.cursor/projects/*/agent-transcripts"),
    "heed": (heed_audit, "~/.heed/logs/heed_audit.jsonl, ~/.hermes/logs/heed_audit.jsonl"),
    "otel": (otel, "~/.heed/otel (from `heed-map listen`)"),
}


def parse_since(s: str | None) -> float:
    if not s:
        return 0
    m = re.fullmatch(r"(\d+)\s*([hdwm])", s.strip().lower())
    if m:
        n, unit = int(m.group(1)), m.group(2)
        return time.time() - n * {"h": 3600, "d": 86400, "w": 604800, "m": 2592000}[unit]
    try:
        from datetime import datetime
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        raise SystemExit(f"--since: use 7d, 12h, 4w, 3m or a date like 2026-11-01 (got {s!r})")


def found_sources(args) -> dict:
    """name -> list of paths, from explicit flags or auto-detection."""
    explicit = {"claude": args.claude, "codex": args.codex, "cursor": args.cursor, "heed": args.audit, "otel": args.otel}
    only = set(args.only.split(",")) if args.only else None
    out = {}
    for name, (mod, _) in SOURCES.items():
        if only and name not in only:
            continue
        paths = [Path(p).expanduser() for p in (explicit[name] or [])]
        if not paths and not any(explicit.values()):
            paths = mod.detect()
        if paths:
            out[name] = paths
    return out


def cmd_sources(args):
    found = found_sources(args)
    print("heed-map looks for agent logs here:\n")
    for name, (mod, where) in SOURCES.items():
        paths = found.get(name)
        mark = "found" if paths else "  -  "
        print(f"  [{mark}] {mod.NAME:<30} {', '.join(map(str, paths)) if paths else where}")
    print("\nPoint at other files with --claude, --codex, --cursor, --audit or --otel (each can repeat).")


def cmd_listen(args):
    httpd = otel.serve(args.host, args.port, Path(args.dir).expanduser())
    print(f"heed-map is listening for OpenTelemetry on http://{args.host}:{args.port}  (Ctrl-C to stop)\n")
    print("In the shell where you run Claude Code:\n")
    print("  export CLAUDE_CODE_ENABLE_TELEMETRY=1")
    print("  export OTEL_LOGS_EXPORTER=otlp")
    print("  export OTEL_EXPORTER_OTLP_LOGS_PROTOCOL=http/json")
    print(f"  export OTEL_EXPORTER_OTLP_LOGS_ENDPOINT=http://{args.host}:{args.port}/v1/logs")
    print("  export OTEL_LOG_TOOL_DETAILS=1     # commands, paths and MCP names")
    print("  export OTEL_LOG_USER_PROMPTS=1     # optional: prompt text\n")
    print(f"Events are saved to {args.dir}. Run `heed-map` any time to draw them.\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


def cmd_map(args):
    since = parse_since(args.since)
    found = found_sources(args)
    if not found:
        cmd_sources(args)
        if os.name == "nt":
        raise SystemExit("\nNo agent logs found. On Windows, logs are often in %APPDATA%\\Claude\\projects, %APPDATA%\\Cursor\\projects, etc. Point heed-map at a log with --claude, --cursor, --codex flags.")
    else:
        raise SystemExit("\nNo agent logs found. Point heed-map at a log with the flags above.")
    datasets = []
    for name, paths in found.items():
        mod = SOURCES[name][0]
        t0 = time.time()
        d = mod.load(paths, since)
        if since:  # files are pre-filtered by modified time; runs by when they started
            d["trains"] = [t for t in d["trains"] if t.get("when") and epoch(t["when"]) >= since]
        n = len(d["trains"])
        calls = sum(len(t["stops"]) + sum(len(b["stops"]) for b in t["branches"]) for t in d["trains"])
        print(f"  {mod.NAME:<30} {n:>5} runs  {calls:>7,} calls  ({time.time() - t0:.1f}s)")
        if d.get("unpricedModels"):
            print(f"    no price for: {', '.join(d['unpricedModels'])} (counted as $0)")
        datasets.append(d)
    out = Path(args.out).expanduser()
    info = build(datasets, out, redact=args.redact)
    print(f"\nWrote {info['path']} ({info['bytes'] // 1024} KB): {info['trains']:,} runs, {info['calls']:,} calls, "
          f"{info['stations']} stations, {info['from']} to {info['to']}.")
    if info["flags"]:
        print(f"{info['flags']:,} calls need a person (high-risk with no rule, turned down, or unchecked).")
    if not args.redact:
        print("The page holds your real prompts and commands (secrets scrubbed). Use --redact before sharing it.")
    if not args.no_open:
        webbrowser.open(out.resolve().as_uri())


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    sub = argv[0] if argv and argv[0] in ("map", "sources", "listen") else "map"
    if argv and argv[0] in ("map", "sources", "listen"):
        argv = argv[1:]
    p = argparse.ArgumentParser(prog=f"heed-map{'' if sub == 'map' else ' ' + sub}", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"heed-map {__version__}")
    if sub == "listen":
        p.add_argument("--host", default="127.0.0.1")
        p.add_argument("--port", type=int, default=4318)
        p.add_argument("--dir", default="~/.heed/otel", help="where to save events (default ~/.heed/otel)")
        return cmd_listen(p.parse_args(argv))
    p.add_argument("--since", help="only activity since 7d, 12h, 4w, 3m, or a date (2026-11-01)")
    p.add_argument("--out", "-o", default="heed-line-map.html", help="output file (default ./heed-line-map.html)")
    p.add_argument("--redact", action="store_true", help="hide prompts, commands, file paths and project names")
    p.add_argument("--no-open", action="store_true", help="don't open the map in a browser")
    p.add_argument("--only", help="comma-separated sources: claude,codex,cursor,heed,otel")
    for flag, name in (("--claude", "Claude Code projects folder"), ("--codex", "Codex sessions folder"),
                       ("--cursor", "Cursor projects folder"), ("--audit", "Heed plugin heed_audit.jsonl"),
                       ("--otel", "folder or file of saved OpenTelemetry events")):
        p.add_argument(flag, action="append", metavar="PATH", help=f"{name} (repeatable; turns off auto-detection)")
    args = p.parse_args(argv)
    return cmd_sources(args) if sub == "sources" else cmd_map(args)


if __name__ == "__main__":
    main()