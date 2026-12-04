from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import frappe

from medical_prescription_admin.his_intake import intake_health
from medical_prescription_admin.recovery import recovery_status, run_recovery


class IntakeActivationTests(unittest.TestCase):
    def tearDown(self):
        frappe.destroy()

    def test_flags_cannot_substitute_for_existing_lock_and_mounted_share(self):
        with tempfile.TemporaryDirectory() as working:
            root = Path(working)
            nas, host = root / "nas", root / "work"
            for folder in (
                nas / "imported", nas / "done", nas / "edit-patient", nas / "edit-patient-done",
                host / "quarantine", host / "backups",
            ):
                folder.mkdir(parents=True)
            self.assertFalse(intake_health(nas, host)["ready"])
            with patch.object(Path, "is_mount", return_value=True):
                self.assertFalse(intake_health(nas, host)["ready"])
                (host / "hisscript.lock").touch()
                self.assertEqual(intake_health(nas, host), {"ready": True, "protocol": 1})

    def test_worker_stops_changed_revision_before_dispatch(self):
        audit = SimpleNamespace(
            owner="Administrator", state="Waiting for worker", operation="Quarantine retry",
            filename="A_00000012_0054.txt", fingerprint="a" * 64,
        )
        with (
            patch("frappe.get_doc", return_value=audit),
            patch("frappe.set_user"),
            patch("medical_prescription_admin.recovery._record_result") as record,
            patch("medical_prescription_admin.recovery.preview_quarantine", return_value={"sha256": "b" * 64}),
            patch("medical_prescription_admin.recovery._quarantine_request") as host,
        ):
            run_recovery("test-audit")
        self.assertEqual([call.args[1] for call in record.call_args_list], ["Checking evidence", "Declined"])
        host.assert_not_called()

    def test_status_is_administrator_only(self):
        frappe.local.session = SimpleNamespace(user="system-manager@example.test")
        with self.assertRaises(frappe.PermissionError):
            recovery_status("test-audit")
