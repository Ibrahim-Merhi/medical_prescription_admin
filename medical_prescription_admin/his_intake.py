"""Restricted host-side intake for manually reviewed HIS admissions."""

import argparse
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import socket
import struct
import sys
import tempfile


MAX_BYTES = 256 * 1024
MAX_REQUEST = ((MAX_BYTES + 2) // 3) * 4 + 1024
ADMISSION_NAME = re.compile(r"A_([0-9]{1,32})_([0-9]{1,32})\.txt")
PENDING_NAME = re.compile(r"[AE]_([0-9]{1,32})_([0-9]{1,32})\.txt")
NAS_FOLDERS = ("imported", "done", "active-admission", "deleted", "skipped")
STATE_FILES = ("processed_files.txt", "active_admission_files.txt", "failed_files.txt")


class IntakeError(ValueError):
    pass


def _exists(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def publish_admission(nas, workdir, filename, content):
    match = ADMISSION_NAME.fullmatch(filename) if isinstance(filename, str) else None
    if not match or not 0 < len(content) <= MAX_BYTES:
        raise IntakeError("Invalid admission payload.")
    if not nas.is_mount():
        raise IntakeError("The HIS share is unavailable.")
    destination = nas / "imported"
    if not destination.is_dir() or destination.is_symlink():
        raise IntakeError("The HIS intake folder is unavailable.")

    lock = os.open(workdir / "hisscript.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o640)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise IntakeError("OmniSync is running. Try again after this pass finishes.") from None
        if not nas.is_mount():
            raise IntakeError("The HIS share is unavailable.")
        for folder in NAS_FOLDERS:
            location = nas / folder
            if location.is_symlink():
                raise IntakeError("An intake or archive folder is a symbolic link. Review the host configuration.")
            if _exists(location / filename):
                raise IntakeError("A copy already exists in HIS intake or archive. Review it before retrying.")
        for folder in (destination, nas / "edit-patient"):
            if folder.is_symlink() or not folder.is_dir():
                raise IntakeError("An intake folder is unavailable. Verify both HIS inputs before queuing.")
            with os.scandir(folder) as pending:
                for entry in pending:
                    identifiers = PENDING_NAME.fullmatch(entry.name)
                    if identifiers and (identifiers[1] == match[1] or identifiers[2] == match[2]):
                        raise IntakeError("A file for this medical file or case is already awaiting OmniSync.")
        quarantine = workdir / "quarantine"
        if quarantine.is_symlink() or _exists(quarantine / filename):
            raise IntakeError("A quarantine copy exists or quarantine configuration requires review.")
        for state_file in STATE_FILES:
            try:
                with (workdir / state_file).open(encoding="utf-8", errors="replace") as records:
                    if any(line.rstrip("\r\n") == filename for line in records):
                        raise IntakeError("OmniSync already has history for this file. Review it before retrying.")
            except FileNotFoundError:
                continue

        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=destination, prefix=".mpa-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            # Publish atomically while refusing to replace a file provided by SyncPack.
            try:
                os.link(temporary, destination / filename)
            except FileExistsError:
                raise IntakeError("A matching file arrived while the upload was being prepared.") from None
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    print("Manual HIS intake could not remove its temporary file", file=sys.stderr)
    finally:
        os.close(lock)


def serve(connection, account, nas, workdir):
    credentials = struct.Struct("3i")
    _, uid, _ = credentials.unpack(connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, credentials.size))
    if uid != pwd.getpwnam(account).pw_uid:
        return
    try:
        with connection.makefile("rb") as stream:
            raw = stream.readline(MAX_REQUEST + 1)
        if not raw.endswith(b"\n") or len(raw) > MAX_REQUEST:
            raise IntakeError("Invalid admission request.")
        request = json.loads(raw)
        content = base64.b64decode(request["content"], validate=True)
        publish_admission(nas, workdir, request["filename"], content)
        digest = hashlib.sha256(content).hexdigest()
        print(f"Manual HIS admission queued sha256={digest}", file=sys.stderr)
        result = {"queued": True, "sha256": digest}
    except IntakeError as error:
        result = {"queued": False, "reason": str(error)}
    except (ValueError, KeyError, TypeError, OSError):
        print("Manual HIS intake failed while validating or publishing the file", file=sys.stderr)
        result = {"queued": False, "reason": "The intake service could not publish the file. Check its service log."}
    connection.sendall(json.dumps(result).encode("utf-8") + b"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nas-root", required=True, type=Path)
    parser.add_argument("--omnisync-directory", required=True, type=Path)
    parser.add_argument("--account", required=True)
    args = parser.parse_args()
    with socket.socket(fileno=0) as connection:
        connection.settimeout(10)
        serve(connection, args.account, args.nas_root, args.omnisync_directory)


if __name__ == "__main__":
    main()
