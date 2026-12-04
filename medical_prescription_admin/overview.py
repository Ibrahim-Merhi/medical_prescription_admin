import sqlite3

import frappe
from frappe.utils import cint, get_system_timezone, now_datetime

from medical_prescription_admin.authorization import require_administrator
from medical_prescription_admin.operations import host_health
from medical_prescription_admin.security_overview import security_checks
from medical_prescription_admin.omnisync_report import read_report
from medical_prescription_admin.his_catalog import latest_file_times
from medical_prescription_admin.intake_status import intake_status


def _omnisync():
    path = frappe.conf.get("mpa_omnisync_report_path")
    if not path:
        return {"available": False, "reason": "Server log collector is not configured."}
    try:
        report = {"available": True, **read_report(path)}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {"available": False, "reason": "Server log snapshot is unavailable or invalid."}
    catalog = frappe.conf.get("mpa_his_catalog_path")
    if catalog:
        rows = [row for entries in report["imports"].values() for row in entries or []]
        try:
            modified = latest_file_times(catalog, [row["filename"] for row in rows])
        except (OSError, sqlite3.Error):
            modified = {}
        for row in rows:
            row["file_modified"] = modified.get(row["filename"])
    return report


@frappe.whitelist(methods=["GET"])
def load_overview():
    require_administrator()
    frappe.local.response_headers["Cache-Control"] = "private, no-store"
    installed = set(frappe.get_installed_apps())
    deletion_available = frappe.db.exists("DocType", "Transaction Deletion Record")
    intake = intake_status()
    return {
        "site": frappe.local.site,
        "intake_status": intake,
        "archive_retry_enabled": bool(intake["ready"] and cint(frappe.conf.get("mpa_enable_archive_retry"))),
        "quarantine_retry_enabled": bool(intake["ready"] and cint(frappe.conf.get("mpa_enable_quarantine_retry"))),
        "host_health": host_health(),
        "security_checks": security_checks(),
        "intake_audit": frappe.get_list(
            "HIS Intake Audit", fields=["name", "filename", "state", "creation"],
            order_by="creation desc", limit_page_length=10,
        ) if frappe.db.exists("DocType", "HIS Intake Audit") else None,
        "omnisync": _omnisync(),
        "checked_at": now_datetime().strftime("%Y-%m-%d %H:%M:%S"),
        "timezone": get_system_timezone(),
        "database": frappe.db.sql("SELECT 1") == ((1,),),
        "components": [
            {"name": name, "installed": app in installed}
            for app, name in (("frappe", "Frappe"), ("erpnext", "ERPNext"), ("healthcare", "Healthcare"))
        ],
        "deletion_records": frappe.get_list(
            "Transaction Deletion Record",
            fields=["name", "status", "modified"],
            order_by="modified desc",
            limit_page_length=10,
        ) if deletion_available else None,
        "errors": frappe.get_list(
            "Error Log",
            fields=["name", "creation"],
            order_by="creation desc",
            limit_page_length=10,
        ),
    }
