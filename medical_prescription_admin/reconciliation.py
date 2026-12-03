"""Compare a page of indexed HIS files with current ERPNext identifiers."""

from collections import defaultdict
import sqlite3

import frappe

from medical_prescription_admin.authorization import require_administrator
from medical_prescription_admin.his_catalog import LOCAL_FOLDERS, NAME, NAS_FOLDERS, reconciliation_page


PAGE_SIZE = 10
FOLDERS = set(NAS_FOLDERS.values()) | set(LOCAL_FOLDERS.values())


def classify(patients, admissions, folder):
    if len(patients) > 1 or len(admissions) > 1:
        return "Duplicate identifiers"
    if admissions:
        admission = admissions[0]
        if not patients or admission.patient != patients[0].name:
            return "Patient and admission identity conflict"
        if admission.docstatus == 2:
            return "Cancelled admission · review required"
        return "Existing admission · review quarantine" if folder == "Quarantine" else "Matched"
    return "Missing admission" if patients else "Missing patient and admission"


@frappe.whitelist(methods=["GET"])
def reconcile_page(folder="Done", offset=0):
    require_administrator()
    frappe.local.response_headers["Cache-Control"] = "private, no-store"
    if folder not in FOLDERS:
        frappe.throw("Choose an indexed HIS folder.")
    try:
        offset = int(offset)
    except (TypeError, ValueError):
        frappe.throw("Invalid result offset.")
    if not 0 <= offset <= 100000:
        frappe.throw("Invalid result offset.")

    catalog = frappe.conf.get("mpa_his_catalog_path")
    if not catalog:
        return {"available": False, "reason": "The HIS file index is not configured."}
    try:
        result = reconciliation_page(catalog, folder, offset, PAGE_SIZE)
    except (OSError, sqlite3.Error):
        return {"available": False, "reason": "The HIS file index is unavailable."}
    if not result["rows"]:
        return result

    if not (
        frappe.db.exists("DocType", "Patient")
        and frappe.db.exists("DocType", "Inpatient Record")
        and frappe.get_meta("Patient").has_field("custom_medical_file")
        and frappe.get_meta("Inpatient Record").has_field("custom_case_number")
    ):
        return {"available": False, "reason": "The site is missing the required HIS patient or admission fields."}

    identifiers = [(row, NAME.fullmatch(row["name"])) for row in result["rows"]]
    identifiers = [(row, match) for row, match in identifiers if match]
    medical_files = sorted({match[1] for _, match in identifiers})
    cases = sorted({match[2] for _, match in identifiers})
    if not medical_files:
        result["rows"] = []
        return result

    patients = frappe.get_list(
        "Patient", fields=["name", "custom_medical_file"],
        filters={"custom_medical_file": ["in", medical_files]}, limit_page_length=501,
    )
    admissions = frappe.get_list(
        "Inpatient Record", fields=["name", "patient", "docstatus", "custom_case_number"],
        filters={"custom_case_number": ["in", cases]}, limit_page_length=501,
    )
    if len(patients) > 500 or len(admissions) > 500:
        return {"available": False, "reason": "Too many ERPNext matches to classify safely. Review duplicate identifiers."}
    patients_by_file = defaultdict(list)
    admissions_by_case = defaultdict(list)
    for patient in patients:
        patients_by_file[patient.custom_medical_file].append(patient)
    for admission in admissions:
        admissions_by_case[admission.custom_case_number].append(admission)
    result["rows"] = [
        {
            **row, "medical_file": match[1], "case_number": match[2],
            "reconciliation": classify(patients_by_file[match[1]], admissions_by_case[match[2]], folder),
        }
        for row, match in identifiers
    ]
    return result
