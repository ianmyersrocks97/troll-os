"""Create-only, crash-safe receipt effect (stdlib only; same code on Windows and Linux).

An external effect may run twice (DBOS steps are at-least-once) and the process may die at any
byte of the write. Contract:
  * the final path never holds a partially written receipt produced by this writer: content goes
    to a private temp file, is fsynced, then published with os.link (atomic, create-only);
  * a pre-existing final file is RECONCILED, never trusted: valid + identical -> no-op;
    valid + different -> refuse (Conflict, never overwrite); unparsable/invalid (torn write by
    another writer, disk fault) -> quarantined beside it as <name>.partial.<ns>, then re-created;
  * stale temp files from dead writers are removed.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

REQUIRED = ("work_id", "status", "routes_used", "verdict", "usage", "input_digest")
STATUSES = {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}


class Conflict(RuntimeError):
    pass


def canonical(receipt: dict) -> str:
    return json.dumps(receipt, indent=2, sort_keys=True)


def validate_text(text: str, work_id: str | None = None) -> tuple[bool, str, dict | None]:
    """(valid, reason, parsed). Never raises on malformed input."""
    try:
        data = json.loads(text)
    except (ValueError, UnicodeDecodeError) as e:
        return False, f"not valid JSON: {type(e).__name__}", None
    if not isinstance(data, dict):
        return False, "receipt is not an object", None
    missing = [k for k in REQUIRED if k not in data]
    if missing:
        return False, f"missing keys {missing}", data
    if data["status"] not in STATUSES:
        return False, f"bad status {data['status']!r}", data
    if work_id is not None and data["work_id"] != work_id:
        return False, "work_id mismatch", data
    if not isinstance(data["routes_used"], list) or not data["routes_used"]:
        return False, "routes_used empty", data
    return True, "ok", data


def validate_file(path: Path, work_id: str | None = None):
    try:
        return validate_text(Path(path).read_text(encoding="utf-8"), work_id)
    except (OSError, UnicodeDecodeError) as e:
        return False, f"unreadable: {type(e).__name__}", None


def write_once(path: Path, receipt: dict) -> str:
    """Returns 'created' | 'exists_identical' | 'reconciled_partial'. Raises Conflict on a different valid receipt."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = canonical(receipt)
    for stale in path.parent.glob(f".{path.name}.*.tmp"):  # temp files of dead writers
        try:
            stale.unlink()
        except OSError:
            pass
    outcome = "created"
    if path.exists():
        ok, why, existing = validate_file(path, receipt["work_id"])
        if ok and canonical(existing) == text:
            return "exists_identical"
        if ok:
            raise Conflict(f"different valid receipt already stored at {path}; reconcile, do not overwrite")
        os.replace(path, path.with_name(f"{path.name}.partial.{time.time_ns()}"))  # keep evidence, free the name
        outcome = "reconciled_partial"
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.link(tmp, path)  # atomic + create-only: loses cleanly to a concurrent writer
    except FileExistsError:
        ok, _, existing = validate_file(path, receipt["work_id"])
        if not (ok and canonical(existing) == text):
            raise Conflict(f"concurrent writer stored a different receipt at {path}")
        outcome = "exists_identical"
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    return outcome
