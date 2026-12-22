import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from heed_map import report
from heed_map.sources import heed_audit

class PolicyTest(unittest.TestCase):
    def test_decisions(self):
        cases = [
            ("allow", {"rule_id":"R1","reason":"Approved by reviewer under rule R1"}, "approved", 0),
            ("allow", {"policy_match":{"policy_name":"deploy"}}, "matched", 0),
            ("allow", {"reason":"No policy match","policy_match":None}, "unmatched", 1),
            ("allow", {}, "unknown", 1),
            ("allow", {"policy_match": None, "rule_id": "classifier"}, "unknown", 1),
            ("allow", {"reason": "Approved by reviewer?"}, "unknown", 1),
            ("allow", {"reason": "Human approved"}, "approved", 0),
            ("allow", {"reason": "Auto-approved by policy"}, "matched", 0),
            ("allow", {"policy_match": {"mode": "shadow"}}, "shadow", 1),
            ("allow", {"reason":"API error — fail open"}, None, 4),
            ("pending", {}, None, 5), ("gate", {}, None, 5),
            ("block", {}, None, 3), ("shadow", {}, "shadow", 1),
            ("grace", {}, "grace", 0), ("other", {}, None, 6),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/"audit.jsonl"
            dst = Path(tmp)/"report.html"
            rows = [dict(timestamp=1700000000+i, decision=d,
                         classification=dict(risk_level="high",rule_id="pattern"),
                         tool_call=dict(tool_name="Bash",args=dict(command="git push secretCanary")), **fields)
                    for i,(d,fields,_,_) in enumerate(cases)]
            src.write_text("".join(json.dumps(row)+"\n" for row in rows))
            result = report.build([heed_audit.load([src])],dst,redact=True)
            if shutil.which("node"):
                subprocess.run(["node", str(Path(__file__).with_name("test_review.cjs")), str(dst)],
                               check=True, stdout=subprocess.PIPE)
            html = dst.read_text(encoding="utf-8")
            self.assertNotIn("secretCanary",html)
            self.assertEqual(result["flags"],11)
            data = json.JSONDecoder().raw_decode(html.split("const DATA = ")[1])[0]
            stops = data["trains"][0]["stops"]
            self.assertEqual(len(stops),len(cases))
            for case, (_,code,_,risk,policy) in zip(cases,stops):
                with self.subTest(case=case):
                    self.assertEqual((policy,code or risk),case[2:])

if __name__ == "__main__":
    unittest.main()
