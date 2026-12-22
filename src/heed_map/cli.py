"""heed-map: draw your AI agents' work as a transit map, from logs already on this computer.

    heed-map                      find logs, build the map in your temp folder, open it
    heed-map --since 7d           only the last 7 days (also 30m, 12h, 2w, or a date: 2026-11-01)
    heed-map --redact             hide prompts, commands, paths and project names (for screen-sharing)
    heed-map --no-cost            hide costs (for example on a subscription plan)
    heed-map --prices my.json     use your own prices; `heed-map prices` shows the defaults
    heed-map sources              show which logs were found
    heed-map listen               receive Claude Code's OpenTelemetry events on 127.0.0.1:4318
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
import time
import webbrowser
from datetime import datetime
from pathlib import Path

from . import __version__
from .report import build
from .util import try_epoch
from .sources import claude_code, codex, cursor, heed_audit, otel

SOURCES = {  # name -> (module, how it finds logs)
    "claude": (claude_code, "~/.claude/projects"),
    "codex": (codex, "~/.codex/sessions"),
    "cursor": (cursor, "~/.cursor/projects/*/agent-transcripts"),
    "heed": (heed_audit, "~/.heed/logs/heed_audit.jsonl, ~/.hermes/logs/heed_audit.jsonl"),
    "otel": (otel, "~/.heed/otel (from `heed-map listen`)"),
}


UNITS = {"s": 1, "sec": 1, "second": 1, "m": 60, "min": 60, "minute": 60, "h": 3600, "hr": 3600, "hour": 3600,
         "d": 86400, "day": 86400, "w": 604800, "wk": 604800, "week": 604800}
PRICES_FILE = Path("~/.heed/prices.json")


def parse_since(s: str | None) -> float:
    """'30m', '12h', '7d', '2w', '7 days' (s, m, h, d, w as in docker and kubectl), or a date or ISO time."""
    if not s:
        return 0
    m = re.fullmatch(r"(\d+)\s*([a-z]+?)s?", s.strip().lower())
    if m and m.group(2) in UNITS:
        return time.time() - int(m.group(1)) * UNITS[m.group(2)]
    if re.match(r"\d{4}-\d{2}-\d{2}", s.strip()):
        try:  # a date or time with no timezone means your local time
            return datetime.fromisoformat(s.strip().replace("Z", "+00:00")).timestamp()
        except ValueError:
            pass
    raise SystemExit(f"--since: use a length like 30m, 12h, 7d or 2w, or a date like 2026-11-01 (got {s!r})")


def default_out() -> Path:
    """The map holds real prompts, so it goes to the temp folder, not into whatever repo you're in."""
    return Path(tempfile.gettempdir()) / "heed-map" / "heed-line-map.html"


