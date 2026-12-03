import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from medical_prescription_admin.his_intake import IntakeError, archive_processed_edit, recover_quarantined_file


class HISRecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.nas = root / "nas"
        self.work = root / "omnisync"
        for folder in (
            self.nas / "imported", self.nas / "edit-patient", self.nas / "edit-patient-done",
            self.work / "quarantine", self.work / "backups",
        ):
            folder.mkdir(parents=True)
        self.content = b"synthetic HIS contents"
        self.digest = hashlib.sha256(self.content).hexdigest()
        mounted = patch.object(Path, "is_mount", return_value=True)
        mounted.start()
        self.addCleanup(mounted.stop)

    def test_archive_preserves_source_requires_matching_digest_and_does_not_replace(self):
        filename = "E_00000012_0054.txt"
        source = self.nas / "edit-patient" / filename
        source.write_bytes(self.content)
        (self.work / "processed_edit_files.txt").write_text(filename + "\n")
        (self.work / "processed_edit_hashes.txt").write_text(f"{filename}|{self.digest}\n")
        self.assertFalse(archive_processed_edit(self.nas, self.work, filename)["archived"])
        with self.assertRaises(IntakeError):
            archive_processed_edit(self.nas, self.work, filename, "a" * 64)
        self.assertTrue(archive_processed_edit(self.nas, self.work, filename, self.digest)["archived"])
        self.assertEqual(source.read_bytes(), self.content)
        self.assertEqual((self.nas / "edit-patient-done" / filename).read_bytes(), self.content)
        with self.assertRaises(IntakeError):
            archive_processed_edit(self.nas, self.work, filename, self.digest)

    def test_quarantine_keeps_backup_and_resets_only_matching_failure(self):
        for kind, intake, registry in (
            ("A", "imported", "failed_files.txt"), ("E", "edit-patient", "failed_edit_files.txt"),
        ):
            with self.subTest(kind=kind):
                medical_file = "00000012" if kind == "A" else "00000013"
                case = "0054" if kind == "A" else "0055"
                filename = f"{kind}_{medical_file}_{case}.txt"
                source = self.work / "quarantine" / filename
                source.write_bytes(self.content)
                failure_log = self.work / registry
                failure_log.write_text(f"{filename}\n{kind}_00000078_0031.txt\n")
                preview = recover_quarantined_file(self.nas, self.work, filename)
                self.assertEqual(preview["sha256"], self.digest)
                self.assertTrue(source.exists())
                result = recover_quarantined_file(self.nas, self.work, filename, self.digest)
                self.assertTrue(result["queued"])
                self.assertFalse(source.exists())
                self.assertEqual((self.nas / intake / filename).read_bytes(), self.content)
                self.assertEqual((self.work / "backups" / f"mpa-{self.digest}-{filename}").read_bytes(), self.content)
                self.assertEqual(failure_log.read_text(), f"{kind}_00000078_0031.txt\n")

    def test_quarantine_patient_edit_with_successful_hash_requires_review(self):
        filename = "E_00000012_0054.txt"
        source = self.work / "quarantine" / filename
        source.write_bytes(self.content)
        (self.work / "processed_edit_hashes.txt").write_text(f"{filename}|{self.digest}\n")
        with self.assertRaisesRegex(IntakeError, "earlier edit revision"):
            recover_quarantined_file(self.nas, self.work, filename, self.digest)
        self.assertTrue(source.exists())
