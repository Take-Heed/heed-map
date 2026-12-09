"""Bad inputs, secrets, risk rules, prices and the OpenTelemetry receiver (from the 2026-12-09 audit).

Run: python3 -m unittest discover -s tests
"""
import gzip
import http.client
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from heed_map import cli  # noqa: E402
from heed_map.classify import risk_of  # noqa: E402
from heed_map.sources import claude_code, codex, cursor, heed_audit, otel  # noqa: E402
from heed_map.util import read_jsonl, scrub  # noqa: E402


def write_jsonl(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(encoding="utf-8", data="\n".join(r if isinstance(r, str) else json.dumps(r) for r in rows) + "\n")


def run_cli(*args):
    import os
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "HOME": tempfile.gettempdir(), "USERPROFILE": tempfile.gettempdir(), "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, "-m", "heed_map", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=60)


class Secrets(unittest.TestCase):
    def test_common_keys_are_scrubbed(self):
        cases = {
            "stripe sk_live_51HxAbCdEfGhIjKlMnOp": "51HxAbCd",
            "rk_live_abcdefghijklmnop12": "abcdefghijkl",
            "key AIzaSyA1234567890abcdefghijklmnopqrstu": "1234567890abc",
            "glpat-abcdefghij1234567890": "abcdefghij123",
            "-----BEGIN RSA PRIVATE KEY-----MIIEabc": "MIIEabc",
            "postgres://admin:hunter2@db/x": "hunter2",
            "export DATABASE_URL=postgresql://u:s3cret@h/d": "s3cret",
            "Authorization: Bearer abc.defghijk": "abc.defghijk",
            'curl -H "Authorization: Bearer tok_123456"': "tok_123456",
            "sk-ant-api03-abcdefghijklmnop": "abcdefghijkl",
        }
        for raw, secret in cases.items():
            self.assertNotIn(secret, scrub(raw, 400), raw)

    def test_ordinary_text_survives(self):
        self.assertEqual(scrub("git push origin main"), "git push origin main")
        self.assertEqual(scrub("pytest -q tests/test_api.py"), "pytest -q tests/test_api.py")


class BadInput(unittest.TestCase):
    def test_non_object_lines_are_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.jsonl"
            write_jsonl(p, ["[]", '"x"', "not json", {"ok": 1}])
            self.assertEqual(read_jsonl(p), [{"ok": 1}])

    def test_every_reader_survives_odd_lines(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            write_jsonl(d / "cc/proj/s.jsonl", ["[]", '"x"'])
            write_jsonl(d / "cx/rollout-x.jsonl", ["[]"])
            write_jsonl(d / "cu/p/agent-transcripts/a/a.jsonl", ["[]"])
            write_jsonl(d / "ot/x.jsonl", ["[]"])
            write_jsonl(d / "audit.jsonl", ["[]"])
            claude_code.load([d / "cc"])
            codex.load([d / "cx"])
            cursor.load([d / "cu"])
            otel.load([d / "ot"])
            heed_audit.load([d / "audit.jsonl"])

    def test_audit_log_with_text_timestamps(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.jsonl"
            write_jsonl(p, [
                {"timestamp": "2026-12-08T10:00:00Z", "decision": "allow", "tool_call": {"tool_name": "Bash", "args": {"command": "ls"}, "session_id": "s1"}},
                {"timestamp": 1765188060, "decision": "allow", "tool_call": {"tool_name": "Bash", "args": {"command": "rm -rf build"}, "session_id": "s1"}},
            ])
            data = heed_audit.load([p], since=1)
            self.assertEqual(sum(len(t["stops"]) for t in data["trains"]), 2)

    def test_missing_path_is_a_clear_error(self):
        missing = str(Path(tempfile.gettempdir()) / "heed-map-no-such-folder")
        r = run_cli("--claude", missing, "--no-open")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn(missing, r.stderr)

    def test_unknown_source_name(self):
        r = run_cli("--only", "claud", "--no-open")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("claud", r.stderr)
        self.assertIn("claude", r.stderr)

    def test_empty_folder_message_names_the_folder(self):
        with tempfile.TemporaryDirectory() as d:
            r = run_cli("--codex", d, "--no-open")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn(d, r.stderr)
            self.assertNotIn("in that range", r.stderr)


class Since(unittest.TestCase):
    def test_units_follow_common_cli_conventions(self):
        now = time.time()
        self.assertAlmostEqual(now - cli.parse_since("30m"), 30 * 60, delta=5)
        self.assertAlmostEqual(now - cli.parse_since("12h"), 12 * 3600, delta=5)
        self.assertAlmostEqual(now - cli.parse_since("7d"), 7 * 86400, delta=5)
        self.assertAlmostEqual(now - cli.parse_since("2w"), 14 * 86400, delta=5)
        self.assertAlmostEqual(now - cli.parse_since("7 days"), 7 * 86400, delta=5)
        self.assertGreater(cli.parse_since("2026-11-01"), 0)

    def test_bad_value_explains(self):
        with self.assertRaises(SystemExit) as e:
            cli.parse_since("5y")
        self.assertIn("7d", str(e.exception))


class SubAgents(unittest.TestCase):
    def test_sub_agent_without_calls_keeps_order(self):
        def tu(i, name, inp, ts, mid):
            return {"type": "assistant", "timestamp": ts, "message": {"id": mid, "content": [{"type": "tool_use", "id": i, "name": name, "input": inp}]}}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "proj"
            write_jsonl(p / "s1.jsonl", [
                {"type": "user", "timestamp": "2026-12-08T10:00:00.000Z", "message": {"content": "run two helpers"}},
                tu("a", "Task", {"description": "A"}, "2026-12-08T10:00:01.000Z", "m1"),
                tu("b", "Task", {"description": "B"}, "2026-12-08T10:00:02.000Z", "m2"),
            ])
            write_jsonl(p / "s1/subagents/agent-a.jsonl", [{"type": "assistant", "timestamp": "2026-12-08T10:00:01.500Z", "message": {"id": "x", "content": [{"type": "text", "text": "answer"}]}}])
            write_jsonl(p / "s1/subagents/agent-b.jsonl", [tu("c", "Bash", {"command": "rm -rf build"}, "2026-12-08T10:00:03.000Z", "y")])
            t = claude_code.load([Path(d)])["trains"][0]
            self.assertEqual([(b["at"], [s["ex"] for s in b["stops"]]) for b in t["branches"]], [(1, ["rm -rf build"])])


class Risk(unittest.TestCase):
    def flag(self, cmd, lane="run", label="Other shell command"):
        return risk_of(lane, label, "Bash", {"command": cmd})

    def test_destructive_still_flagged(self):
        for cmd in ("rm -rf build", "ls && rm -rf build", "psql -c 'DROP TABLE users'", "echo 'DELETE FROM t' | psql",
                    "sqlite3 app.db 'delete from orders'", "git push --force origin main", "bash -c 'rm -rf /tmp/x'"):
            self.assertIsNotNone(self.flag(cmd), cmd)

    def test_updates_flagged_as_data_changes(self):
        self.assertIn("database", self.flag("psql -c \"UPDATE users SET admin = true\""))

    def test_mentions_and_inserts_not_flagged(self):
        for cmd in ('grep -rn "delete from" src', 'git commit -m "drop table cleanup"', "rg 'rm -rf' docs",
                    "psql -c \"INSERT INTO log VALUES (1)\""):
            self.assertIsNone(self.flag(cmd), cmd)


class Prices(unittest.TestCase):
    def test_defaults_match_published_rates(self):
        self.assertEqual(claude_code.price_for("claude-opus-5-5")[:3], (4, 20, 0.20))
        self.assertEqual(claude_code.price_for("claude-opus-4-5-20251101")[:3], (5, 25, 0.50))

    def test_haiku_long_prompts_cost_more(self):
        short = claude_code.message_cost("claude-haiku-5-5", {"input_tokens": 1000, "output_tokens": 1000})
        long = claude_code.message_cost("claude-haiku-5-5", {"input_tokens": 150_000, "output_tokens": 1000})
        self.assertAlmostEqual(short, (1000 * 0.10 + 1000 * 0.50) / 1e6)
        self.assertAlmostEqual(long, (150_000 * 0.50 + 1000 * 2.50) / 1e6)

    def test_own_prices_file_overrides(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "prices.json"
            f.write_text(json.dumps({"claude-opus-5-5": {"input": 1, "output": 2}}), encoding="utf-8")
            claude_code.set_prices(claude_code.load_prices(f))
            try:
                self.assertAlmostEqual(claude_code.message_cost("claude-opus-5-5", {"input_tokens": 1e6, "output_tokens": 1e6}), 3.0)
            finally:
                claude_code.set_prices(None)

    def test_bad_prices_file_is_a_clear_error(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "prices.json"
            f.write_text('{"claude-opus-5-5": {"input": "cheap"}}', encoding="utf-8")
            with self.assertRaises(SystemExit) as e:
                claude_code.load_prices(f)
            self.assertIn("input", str(e.exception))

    def test_prices_command_lists_sources(self):
        r = run_cli("prices")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("claude-opus-5-5", r.stdout)
        self.assertIn("https://", r.stdout)

    def test_no_cost_hides_costs(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            write_jsonl(d / "cc/proj/s.jsonl", [
                {"type": "user", "timestamp": "2026-12-08T10:00:00.000Z", "message": {"content": "hi"}},
                {"type": "assistant", "timestamp": "2026-12-08T10:00:01.000Z", "message": {"id": "m", "model": "claude-opus-5-5", "usage": {"input_tokens": 1000, "output_tokens": 10},
                 "content": [{"type": "tool_use", "id": "t", "name": "Read", "input": {"file_path": "x.py"}}]}},
            ])
            out = d / "map.html"
            r = run_cli("--claude", str(d / "cc"), "--no-cost", "--no-open", "-o", str(out))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('"hasCost":false', out.read_text(encoding="utf-8"))


class DefaultOutput(unittest.TestCase):
    def test_map_goes_to_temp_folder_not_cwd(self):
        self.assertTrue(str(cli.default_out()).startswith(tempfile.gettempdir()))


class Receiver(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.out = Path(self.dir.name)
        self.httpd = otel.serve("127.0.0.1", 0, self.out, quiet=True)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.dir.cleanup()

    def post(self, body, headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("POST", "/v1/logs", body=body, headers=headers)
        r = c.getresponse()
        return r.status, r.read().decode()

    def saved(self):
        return [json.loads(l) for p in self.out.glob("*.jsonl") for l in p.read_text(encoding="utf-8").splitlines()]

    PAYLOAD = {"resourceLogs": [{"scopeLogs": [{"logRecords": [{"body": {"stringValue": "x"}}]}]}]}

    def test_chunked_body_is_kept(self):
        body = json.dumps(self.PAYLOAD).encode()
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.putrequest("POST", "/v1/logs")
        c.putheader("Content-Type", "application/json")
        c.putheader("Transfer-Encoding", "chunked")
        c.endheaders()
        c.send(b"%x\r\n%s\r\n0\r\n\r\n" % (len(body), body))
        self.assertEqual(c.getresponse().status, 200)
        self.assertEqual(self.saved(), [self.PAYLOAD])

    def test_gzip_body_is_kept(self):
        status, _ = self.post(gzip.compress(json.dumps(self.PAYLOAD).encode()), {"Content-Type": "application/json", "Content-Encoding": "gzip"})
        self.assertEqual(status, 200)
        self.assertEqual(self.saved(), [self.PAYLOAD])

    def test_non_object_payload_is_refused_clearly(self):
        status, text = self.post(b"[1,2]", {"Content-Type": "application/json"})
        self.assertEqual(status, 400)
        self.assertIn("resourceLogs", text)
        self.assertEqual(self.saved(), [])

    def test_oversized_body_is_refused(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.putrequest("POST", "/v1/logs")
        c.putheader("Content-Type", "application/json")
        c.putheader("Content-Length", str(otel.MAX_BODY + 1))
        c.endheaders()
        self.assertEqual(c.getresponse().status, 413)


if __name__ == "__main__":
    unittest.main()