def found_sources(args) -> dict:
    """name -> list of paths, from explicit flags or auto-detection."""
    explicit = {"claude": args.claude, "codex": args.codex, "cursor": args.cursor, "heed": args.audit, "otel": args.otel}
    only = None
    if args.only:
        only = {n.strip() for n in args.only.split(",") if n.strip()}
        unknown = sorted(only - set(SOURCES))
        if unknown:
            raise SystemExit(f"--only: no source called {', '.join(unknown)}. Use any of: {', '.join(SOURCES)}")
    flag = {"claude": "--claude", "codex": "--codex", "cursor": "--cursor", "heed": "--audit", "otel": "--otel"}
    out = {}
    for name, (mod, _) in SOURCES.items():
        if only and name not in only:
            continue
        paths = [Path(p).expanduser() for p in (explicit[name] or [])]
        for p in paths:
            if not p.exists():
                raise SystemExit(f"{flag[name]}: no such file or folder: {p}")
        if paths and name == "claude":
            for p in paths:
                if not p.is_dir():
                    raise SystemExit(f"--claude: {p} is a file; point at the projects folder, e.g. ~/.claude/projects")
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
    env = [("CLAUDE_CODE_ENABLE_TELEMETRY", "1", ""), ("OTEL_LOGS_EXPORTER", "otlp", ""),
           ("OTEL_EXPORTER_OTLP_LOGS_PROTOCOL", "http/json", ""),
           ("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", f"http://{args.host}:{args.port}/v1/logs", ""),
           ("OTEL_LOG_TOOL_DETAILS", "1", "commands, paths and MCP names"),
           ("OTEL_LOG_USER_PROMPTS", "1", "optional: prompt text")]
    if os.name == "nt":
        print("In the PowerShell window where you run Claude Code:\n")
        for k, v, note in env:
            print(f'  $env:{k} = "{v}"' + (f"     # {note}" if note else ""))
    else:
        print("In the shell where you run Claude Code:\n")
        for k, v, note in env:
            print(f"  export {k}={v}" + (f"     # {note}" if note else ""))
    print(f"\nEvents are saved to {args.dir}. Run `heed-map` any time to draw them.\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


def cmd_prices(args):
    pr = claude_code
    custom_path = Path(args.prices).expanduser() if getattr(args, "prices", None) else PRICES_FILE.expanduser()
    print(f"Claude Code costs are estimated from the tokens in its logs at Anthropic's API list prices,\n"
          f"checked {pr.PRICES_CHECKED} against {pr.PRICE_SOURCE}\n")
    print(f"  {'model (prefix)':<22} {'input':>8} {'output':>8} {'cache read':>11} {'5m write':>9} {'1h write':>9}   USD per million tokens")
    for model in pr.PRICES:
        i, o, r, w5, w1 = pr.price_for(model)
        print(f"  {model:<22} {i:>8g} {o:>8g} {r:>11g} {w5:>9g} {w1:>9g}")
    for model, (limit, (i, o, r)) in pr.LONG_PROMPT.items():
        print(f"  {model + ' (long)':<22} {i:>8g} {o:>8g} {r:>11g} {i * 1.25:>9g} {i * 2:>9g}   prompts over {limit:,} tokens")
    print("\n  Fast mode costs 2x. Batch, data-residency and negotiated discounts are not applied.")
    print("  Cost reported by Claude Code over OpenTelemetry is used as is. Codex and Cursor logs carry no cost.\n")
    print("Your bill can differ: a Claude subscription (Pro, Max, Team) is not billed per token, and some teams")
    print("have their own rates. To hide costs, use --no-cost. To use your own prices, write a file like this")
    print(f"to {PRICES_FILE} (read automatically) or pass it with --prices FILE:\n")
    print('  {"claude-opus-5-5": {"input": 3.2, "output": 16},\n   "*": {"input": 0, "output": 0}}\n')
    print(f"  Fields: {', '.join(pr.PRICE_FIELDS)}. Ones you leave out keep the published price;")
    print('  "*" prices any model that has no published price.')
    if custom_path.is_file():
        print(f"\nIn use now: {custom_path}")


def setup_prices(args) -> str:
    """Load the user's prices, if any. Returns a sentence for the page about where cost figures come from."""
    path = Path(args.prices).expanduser() if args.prices else PRICES_FILE.expanduser()
    if args.prices or path.is_file():
        claude_code.set_prices(claude_code.load_prices(path))
        return f"Cost estimated at your prices from {path.name}."
    return f"Cost estimated at Anthropic API list prices as of {claude_code.PRICES_CHECKED}; a subscription is billed differently."


def cmd_map(args):
    since = parse_since(args.since)
    found = found_sources(args)
    if not found:
        cmd_sources(args)
        hint = (" On Windows they are usually under %USERPROFILE%, e.g. --claude %USERPROFILE%\\.claude\\projects."
                if os.name == "nt" else "")
        raise SystemExit("\nNo agent logs found. Point heed-map at a log with the flags above." + hint)
    cost_note = "" if args.no_cost else setup_prices(args)
    if since:
        print(f"Activity since {datetime.fromtimestamp(since).strftime('%Y-%m-%d %H:%M')} ({args.since})\n")
    datasets = []
    for name, paths in found.items():
        mod = SOURCES[name][0]
        t0 = time.time()
        d = mod.load(paths, since)
        if since:  # files are pre-filtered by modified time; runs by when they started
            d["trains"] = [t for t in d["trains"] if (try_epoch(t.get("when")) or 0) >= since]
        if args.no_cost:
            d["hasCost"] = False
            for t in d["trains"]:
                t["cost"], t["replyCost"] = None, 0
                for s in t["stops"] + [x for b in t["branches"] for x in b["stops"]]:
                    s["c"] = None
        n = len(d["trains"])
        calls = sum(len(t["stops"]) + sum(len(b["stops"]) for b in t["branches"]) for t in d["trains"])
        print(f"  {mod.NAME:<30} {n:>5} runs  {calls:>7,} calls  ({time.time() - t0:.1f}s)")
        if d.get("unpricedModels") and not args.no_cost:
            print(f"    no price for: {', '.join(d['unpricedModels'])} (excluded from cost; see `heed-map prices`)")
        datasets.append(d)
    if not any(d["trains"] for d in datasets):
        where = "; ".join(str(p) for paths in found.values() for p in paths)
        when = f" since {datetime.fromtimestamp(since).strftime('%Y-%m-%d %H:%M')}" if since else ""
        raise SystemExit(f"\nNo agent runs found{when} in: {where}")
    out = Path(args.out).expanduser() if args.out else default_out()
    info = build(datasets, out, redact=args.redact, cost_note=cost_note)
    print(f"\nWrote {info['path']} ({info['bytes'] // 1024} KB): {info['trains']:,} runs, {info['calls']:,} calls, "
          f"{info['stations']} stations, {info['from']} to {info['to']}.")
    if not args.no_cost:
        print(f"Cost data available for {info['priced']:,} of {info['trains']:,} runs.")
    if info["flags"]:
        labels = {"unknown": "high risk, policy unknown", "unmatched": "no policy match",
                  "shadow": "shadow only", "pending": "pending approval", "unclear": "unknown decision"}
        print(f"{info['flags']:,} records flagged for review")
        for key, count in info["findings"].items():
            print(f"  {count:,} {labels.get(key, key)}")

    if not args.redact:
        print("The page holds your real prompts and commands (secrets scrubbed). Use --redact before sharing it.")
    if not args.no_open:
        webbrowser.open(out.resolve().as_uri())


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # a Windows console or pipe may not take every character we print
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    argv = sys.argv[1:] if argv is None else argv
    subs = ("map", "sources", "listen", "prices")
    sub = argv[0] if argv and argv[0] in subs else "map"
    if argv and argv[0] in subs:
        argv = argv[1:]
    p = argparse.ArgumentParser(prog=f"heed-map{'' if sub == 'map' else ' ' + sub}", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"heed-map {__version__}")
    if sub == "listen":
        p.add_argument("--host", default="127.0.0.1")
        p.add_argument("--port", type=int, default=4318)
        p.add_argument("--dir", default="~/.heed/otel", help="where to save events (default ~/.heed/otel)")
        args = p.parse_args(argv)
        try:
            return cmd_listen(args)
        except OSError as e:
            raise SystemExit(f"heed-map listen: can't use {args.host}:{args.port} ({e.strerror or e}). "
                             f"Is another receiver running? Try --port {args.port + 1}.")
    p.add_argument("--prices", metavar="FILE", help=f"your own prices, as JSON (default {PRICES_FILE} if it exists; see `heed-map prices`)")
    if sub == "prices":
        return cmd_prices(p.parse_args(argv))
    p.add_argument("--since", help="only activity since 30m, 12h, 7d, 2w, or a date (2026-11-01)")
    p.add_argument("--out", "-o", help=f"output file (default {default_out()})")
    p.add_argument("--redact", action="store_true", help="hide prompts, commands, file paths and project names")
    p.add_argument("--no-cost", action="store_true", help="hide costs, for example on a subscription plan")
    p.add_argument("--no-open", action="store_true", help="don't open the map in a browser")
    p.add_argument("--only", help="comma-separated sources: " + ",".join(SOURCES))
    for flag, name in (("--claude", "Claude Code projects folder"), ("--codex", "Codex sessions folder"),
                       ("--cursor", "Cursor projects folder"), ("--audit", "Heed plugin heed_audit.jsonl"),
                       ("--otel", "folder or file of saved OpenTelemetry events")):
        p.add_argument(flag, action="append", metavar="PATH", help=f"{name} (repeatable; turns off auto-detection)")
    args = p.parse_args(argv)
    return cmd_sources(args) if sub == "sources" else cmd_map(args)


if __name__ == "__main__":
    main()
