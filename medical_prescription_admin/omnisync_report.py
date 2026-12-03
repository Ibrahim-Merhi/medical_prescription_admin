"""Collect structured OmniSync run facts without exporting raw log lines."""

import argparse
import csv
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from urllib.parse import quote


LOGS = ("last_run.txt", "runs.log", "cron.log", "run.log")
IMPORT_LOGS = {"upload_log.csv": "A", "upload_edit_log.csv": "E"}
HIS_FILENAME = re.compile(r"[AE]_[0-9]{1,32}_[0-9]{1,32}\.txt")
IMPORT_ACTIONS = {
    "created": "Admission created",
    "case_updated": "Existing admission updated",
    "active_admission": "Active admission conflict",
}
IMPORT_RESULTS = {*IMPORT_ACTIONS.values(), "Already exists", "Retry pending", "Failed", "Unclassified"}

TAIL_BYTES = 64 * 1024
MAX_EVENTS = 50
TIMESTAMP = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
EXIT_CODE = re.compile(r"\bexit(?:ed with code)? (\d{1,3})\b", re.I)
DURATION = re.compile(r"\b(\d{1,6})s\b")
COUNTS = re.compile(
    r"(\d{1,9}) full check\(s\), (\d{1,9}) lines sent, (\d{1,9}) errors, (\d{1,9}) to retry later"
)
CATEGORIES = {
    "Fallback activated", "Syntax failure", "HIS credentials unavailable",
    "NAS unavailable", "ERPNext API unavailable", "Dependency unavailable",
    "Python startup failure", "Lock held", "No new files", "Synchronization paused",
    "Run completed", "Run failed", "Engine exception",
}


def classify(line, source):
    stamp = TIMESTAMP.match(line)
    if not stamp:
        return None
    text = line[stamp.end():].strip()
    folded = text.lower()
    code_match = EXIT_CODE.search(text)
    code = int(code_match[1]) if code_match else None
    duration_match = DURATION.search(text)
    engine = "Python" if folded.startswith("python") else "Bash" if folded.startswith("bash") else None
    counts = COUNTS.search(text)

    if "fallback" in folded and (folded.startswith("python") or "fallback:" in folded):
        category = "Fallback activated"
        engine = "Bash"
    elif "indentationerror" in folded or "syntaxerror" in folded:
        category = "Syntax failure"
        engine = "Python"
    elif "his api credentials unavailable" in folded:
        category = "HIS credentials unavailable"
    elif "his share unavailable" in folded:
        category = "NAS unavailable"
    elif "api unavailable http=" in folded:
        category = "ERPNext API unavailable"
    elif "dependency unavailable" in folded or "nas or erpnext unavailable" in folded:
        category = "Dependency unavailable"
    elif "crashed or could not start" in folded:
        category = "Python startup failure"
    elif "holds the lock" in folded or "locked:" in folded:
        category = "Lock held"
    elif "nothing new" in folded:
        category = "No new files"
    elif folded.startswith("off:"):
        category = "Synchronization paused"
    elif "fatal:" in folded:
        category = "Engine exception"
    elif engine and code is not None:
        category = "Run completed" if code == 0 else "Run failed"
    else:
        return None

    event = {
        "time": stamp[1],
        "source": source,
        "engine": engine,
        "result": category,
        "exit_code": code,
        "duration": int(duration_match[1]) if duration_match else None,
    }
    if counts:
        event.update(zip(("checks", "sent", "errors", "retry"), map(int, counts.groups()), strict=True))
    return event


def _tail(path):
    with path.open("rb") as stream:
        end = stream.seek(0, os.SEEK_END)
        offset = max(0, end - TAIL_BYTES)
        stream.seek(offset)
        if offset:
            stream.readline(TAIL_BYTES)
        return stream.read(TAIL_BYTES).decode("utf-8", errors="replace").splitlines()



def _import_result(raw):
    if raw.startswith("RETRY_LATER:"):
        return "Retry pending"
    if raw == "SKIPPED: case already exists in ERPNext":
        return "Already exists"
    if "Already Admission Scheduled Patient" in raw:
        return "Active admission conflict"
    if raw.startswith(("ERROR:", "CONNECTION_ERROR:", "INVALID_JSON:", "INVALID_API_MESSAGE:", "CURL_ERROR(", "SKIPPED:")):
        return "Failed"
    try:
        payload = json.loads(raw)
    except ValueError:
        return "Unclassified"
    if not isinstance(payload, dict):
        return "Unclassified"
    if "exc_type" in payload or "exception" in payload:
        return "Failed"
    message = payload.get("message")
    if not isinstance(message, dict):
        return "Unclassified"
    if message.get("status") in ("error", "failed", "failure"):
        return "Failed"
    action = message.get("action")
    return IMPORT_ACTIONS.get(action, "Unclassified") if isinstance(action, str) else "Unclassified"



