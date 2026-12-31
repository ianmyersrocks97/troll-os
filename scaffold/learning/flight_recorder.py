"""Flight recorder: what ran, how long, how it ended. Never what it was about.

One row per event in its own HIVE Store, on this device only, cleared after 30
days. A row holds generated ids, a tool or model id, numbers, a fixed result word
and a hash of the settings. It never holds prompts, answers, file names, paths or
error text, and no caller can pass any of those in.

Rows are written by one background thread, so a slow, locked, read-only or
missing database can only lose rows. It cannot fail or delay the real job.

HIVE_FLIGHT_ROOT picks the folder; "off" turns recording off.
"""
from __future__ import annotations

import atexit
import contextlib
import contextvars
import hashlib
import json
import os
import queue
import re
import sys
import threading
import time
import uuid
from pathlib import Path

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
KEEP_SECONDS = 30 * 24 * 3600
RESULTS = frozenset("ok error blocked stopped check_failed refused declined "
                    "zero-model local-model hosted-cli".split())
COLUMNS = ("id", "at", "run", "parent", "tool", "wait_ms", "run_ms", "tokens", "result", "fingerprint")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@+-]{0,79}")

_CURRENT = contextvars.ContextVar("hive_flight_span", default=None)
# ponytail: bounded queue, rows are dropped past this; raise it if a burst ever outruns the writer.
_QUEUE: queue.Queue = queue.Queue(maxsize=10_000)
_LOCK = threading.Lock()
_writer = None


def root() -> Path | None:
    chosen = os.environ.get("HIVE_FLIGHT_ROOT", "").strip()
    if chosen:
        return None if chosen.lower() == "off" else Path(chosen)
    base = os.environ.get("LOCALAPPDATA" if os.name == "nt" else "XDG_STATE_HOME")
    return (Path(base) if base else Path.home() / ".local" / "state") / "hexgenie-flight"


# Reject email-like '@' and generic file extensions like `.pdf`, `.rtf`, `.heic`, `.env`, `.org`
# while permitting model version dots followed by digits (e.g. `nanbeige4.3-3b`, `qwen3.8-27b-vl`).
_FILENAME_OR_DOMAIN = re.compile(r"\.[A-Za-z][A-Za-z0-9]{1,7}$")


def safe_id(value) -> str:
    """A code or model id. Anything path-like, filename-like, email-like, or wordy is kept only as a hash."""
    text = value if isinstance(value, str) else ""
    if _ID.fullmatch(text) and "@" not in text and not _FILENAME_OR_DOMAIN.search(text):
        return text
    return "id-" + hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:12]


def fingerprint(*settings) -> str:
    return hashlib.sha256(repr(settings).encode("utf-8", "replace")).hexdigest()[:12]


def _count(value):
    return value if type(value) is int and 0 <= value < 2**53 else None


def _ms(value) -> float:
    return round(max(0.0, float(value)), 3)


def record(tool, result, *, wait_ms=0.0, run_ms=0.0, tokens=None, settings="", at=None, own=None):
    """Queue one row. Never raises."""
    try:
        where = root()
        if where is None:
            return
        parent = _CURRENT.get()
        own = own or uuid.uuid4().hex
        row = (own, time.time() if at is None else at, parent["run"] if parent else own,
               parent["id"] if parent else "", safe_id(tool), _ms(wait_ms), _ms(run_ms), _count(tokens),
               result if result in RESULTS else "error", fingerprint(settings))
        _start()
        _QUEUE.put_nowait((where, row))
    except Exception:  # noqa: BLE001 - recording must never touch the job
        pass


@contextlib.contextmanager
def span(tool, *, settings=""):
    """Time one job. The body may set row["result"|"tokens"|"tool"|"settings"]."""
    parent = _CURRENT.get()
    own = uuid.uuid4().hex
    row = {"id": own, "run": parent["run"] if parent else own, "tool": tool,
           "settings": settings, "result": "ok", "tokens": None}
    state = _CURRENT.set(row)
    at, started = time.time(), time.monotonic()
    try:
        yield row
    except BaseException as exc:
        row["result"] = _outcome(exc)
        raise
    finally:
        _CURRENT.reset(state)
        record(row["tool"], row["result"], run_ms=(time.monotonic() - started) * 1000,
               tokens=row["tokens"], settings=row["settings"], at=at, own=own)


def note(*, tokens=None, **values):
    """Add to the job being timed: the model chosen, or tokens it reported."""
    row = _CURRENT.get()
    if row is None:
        return
    row.update(values)
    if _count(tokens) is not None:
        row["tokens"] = (row["tokens"] or 0) + tokens


def _outcome(exc) -> str:
    # Class names only; the message is never read.
    names = {cls.__name__ for cls in type(exc).__mro__}
    for name, result in (("InterruptedError", "stopped"), ("Blocked", "blocked"), ("GpuBusy", "refused"),
                         ("PermissionError", "refused"), ("CheckFailed", "check_failed")):
        if name in names:
            return result
    return "error"


def _start():
    global _writer
    if _writer is None or not _writer.is_alive():
        with _LOCK:
            if _writer is None or not _writer.is_alive():
                _writer = threading.Thread(target=_write, name="hive-flight", daemon=True)
                _writer.start()


def _open(where):
    from scaffold import hive_root
    if str(hive_root.HIVE_SRC) not in sys.path:
        sys.path.insert(0, str(hive_root.HIVE_SRC))
    from hive.storage import Store

    store = Store(where)
    store.db.execute("PRAGMA busy_timeout=1000")
    store.db.execute("CREATE TABLE IF NOT EXISTS flight (id TEXT PRIMARY KEY, at REAL NOT NULL, run TEXT, "
                     "parent TEXT, tool TEXT, wait_ms REAL, run_ms REAL, tokens INTEGER, result TEXT, "
                     "fingerprint TEXT)")
    store.db.execute("CREATE INDEX IF NOT EXISTS flight_at ON flight(at)")
    return store


def _write():
    stores, purged = {}, {}
    while True:
        batch = [_QUEUE.get()]
        while len(batch) < 500:
            try:
                batch.append(_QUEUE.get_nowait())
            except queue.Empty:
                break
        by_root = {}
        for where, row in batch:
            if where is not None:
                by_root.setdefault(where, []).append(row)
        for where, rows in by_root.items():
            try:
                store = stores.get(where) or stores.setdefault(where, _open(where))
                db = store.db
                db.execute("BEGIN IMMEDIATE")
                if time.time() - purged.get(where, 0) > 3600:
                    db.execute("DELETE FROM flight WHERE at < ?", (time.time() - KEEP_SECONDS,))
                    purged[where] = time.time()
                db.executemany("INSERT INTO flight VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
                db.execute("COMMIT")
            except Exception:  # noqa: BLE001 - these rows are lost, the jobs are not
                stale = stores.pop(where, None)
                purged.pop(where, None)
                with contextlib.suppress(Exception):
                    stale.close()
        for where, row in batch:
            if where is None:
                row.set()  # a flush() marker
            _QUEUE.task_done()


def flush(timeout=5.0) -> bool:
    """Wait until queued rows have been written or dropped."""
    if _writer is None or not _writer.is_alive():
        return True
    done = threading.Event()
    try:
        _QUEUE.put((None, done), timeout=timeout)
    except queue.Full:
        return False
    return done.wait(timeout)


atexit.register(flush, 1.0)
