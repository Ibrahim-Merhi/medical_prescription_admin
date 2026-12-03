"""Collect structured OmniSync run facts without exporting raw log lines."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import tempfile


LOGS = ("last_run.txt", "runs.log", "cron.log", "run.log")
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
    }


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
        "stale": not 0 <= age < 180,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log-directory", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=args.output.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(collect(args.log_directory), stream)
        temporary.chmod(0o640)
        temporary.replace(args.output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
