"""Administrator lookup for indexed HIS files and matching ERPNext records."""

import sqlite3

import frappe

from medical_prescription_admin.authorization import require_administrator
from medical_prescription_admin.his_catalog import NAME, NUMBER, lookup
from medical_prescription_admin.omnisync_report import read_report


@frappe.whitelist(methods=["POST"])
def search(query):
    require_administrator()
    frappe.local.response_headers["Cache-Control"] = "private, no-store"
    if not isinstance(query, str) or len(query) > 72:
        frappe.throw("Enter an exact HIS TXT filename or medical file number.")
    query = query.strip()
    match = NAME.fullmatch(query)
    if not match and not NUMBER.fullmatch(query):
        frappe.throw("Enter an exact HIS TXT filename or medical file number.")
    medical_file = match[1] if match else query
    result = {"available": False, "files": [], "folders": []}
    catalog = frappe.conf.get("mpa_his_catalog_path")
    if catalog:
        try:
            result = lookup(catalog, query)
        except (sqlite3.Error, OSError, TypeError):
            pass

    result["medical_file"] = medical_file
    result["case_number"] = match[2] if match else None
    result["patients"] = []
    result["admissions"] = []
    if frappe.db.exists("DocType", "Patient") and frappe.get_meta("Patient").has_field("custom_medical_file"):
        result["patients"] = frappe.get_list(
            "Patient", fields=["name", "patient_name"],
            filters={"custom_medical_file": medical_file}, limit_page_length=10,
        )
        if frappe.db.exists("DocType", "Inpatient Record") and frappe.get_meta("Inpatient Record").has_field("custom_case_number"):
            filters = (
                {"custom_case_number": match[2]} if match
                else {"patient": ["in", [patient.name for patient in result["patients"]]]}
            )
            if match or result["patients"]:
                result["admissions"] = frappe.get_list(
                    "Inpatient Record", fields=["name", "patient", "status", "custom_case_number"],
                    filters=filters, order_by="modified desc", limit_page_length=20,
                )

    result["attempts"] = []
    report_path = frappe.conf.get("mpa_omnisync_report_path")
    if report_path:
        try:
            reports = read_report(report_path)["imports"]
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return result
        for rows in reports.values():
            for row in rows or []:
                filename = row["filename"]
                if (match and filename == query) or (not match and NAME.fullmatch(filename)[1] == medical_file):
                    result["attempts"].append(row)
    return result
