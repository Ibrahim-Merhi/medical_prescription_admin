"""Administrator-only recovery of an archive copy with verified OmniSync evidence."""

from datetime import datetime
import json
import re
import socket

import frappe
from frappe.utils import cint, get_datetime, get_system_timezone
from zoneinfo import ZoneInfo

from medical_prescription_admin.authorization import require_administrator
from medical_prescription_admin.his_catalog import NAME
from medical_prescription_admin.his_intake import MAX_REQUEST
from medical_prescription_admin.intake_status import intake_status
from medical_prescription_admin.his_preview import _reconcile, preview_txt
from medical_prescription_admin.manual_sync import _record_result


def _archive_request(filename, fingerprint=None, audit=None):
    path = frappe.conf.get("mpa_his_intake_socket")
    if not path or not cint(frappe.conf.get("mpa_enable_archive_retry")) or not intake_status()["ready"]:
        frappe.throw("Archive-only recovery is not enabled on this site.")
    matched = NAME.fullmatch(filename) if isinstance(filename, str) else None
    if not matched or not filename.startswith("E_"):
        frappe.throw("Archive-only recovery requires an exact patient-edit TXT filename.")
    if not _reconcile(matched[1], matched[2]).startswith("Existing admission"):
        frappe.throw("The archive recovery requires a matching Patient and Inpatient Record.")
    payload = {
        "filename": filename,
        "operation": "archive_execute" if fingerprint is not None else "archive_preview",
        "expected_sha256": fingerprint,
    }
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(12)
            connection.connect(path)
            connection.sendall(json.dumps(payload).encode() + b"\n")
            connection.shutdown(socket.SHUT_WR)
            with connection.makefile("rb") as response:
                result = json.loads(response.readline(4096))
    except (OSError, ValueError):
        if audit:
            _record_result(audit, "Unconfirmed")
        frappe.throw("The host did not confirm the archive operation. Check the archive before retrying.")
    if (
        not isinstance(result, dict)
        or result.get("archived") is not (fingerprint is not None)
        or not isinstance(result.get("sha256"), str)
        or not re.fullmatch(r"[a-f0-9]{64}", result["sha256"])
        or (fingerprint is not None and result["sha256"] != fingerprint)
    ):
        if audit:
            _record_result(audit, "Unconfirmed")
        frappe.throw(result.get("reason", "The host declined the archive operation.") if isinstance(result, dict)
                     else "The host returned an invalid recovery response.")
    if audit:
        _record_result(audit, "Archived")
    return result


@frappe.whitelist(methods=["POST"])
def preview_archive(filename):
    require_administrator()
    return _archive_request(filename)


@frappe.whitelist(methods=["POST"])
def retry_archive(filename, expected_sha256):
    require_administrator()
    preview = preview_archive(filename)
    if preview["sha256"] != expected_sha256:
        frappe.throw("Preview the exact edit revision before archiving.")
    return _submit_recovery(filename, expected_sha256, "Archive")



def _quarantine_request(filename, operation, fingerprint=None):
    path = frappe.conf.get("mpa_his_intake_socket")
    if not path or not cint(frappe.conf.get("mpa_enable_quarantine_retry")) or not intake_status()["ready"]:
        frappe.throw("Quarantine retry is not enabled on this site.")
    matched = NAME.fullmatch(filename) if isinstance(filename, str) else None
    if not matched:
        frappe.throw("Use an exact quarantined admission or patient-edit TXT filename.")
    state = _reconcile(matched[1], matched[2])
    reconciliation_only = False
    if filename.startswith("E_"):
        if not cint(frappe.conf.get("mpa_enable_patient_edit_resync")):
            frappe.throw("Patient-edit resync is not enabled on this site.")
        if state not in {"Existing admission · Admitted", "Existing admission · Admission Scheduled"}:
            frappe.throw("Patient-edit resync requires a matching open admission.")
    else:
        reconciliation_only = operation == "quarantine_preview" and state.startswith("Existing admission")
        if not reconciliation_only and state not in {"Missing patient and admission", "Missing admission"}:
            frappe.throw("Existing or conflicting ERPNext records require review.")
        if not reconciliation_only and frappe.db.exists("Inpatient Record", {"custom_case_number": matched[2]}):
            frappe.throw("An admission already uses this case number.")
        patient = None if reconciliation_only else frappe.db.get_value("Patient", {"custom_medical_file": matched[1]}, "name")
        if patient and frappe.db.exists("Inpatient Record", {
            "patient": patient,
            "docstatus": ["!=", 2],
            "status": ["in", ["Admission Scheduled", "Admitted", "Discharge Scheduled"]],
        }):
            frappe.throw("The patient already has an active admission.")
    payload = {
        "operation": "reconcile_preview" if reconciliation_only else operation,
        "filename": filename, "expected_sha256": fingerprint,
    }
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(12)
            connection.connect(path)
            connection.sendall(json.dumps(payload).encode() + b"\n")
            connection.shutdown(socket.SHUT_WR)
            with connection.makefile("rb") as response:
                result = json.loads(response.readline(MAX_REQUEST + 1))
    except (OSError, ValueError):
        frappe.throw("The host did not confirm the operation. Check intake and quarantine before retrying.")
    if not isinstance(result, dict) or result.get("reason"):
        frappe.throw(result.get("reason", "The host declined the operation.") if isinstance(result, dict)
                     else "The host returned an invalid response.")
    if reconciliation_only:
        result.update(reconciliation_only=True, reconciliation=state)
    return result


