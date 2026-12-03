import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

from medical_prescription_admin.omnisync_report import collect, history_page, read_report, retain_history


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

    def test_import_history_uses_api_outcome_and_omits_raw_values(self):
        with tempfile.TemporaryDirectory() as working:
            root = Path(working)
            filename = "E_0000012_0054.txt"
            with (root / "upload_edit_log.csv").open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
                for action in ("created", "case_updated", "active_admission"):
                    row = [
                        filename, "Synthetic patient", "0000012", "0054",
                        "Synthetic practitioner", "Synthetic service", "Synthetic floor",
                        json.dumps({"message": {"status": "success", "action": action}}),
                    ]
                    if action == "active_admission":
                        row.append("2026-12-03T02:00:00+00:00")
                    writer.writerow(row)
            data = collect(root)
            output = root / "report.json"
            output.write_text(json.dumps(data), encoding="utf-8")
            self.assertNotIn("Synthetic patient", output.read_text(encoding="utf-8"))
            result = read_report(output)["imports"]
            self.assertIsNone(result["upload_log.csv"])
            self.assertEqual(
                [row["result"] for row in result["upload_edit_log.csv"]],
                ["Active admission conflict", "Existing admission updated", "Admission created"],
            )
            self.assertEqual(result["upload_edit_log.csv"][0]["filename"], filename)
            self.assertEqual(result["upload_edit_log.csv"][0]["processed_at"], "2026-12-03T02:00:00+00:00")
            self.assertNotIn("processed_at", result["upload_edit_log.csv"][1])

    def test_retained_history_deduplicates_and_expires_old_rows(self):
        with tempfile.TemporaryDirectory() as working:
            history = Path(working) / "history.sqlite"
            now = datetime.now(timezone.utc)
            fresh = {"time": now.strftime("%Y-%m-%d %H:%M:%S"), "source": "cron.log", "result": "Run completed"}
            old = dict(fresh, time=(now - timedelta(days=31)).strftime("%Y-%m-%d %H:%M:%S"))
            retain_history(history, [fresh, old], 30)
            retain_history(history, [fresh], 30)
            rows, has_more = history_page(history, "cron.log", 0, 10)
            self.assertEqual(rows, [fresh])
            self.assertFalse(has_more)
