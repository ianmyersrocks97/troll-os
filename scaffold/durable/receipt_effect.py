"""Create-only receipt effect for a single-driver sandbox (Windows and Linux).

Publish a private, synced file by hard link. Replay compares the entire receipt,
including work_id. Only a truncated prefix of the intended write is recoverable.
"""
from __future__ import annotations

import json
import math
import os
import stat
import tempfile
from pathlib import Path

REQUIRED = ("work_id", "status", "routes_used", "verdict", "usage", "input_digest")
STATUSES = {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}


class Conflict(RuntimeError):
    pass


def canonical(receipt: dict) -> str:
    return json.dumps(receipt, indent=2, sort_keys=True, allow_nan=False)


def _unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate field")
    return obj


def _finite(token):
    number = float(token)
    if not math.isfinite(number):
        raise ValueError("non-finite number")
    return number


def _nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def validate_text(text: str, work_id: str | None = None) -> tuple[bool, str, dict | None]:
    """(valid, reason, parsed). Never raises on malformed input."""
    try:
        data = json.loads(text, object_pairs_hook=_unique_object,
                          parse_float=_finite, parse_constant=_finite)
    except (TypeError, ValueError, RecursionError) as e:
        return False, f"not valid JSON: {type(e).__name__}", None
    if not isinstance(data, dict):
        return False, "receipt is not an object", None
    missing = [k for k in REQUIRED if k not in data]
    if missing:
        return False, f"missing keys {missing}", data
    if not isinstance(data["status"], str) or data["status"] not in STATUSES:
        return False, "bad status", data
    if not _nonblank(data["work_id"]) or not _nonblank(data["input_digest"]):
        return False, "bad work_id or input_digest", data
    if work_id is not None and data["work_id"] != work_id:
        return False, "work_id mismatch", data
    if not isinstance(data["usage"], dict) or not isinstance(data["verdict"], dict):
        return False, "usage and verdict must be objects", data
    routes = data["routes_used"]
    if not isinstance(routes, list) or not routes or not all(
        _nonblank(r) or (isinstance(r, dict) and r) for r in routes
    ):
        return False, "bad routes_used", data
    return True, "ok", data


def validate_file(path: Path, work_id: str | None = None):
    try:
        return validate_text(Path(path).read_text(encoding="utf-8"), work_id)
    except (OSError, ValueError, TypeError) as e:
        return False, f"unreadable: {type(e).__name__}", None


def _inspect(path: Path, text: str):
    """Return a recoverable snapshot, None for an exact replay, or refuse."""
    original = path.lstat()
    if not stat.S_ISREG(original.st_mode):
        raise Conflict(f"not a regular receipt at {path}")
    raw = path.read_bytes()
    try:
        ok, why, existing = validate_text(raw.decode("utf-8"))
    except UnicodeDecodeError as e:
        raise Conflict(f"unreadable receipt at {path}") from e
    if ok:
        if canonical(existing) == text:
            return None
        raise Conflict(f"different valid receipt already stored at {path}")
    # Legacy Windows text writes use CRLF, possibly cut between CR and LF.
    if not any(candidate.encode().startswith(raw) for candidate in (text, text.replace("\n", "\r\n"))):
        raise Conflict(f"ambiguous receipt at {path}: {why}")
    return original, raw


def _quarantine(path: Path, original, raw: bytes):
    # One exclusive evidence name per modification time also fences competing
    # recoveries of this snapshot. Keep any pre-existing evidence untouched.
    evidence = path.with_name(f"{path.name}.partial.{original.st_mtime_ns}")
    try:
        os.link(path, evidence)
    except FileExistsError as e:
        raise Conflict(f"quarantine already exists at {evidence}") from e
    try:
        if (not os.path.samestat(original, evidence.lstat()) or path.read_bytes() != raw
                or not os.path.samestat(original, path.lstat())):
            raise Conflict(f"receipt changed during recovery at {path}")
        path.unlink()
    except (OSError, Conflict):
        # Keep the evidence if another writer detached the original name.
        if path.samefile(evidence):
            evidence.unlink()
        raise


def write_once(path: Path, receipt: dict) -> str:
    """Returns 'created' | 'exists_identical' | 'reconciled_partial'. Invalid input raises ValueError."""
    try:
        text = canonical(receipt)
        valid, why, parsed = validate_text(text)
        if not valid or parsed != receipt:  # also reject lossy JSON coercions
            raise ValueError(why if not valid else "not a JSON receipt")
    except (TypeError, RecursionError) as e:
        raise ValueError("invalid receipt") from e

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        partial = _inspect(path, text)
        if partial is None:
            return "exists_identical"
    except FileNotFoundError:
        partial = None

    stage = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                        prefix=f".{path.name}.", suffix=".tmp", delete=False)
    try:
        with stage:
            stage.write(text)
            stage.flush()
            os.fsync(stage.fileno())
        if partial is not None:
            _quarantine(path, *partial)
        try:
            os.link(stage.name, path)
        except FileExistsError:
            if _inspect(path, text) is not None:
                raise Conflict(f"concurrent partial receipt at {path}")
            return "exists_identical"
        return "reconciled_partial" if partial is not None else "created"
    finally:
        Path(stage.name).unlink()
