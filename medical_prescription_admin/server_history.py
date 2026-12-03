"""Administrator-only access to retained OmniSync events."""

import sqlite3

import frappe

from medical_prescription_admin.authorization import require_administrator
from medical_prescription_admin.omnisync_report import CATEGORIES, LOGS, TIMESTAMP, history_page


@frappe.whitelist(methods=["GET"])
def events(source="", offset=0):
    require_administrator()
    frappe.local.response_headers["Cache-Control"] = "private, no-store"
    if source and source not in LOGS:
        frappe.throw("Choose an OmniSync log source.")
    try:
        offset = int(offset)
    except (TypeError, ValueError):
        frappe.throw("Invalid event offset.")
    if not 0 <= offset <= 10000:
        frappe.throw("Invalid event offset.")
    path = frappe.conf.get("mpa_omnisync_history_path")
    if not path:
        return {"available": False, "reason": "Retained server log history is not configured."}
    try:
        rows, has_more = history_page(path, source, offset, 10)
    except (OSError, sqlite3.Error, ValueError):
        return {"available": False, "reason": "Retained server log history is unavailable."}
    safe = [
        {"time": row["time"], "source": row["source"], "result": row["result"]}
        for row in rows if isinstance(row, dict)
        and row.get("source") in LOGS and row.get("result") in CATEGORIES
        and TIMESTAMP.fullmatch(row.get("time", ""))
    ]
    return {"available": True, "rows": safe, "has_more": has_more and offset + 10 <= 10000}
