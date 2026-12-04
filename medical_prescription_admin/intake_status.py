"""Live intake socket status, separate from staging acceptance."""

import json
import socket

import frappe


def intake_status():
    path = frappe.conf.get("mpa_his_intake_socket")
    if not path:
        return {"ready": False, "reason": "The site has no intake socket configured."}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(2)
            connection.connect(path)
            connection.sendall(b'{"operation":"health"}\n')
            connection.shutdown(socket.SHUT_WR)
            with connection.makefile("rb") as response:
                result = json.loads(response.readline(4096))
    except (OSError, ValueError, TypeError):
        return {"ready": False, "reason": "The intake socket did not answer the health check."}
    if not isinstance(result, dict):
        return {"ready": False, "reason": "The intake service returned an invalid health response."}
    if result.get("ready") is True and result.get("protocol") == 1:
        return {"ready": True, "reason": "The intake service and required directories responded."}
    return {"ready": False, "reason": "The intake service did not verify its filesystem prerequisites. Check the service log."}
