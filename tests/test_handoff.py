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

    def test_invalid_timeline(self):
        for steps, message in [([], "at least one"), ({}, "at least one"),
                               (self.timeline["steps"][::-1], "strictly increasing")]:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                build({**self.timeline, "steps": steps}, self.recovery)

    def test_rejects_mismatched_verification(self):
        verify = self.timeline["steps"][-1]["verification"]
        for key, value in [
            ("status", "mismatch"), ("recorded_decision", "proceed"),
            ("replayed_decision", "proceed"), ("differences", ["decision"]),
        ]:
            with self.subTest(key=key), patch.dict(verify, {key: value}):
                with self.assertRaisesRegex(ValueError, "verified replay"):
                    build(self.timeline, self.recovery)
        step = self.timeline["steps"][-1]
        step["decision"]["decision"] = "invalid"
        with self.assertRaisesRegex(ValueError, "verified replay"):
            build(self.timeline, self.recovery)
        step["decision"].update(decision="roll_back", evaluated_at="2026-12-20T03:34:00Z")
        with self.assertRaisesRegex(ValueError, "verified replay"):
            build(self.timeline, self.recovery)

    def test_invalid_recovery(self):
        for changes, message in [
            ({"rollback_decision_at": "2026-12-20T03:34:00Z"}, "latest ROLL BACK"),
            ({"rollback_completed_at": "2026-12-20T03:43:00Z"}, "latest ROLL BACK"),
            ({"rollback_decision_at": None}, "UTC offset"),
            ({"rollback_decision_at": "2026-12-20T03:35:00"}, "UTC offset"),
            ({"checks": {}}, "baseline checks"), ({"checks": []}, "baseline checks"),
            ({"checks": {" ": {"status": "pass", "reason": "OK"}}}, "invalid recovery check"),
            ({"checks": {"x": {"status": "bad", "reason": "OK"}}}, "invalid recovery check"),
            ({"checks": {"x": {"status": "pass", "reason": None}}}, "invalid recovery check"),
            ({"outcome": "pending"}, "inconsistent"),
        ]:
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, message):
                build(self.timeline, {**self.recovery, **changes})

    def test_all_checks_pending_and_markup(self):
        source = read_json(EXAMPLES / "pending.json")
        check = source["checks"]["Site B routing neighbor"]
        source["checks"] = {"[Site B] <neighbor>": check}
        text = markdown(build(self.timeline, source))
        self.assertIn("None confirmed.", text)
        self.assertIn(r"\[Site B\] &lt;neighbor&gt;", text)

    def test_duplicate_json_exits_two(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.json"
            path.write_text('{"steps":0,"steps":1}')
            with contextlib.redirect_stderr(io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(["--timeline", str(path), "--recovery", str(EXAMPLES / "pending.json")]), 2)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("duplicate JSON key", err.getvalue())
