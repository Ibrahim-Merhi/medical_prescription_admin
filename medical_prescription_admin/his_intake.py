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
import stat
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



def archive_processed_edit(nas, workdir, filename, expected_sha256=None):
    if not isinstance(filename, str) or not re.fullmatch(r"E_[0-9]{1,32}_[0-9]{1,32}\.txt", filename):
        raise IntakeError("Use an exact patient-edit TXT filename.")
    if not nas.is_mount():
        raise IntakeError("The HIS share is unavailable.")

    lock = os.open(workdir / "hisscript.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o640)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise IntakeError("OmniSync is running. Try again after this pass finishes.") from None
        if not nas.is_mount():
            raise IntakeError("The HIS share is unavailable.")
        source_folder, archive = nas / "edit-patient", nas / "edit-patient-done"
        if any(folder.is_symlink() or not folder.is_dir() for folder in (source_folder, archive)):
            raise IntakeError("The edit intake or archive folder is unavailable.")
        if _exists(archive / filename):
            raise IntakeError("An archive copy already exists. Review it before taking further action.")
        try:
            with (workdir / "processed_edit_files.txt").open(encoding="utf-8") as records:
                registered = any(line.rstrip("\r\n") == filename for line in records)
            saved_hash = None
            with (workdir / "processed_edit_hashes.txt").open(encoding="utf-8") as fingerprints:
                for line in fingerprints:
                    name, _, digest = line.rstrip("\r\n").partition("|")
                    if name == filename:
                        saved_hash = digest
        except FileNotFoundError:
            raise IntakeError("The successful edit registries are unavailable.") from None
        if not registered or not saved_hash or not re.fullmatch(r"[a-f0-9]{64}", saved_hash):
            raise IntakeError("OmniSync has no successful checksum for this revision.")
        if _exists(workdir / "quarantine" / filename):
            raise IntakeError("A quarantine copy exists. Review the conflicting state first.")
        try:
            fd = os.open(source_folder / filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            raise IntakeError("The edit file is not available in the incoming folder.") from None
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise IntakeError("The source is not a regular TXT file.")
            content = stream.read(MAX_BYTES + 1)
        if not 0 < len(content) <= MAX_BYTES or hashlib.sha256(content).hexdigest() != saved_hash:
            raise IntakeError("The incoming file does not match the successful checksum.")
        if expected_sha256 is None:
            return {"sha256": saved_hash, "archived": False}
        if expected_sha256 != saved_hash:
            raise IntakeError("The revision has changed. Preview the archive operation again.")

        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=archive, prefix=".mpa-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(temporary, archive / filename)
            except FileExistsError:
                raise IntakeError("An archive copy appeared during recovery. No copy was replaced.") from None
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    print("Manual HIS archive could not remove its temporary file", file=sys.stderr)
        print(f"Manual archive-only copy completed sha256={saved_hash}", file=sys.stderr)
        return {"sha256": saved_hash, "archived": True}
    finally:
        os.close(lock)




def quarantine_evidence(workdir, filename):
    if not isinstance(filename, str) or not PENDING_NAME.fullmatch(filename):
        raise IntakeError("Use an exact quarantined HIS TXT filename.")
    quarantine = workdir / "quarantine"
    if quarantine.is_symlink() or not quarantine.is_dir():
        raise IntakeError("The quarantine directory is unavailable.")
    try:
        fd = os.open(quarantine / filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise IntakeError("The quarantined file is unavailable.") from None
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise IntakeError("The quarantined source is not a regular TXT file.")
        content = stream.read(MAX_BYTES + 1)
    if not 0 < len(content) <= MAX_BYTES:
        raise IntakeError("The quarantined file is empty or exceeds the manual intake size limit.")
    return {
        "sha256": hashlib.sha256(content).hexdigest(),
        "content": base64.b64encode(content).decode("ascii"),
    }


def recover_quarantined_file(nas, workdir, filename, expected_sha256=None):
    if not isinstance(filename, str) or not (match := PENDING_NAME.fullmatch(filename)):
        raise IntakeError("Use an exact quarantined admission or patient-edit TXT filename.")
    if not nas.is_mount():
        raise IntakeError("The HIS share is unavailable.")

    edit = filename.startswith("E_")
    incoming, archived, active = (
        ("edit-patient", "edit-patient-done", "edit-patient-active-admission") if edit
        else ("imported", "done", "active-admission")
    )
    registries = (
        ("processed_edit_files.txt", "edit_active_admission_files.txt") if edit
        else ("processed_files.txt", "active_admission_files.txt")
    )

    lock = os.open(workdir / "hisscript.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o640)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise IntakeError("OmniSync is running. Try again after this pass finishes.") from None
        if not nas.is_mount():
            raise IntakeError("The HIS share is unavailable.")
        quarantine = workdir / "quarantine"
        destination = nas / incoming
        if any(folder.is_symlink() or not folder.is_dir() for folder in (quarantine, destination)):
            raise IntakeError("The quarantine or intake folder is unavailable.")
        for folder in (nas / archived, nas / active):
            if folder.is_symlink() or _exists(folder / filename):
                raise IntakeError("A processed or active copy exists or requires review.")
        for folder in (nas / "imported", nas / "edit-patient"):
            if folder.is_symlink() or not folder.is_dir():
                raise IntakeError("Both HIS intake folders must be available.")
            with os.scandir(folder) as pending:
                for entry in pending:
                    identifiers = PENDING_NAME.fullmatch(entry.name)
                    if identifiers and (identifiers[1] == match[1] or identifiers[2] == match[2]):
                        raise IntakeError("A file for this medical file or case is already awaiting OmniSync.")
        for name in registries:
            try:
                with (workdir / name).open(encoding="utf-8", errors="replace") as records:
                    if any(line.rstrip("\r\n") == filename for line in records):
                        raise IntakeError("A prior successful or active admission is recorded for this file.")
            except FileNotFoundError:
                continue
        if edit:
            for name in ("processed_edit_hashes.txt", "edit_active_admission_hashes.txt"):
                try:
                    with (workdir / name).open(encoding="utf-8", errors="replace") as records:
                        if any(line.partition("|")[0] == filename for line in records):
                            raise IntakeError("An earlier edit revision is already registered and requires review.")
                except FileNotFoundError:
                    continue
        source = quarantine / filename
        try:
            fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            raise IntakeError("The quarantined file is unavailable.") from None
        with os.fdopen(fd, "rb") as stream:
            original = os.fstat(stream.fileno())
            if not stat.S_ISREG(original.st_mode):
                raise IntakeError("The quarantined source is not a regular TXT file.")
            content = stream.read(MAX_BYTES + 1)
        if not 0 < len(content) <= MAX_BYTES:
            raise IntakeError("The quarantined file is empty or exceeds the manual intake size limit.")
        digest = hashlib.sha256(content).hexdigest()
        if expected_sha256 is None:
            return {
                "sha256": digest, "content": base64.b64encode(content).decode("ascii"),
                "modified": int(original.st_mtime),
            }
        if expected_sha256 != digest:
            raise IntakeError("The quarantined file changed. Preview the recovery again.")

        backup_root = workdir / "backups"
        if backup_root.is_symlink() or not backup_root.is_dir():
            raise IntakeError("The OmniSync backup directory is unavailable.")
        backup = backup_root / f"mpa-{digest}-{filename}"
        if not _exists(backup):
            _publish_copy(backup, content)
        else:
            with os.fdopen(os.open(backup, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode) or stream.read(MAX_BYTES + 1) != content:
                    raise IntakeError("The existing recovery backup cannot be verified.")

        registry = workdir / ("failed_edit_files.txt" if edit else "failed_files.txt")
        if registry.is_symlink():
            raise IntakeError("The failed admission registry requires review.")
        if registry.exists():
            temporary = None
            try:
                with registry.open("rb") as records, tempfile.NamedTemporaryFile(
                    dir=workdir, prefix=".mpa-failed-", delete=False,
                ) as stream:
                    temporary = Path(stream.name)
                    for line in records:
                        if line.rstrip(b"\r\n") != filename.encode("ascii"):
                            stream.write(line)
                    stream.flush()
                    os.fsync(stream.fileno())
                temporary.replace(registry)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        _publish_copy(destination / filename, content)
        current = source.lstat()
        if (current.st_dev, current.st_ino, current.st_mtime_ns, current.st_size) != (
            original.st_dev, original.st_ino, original.st_mtime_ns, original.st_size
        ):
            raise IntakeError("The quarantine source changed during recovery. Check the intake and backup before retrying.")
        source.unlink()
        print(f"Manual quarantine file queued sha256={digest}", file=sys.stderr)
        return {"sha256": digest, "queued": True}
    finally:
        os.close(lock)


def _publish_copy(destination, content):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".mpa-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, destination)
        except FileExistsError:
            raise IntakeError("A destination copy already exists. No file was replaced.") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)



def intake_health(nas, workdir):
    """Report observable filesystem prerequisites without writing to them."""
    if not nas.is_mount():
        return {"ready": False, "reason": "The configured HIS share is not mounted."}
    lock = workdir / "hisscript.lock"
    if lock.is_symlink() or not lock.is_file() or not os.access(lock, os.R_OK | os.W_OK):
        return {"ready": False, "reason": "The existing OmniSync lock is unavailable to the intake account."}
    folders = (
        nas / "imported", nas / "done", nas / "edit-patient", nas / "edit-patient-done",
        workdir / "quarantine", workdir / "backups",
    )
    if any(folder.is_symlink() or not folder.is_dir() or not os.access(folder, os.R_OK | os.W_OK | os.X_OK)
           for folder in folders):
        return {"ready": False, "reason": "An intake, archive, quarantine, or backup directory is unavailable."}
    return {"ready": True, "protocol": 1}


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
        operation = request.get("operation", "queue_admission")
        if operation == "health":
            result = intake_health(nas, workdir)
        elif operation == "reconcile_preview":
            result = quarantine_evidence(workdir, request["filename"])
        elif operation in {"archive_preview", "archive_execute"}:
            expected = request["expected_sha256"] if operation == "archive_execute" else None
            if operation == "archive_execute" and (
                not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected)
            ):
                raise IntakeError("A valid preview checksum is required.")
            result = archive_processed_edit(nas, workdir, request["filename"], expected)
        elif operation in {"quarantine_preview", "quarantine_execute"}:
            expected = request["expected_sha256"] if operation == "quarantine_execute" else None
            if operation == "quarantine_execute" and (
                not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected)
            ):
                raise IntakeError("A valid preview checksum is required.")
            result = recover_quarantined_file(nas, workdir, request["filename"], expected)
        elif operation == "queue_admission":
            content = base64.b64decode(request["content"], validate=True)
            publish_admission(nas, workdir, request["filename"], content)
            digest = hashlib.sha256(content).hexdigest()
            print(f"Manual HIS admission queued sha256={digest}", file=sys.stderr)
            result = {"queued": True, "sha256": digest}
        else:
            raise IntakeError("Unsupported intake action.")
    except IntakeError as error:
        result = {"queued": False, "reason": str(error)}
    except (AttributeError, ValueError, KeyError, TypeError, OSError):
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
