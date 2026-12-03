import frappe
from frappe.utils import get_system_timezone, now_datetime

from medical_prescription_admin.authorization import require_administrator
from medical_prescription_admin.operations import host_health
from medical_prescription_admin.omnisync_report import read_report


def _omnisync():
    path = frappe.conf.get("mpa_omnisync_report_path")
    if not path:
        return {"available": False, "reason": "Server log collector is not configured."}
    try:
        return {"available": True, **read_report(path)}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {"available": False, "reason": "Server log snapshot is unavailable or invalid."}


@frappe.whitelist(methods=["GET"])
def load_overview():
    require_administrator()
    frappe.local.response_headers["Cache-Control"] = "private, no-store"
    installed = set(frappe.get_installed_apps())
    deletion_available = frappe.db.exists("DocType", "Transaction Deletion Record")
    return {
        "site": frappe.local.site,
        "host_health": host_health(),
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
