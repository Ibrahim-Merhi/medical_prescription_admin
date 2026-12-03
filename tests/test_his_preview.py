from types import SimpleNamespace
import unittest
from unittest.mock import patch

import frappe

from medical_prescription_admin.his_preview import _reconcile, inspect_txt, preview_txt


def record(medical_file="0000012", case_number="0054", service="07"):
    fields = [""] * 19
    fields[1:3] = [medical_file, case_number]
    fields[5:7] = ["تجريبي", "اسم"]
    fields[12] = "01/01/2000"
    fields[17:19] = ["طبيب تجريبي", service]
    return "@#".join(fields)


class HISPreviewTests(unittest.TestCase):
    def tearDown(self):
        frappe.destroy()

    def test_accepts_utf8_and_preserves_leading_zeros(self):
        for kind, separator in (("A", "\n"), ("E", "\r\n")):
            with self.subTest(kind=kind):
                data = separator.join([" ", record(), "\t"]).encode("utf-8")
                result = inspect_txt(f"{kind}_0000012_0054.txt", data)
                self.assertEqual(result["medical_file"], "0000012")
                self.assertEqual(result["case_number"], "0054")
                self.assertEqual(result["blank_lines"], 2)
                self.assertEqual(result["rows"], 1)
                self.assertTrue(result["services"])
                self.assertFalse(result["errors"])

    def test_rejects_unsafe_or_empty_inputs(self):
        for filename, body in (
            ("../A_0000012_0054.txt", b"nonempty"),
            ("A_0000012_0054.txt", b" \r\n"),
            ("A_0000012_0054.txt", b"\xff"),
        ):
            with self.subTest(filename=filename), self.assertRaises(ValueError):
                inspect_txt(filename, body)

    def test_detects_mismatches_and_duplicates(self):
        filename = "A_0000012_0054.txt"
        for text, expected in (
            (record(case_number="54"), "identifiers differ"),
            (record(service="unknown"), "unknown service"),
            (record() + "\n" + record(), "Multiple rows"),
            ("invalid", "19 delimited fields"),
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, " ".join(inspect_txt(filename, text.encode())["errors"]))

    def test_reconciliation_blocks_conflicting_identity(self):
        frappe.local.db = SimpleNamespace(exists=lambda *args: True, close=lambda: None)
        with (
            patch("frappe.get_meta", return_value=SimpleNamespace(has_field=lambda field: True)),
            patch("frappe.get_list", side_effect=[
                [SimpleNamespace(name="synthetic-patient")],
                [SimpleNamespace(patient="different-patient", status="Admitted")],
            ]),
        ):
            self.assertEqual(_reconcile("0000012", "0054"), "Patient and admission identity conflict")

    def test_preview_requires_builtin_administrator(self):
        frappe.local.session = SimpleNamespace(user="system-manager@example.test")
        with self.assertRaises(frappe.PermissionError):
            preview_txt("A_0000012_0054.txt", "")
