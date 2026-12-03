"""Systemd socket-activated credential provider for the local OmniSync account."""

import argparse
import pwd
import re
import socket
import struct
import sys

import frappe


TOKEN = re.compile(r"[A-Za-z0-9_-]{1,256}")
PEER_CREDENTIALS = struct.Struct("3i")


def send_credentials(connection, site, sites_path, account):
    peer = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, PEER_CREDENTIALS.size)
    _, uid, _ = PEER_CREDENTIALS.unpack(peer)
    if uid != pwd.getpwnam(account).pw_uid:
        return

    frappe.init(site=site, sites_path=sites_path)
    try:
        frappe.connect(set_admin_as_user=False)
        settings = frappe.get_single("HIS Integration Credentials")
        key = settings.get_password("api_key", raise_exception=False)
        secret = settings.get_password("api_secret", raise_exception=False)
        if not key or not secret or not TOKEN.fullmatch(key) or not TOKEN.fullmatch(secret):
            raise ValueError("Missing or invalid HIS credentials")
        connection.sendall(f'header = "Authorization: token {key}:{secret}"\n'.encode("ascii"))
    finally:
        frappe.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", required=True)
    parser.add_argument("--sites-path", required=True)
    parser.add_argument("--account", required=True)
    args = parser.parse_args()
    try:
        with socket.socket(fileno=0) as connection:
            connection.settimeout(5)
            send_credentials(connection, args.site, args.sites_path, args.account)
    except Exception:
        print("HIS credential provider failed; check the site configuration and stored credentials", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
