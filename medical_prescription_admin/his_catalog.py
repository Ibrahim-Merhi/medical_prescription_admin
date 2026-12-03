"""Build and query a bounded, read-only index of approved OmniSync folders."""

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from urllib.parse import quote


NAME = re.compile(r"[AE]_([0-9]{1,32})_([0-9]{1,32})\.txt")
NUMBER = re.compile(r"[0-9]{1,32}")
NAS_FOLDERS = {
    "done": "Done",
    "edit-patient-done": "Edit done",
    "active-admission": "Active admission",
    "edit-patient-active-admission": "Active patient edit",
    "deleted": "Deleted folder",
    "skipped": "Skipped folder",
}
LOCAL_FOLDERS = {"quarantine": "Quarantine", "deleted": "Local deleted folder", "skipped": "Local skipped folder"}
MAX_ENTRIES = 100000


def build_catalog(nas, local, output):
    nas, local, output = map(Path, (nas, local, output))
    fd, path = tempfile.mkstemp(dir=output.parent)
    os.close(fd)
    temporary = Path(path)
    try:
        with sqlite3.connect(temporary) as db:
            db.executescript("""
                CREATE TABLE file (name TEXT, medical_file TEXT, location TEXT, size INTEGER, modified INTEGER);
                CREATE INDEX by_name ON file(name);
                CREATE INDEX by_medical_file ON file(medical_file);
                CREATE INDEX by_location_time ON file(location, modified DESC, name);
                CREATE TABLE folder (label TEXT, status TEXT);
                CREATE TABLE metadata (collected_at TEXT);
            """)
            for root, folders, available in ((nas, NAS_FOLDERS, nas.is_mount()), (local, LOCAL_FOLDERS, True)):
                for subdir, label in folders.items():
                    folder = root / subdir
                    status = "Unavailable"
                    if available and not folder.is_symlink():
                        try:
                            with os.scandir(folder) as entries:
                                status = "Scanned"
                                for number, entry in enumerate(entries):
                                    if number >= MAX_ENTRIES:
                                        status = "Partial scan"
                                        break
                                    match = NAME.fullmatch(entry.name)
                                    if not match:
                                        continue
                                    try:
                                        if not entry.is_file(follow_symlinks=False):
                                            continue
                                        metadata = entry.stat(follow_symlinks=False)
                                    except OSError:
                                        status = "Partial scan"
                                        continue
                                    db.execute("INSERT INTO file VALUES (?, ?, ?, ?, ?)", (
                                        entry.name, match[1], label, metadata.st_size, int(metadata.st_mtime),
                                    ))
                        except OSError:
                            status = "Unavailable"
                    db.execute("INSERT INTO folder VALUES (?, ?)", (label, status))
            db.execute("INSERT INTO metadata VALUES (?)", (datetime.now(timezone.utc).isoformat(timespec="seconds"),))
        temporary.chmod(0o640)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)


def lookup(path, query):
    column = "name" if NAME.fullmatch(query) else "medical_file"
    uri = "file:" + quote(str(Path(path).absolute())) + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            f"SELECT name, location, size, modified FROM file WHERE {column} = ? ORDER BY modified DESC, name LIMIT 51",
            (query,),
        ).fetchall()
        collected = db.execute("SELECT collected_at FROM metadata").fetchone()[0]
        folders = db.execute("SELECT label, status FROM folder").fetchall()
    return {
        "available": True,
        "files": [dict(row) for row in rows[:50]],
        "limited": len(rows) > 50,
        "collected_at": collected,
        "folders": [dict(row) for row in folders],
    }



def latest_file_times(path, filenames):
    filenames = sorted(set(filenames))
    if not filenames:
        return {}
    uri = "file:" + quote(str(Path(path).absolute())) + "?mode=ro"
    placeholders = ", ".join("?" for _ in filenames)
    with sqlite3.connect(uri, uri=True) as db:
        return dict(db.execute(
            f"SELECT name, MAX(modified) FROM file WHERE name IN ({placeholders}) GROUP BY name",
            filenames,
        ))



def reconciliation_page(path, folder, offset, page_size):
    uri = "file:" + quote(str(Path(path).absolute())) + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "SELECT name, location FROM file WHERE location = ? ORDER BY modified DESC, name LIMIT ? OFFSET ?",
            (folder, page_size + 1, offset),
        ).fetchall()
        collected = db.execute("SELECT collected_at FROM metadata").fetchone()[0]
        scan = db.execute("SELECT status FROM folder WHERE label = ?", (folder,)).fetchone()
    return {
        "available": True,
        "rows": [dict(row) for row in rows[:page_size]],
        "has_more": len(rows) > page_size,
        "collected_at": collected,
        "folder_status": scan["status"] if scan else "Unavailable",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nas-root", required=True, type=Path)
    parser.add_argument("--log-directory", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    build_catalog(args.nas_root, args.log_directory, args.output)


if __name__ == "__main__":
    main()
