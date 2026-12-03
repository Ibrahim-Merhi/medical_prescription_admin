"""Administrator confirmation and ERPNext checks for manual HIS intake."""

import json
import socket

import frappe

from medical_prescription_admin.authorization import require_administrator
from medical_prescription_admin.his_preview import preview_txt


def _record_result(audit, result):
    audit.db_set("state", result)
    frappe.db.commit()


@frappe.whitelist(methods=["POST"])
def queue_admission(filename, content, expected_sha256):
    require_administrator()
    socket_path = frappe.conf.get("mpa_his_intake_socket")
    if not socket_path:
        frappe.throw("The manual HIS intake service is not configured on this site.")

    preview = preview_txt(filename, content)
    if preview["errors"] or preview["sha256"] != expected_sha256:
        frappe.throw("Validate this exact file again before confirming sync.")
    if preview["type"] != "Admission":
        frappe.throw("Patient edit files require a revision review before manual sync.")
    if preview["reconciliation"] not in {"Missing admission", "Missing patient and admission"}:
        frappe.throw("ERPNext already has a matching record, or the identifiers require review.")
    if frappe.db.exists("Inpatient Record", {"custom_case_number": preview["case_number"]}):
        frappe.throw("A prior admission uses this case number. Review its history before recovery.")
    patient = frappe.db.get_value("Patient", {"custom_medical_file": preview["medical_file"]}, "name")
    if patient and frappe.db.exists("Inpatient Record", {
        "patient": patient,
        "docstatus": ["!=", 2],
        "status": ["in", ["Admission Scheduled", "Admitted", "Discharge Scheduled"]],
    }):
        frappe.throw("This patient already has an active admission. Review it before syncing.")

    audit = frappe.get_doc({
        "doctype": "HIS Intake Audit",
        "filename": filename,
        "fingerprint": preview["sha256"],
        "state": "Requested",
    }).insert(ignore_permissions=True)
    # Persist the request before the external write so timeouts can be investigated.
    frappe.db.commit()

    payload = json.dumps({"filename": filename, "content": content}).encode("utf-8") + b"\n"
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(12)
            connection.connect(socket_path)
            connection.sendall(payload)
            connection.shutdown(socket.SHUT_WR)
            with connection.makefile("rb") as response:
                result = json.loads(response.readline(4096))
    except (OSError, ValueError):
        _record_result(audit, "Unconfirmed")
        frappe.throw("The intake service did not confirm the handoff. Check the intake folder and service log before retrying.")
    if not isinstance(result, dict):
        _record_result(audit, "Unconfirmed")
        frappe.throw("The intake service returned an invalid response. Check the intake folder before retrying.")
    if result.get("queued") is not True:
        _record_result(audit, "Declined")
        frappe.throw(result.get("reason") or "The intake service declined the file.")
    if result.get("sha256") != preview["sha256"]:
        _record_result(audit, "Unconfirmed")
        frappe.throw("The intake service did not confirm the validated fingerprint. Check the intake folder before retrying.")
    _record_result(audit, "Queued")
    return {"state": "Queued for OmniSync", "sha256": preview["sha256"], "audit": audit.name}
