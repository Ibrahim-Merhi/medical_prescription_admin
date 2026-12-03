import os
import socket
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medical_prescription_admin.omnisync_credentials import send_credentials


class OmniSyncCredentialsTests(unittest.TestCase):
    def test_sends_config_only_to_expected_peer(self):
        for uid, expected in ((os.getuid(), True), (os.getuid() + 1, False)):
            server, client = socket.socketpair()
            with self.subTest(allowed=expected), server, client:
                values = {"api_key": "test-key", "api_secret": "test-secret"}
                settings = SimpleNamespace(get_password=lambda field, **kwargs: values[field])
                with (
                    patch("medical_prescription_admin.omnisync_credentials.pwd.getpwnam", return_value=SimpleNamespace(pw_uid=uid)),
                    patch("frappe.init"),
                    patch("frappe.connect"),
                    patch("frappe.get_single", return_value=settings) as get_settings,
                    patch("frappe.destroy"),
                ):
                    send_credentials(server, "test.site", ".", "test-account")
                    self.assertEqual(get_settings.called, expected)
                server.shutdown(socket.SHUT_WR)
                self.assertEqual(
                    client.recv(1024),
                    b'header = "Authorization: token test-key:test-secret"\n' if expected else b"",
                )
