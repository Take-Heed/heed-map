"""Group tool calls into stations, and stations into lines (kinds of activity).

The lines are written so they read for any agent, not only coding agents:
an MCP call to Gmail, Stripe or Salesforce lands on "Look things up", "Change things"
or "Send and ship" by its verb, and gets a station like "Stripe: move money".
"""
from __future__ import annotations

import re

from .util import scrub, slug

LANES = {
    "look": "Look things up",
    "web": "The web",
    "agents": "Agents and tools",
    "change": "Change things",
    "run": "Run and test",
    "ship": "Send and ship",
}

LEAD = re.compile(r"^\s*((cd\s+\S+|set\s+-\w+|export\s+\w+=\S+|\w+=\S+|source\s+\S+)\s*(&&|;)\s*)+")


def first_command(cmd: str) -> str:
    cmd = LEAD.sub("", str(cmd).strip())
    cmd = re.sub(r"^(sudo|time|env|nice|timeout\s+\d+\w?)\s+", "", cmd)
    cmd = re.sub(r"""^(\w+=("[^"]*"|'[^']*'|\S+)\s+)+""", "", cmd)
    return cmd


def classify_bash(cmd: str) -> tuple[str, str]:
    c = first_command(cmd)
    w = c.split()
    head = w[0].rsplit("/", 1)[-1] if w else ""
    if re.search(r"\bddev\b", c):
        return ("run", "Drupal admin (drush)") if "drush" in c else ("run", "Local site (ddev)")
    if head in ("drush", "wp", "artisan") or c.startswith("php artisan"):
        return "run", "App admin command"
    if head == "terminus" and not re.search(r"\b(env:deploy|env:clone-content|backup:restore|import:\w+|multidev:create|env:wipe)\b", c):
        return "ship", "Hosting CLI"
    if head in ("terminus", "vercel", "fly", "flyctl", "railway", "heroku", "netlify", "wrangler") or re.search(r"\b(kubectl apply|helm (install|upgrade)|terraform apply|cdk deploy|sam deploy|serverless deploy)\b", c):
        return "ship", "Deploy"
    if head in ("kubectl", "terraform", "aws", "gcloud", "az", "helm"):
        return "run", "Cloud and infra"
    if head == "docker" or head == "docker-compose":
        return "run", "Containers"
    if head in ("for", "while", "if", "{") or "()" in c.split("{")[0] or head.startswith("./") or head.endswith(".sh"):
        return "run", "Run a script"
    if head in ("phpcbf", "phpcs", "phpstan"):
        return "run", "Build or lint"
    if head == "cd":
        return "look", "List files"
    if head == "git":
        sub = w[1] if len(w) > 1 else ""
        if sub == "push":
            return "ship", "Git push"
        if sub in ("add", "commit"):
            return "ship", "Git commit"
        if sub in ("checkout", "switch", "merge", "rebase", "stash", "reset", "cherry-pick", "pull", "clone"):
            return "ship", "Switch or merge branches"
        return "ship", "Check git state"
    if head == "gh":
        return "ship", "GitHub CLI"
    if head in ("ssh", "scp", "rsync", "sftp"):
        return "ship", "Reach another machine"
    if re.search(r"\b(psql|mysql|sqlite3|mongosh|redis-cli)\b", c) or re.search(r"\b(drop|truncate)\s+table\b|\bdelete\s+from\b", c, re.I):
        return "run", "Query a database"
    if re.search(r"\b(pytest|vitest|jest|mocha|make test|npm (run )?test|pnpm test|yarn test|go test|cargo test|phpunit|rspec)\b", c):
        return "run", "Run tests"
    if re.search(r"\b(npm (i|install|ci)|pnpm (i|install|add)|yarn( install| add)?$|pip3? install|uv (sync|pip|add)|brew install|make install|poetry (install|add)|composer (install|require|update))\b", c):
        return "run", "Install packages"
    if re.search(r"\b(npm run (dev|start)|make dev|uvicorn|http\.server|next dev|vite\b|flask run|rails s)", c):
        return "run", "Start the app"
    if re.search(r"\b(npm run build|make build|tsc\b|next build|ruff|eslint|mypy|make lint|prettier|black)", c):
        return "run", "Build or lint"
    if "Google Chrome" in c or head in ("open", "screencapture", "osascript"):
        return "run", "Open or screenshot"
    if head in ("curl", "wget", "http", "xh"):
        return ("run", "Call a local server") if re.search(r"localhost|127\.0\.0\.1", c) else ("web", "Fetch a page")
    if head in ("python", "python3", "node", "bash", "sh", "zsh", "deno", "bun", "make", "npx", "uv", "uvx", "ruby", "php", "go", "cargo", "java"):
        return "run", "Run a script"
    if head in ("rm", "mv", "cp", "mkdir", "touch", "ln", "chmod", "chown", "rmdir", "unzip", "tar", "zip"):
        return "change", "Move or delete files"
    if head == "sed" and re.search(r"\s-i\b", c):
        return "change", "Edit in the shell"
    if head in ("grep", "rg", "find", "fd", "ag", "graft", "trail", "ack"):
        return "look", "Search files"
    if head in ("ls", "tree", "du", "pwd", "which", "stat", "df", "whoami", "ps", "lsof"):
        return "look", "List files"
    if head in ("cat", "head", "tail", "sed", "wc", "file", "less", "awk", "jq", "diff", "echo", "printf", "sort", "uniq", "cut", "xxd"):
        return "look", "Peek in the shell"
    ps = head.lower()  # PowerShell and cmd.exe (Codex and Cursor on Windows)
    if ps in ("get-content", "gc", "type", "more", "format-hex", "measure-object", "compare-object"):
        return "look", "Peek in the shell"
    if ps in ("select-string", "sls", "findstr", "where-object"):
        return "look", "Search files"
    if ps in ("get-childitem", "gci", "dir", "get-location", "get-item", "test-path", "get-process", "where", "where.exe", "get-command"):
        return "look", "List files"
    if ps in ("remove-item", "ri", "del", "erase", "rd", "move-item", "copy-item", "new-item", "rename-item", "copy", "move", "xcopy", "robocopy", "md", "expand-archive", "compress-archive"):
        return "change", "Move or delete files"
    if ps in ("set-content", "add-content", "out-file"):
        return "change", "Edit in the shell"
    if ps in ("invoke-webrequest", "iwr", "invoke-restmethod", "irm"):
        return ("run", "Call a local server") if re.search(r"localhost|127\.0\.0\.1", c) else ("web", "Fetch a page")
    if ps in ("powershell", "pwsh", "cmd", "cmd.exe", "powershell.exe", "pwsh.exe") or ps.endswith(".ps1") or ps.endswith(".bat") or ps.endswith(".cmd"):
        inner = re.sub(r"(?i)^\S+\s+((-\w+|/c)\s+)*", "", c).strip("'\" ")
        return classify_bash(inner) if inner and inner != c else ("run", "Run a script")
    return "run", "Other shell command"


