"""Small shared helpers: reading JSONL, scrubbing secrets, naming projects."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

HOME = str(Path.home())

SECRET_PATTERNS = [
    (re.compile(r"/(Users|home)/[^/\s]+"), "~"),  # anyone's home folder
    (re.compile(r"(?i)\b[A-Z]:[\\/]+Users[\\/]+[^\\/\s]+"), "~"),  # Windows home folder, C:\Users\name or C:/Users/name
    (re.compile(r"\b(Users|home)-[A-Za-z0-9_.]+-"), ""),  # Cursor's project folder names
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "<email>"),
    (re.compile(r"\b(sk|pk|rk)-[A-Za-z0-9_-]{12,}"), "<key>"),
    (re.compile(r"\bhd_(live|test)_[A-Za-z0-9_]+"), "<heed-key>"),
    (re.compile(r"\b(ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{10,}"), "<gh-token>"),
    (re.compile(r"\bxox[abpr]-[A-Za-z0-9-]+"), "<slack-token>"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "<aws-key>"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+"), "<jwt>"),
    (re.compile(r"(?i)(token|secret|password|passwd|api[_-]?key|authorization)(\s*[=:]\s*|\s+bearer\s+)\S+"), r"\1\2<redacted>"),
    (re.compile(r"(?i)(https?://)[^/\s:@]+:[^/\s@]+@"), r"\1<user>:<pass>@"),
    (re.compile(r"\b[0-9a-f]{32,}\b"), "<hex>"),
    (re.compile(r"/private/tmp/claude-\d+/\S*"), "<tmp>"),
]


def scrub(text: str, limit: int = 110) -> str:
    text = str(text).replace(HOME, "~")
    for pat, rep in SECRET_PATTERNS:
        text = pat.sub(rep, text)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def read_jsonl(path: Path) -> list:
    rows = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return rows


def slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")


def project_of(path: str) -> str | None:
    """'~/dev/acme/api/src/x.py' -> 'acme/api'; '~/dev/site/x' -> 'site'; '~/Documents/x' -> 'Documents'."""
    if not path:
        return None
    p = str(path).strip("'\"")
    if re.match(r"(?i)^[A-Z]:[\\/]", p):  # Windows: C:\Users\name\dev\x -> ~/dev/x
        p = re.sub(r"(?i)^[A-Z]:/+Users/+[^/]+", "~", p.replace("\\", "/"))
    p = re.sub(r"^/(Users|home)/[^/]+", "~", p)
    if not p.startswith("~/") or "/.cursor/" in p or "/.claude/" in p or "/.codex/" in p:
        return None
    parts = p.split("/")
    if len(parts) > 2 and parts[1] in ("dev", "code", "src", "projects", "repos", "work", "git", "Developer", "Projects"):
        if len(parts) > 4 and not re.search(r"\.\w+$", parts[3]):
            return f"{parts[2]}/{parts[3]}"
        return parts[2]
    return parts[1] if len(parts) > 2 else None


def iso(ts) -> str | None:
    """Epoch seconds/ms/ns or an ISO string -> ISO 8601 UTC."""
    if ts is None or ts == "":
        return None
    if isinstance(ts, str) and not ts.replace(".", "").isdigit():
        return ts
    x = float(ts)
    while x > 1e11:  # ms or ns
        x /= 1000
    return datetime.fromtimestamp(x, tz=timezone.utc).isoformat()


def epoch(when: str) -> float:
    return datetime.fromisoformat(when.replace("Z", "+00:00")).timestamp()
