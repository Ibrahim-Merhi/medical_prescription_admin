from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from medical_prescription_admin.his_catalog import build_catalog, lookup


class HISCatalogTests(unittest.TestCase):
    def test_exact_filename_and_medical_file_search(self):
        with tempfile.TemporaryDirectory() as working:
            root = Path(working)
            nas, local = root / "nas", root / "local"
            for folder in (nas / "done", local / "quarantine", local / "skipped"):
                folder.mkdir(parents=True)
            record = "A_00000012_0054.txt"
            (nas / "done" / record).write_text("fictional HIS record")
            (local / "quarantine" / record).write_text("another fictional record")
            (local / "skipped" / "E_00000012_0054.txt").symlink_to(nas / "done" / record)
            catalog = root / "index.sqlite"
            with patch.object(Path, "is_mount", return_value=True):
                build_catalog(nas, local, catalog)
            exact = lookup(catalog, record)
            broader = lookup(catalog, "00000012")
            self.assertEqual(exact["files"], broader["files"])
            self.assertEqual({row["location"] for row in exact["files"]}, {"Done", "Quarantine"})
            self.assertEqual(lookup(catalog, "12")["files"], [])
            self.assertIn({"label": "Deleted folder", "status": "Unavailable"}, exact["folders"])