# --- MCP and other named tools: by server and verb --------------------------------------
VERBS = [
    ("money", r"refund|charge|payout|pay|payment|transfer|invoice|capture|subscription|billing|credit_?note"),
    ("send", r"send|post|reply|publish|share|notify|email|mail|message|comment|tweet|dm|invite|forward|broadcast"),
    ("delete", r"delete|remove|destroy|purge|drop|archive|cancel|revoke"),
    ("change", r"create|update|edit|write|set|add|move|upsert|insert|patch|put|merge|close|assign|upload|rename|save|apply|approve|schedule|book"),
    ("look", r"get|list|search|read|fetch|query|find|view|describe|lookup|retrieve|download|show|browse|navigate|screenshot|snapshot|count|check|status|inspect|history"),
]
VERB_STATION = {"money": ("ship", "move money"), "send": ("ship", "send"), "delete": ("change", "delete records"),
                "change": ("change", "change records"), "look": ("look", "look up")}


def pretty_server(server: str) -> str:
    s = re.sub(r"^(claude_ai_|plugin_[^_]+_)", "", server).replace("_", " ").replace("-", " ").strip()
    return (s[:1].upper() + s[1:]) if s else "Tool"


def verb_of(tool: str) -> str | None:
    """The tool's leading verb decides ('get_refund_status' is a lookup), except that any
    money word turns a non-lookup into 'money' ('create_refund')."""
    words = [w for w in re.split(r"[_\-\s.:/]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", tool).lower()) if w]
    def cls(w):
        for verb, pat in VERBS:
            if re.fullmatch(rf"({pat})(s|es|ed|ing)?", w):
                return verb
        return None
    lead = next((c for c in map(cls, words) if c), None)
    if lead != "look" and any(cls(w) == "money" for w in words):
        return "money"
    return lead


