"""Read-only operational views for Medical Admin."""

from datetime import date
import os
from pathlib import Path
import shutil

import frappe

from medical_prescription_admin.authorization import require_administrator


LOG_SOURCES = {
    "errors": ("Error Log", "creation", None),
    "integration": ("Integration Request", "creation", "status"),
    "deletion": ("Transaction Deletion Record", "modified", "status"),
}
PAGE_SIZE = 25


def _classify(error):
    error = (error or "").lower()
    categories = (
        ("Transaction deletion", ("transaction deletion record",)),
        ("Database lock", ("lock wait timeout", "deadlock")),
        ("Python syntax", ("indentationerror", "syntaxerror")),
        ("Permission denied", ("permissionerror", "permission denied")),
        ("Validation", ("validationerror",)),
        ("Network timeout", ("timeouterror", "read timed out")),
    )
    for category, indicators in categories:
        if any(indicator in error for indicator in indicators):
            return category
    return "Unclassified"


def _date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        frappe.throw("Use a valid date in YYYY-MM-DD format.")


@frappe.whitelist(methods=["GET"])
def list_events(source="errors", start=None, end=None, record=None, offset=0):
    require_administrator()
    frappe.local.response_headers["Cache-Control"] = "private, no-store"
    if source not in LOG_SOURCES:
        frappe.throw("Invalid event source.")
    try:
        offset = int(offset)
    except (ValueError, TypeError):
        frappe.throw("Invalid page offset.")
    if not 0 <= offset <= 10000:
        frappe.throw("Narrow the date range to continue.")
    doctype, timestamp, status = LOG_SOURCES[source]
    if not frappe.db.exists("DocType", doctype):
        return {"available": False, "rows": [], "has_more": False}

    first, last = _date(start) if start else None, _date(end) if end else None
    if first and last and first > last:
        frappe.throw("Start date must be on or before end date.")
    filters = []
    if first:
        filters.append([timestamp, ">=", f"{first} 00:00:00"])
    if last:
        filters.append([timestamp, "<=", f"{last} 23:59:59.999999"])
    if record:
        if not isinstance(record, str) or len(record) > 140:
            frappe.throw("Invalid record ID.")
        filters.append(["name", "=", record.strip()])
    fields = ["name", timestamp]
    if status:
        fields.append(status)
    if source == "errors":
        fields.append("error")
    documents = frappe.get_list(
        doctype,
        filters=filters,
        fields=fields,
        order_by=f"{timestamp} desc, name desc",
        limit_start=offset,
        limit_page_length=PAGE_SIZE + 1,
    )
    return {
        "available": True,
        "rows": [
            {
                "name": doc.name,
                "time": doc[timestamp],
                "state": _classify(doc.error) if source == "errors" else doc.get(status),
            }
            for doc in documents[:PAGE_SIZE]
        ],
        "has_more": len(documents) > PAGE_SIZE and offset + PAGE_SIZE <= 10000,
        "page_size": PAGE_SIZE,
    }


def host_health():
    """Report Linux web-host measurements without reading clinical files."""
    try:
        disk = shutil.disk_usage(frappe.get_site_path())
        disk_percent = round(100 * disk.used / disk.total)
    except (OSError, ZeroDivisionError):
        disk_percent = None
    try:
        values = {}
        with Path("/proc/meminfo").open(encoding="ascii") as info:
            for line in info:
                key, value = line.split(":", 1)
                if key in {"MemTotal", "MemAvailable"}:
                    values[key] = int(value.split()[0])
        memory_percent = round(100 * (1 - values["MemAvailable"] / values["MemTotal"]))
    except (OSError, ValueError, KeyError, ZeroDivisionError):
        memory_percent = None
    try:
        load_1m = round(os.getloadavg()[0], 2)
    except OSError:
        load_1m = None
    return {"disk_percent": disk_percent, "memory_percent": memory_percent, "load_1m": load_1m}
