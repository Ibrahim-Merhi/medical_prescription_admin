app_name = "medical_prescription_admin"
app_title = "Medical Prescription Administration"
app_description = "Medical Administration Control Center"
required_apps = ["erpnext"]

add_to_apps_screen = [
    {
        "name": app_name,
        "title": "Medical Admin",
        "logo": "/assets/medical_prescription_admin/control-center.svg",
        "route": "/desk/medical-admin",
        "has_permission": "medical_prescription_admin.authorization.is_administrator",
    }
]

before_request = ["medical_prescription_admin.authorization.guard_control_center"]

app_include_js = "/assets/medical_prescription_admin/desktop-navigation.js"
