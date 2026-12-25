"""Merge parsed sources into one self-contained HTML page.

The page gets a station catalogue and compact trains (each stop is [station, status, cost, risky, policy, optional example]);
it does all the counting itself for the selected time range. Fonts are embedded, so the
page makes no network requests when you open it.
"""
from __future__ import annotations

import base64
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path

from .classify import LANES
from .util import try_epoch

STATUS = {"ok": 0, "error": 1, "denied": 2, "blocked": 3, "unchecked": 4, "pending": 5, "unclear": 6}


def asset(name: str) -> bytes:
    return resources.files("heed_map").joinpath("assets", name).read_bytes()


def all_stops(t):
    return t["stops"] + [s for b in t["branches"] for s in b["stops"]]


def kind(t) -> str:
    lanes = {s["lane"] for s in all_stops(t)}
    if "ship" in lanes:
        return "Build and ship" if "change" in lanes else "Check and send"
    if "change" in lanes and "run" in lanes:
        return "Edit and test"
    if "change" in lanes:
        return "Change things"
    if "run" in lanes:
        return "Run and inspect"
    if "web" in lanes:
        return "Research online"
    return "Look and answer"


def clean_prompt(t: str) -> str:
    t = re.sub(r"<pasted_content[^>]*>\s*", "[pasted] ", t or "")
    return t.replace("</pasted_content>", "").strip()


def build(datasets: list, dst: Path, redact: bool = False, cost_note: str = "") -> dict:
    sources, trains, has_cost, cost_kinds = [], [], False, set()
    for d in datasets:
        if not d["trains"]:
            continue
        sources.append(d["source"])
        has_cost |= d.get("hasCost", False)
        if d.get("hasCost"):
            cost_kinds.add(d.get("costKind", "estimate"))
        trains += d["trains"]
    for t in trains:
        t["_t"] = try_epoch(t.get("when"))
    trains = [t for t in trains if t["_t"] is not None and all_stops(t)]  # a run with an unreadable time is left out
    trains.sort(key=lambda t: t["_t"])
    if not trains:
        raise SystemExit("No agent activity found in that range.")

    for t in trains:
        t["kind"] = kind(t)
    counts = Counter(t["kind"] for t in trains)
    top = [k for k, _ in counts.most_common(5)]
    names = top + (["Other work"] if len(counts) > len(top) else [])
    families = [{"id": re.sub(r"[^a-z0-9]+", "-", n.lower()), "name": n} for n in names]
    fam_id = {f["name"]: f["id"] for f in families}

    projects = {}
    if redact:
        for t in trains:
            projects.setdefault(t["project"], f"Project {chr(65 + len(projects))}" if len(projects) < 26 else f"Project {len(projects) + 1}")

    cat, index = [], {}
    examples, samples, risks = defaultdict(Counter), defaultdict(list), defaultdict(list)

    def sid(s):
        if s["s"] not in index:
            index[s["s"]] = len(cat)
            cat.append({"id": s["s"], "label": s["l"], "lane": s["lane"]})
        return index[s["s"]]

    findings = Counter()
    out = []
    for t in trains:
        ms = int(t["_t"] * 1000)

        def pack(seq):
            packed = []
            for s in seq:
                i = sid(s)
                cmd = "" if redact else s.get("ex", "")
                examples[i][cmd] += 1
                policy = s.get("policy", "unknown")
                high = s.get("risk") == "high" and s["st"] == "ok"
                risky = int(high and policy not in ("matched", "approved", "grace"))
                if risky:
                    findings[policy] += 1
                elif STATUS.get(s["st"], 1) > 1:
                    findings[s["st"]] += 1
                if s["st"] != "ok" and len(samples[i]) < 40:
                    samples[i].append({"t": ms, "status": s["st"], "cmd": cmd, "msg": "" if redact else s.get("m", "")})
                if risky and len(risks[i]) < 40:
                    risks[i].append({"t": ms, "status": policy, "risk": True, "cmd": cmd, "msg": "" if redact else s.get("m", "")})
                cost = round(s["c"], 6) if s.get("c") is not None else None
                show_policy = high or (s["st"] == "ok" and policy in ("matched", "approved", "grace", "shadow"))
                packed.append([i, STATUS.get(s["st"], 1), cost, risky, policy if show_policy else None])
                if cmd and (risky or STATUS.get(s["st"], 1) > 1):
                    packed[-1].append(cmd)
            return packed

        prompt = clean_prompt(t["prompt"])[:240]
        out.append({"id": t["id"], "source": t["source"], "project": projects.get(t["project"], t["project"]), "t": ms,
                    "prompt": f"{t['kind']} · {len(all_stops(t))} calls" if redact else prompt,
                    "cost": t.get("cost"), "reply": round(t.get("replyCost") or 0, 5), "family": fam_id.get(t["kind"], "other-work"),
                    "stops": pack(t["stops"]), "branches": [{"at": b["at"], "stops": pack(b["stops"])} for b in t["branches"]]})

    for i, s in enumerate(cat):
        s["examples"] = [] if redact else [e for e, _ in examples[i].most_common(6) if e]
        s["samples"] = samples[i] + risks[i]

    data = {"sources": sources, "hasCost": has_cost, "costKind": "reported" if cost_kinds == {"reported"} else "mixed" if len(cost_kinds) > 1 else "estimate",
            "costNote": cost_note,
            "lanes": LANES, "families": families, "stations": cat, "trains": out, "redacted": redact,
            "built": datetime.now().isoformat(timespec="minutes")}
    fonts = "\n".join(
        f'@font-face {{ font-family: "{fam}"; font-style: normal; font-weight: 400 600; font-display: swap; '
        f'src: url(data:font/woff2;base64,{base64.b64encode(asset(f)).decode()}) format("woff2"); }}'
        for fam, f in (("Wix Madefor Display", "wix-madefor-display.woff2"), ("Wix Madefor Text", "wix-madefor-text.woff2")))
    html = (asset("report.html").decode()
            .replace("__FONTS__", fonts)
            .replace("__TITLE__", "Heed Line Map")
            .replace("__SCRIPT__", asset("report.js").decode())
            .replace("__DATA__", json.dumps(data, separators=(",", ":")).replace("</", "<\\/")))
    # Deterministic LF output: on Windows, git autocrlf hands us CRLF asset bytes and
    # write_text would translate them again into \r\r\n, which breaks byte-level consumers
    # (e.g. tests/test_review.cjs). Normalize, then write without newline translation.
    html = html.replace("\r\n", "\n").replace("\r", "\n")
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    return {"path": dst, "bytes": len(html), "trains": len(trains), "calls": sum(len(all_stops(t)) for t in trains),
            "stations": len(cat), "from": datetime.fromtimestamp(trains[0]["_t"], tz=timezone.utc).strftime("%Y-%m-%d"),
            "to": datetime.fromtimestamp(trains[-1]["_t"], tz=timezone.utc).strftime("%Y-%m-%d"),
            "priced": sum(t.get("cost") is not None for t in trains), "flags": sum(findings.values()), "findings": dict(findings)}
