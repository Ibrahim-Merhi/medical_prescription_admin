import json
from pathlib import Path
import tempfile
import unittest

from medical_prescription_admin.omnisync_report import collect, read_report


class OmniSyncReportTests(unittest.TestCase):
    def test_sanitized_cron_history(self):
        with tempfile.TemporaryDirectory() as working:
            root = Path(working)
            (root / "cron.log").write_text(
                "IndentationError: fixture-secret\n"
                "2026-12-03 02:00:00 [cron] FALLBACK: python exited with code 1\n",
                encoding="utf-8",
            )
            (root / "runs.log").write_text(
                "2026-12-03 02:01:00 PYTHON 1 full check(s), 2 lines sent, 0 errors, 0 to retry later, exit 0, 6s\n",
                encoding="utf-8",
            )
            report = root / "report.json"
            report.write_text(json.dumps(collect(root)), encoding="utf-8")
            self.assertNotIn("fixture-secret", report.read_text(encoding="utf-8"))
            result = read_report(report)
            self.assertEqual(result["events"][0]["sent"], 2)
            self.assertEqual(result["events"][0]["duration"], 6)
            self.assertEqual(
                {event["result"] for event in result["events"]},
                {"Syntax failure", "Fallback activated", "Run completed"},
            )
            self.assertIn("run.log", result["missing"])
