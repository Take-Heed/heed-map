"""One small sample log per format, so a change in any agent's log format shows up as a failing test.

Run: python3 -m unittest discover -s tests   (from the repo root, with src/ on the path)
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from heed_map.classify import classify, risk_of  # noqa: E402
from heed_map.report import build  # noqa: E402
from heed_map.sources import claude_code, codex, cursor, heed_audit, otel  # noqa: E402


def write_jsonl(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(encoding="utf-8", data="\n".join(json.dumps(r) for r in rows) + "\n")


class Classify(unittest.TestCase):
    def test_non_coding_tools_get_verbs(self):
        self.assertEqual(classify("mcp__stripe__create_refund", {}), ("ship", "Stripe: move money"))
        self.assertEqual(classify("mcp__stripe__get_refund_status", {}), ("look", "Stripe: look up"))
        self.assertEqual(classify("mcp__claude_ai_Gmail__send_email", {}), ("ship", "Gmail: send"))
        self.assertEqual(classify("mcp__zendesk__delete_ticket", {}), ("change", "Zendesk: delete records"))

    def test_shell(self):
        self.assertEqual(classify("Bash", {"command": "cd x && git push origin main"}), ("ship", "Git push"))
        self.assertEqual(classify("exec_command", {"command": "pytest -q"}), ("run", "Run tests"))

    def test_risk_is_about_writes(self):
        self.assertIsNone(risk_of("run", "Drupal admin (drush)", "Bash", {"command": "drush sqlq 'SELECT 1'"}))
        self.assertIsNotNone(risk_of("change", "Move or delete files", "Bash", {"command": "rm -rf build"}))
        self.assertIsNotNone(risk_of("ship", "Stripe: move money", "mcp__stripe__create_refund", {}))
        self.assertIsNotNone(risk_of("change", "Move or delete files", "shell", {"command": "Remove-Item -Recurse -Force build"}))
        self.assertIsNotNone(risk_of("change", "Move or delete files", "shell", {"command": "rd /s /q build"}))
        self.assertIsNone(risk_of("change", "Move or delete files", "shell", {"command": "Remove-Item notes.txt"}))


class WindowsPaths(unittest.TestCase):
    def test_scrub_hides_windows_home(self):
        from heed_map.util import scrub
        for raw in (r"type C:\Users\alice\dev\app\x.py", "cat C:/Users/alice/dev/app/x.py", r"c:\users\alice\x"):
            self.assertNotIn("alice", scrub(raw), raw)

    def test_project_of_windows(self):
        from heed_map.util import project_of
        self.assertEqual(project_of(r"C:\Users\alice\dev\acme\api\src\x.py"), "acme/api")
        self.assertEqual(project_of("C:/Users/alice/Documents/notes.md"), "Documents")
        self.assertIsNone(project_of(r"C:\Users\alice\.claude\projects\x.jsonl"))


class PowerShell(unittest.TestCase):
    def test_powershell_commands_get_stations(self):
        self.assertEqual(classify("shell", {"command": "Get-Content src\\app.py"}), ("look", "Peek in the shell"))
        self.assertEqual(classify("shell", {"command": "Select-String -Path *.py -Pattern TODO"}), ("look", "Search files"))
        self.assertEqual(classify("shell", {"command": "Remove-Item -Recurse build"}), ("change", "Move or delete files"))
        self.assertEqual(classify("shell", {"command": "powershell -NoProfile -Command \"Get-ChildItem\""}), ("look", "List files"))
        self.assertEqual(classify("shell", {"command": "pwsh -c 'git push origin main'"}), ("ship", "Git push"))


class Cli(unittest.TestCase):
    """The other tests never import cli.py, so 0.1.2 shipped with an IndentationError there."""

    def test_command_starts(self):
        import os
        import subprocess
        env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
        out = subprocess.run([sys.executable, "-m", "heed_map", "--version"], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(out.returncode, 0, out.stderr)
        from heed_map import __version__
        self.assertIn(__version__, out.stdout)

    def test_version_matches_pyproject(self):
        import re
        from heed_map import __version__
        pyproject = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
        self.assertEqual(re.search(r'^version = "([^"]+)"', pyproject, re.M).group(1), __version__)


class Sources(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_claude_code(self):
        root = self.tmp / "projects"
        write_jsonl(root / "-Users-a-dev-shop" / "s1.jsonl", [
            {"type": "user", "cwd": "/Users/a/dev/shop", "timestamp": "2026-12-01T10:00:00Z", "message": {"content": "fix the tests"}},
            {"type": "assistant", "timestamp": "2026-12-01T10:00:05Z", "message": {"id": "m1", "model": "claude-sonnet-5-5",
             "usage": {"input_tokens": 1000, "output_tokens": 100}, "content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "pytest"}}]}},
            {"type": "user", "timestamp": "2026-12-01T10:00:09Z", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": "1 failed"}]}},
        ])
        d = claude_code.load([root])
        self.assertEqual(len(d["trains"]), 1)
        t = d["trains"][0]
        self.assertEqual((t["project"], t["prompt"]), ("shop", "fix the tests"))
        self.assertEqual((t["stops"][0]["l"], t["stops"][0]["st"]), ("Run tests", "error"))
        self.assertAlmostEqual(t["cost"], (1000 * 2 + 100 * 10) / 1e6, places=6)

    def test_missing_prices_are_not_zero(self):
        self.test_claude_code()
        root = self.tmp / "projects"
        path = next(root.rglob("*.jsonl"))
        path.write_text(path.read_text().replace("claude-sonnet-5-5", "unknown-provider"))
        t = claude_code.load([root])["trains"][0]
        self.assertIsNone(t["cost"])
        self.assertIsNone(t["stops"][0]["c"])

        self.test_otel()
        path = next((self.tmp / "otel").glob("*.jsonl"))
        original = path.read_text()
        for replacement, expected in [("other", None), ("cost_usd", 0.0)]:
            path.write_text(original.replace("cost_usd", replacement).replace("0.02", "0.0"))
            t = otel.load([path.parent])["trains"][0]
            self.assertEqual(t["cost"], expected)
            self.assertEqual(t["stops"][0]["c"], expected)

    def test_codex_exec_cell(self):
        root = self.tmp / "sessions"
        write_jsonl(root / "2026" / "12" / "01" / "rollout-x.jsonl", [
            {"timestamp": "2026-12-01T10:00:00Z", "type": "turn_context", "payload": {"cwd": "/Users/a/dev/shop"}},
            {"timestamp": "2026-12-01T10:00:01Z", "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "UserMessage", "content": [{"type": "text", "text": "list files"}]}}},
            {"timestamp": "2026-12-01T10:00:02Z", "type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec", "call_id": "c1",
             "input": 'text(await tools.exec_command({cmd:"ls -la"})); await tools.apply_patch("*** Begin Patch\\n*** Update File: a.py\\n")'}},
            {"timestamp": "2026-12-01T10:00:03Z", "type": "response_item", "payload": {"type": "custom_tool_call_output", "call_id": "c1", "output": [{"type": "input_text", "text": "{\"exit_code\":0}"}]}},
        ])
        t = codex.load([root])["trains"][0]
        self.assertEqual([s["l"] for s in t["stops"]], ["List files", "Edit a file"])
        self.assertEqual((t["project"], t["prompt"]), ("shop", "list files"))

    def test_cursor_transcript(self):
        root = self.tmp / "cursor"
        write_jsonl(root / "Users-a-dev-shop" / "agent-transcripts" / "abc" / "abc.jsonl", [
            {"role": "user", "message": {"content": [{"type": "text", "text": "<timestamp>Friday, Oct 30, 2026, 10:18 AM (UTC-4)</timestamp>\n<user_query>\nwhy is it slow\n</user_query>"}]}},
            {"role": "assistant", "message": {"content": [{"type": "tool_use", "name": "Shell", "input": {"command": "rg slow"}}, {"type": "tool_use", "name": "Read", "input": {"path": "/Users/a/dev/shop/app.py"}}]}},
        ])
        t = cursor.load([root])["trains"][0]
        self.assertEqual(t["prompt"], "why is it slow")
        self.assertEqual(t["when"][:16], "2026-10-30T14:18")
        self.assertEqual([s["l"] for s in t["stops"]], ["Search files", "Read a file"])

    def test_heed_audit(self):
        f = self.tmp / "heed_audit.jsonl"
        base = {"decision": "allow", "reason": "No policy match", "classification": {"risk_level": "none"}}
        write_jsonl(f, [
            {**base, "timestamp": 1796566000, "tool_call": {"tool_name": "Shell", "args": {"command": "git push"}, "agent_id": "cursor", "session_id": "s"}},
            {**base, "timestamp": 1796566001, "tool_call": {"tool_name": "MCP:browser_click", "args": {"x": 1}, "agent_id": "cursor", "session_id": "s"}},
            {**base, "timestamp": 1796566002, "tool_call": {"tool_name": "browser_click", "args": {"x": 1}, "agent_id": "cursor", "session_id": "s"}},
            {**base, "timestamp": 1796566003, "reason": "classification_timeout — fail open", "tool_call": {"tool_name": "Read", "args": {"file_path": "/x"}, "agent_id": "cursor", "session_id": "s"}},
        ])
        t = heed_audit.load([f])["trains"][0]
        self.assertEqual(len(t["stops"]), 3)  # the duplicate MCP row is dropped
        self.assertEqual(t["stops"][2]["st"], "unchecked")

    def test_otel(self):
        def kv(k, v):
            return {"key": k, "value": {"doubleValue": v} if isinstance(v, float) else {"stringValue": v}}
        def rec(name, t, **a):
            return {"body": {"stringValue": f"claude_code.{name}"}, "attributes": [kv(k, v) for k, v in {"event.name": name, "event.timestamp": t, "prompt.id": "p1", **a}.items()]}
        f = self.tmp / "otel" / "2026-12-06.jsonl"
        write_jsonl(f, [{"resourceLogs": [{"scopeLogs": [{"logRecords": [
            rec("user_prompt", "2026-12-06T14:00:00Z", prompt="refund it"),
            rec("api_request", "2026-12-06T14:00:01Z", request_id="r1", cost_usd=0.02),
            rec("tool_result", "2026-12-06T14:00:02Z", request_id="r1", tool_name="mcp__stripe__create_refund", success="true"),
            rec("tool_decision", "2026-12-06T14:00:03Z", tool_name="mcp__gmail__send_email", decision="reject", source="user_reject"),
        ]}]}]}])
        t = otel.load([f.parent])["trains"][0]
        self.assertEqual(t["prompt"], "refund it")
        self.assertEqual([(s["l"], s["st"]) for s in t["stops"]], [("Stripe: move money", "ok"), ("Gmail: send", "denied")])
        self.assertAlmostEqual(t["cost"], 0.02)
        self.assertEqual(t["stops"][0].get("risk"), "high")

    def test_report_builds_and_redacts(self):
        self.test_otel()
        d = otel.load([self.tmp / "otel"])
        out = self.tmp / "map.html"
        info = build([d], out, redact=True)
        html = out.read_text(encoding="utf-8")
        self.assertEqual(info["trains"], 1)
        self.assertNotIn("refund it", html)
        self.assertIn("Wix Madefor Display", html)
        self.assertNotIn("fonts.googleapis", html)


if __name__ == "__main__":
    unittest.main()