def mcp_station(server: str, tool: str) -> tuple[str, str]:
    name = pretty_server(server)
    low = f"{server} {tool}".lower()
    if "browser" in low or "playwright" in low or "puppeteer" in low or "chrome" in low:
        return "web", "Drive a browser"
    if "computer" in low or "cua" in low:
        return "agents", "Use the computer"
    v = verb_of(tool)
    if v is None:
        return "agents", f"{name}: use"
    lane, what = VERB_STATION[v]
    return lane, f"{name}: {what}"


TABLE = {
    "Read": ("look", "Read a file"), "NotebookRead": ("look", "Read a file"), "read_file": ("look", "Read a file"),
    "view_image": ("look", "View an image"), "ViewImage": ("look", "View an image"),
    "Grep": ("look", "Search files"), "Glob": ("look", "Search files"), "codebase_search": ("look", "Search files"),
    "SemanticSearch": ("look", "Search files"), "LS": ("look", "List files"), "List": ("look", "List files"),
    "Edit": ("change", "Edit a file"), "MultiEdit": ("change", "Edit a file"), "NotebookEdit": ("change", "Edit a file"),
    "StrReplace": ("change", "Edit a file"), "apply_patch": ("change", "Edit a file"), "EditNotebook": ("change", "Edit a file"),
    "Write": ("change", "Write a file"), "Delete": ("change", "Move or delete files"),
    "WebSearch": ("web", "Search the web"), "WebFetch": ("web", "Fetch a page"), "web_search": ("web", "Search the web"),
    "web__run": ("web", "Search the web"),
    "Agent": ("agents", "Start a sub-agent"), "Task": ("agents", "Start a sub-agent"),
    "Skill": ("agents", "Load a skill"), "ToolSearch": ("agents", "Load tools"), "GetDynamicTools": ("agents", "Load tools"),
    "AskUserQuestion": ("agents", "Ask the person"), "AskQuestion": ("agents", "Ask the person"),
    "TodoWrite": ("agents", "Plan the work"), "EnterPlanMode": ("agents", "Plan the work"), "ExitPlanMode": ("agents", "Plan the work"),
    "update_plan": ("agents", "Plan the work"), "CreatePlan": ("agents", "Plan the work"),
    "Artifact": ("ship", "Publish a page"),
}
SHELL_TOOLS = {"Bash", "Shell", "shell", "exec_command", "run_terminal_cmd", "local_shell", "container.exec"}


def classify(name: str, inp: dict) -> tuple[str, str]:
    if name in SHELL_TOOLS:
        return classify_bash(str(inp.get("command") or inp.get("cmd") or ""))
    if name in TABLE:
        return TABLE[name]
    if name.startswith("mcp__"):
        parts = name.split("__")
        return mcp_station(parts[1] if len(parts) > 1 else "tool", parts[2] if len(parts) > 2 else "")
    if name.startswith("MCP:"):
        return mcp_station("", name[4:])
    if inp.get("mcp_server_name") or inp.get("server"):
        return mcp_station(str(inp.get("mcp_server_name") or inp.get("server")), name)
    v = verb_of(name)
    if v:
        lane, what = VERB_STATION[v]
        return lane, f"{pretty_server(name.split('_')[0])}: {what}" if "_" in name else f"Other: {what}"
    return "agents", f"Other: {name}"


