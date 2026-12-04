"""Validate one HIS TXT revision without creating or changing clinical records."""

import base64
import binascii
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

import frappe

from medical_prescription_admin.authorization import require_administrator
from medical_prescription_admin.intake_status import intake_status


MAX_BYTES = 256 * 1024
MAX_ROWS = 100
FILENAME = re.compile(r"([AE])_([0-9]{1,32})_([0-9]{1,32})\.txt")
SERVICE_MAP = json.loads(Path(__file__).with_name("his_service_map.json").read_text(encoding="utf-8"))


def inspect_txt(filename, content):
    match = FILENAME.fullmatch(filename) if isinstance(filename, str) else None
    if not match:
        raise ValueError("Use an A_<medical file>_<case>.txt or E_<medical file>_<case>.txt filename.")
    if not content or len(content) > MAX_BYTES:
        raise ValueError("Upload a non-empty TXT file of up to 256 KB.")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("The TXT file must use UTF-8 encoding.") from None
    if "\x00" in text:
        raise ValueError("The TXT file contains binary data.")

    kind, medical_file, case_number = match.groups()
    errors = []
    services = set()
    rows = blanks = 0
    for line_number, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            blanks += 1
            continue
        rows += 1
        if rows > MAX_ROWS:
            raise ValueError(f"Upload at most {MAX_ROWS} non-blank rows per file.")
        fields = line.split("@#")
        reason = None
        if len(fields) < 19:
            reason = "expected at least 19 delimited fields"
        elif (fields[1].strip(), fields[2].strip()) != (medical_file, case_number):
            reason = "identifiers differ from the filename"
        elif not any(field.strip(" -.") for field in fields[5:8]) or not fields[17].strip(" -."):
            reason = "patient and practitioner names are required"
        else:
            code = fields[18].strip()
            mapped = SERVICE_MAP.get(code.lstrip("0") or code, SERVICE_MAP.get(code))
            if not mapped:
                reason = "unknown service code"
            elif fields[12].strip():
                try:
                    datetime.strptime(fields[12].strip(), "%d/%m/%Y")
                except ValueError:
                    reason = "invalid date of birth format"
            if mapped and reason is None:
                services.add(tuple(mapped))
        if reason:
            errors.append(f"Line {line_number}: {reason}.")
    if not rows:
        raise ValueError("No non-blank HIS records were found.")
    if rows > 1:
        errors.append("Multiple rows share these identifiers. Review the file for duplicate revisions.")
    return {
        "filename": filename,
        "type": "Admission" if kind == "A" else "Patient edit",
        "medical_file": medical_file,
        "case_number": case_number,
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "rows": rows,
        "blank_lines": blanks,
        "services": sorted(services),
        "errors": errors,
    }


def _reconcile(medical_file, case_number):
    if not (
        frappe.db.exists("DocType", "Patient")
        and frappe.db.exists("DocType", "Inpatient Record")
        and frappe.get_meta("Patient").has_field("custom_medical_file")
        and frappe.get_meta("Inpatient Record").has_field("custom_case_number")
    ):
        return "Unavailable on this site"
    patients = frappe.get_list(
        "Patient", filters={"custom_medical_file": medical_file}, fields=["name"], limit_page_length=2,
    )
    cases = frappe.get_list(
        "Inpatient Record", filters={"custom_case_number": case_number, "docstatus": ["!=", 2]},
        fields=["patient", "status"], limit_page_length=2,
    )
    if len(patients) > 1 or len(cases) > 1:
        return "Duplicate identifiers"
    if cases and (not patients or cases[0].patient != patients[0].name):
        return "Patient and admission identity conflict"
    if cases:
        return "Existing admission · " + (cases[0].status or "status unavailable")
    return "Missing admission" if patients else "Missing patient and admission"


@frappe.whitelist(methods=["POST"])
def preview_txt(filename, content):
    require_administrator()
    frappe.local.response_headers["Cache-Control"] = "private, no-store"
    if not isinstance(content, str) or len(content) > ((MAX_BYTES + 2) // 3) * 4:
        frappe.throw("Upload a TXT file of up to 256 KB.")
    try:
        decoded = base64.b64decode(content, validate=True)
        preview = inspect_txt(filename, decoded)
    except (ValueError, binascii.Error) as error:
        frappe.throw(str(error))
    if not preview["errors"]:
        preview["reconciliation"] = _reconcile(preview["medical_file"], preview["case_number"])
    preview["can_queue"] = bool(
        preview["type"] == "Admission"
        and preview.get("reconciliation") in {"Missing admission", "Missing patient and admission"}
        and intake_status()["ready"]
    )
    return preview
