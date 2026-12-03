import frappe


def is_administrator():
    return getattr(frappe.session, "user", None) == "Administrator"


def require_administrator():
    if not is_administrator():
        raise frappe.PermissionError


def guard_control_center():
    # Keep the protected website route outside of Frappe's website cache.
    path = frappe.request.path.rstrip("/")
    if path == "/medical-administration":
        frappe.local.no_cache = True
        require_administrator()