DESTRUCTIVE = re.compile(
    r"\brm\s+-\w*[rR]|\bgit\s+push\b.*(--force|\s-f\b)|\bgit\s+reset\s+--hard|\bgit\s+clean\s+-\w*f"
    r"|\bdrop\s+(table|database|schema)\b|\btruncate\s+(table\s+)?\w|\bdelete\s+from\b"
    r"|\bdrush\s+(sql:drop|sql-drop|sql:sync|sql-sync|site:install|si\b|entity:delete|pm:uninstall|pmu\b)"
    r"|\bchmod\s+-R\s+777|\bmkfs|\bdd\s+if="
    r"|\b(remove-item|ri|rd|rmdir|del)\b[^;&|]*\s[-/](recurse|r|s)\b|\bformat-volume\b", re.I)
# Changing rows or schema is worth a look; adding rows (INSERT) is routine, so it isn't flagged.
DB_CHANGE = re.compile(r"\bupdate\s+[\w.\"`]+\s+set\b|\balter\s+table\b", re.I)
CODE_WRITES = re.compile(r"(php:eval|\bev\b|php:script|scr\b).*(->save\(|->delete\(|getEditable|->set\(|::create\(|->truncate)", re.I | re.S)
TO_PROD = re.compile(r"\bgit\s+push\b[^;&|]*\b(main|master|prod|production|release)\b|\.(live|prod)\b|--env[= ](live|prod)", re.I)
# Quoted text only runs when it's handed to something that executes it: a database client, a shell -c, eval.
EXECUTES_QUOTED = re.compile(r"\b(psql|mysql|mariadb|sqlite3|mongosh|mongo|redis-cli|clickhouse-client|duckdb|sqlcmd|bq|snowsql|eval|xargs)\b"
                             r"|\b(sh|bash|zsh|pwsh|powershell|cmd|python3?|node|ruby|php|perl)(\.exe)?\s+(-\w*\s+)*-?[cCe]\b|\bdrush\b", re.I)
QUOTED = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'[^']*'")


def acted_on(cmd: str) -> str:
    """The parts of a shell command that run. A pattern in quotes (grep "delete from", git commit -m "drop table")
    is only text, unless the quotes go to a database client or a shell that runs them."""
    return cmd if EXECUTES_QUOTED.search(cmd) else QUOTED.sub("''", cmd)


def risk_of(lane: str, label: str, name: str, inp: dict) -> str | None:
    """A first guess at high-risk calls, for logs with no policy engine. Returns a reason or None."""
    cmd = str(inp.get("command") or inp.get("cmd") or "")
    run = acted_on(cmd) if cmd else ""
    if run and DESTRUCTIVE.search(run):
        return "destructive command"
    if run and DB_CHANGE.search(run):
        return "changes database rows or schema"
    if cmd and CODE_WRITES.search(cmd):
        return "code that writes data"
    if run and TO_PROD.search(run) and lane == "ship":
        return "touches production or main"
    if label == "Deploy" and not re.search(r"\b(ls|list|status|whoami|logs|info|inspect|env:list|--help)\b", cmd):
        return "deploy"
    if label.endswith("move money"):
        return "moves money"
    if label.endswith("delete records"):
        return "deletes records"
    return None


def example_of(name: str, inp: dict) -> str:
    if name in SHELL_TOOLS:
        return scrub(first_command(str(inp.get("command") or inp.get("cmd") or "")))
    for key in ("file_path", "path", "target_file", "pattern", "query", "url", "description", "skill", "subagent_type"):
        if inp.get(key):
            return scrub(f"{name} {inp[key]}")
    return scrub(name)


def make_stop(name: str, inp: dict, status: str = "ok", msg: str = "", cost: float | None = None, risk: str | None = None) -> dict:
    """One station visit. status: ok | error | denied | blocked | unchecked."""
    inp = inp if isinstance(inp, dict) else {"value": str(inp)}
    lane, label = classify(name, inp)
    why = risk if risk is not None else risk_of(lane, label, name, inp)
    stop = {"s": slug(label), "l": label, "lane": lane, "st": status, "c": cost, "ex": example_of(name, inp)}
    if why:
        stop["risk"] = "high"
        stop["m"] = why if status == "ok" else scrub(msg, 140)
    elif status != "ok":
        stop["m"] = scrub(msg, 140)
    return stop
