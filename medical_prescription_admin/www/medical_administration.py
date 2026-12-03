import frappe
from frappe.utils import now_datetime

from medical_prescription_admin.authorization import require_administrator

no_cache = 1
sitemap = 0


def get_context(context):
    require_administrator()
    frappe.local.response_headers["Cache-Control"] = "private, no-store"
    installed = set(frappe.get_installed_apps())
    context.title = "Medical Administration Control Center"
    context.site_name = frappe.local.site
    context.checked_at = str(now_datetime())
    context.components = [
        {"name": name, "status": "Installed on this site" if app in installed else "Unavailable"}
        for app, name in (("frappe", "Frappe"), ("erpnext", "ERPNext"), ("healthcare", "Healthcare"))
    ]
    context.database_status = "Responded" if frappe.db.sql("SELECT 1") == ((1,),) else "Unexpected response"
    context.hide_navbar = True
    context.hide_footer = True
    return context
