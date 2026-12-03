import fcntl
import json
import os
from pathlib import Path
import socket
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medical_prescription_admin.his_intake import IntakeError, publish_admission, serve


class HISIntakeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.nas = root / "nas"
        self.work = root / "omnisync"
        for folder in (self.nas / "imported", self.nas / "edit-patient", self.nas / "done", self.work):
            folder.mkdir(parents=True)
        self.filename = "A_00000012_0054.txt"
        self.content = b"synthetic HIS contents"
        mounted = patch.object(Path, "is_mount", return_value=True)
        mounted.start()
        self.addCleanup(mounted.stop)

    def test_publishes_once_without_overwriting(self):
        publish_admission(self.nas, self.work, self.filename, self.content)
        path = self.nas / "imported" / self.filename
        self.assertEqual(path.read_bytes(), self.content)
        with self.assertRaises(IntakeError):
            publish_admission(self.nas, self.work, self.filename, b"other content")
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_rejects_pending_medical_file(self):
        (self.nas / "edit-patient" / "E_00000012_0099.txt").write_bytes(self.content)
        with self.assertRaisesRegex(IntakeError, "already awaiting"):
            publish_admission(self.nas, self.work, self.filename, self.content)

    def test_rejects_previous_archive_and_busy_lock(self):
        (self.nas / "done" / self.filename).write_bytes(self.content)
        with self.assertRaisesRegex(IntakeError, "already exists"):
            publish_admission(self.nas, self.work, self.filename, self.content)
        with (self.work / "hisscript.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(IntakeError, "OmniSync is running"):
                publish_admission(self.nas, self.work, self.filename, self.content)

    def test_socket_requires_expected_peer_and_reports_invalid_request(self):
        for uid, expected in ((os.getuid(), True), (os.getuid() + 1, False)):
            with self.subTest(authorized=expected):
                server, client = socket.socketpair()
                with (
                    server, client,
                    patch("medical_prescription_admin.his_intake.pwd.getpwnam", return_value=SimpleNamespace(pw_uid=uid)),
                ):
                    client.sendall(b"{}\n")
                    client.shutdown(socket.SHUT_WR)
                    serve(server, "frappe", self.nas, self.work)
                    server.shutdown(socket.SHUT_WR)
                    reply = client.recv(4096)
                    if expected:
                        self.assertFalse(json.loads(reply)["queued"])
                    else:
                        self.assertEqual(reply, b"")
