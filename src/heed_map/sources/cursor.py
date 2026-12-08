"""Cursor agent transcripts: ~/.cursor/projects/<project>/agent-transcripts/<id>/<id>.jsonl.

Rows are {"role": "user"|"assistant", "message": {"content": [...]}}. User rows carry the
prompt (inside <user_query>) and a <timestamp>; assistant rows carry tool_use blocks. The
transcripts don't record tool results or tokens, so there are no errors or costs here.
Pair with the Heed plugin's log for decisions and risk.
"""
from __future__ import annotations
import os

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..classify import make_stop
from ..util import project_of, read_jsonl, scrub

NAME = "Cursor"
DEFAULT = Path("~/.cursor/projects").expanduser()


def detect(root: Path = DEFAULT) -> list:
    if root.is_dir() and any(root.glob("*/agent-transcripts/*/*.jsonl")):
        return [root]
    # Windows fallbacks
    if os.name == "nt":
        for candidate in [
            Path(os.environ.get("APPDATA", "~")).expanduser() / "Cursor" / "projects",
            Path(os.environ.get("LOCALAPPDATA", "~")).expanduser() / "Cursor" / "projects",
        ]:
            if candidate.is_dir() and any(candidate.glob("*/agent-transcripts/*/*.jsonl")):
                return [candidate]
    return []


def when_of(text: str, fallback: float):
    m = re.search(r"<timestamp>[A-Za-z]+, ([A-Za-z]{3}) (\d+), (\d{4}), (\d+):(\d+) (AM|PM)(?: \(UTC([+-]\d+)(?::?(\d+))?\))?</timestamp>", text)
    if not m:
        return datetime.fromtimestamp(fallback, tz=timezone.utc).isoformat()
    mon, day, year, hh, mm, ap, off, offm = m.groups()
    h = int(hh) % 12 + (12 if ap == "PM" else 0)
    tz = timezone(timedelta(hours=int(off or 0), minutes=(int(offm or 0) * (1 if int(off or 0) >= 0 else -1))))
    dt = datetime.strptime(f"{year} {mon} {day} {h}:{mm}", "%Y %b %d %H:%M").replace(tzinfo=tz)
    return dt.astimezone(timezone.utc).isoformat()


def prompt_of(text: str) -> str:
    m = re.search(r"<user_query>(.*?)</user_query>", text, re.S)
    return (m.group(1) if m else re.sub(r"<[^>]+>.*?</[^>]+>", "", text, flags=re.S)).strip()


def project_name(folder: str, calls: list) -> str:
    for _, inp in calls:
        for k in ("path", "file_path", "target_file"):
            p = project_of(str(inp.get(k, "")))
            if p:
                return p
    name = re.sub(r"^(Users|home)-[^-]+-", "", folder)
    name = re.sub(r"^(dev|code|src|projects)-", "", name)
    return name or folder


def load(roots: list, since: float = 0) -> dict:
    trains = []
    for root in roots:
        for f in sorted(Path(root).glob("*/agent-transcripts/*/*.jsonl")):
            mtime = f.stat().st_mtime
            if mtime < since:
                continue
            folder = f.parents[2].name
            rows = read_jsonl(f)
            cur = {"prompt": None, "when": None, "calls": []}
            n, sess = 0, f.stem[:6]

            def flush():
                nonlocal n
                if cur["calls"]:
                    n += 1
                    trains.append({"id": f"cu-{sess}-{n}", "source": NAME, "project": project_name(folder, cur["calls"]),
                                   "when": cur["when"] or datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat(),
                                   "prompt": scrub(cur["prompt"] or "(continued)", 140), "cost": None, "replyCost": 0,
                                   "stops": [make_stop(nm, inp) for nm, inp in cur["calls"]], "branches": []})
                cur.update(prompt=None, when=None, calls=[])

            for r in rows:
                content = (r.get("message") or {}).get("content") if isinstance(r.get("message"), dict) else None
                if not isinstance(content, list):
                    continue
                if r.get("role") == "user":
                    text = " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
                    if text.strip():
                        flush()
                        cur["prompt"], cur["when"] = prompt_of(text), when_of(text, mtime)
                elif r.get("role") == "assistant":
                    for b in content:
                        if isinstance(b, dict) and b.get("type") == "tool_use":
                            inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                            name = b.get("name") or "unknown"
                            if name == "Read" and "path" in inp and "file_path" not in inp:
                                inp = {**inp, "file_path": inp["path"]}
                            cur["calls"].append((name, inp))
            flush()
    # Turns without their own timestamp inherit the file's time; keep only the dated ones in order.
    trains.sort(key=lambda t: t["when"])
    return {"source": NAME, "hasCost": False, "trains": trains}
