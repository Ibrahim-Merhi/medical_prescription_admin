from types import SimpleNamespace
import unittest

from medical_prescription_admin.reconciliation import classify


class ReconciliationTests(unittest.TestCase):
    def test_classifies_matches_and_conflicts(self):
        patient = SimpleNamespace(name="synthetic-patient")
        admission = SimpleNamespace(patient=patient.name, docstatus=0)
        cancelled = SimpleNamespace(patient=patient.name, docstatus=2)
        for patients, admissions, folder, expected in (
            ([], [], "Done", "Missing patient and admission"),
            ([patient], [], "Done", "Missing admission"),
            ([patient, patient], [], "Done", "Duplicate identifiers"),
            ([], [admission], "Done", "Patient and admission identity conflict"),
            ([patient], [admission], "Done", "Matched"),
            ([patient], [admission], "Quarantine", "Existing admission · review quarantine"),
            ([patient], [cancelled], "Done", "Cancelled admission · review required"),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(classify(patients, admissions, folder), expected)