@frappe.whitelist(methods=["POST"])
def preview_quarantine(filename):
    require_administrator()
    result = _quarantine_request(filename, "quarantine_preview")
    preview = preview_txt(filename, result.get("content"))
    if preview["errors"] or result.get("sha256") != preview["sha256"]:
        frappe.throw("The quarantined file failed validation.")
    if result.get("reconciliation_only"):
        return {"reconciliation_only": True, "reconciliation": result["reconciliation"]}
    if filename.startswith("E_"):
        modified = result.get("modified")
        if type(modified) is not int:
            frappe.throw("The source modification time could not be verified.")
        zone = ZoneInfo(get_system_timezone())
        source_time = datetime.fromtimestamp(modified, zone).replace(tzinfo=None)
        patient_time = frappe.db.get_value("Patient", {"custom_medical_file": preview["medical_file"]}, "modified")
        case_time = frappe.db.get_value(
            "Inpatient Record", {"custom_case_number": preview["case_number"], "docstatus": ["!=", 2]}, "modified",
        )
        if not patient_time or not case_time or any(
            get_datetime(value) > source_time for value in (patient_time, case_time)
        ):
            frappe.throw("The current patient or admission is newer than the quarantined edit. Review the revision manually.")
    return {"sha256": preview["sha256"], "reconciliation": preview["reconciliation"]}


@frappe.whitelist(methods=["POST"])
def retry_quarantine(filename, expected_sha256):
    require_administrator()
    preview = preview_quarantine(filename)
    if preview.get("reconciliation_only") or preview["sha256"] != expected_sha256:
        frappe.throw("Preview the quarantined revision again before confirming.")
    return _submit_recovery(filename, expected_sha256, "Quarantine retry")


@frappe.whitelist(methods=["POST"])
def reconcile_quarantine(filename):
    require_administrator()
    state = preview_quarantine(filename)
    if not state.get("reconciliation_only"):
        frappe.throw("No matching existing admission was confirmed.")
    doc = frappe.get_doc({
        "doctype": "HIS Intake Audit", "filename": filename, "operation": "Reconcile", "state": "Reconciled",
    }).insert(ignore_permissions=True)
    return {"audit": doc.name, "state": "Reconciled"}


def _submit_recovery(filename, fingerprint, operation):
    doc = frappe.get_doc({
        "doctype": "HIS Intake Audit", "filename": filename, "operation": operation,
        "fingerprint": fingerprint, "state": "Waiting for worker",
    }).insert(ignore_permissions=True)
    frappe.enqueue(
        "medical_prescription_admin.recovery.run_recovery",
        queue="short", timeout=90, enqueue_after_commit=True, audit_name=doc.name,
    )
    return {"audit": doc.name, "state": doc.state}


def run_recovery(audit_name):
    audit = frappe.get_doc("HIS Intake Audit", audit_name, for_update=True)
    if audit.owner != "Administrator" or audit.state != "Waiting for worker":
        return
    if audit.operation not in {"Archive", "Quarantine retry"}:
        return
    frappe.set_user("Administrator")
    _record_result(audit, "Checking evidence")
    try:
        if audit.operation == "Archive":
            _archive_request(audit.filename, audit.fingerprint, audit)
            return
        preview = preview_quarantine(audit.filename)
        if preview.get("reconciliation_only") or preview.get("sha256") != audit.fingerprint:
            _record_result(audit, "Declined")
            return
        result = _quarantine_request(audit.filename, "quarantine_execute", audit.fingerprint)
        if result.get("queued") is not True or result.get("sha256") != audit.fingerprint:
            _record_result(audit, "Unconfirmed")
            return
        _record_result(audit, "Queued")
    except frappe.ValidationError:
        audit.reload()
        if audit.state == "Checking evidence":
            _record_result(audit, "Unconfirmed")
    except Exception:
        _record_result(audit, "Unconfirmed")
        raise


@frappe.whitelist(methods=["GET"])
def recovery_status(audit_name):
    require_administrator()
    frappe.local.response_headers["Cache-Control"] = "private, no-store"
    doc = frappe.get_doc("HIS Intake Audit", audit_name)
    return {"state": doc.state, "updated": doc.modified}