def _processed_at(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00", value):
        return None
    try:
        return datetime.fromisoformat(value).isoformat(timespec="seconds")
    except ValueError:
        return None


def collect_imports(directory):
    reports = {}
    for source, kind in IMPORT_LOGS.items():
        try:
            rows = _tail(directory / source)
        except OSError:
            reports[source] = None
            continue
        events = []
        for line in reversed(rows):
            try:
                fields = next(csv.reader([line.lstrip("\ufeff")], strict=True), [])
            except csv.Error:
                continue
            if len(fields) not in (8, 9) or not HIS_FILENAME.fullmatch(fields[0]) or fields[0][0] != kind:
                continue
            event = {"filename": fields[0], "result": _import_result(fields[7])}
            if len(fields) == 9 and (processed := _processed_at(fields[8])):
                event["processed_at"] = processed
            events.append(event)
            if len(events) == MAX_EVENTS:
                break
        reports[source] = events
    return reports


def _read_imports(raw):
    reports = {}
    for source, kind in IMPORT_LOGS.items():
        rows = raw.get(source)
        if not isinstance(rows, list):
            reports[source] = None
            continue
        reports[source] = []
        for row in rows[:MAX_EVENTS]:
            if not isinstance(row, dict):
                continue
            name, result = row.get("filename"), row.get("result")
            if (
                isinstance(name, str) and HIS_FILENAME.fullmatch(name) and name[0] == kind
                and isinstance(result, str) and result in IMPORT_RESULTS
            ):
                event = {"filename": name, "result": result}
                if processed := _processed_at(row.get("processed_at")):
                    event["processed_at"] = processed
                reports[source].append(event)
    return reports


def collect(directory):
    events = []
    missing = []
    for source in LOGS:
        try:
            lines = _tail(directory / source)
        except OSError:
            missing.append(source)
            continue
        syntax_failure = False
        for line in lines:
            if source == "cron.log" and re.match(r"^\s*(IndentationError|SyntaxError):", line):
                syntax_failure = True
                continue
            event = classify(line, source)
            if event is None:
                continue
            if syntax_failure and event["result"] == "Fallback activated":
                events.append(dict(event, engine="Python", result="Syntax failure"))
            syntax_failure = False
            events.append(event)
    events.sort(key=lambda event: event["time"], reverse=True)
    return {
        "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "missing": missing,
        "events": events[:MAX_EVENTS],
        "imports": collect_imports(directory),
    }



def retain_history(path, events, days):
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o640)
    os.close(fd)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS event (
            time TEXT NOT NULL, source TEXT NOT NULL, detail TEXT NOT NULL,
            PRIMARY KEY (time, source, detail)
        ) WITHOUT ROWID""")
        db.executemany("INSERT OR IGNORE INTO event VALUES (?, ?, ?)", (
            (event["time"], event["source"], json.dumps(event, sort_keys=True))
            for event in events if event["time"][:10] >= cutoff
        ))
        db.execute("DELETE FROM event WHERE time < ?", (cutoff,))


def history_page(path, source, offset, page_size):
    uri = "file:" + quote(str(Path(path).absolute())) + "?mode=ro"
    where = "WHERE source = ?" if source else ""
    params = [source] if source else []
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
        rows = db.execute(
            f"SELECT detail FROM event {where} ORDER BY time DESC, source, detail LIMIT ? OFFSET ?",
            (*params, page_size + 1, offset),
        ).fetchall()
    return [json.loads(row[0]) for row in rows[:page_size]], len(rows) > page_size


def read_report(path):
    with Path(path).open("rb") as stream:
        data = json.loads(stream.read(TAIL_BYTES))
    collected = datetime.fromisoformat(data["collected_at"])
    if collected.tzinfo is None:
        raise ValueError("Invalid snapshot timestamp")
    events = []
    for event in data["events"][:MAX_EVENTS]:
        if event.get("source") not in LOGS or event.get("result") not in CATEGORIES:
            continue
        if not TIMESTAMP.fullmatch(event.get("time", "")):
            continue
        clean = {key: event[key] for key in ("time", "source", "result")}
        clean["engine"] = event.get("engine") if event.get("engine") in {"Python", "Bash"} else None
        for key in ("exit_code", "duration", "checks", "sent", "errors", "retry"):
            value = event.get(key)
            clean[key] = value if type(value) is int and 0 <= value <= 10**9 else None
        events.append(clean)
    age = (datetime.now(timezone.utc) - collected).total_seconds()
    return {
        "collected_at": collected.isoformat(timespec="seconds"),
        "missing": [source for source in LOGS if source in data["missing"]],
        "events": events,
        "imports": _read_imports(data.get("imports", {})),
        "stale": not 0 <= age < 180,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log-directory", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--history", type=Path)
    parser.add_argument("--retention-days", type=int, default=30)
    args = parser.parse_args()
    if not 1 <= args.retention_days <= 90:
        parser.error("--retention-days must be between 1 and 90")
    report = collect(args.log_directory)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=args.output.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(report, stream)
        temporary.chmod(0o640)
        temporary.replace(args.output)
        if args.history:
            retain_history(args.history, report["events"], args.retention_days)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
