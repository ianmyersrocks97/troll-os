"""Common, job-confined I/O for system evidence. No host permission is conveyed by an input field."""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .core import Blocked, confined
from .media_base import digest, items, read_json, source, target, text, tools, write_json

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def tag(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def label(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value):
        raise ValueError("Choose a short local identifier without paths or spaces.")
    return value


def labels(value, *, lo=1, hi=64):
    names = [label(v) for v in items(value, lo, hi)]
    if len(names) != len(set(names)):
        raise ValueError("Use distinct local identifiers.")
    return names


def stamp(value):
    when = datetime.fromisoformat(text(value, 48))
    if when.tzinfo is None:
        raise ValueError("Include an explicit time zone.")
    return when.astimezone(timezone.utc)


def approved(data):
    if data.get("authorized") is not True:
        raise Blocked("Use authorized local evidence and confirm the scope before processing.")


def put(root, name, body):
    write_json(target(root, name), body)
    return name


def read(root, name):
    return read_json(source(root, name, (".json",), 2 << 20))


def report(root, value, *files):
    return {"files": [put(root, "result.json", value), *files]}


def system_metrics():
    """Only approved system packages may read the local CPU and memory counters."""
    try:
        from .system_psutil import admitted_psutil
        return admitted_psutil()
    except ImportError as exc:
        raise Blocked("The verified local psutil system metrics package is unavailable.") from exc


def pack(specs, operation, example, verify):
    """Only local analysis, reversible job artifacts or deterministic in-memory experiments."""
    def scoped(n, data, root):
        for key in ("install", "actuate", "send", "submit", "delete_host", "apply_to_host", "launch",
                    "start_service", "secret", "password", "api_key", "credentials", "private_key"):
            if key in data and data[key] is not False:
                raise Blocked("A local evidence job cannot change devices, use credentials or cause external effects.")
        return operation(n, data, root)

    def checked(n, data, result, root):
        if result["files"][0] != "result.json":
            return False
        return verify(n, data, read(root, "result.json"), result["files"][1:], root)

    return tools(specs, scoped, example, checked)


def sample_files(root):
    paths = ["notes.txt", "design.json"]
    target(root, paths[0]).write_text("Orchard lighting plan\n", encoding="utf-8")
    put(root, paths[1], {"version": 2, "palette": ["indigo", "gold"]})
    return paths


SAFE_CONTENT = (".txt", ".md", ".json", ".csv", ".png", ".jpg", ".webp", ".wav", ".mp4", ".glb")


def assets(root, names):
    seen = set()
    entries = []
    for name in items(names, hi=32):
        path = source(root, name, SAFE_CONTENT, 8 << 20)
        if name.casefold() in seen:
            raise ValueError("Duplicate file in the selected set.")
        seen.add(name.casefold())
        entries.append((name, path, digest(path)))
    if sum(path.stat().st_size for _,path,_ in entries) > 32 << 20:
        raise ValueError("Choose a set no larger than 32 MiB.")
    return entries


def restore_probe(archive, entries, root):
    """Read known file names only. Never extract paths, links, or executable payloads from a ZIP."""
    started = time.perf_counter()
    restored = {}
    with tempfile.TemporaryDirectory(dir=root, prefix=".restore-") as folder, zipfile.ZipFile(archive, "r") as bundle:
        if sorted(bundle.namelist()) != sorted(name for name,_,_ in entries):
            raise ValueError("Archive inventory does not match the selected file set.")
        for i, (name, src, expected) in enumerate(entries):
            if bundle.getinfo(name).file_size != src.stat().st_size:
                raise ValueError("The restored size differs from the source.")
            path = target(Path(folder), f"restore-{i}.bin")
            with bundle.open(name) as stream, path.open("xb") as copy:
                remaining = src.stat().st_size
                while remaining:
                    chunk = stream.read(min(remaining, 65536))
                    if not chunk:
                        raise ValueError("Truncated archive member.")
                    copy.write(chunk)
                    remaining -= len(chunk)
            if digest(path) != expected:
                raise ValueError("Restored file differs from the source.")
            restored[name] = expected
    return {"restored": restored, "restore_ms": 1000 * (time.perf_counter() - started)}


def archive(n, data, root):
    approved(data)
    entries = assets(root, data.get("files"))
    name = "portable.zip" if n == 520 else "archive.zip"
    path = target(root, name)
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as output:
        for filename, file, _ in entries:
            output.write(file, filename)
    proof = restore_probe(path, entries, root)
    proof.update(byte_count=sum(path.stat().st_size for _,path,_ in entries), archive_sha256=digest(path),
                 original_files_removed=False, operation=n, destination="isolated local job")
    return report(root, proof, name)


def check_archive(n, data, body, names, root):
    entries = assets(root, data["files"])
    archive_path = confined(root, names[0])
    return (body["operation"] == n and body["archive_sha256"] == digest(archive_path)
            and not body["original_files_removed"] and body["restore_ms"] >= 0
            and body["restored"] == restore_probe(archive_path, entries, root)["restored"]
            and all(digest(path) == body["restored"][name] for name, path, _ in entries))
