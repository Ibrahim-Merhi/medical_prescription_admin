from types import SimpleNamespace
import unittest
from unittest.mock import patch

import frappe
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from medical_prescription_admin.authorization import guard_control_center, is_administrator
from medical_prescription_admin.www.medical_administration import get_context


class ControlCenterTests(unittest.TestCase):
    def setUp(self):
        frappe.local.site = "hospital-dev.test"
        frappe.local.response_headers = {}

    def tearDown(self):
        frappe.destroy()

    def test_denies_non_administrators(self):
        for user in ("Guest", "doctor@example.test", "system-manager@example.test", "administrator"):
            with self.subTest(user=user):
                frappe.local.session = SimpleNamespace(user=user)
                self.assertFalse(is_administrator())
                with self.assertRaises(frappe.PermissionError):
                    get_context(frappe._dict())

    def test_protected_route_bypasses_cache(self):
        frappe.local.session = SimpleNamespace(user="Administrator")
        frappe.local.request = Request(EnvironBuilder(path="/medical-administration/").get_environ())
        guard_control_center()
        self.assertTrue(frappe.local.no_cache)
        frappe.local.session.user = "Guest"
        with self.assertRaises(frappe.PermissionError):
            guard_control_center()

    def test_site_checks_use_live_dependencies(self):
        frappe.local.session = SimpleNamespace(user="Administrator")
        with (
            patch("frappe.get_installed_apps", return_value=["frappe", "erpnext"]),
            patch("medical_prescription_admin.www.medical_administration.now_datetime", return_value="now"),
        ):
            frappe.local.db = SimpleNamespace(sql=lambda query: ((1,),) if query == "SELECT 1" else None, close=lambda: None)
            context = get_context(frappe._dict())
        self.assertEqual(context.database_status, "Responded")
        self.assertEqual(context.components[-1]["status"], "Unavailable")
        self.assertEqual(frappe.local.response_headers["Cache-Control"], "private, no-store")
