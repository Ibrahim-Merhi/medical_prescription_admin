"""Report visible site and application safeguards without returning secrets."""

import frappe
from frappe.utils import cint


def security_checks():
    scripts = frappe.get_list(
        "Server Script",
        filters={"script_type": "API", "api_method": "his_patient_sync", "disabled": 0},
        fields=["allow_guest"],
        limit_page_length=2,
    )
    if not scripts:
        guest = ("Review", "No enabled HIS API Server Script was found.")
    elif any(cint(script.allow_guest) for script in scripts):
        guest = ("Attention", "An enabled HIS Server Script allows Guest access.")
    elif len(scripts) > 1:
        guest = ("Attention", "Multiple enabled Server Scripts use the HIS API method.")
    else:
        guest = ("Configured", "Guest access is disabled on the enabled HIS Server Script. Verify the dedicated caller separately.")

    checks = [
        {"check": "HIS API Guest access", "status": guest[0], "detail": guest[1]},
        {
            "check": "Developer mode",
            "status": "Review" if cint(frappe.conf.get("developer_mode")) else "Configured",
            "detail": "Developer mode is enabled." if cint(frappe.conf.get("developer_mode")) else "Developer mode is disabled.",
        },
        {
            "check": "Manual intake",
            "status": "Review" if frappe.conf.get("mpa_his_intake_socket") else "Inactive",
            "detail": "An intake socket is configured. Verify host permissions and staging acceptance."
            if frappe.conf.get("mpa_his_intake_socket") else "No manual intake socket is configured for this site.",
        },
    ]
    return checks
