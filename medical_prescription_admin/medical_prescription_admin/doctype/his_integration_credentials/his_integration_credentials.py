from frappe.model.document import Document

from medical_prescription_admin.authorization import require_administrator


class HISIntegrationCredentials(Document):
    def validate(self):
        require_administrator()
