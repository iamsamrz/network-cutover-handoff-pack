import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from handoff import build, main, markdown, read_json

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.timeline = read_json(EXAMPLES / "timeline-report.json")
        self.recovery = read_json(EXAMPLES / "recovered.json")

    def test_demo_formats_and_actionable_open_items(self):
        for outcome, title, status, action in [
            ("pending", "PENDING VERIFICATION", "pending", "Collect a fresh"),
            ("incomplete", "RECOVERY INCOMPLETE", "fail", "Investigate the mismatch"),
            ("recovered", "RECOVERED", None, "No open recovery items."),
        ]:
            with self.subTest(outcome=outcome):
                args = ["--timeline", str(EXAMPLES / "timeline-report.json"),
                        "--recovery", str(EXAMPLES / f"{outcome}.json")]
                result = subprocess.run([sys.executable, str(ROOT / "handoff.py"), *args],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                for fmt in ("markdown", "json"):
                    with contextlib.redirect_stdout(io.StringIO()) as out:
                        self.assertEqual(main([*args, "--format", fmt]), 0)
                    if fmt == "markdown":
                        self.assertEqual(result.stdout, out.getvalue())
                        self.assertIn(f"**{title}**", result.stdout)
                        self.assertIn(action, result.stdout)
                        self.assertLess(result.stdout.index("**PROCEED**"), result.stdout.index("**HOLD**"))
                        self.assertLess(result.stdout.index("**HOLD**"), result.stdout.index("**ROLL BACK**"))
                        self.assertIn("Rollback completed: 2026-12-20T03:38:00+00:00", result.stdout)
                        self.assertIn("- Site A uplink", result.stdout)
                    else:
                        report = json.loads(out.getvalue())
                        self.assertEqual(report["outcome"], outcome)
                        self.assertEqual(report["evaluated_at"], "2026-12-20T03:42:00+00:00")
                        if status is None:
                            self.assertEqual(report["open_items"], [])
                        else:
                            item, = report["open_items"]
                            self.assertEqual((item["check"], item["status"], item["expected"]),
                                             ("Site B routing neighbor", status, "established"))
                            self.assertEqual(item["observed"], "down" if status == "fail" else "established")
                            self.assertIn(action, item["action"])
