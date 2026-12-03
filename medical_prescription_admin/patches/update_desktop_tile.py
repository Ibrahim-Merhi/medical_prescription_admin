import json

import frappe


def execute():
    old = "Medical Prescription Administration"
    new = "Medical Admin"
    app = "medical_prescription_admin"
    old_icon = frappe.db.get_value("Desktop Icon", {"name": old, "app": app}, "name")
    if old_icon:
        frappe.delete_doc("Desktop Icon", old_icon, ignore_permissions=True)

    if not frappe.db.exists("Desktop Layout", "Administrator"):
        return
    layout = frappe.get_doc("Desktop Layout", "Administrator")
    icons = json.loads(layout.layout or "[]")
    if not isinstance(icons, list):
        return
    for icon in icons:
        if icon.get("app") == app:
            icon.update(name=new, label=new, link="/desk/medical-admin", hidden=0)
            layout.layout = json.dumps(icons)
            layout.save(ignore_permissions=True)
            break
