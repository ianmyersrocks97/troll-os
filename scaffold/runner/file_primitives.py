"""W08 developer operations. Only the bound submit function takes untrusted data.

The Windows host supplies a private, stable scope and an independently approved
manifest (sorted relative names, SHA-256 for files and None for directories).
Outputs occupy a logical destination only. There is no filesystem publication.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import stat
import struct
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from types import MappingProxyType

from scaffold.runner import stage_receipt as stage

OPERATIONS = MappingProxyType({
    "file_list": "HIVE-021", "file_find": "HIVE-022",
    "file_pack": "HIVE-023", "file_unpack": "HIVE-023",
    "file_checksum": "HIVE-024", "file_duplicates": "HIVE-025", "file_usage": "HIVE-026",
})
LEDGER_STOP = Path(__file__).resolve().parents[2] / "ledger/overseer/STOP"
COUNT, FILE, TOTAL = 32, 65536, 262144
ARCHIVE = TOTAL + COUNT * 512 + 22
Manifest = tuple[tuple[str, str | None], ...]
Members = tuple[tuple[str, bytes | None], ...]


@dataclass(frozen=True, slots=True)
class Usage:
    logical_bytes: int
    allocated_bytes: None = None
    inaccessible: tuple = ()  # An unreadable path refuses the entire operation.


@dataclass(frozen=True, slots=True)
class Result:
    capability: str
    operation: str
    value: Manifest | Members | tuple[str, ...] | tuple[tuple[str, ...], ...] | bytes | str | Usage


def _require(ok):
    if not ok:
        raise ValueError


def _name(name):
    _require(type(name) is str and len(name) <= 96 and name.count("/") < 4)
    for part in name.split("/"):
        _require(len(part) <= 40 and re.fullmatch(r"[a-z0-9][a-z0-9_-]*(?:\.[a-z0-9][a-z0-9_-]*)*", part)
                 and not PureWindowsPath(part).is_reserved()
                 and part.split(".")[0] not in {"com0", "lpt0", "stop", "brain", "brains", "memory", "memories",
                                              "holdout", "holdouts", "private-evaluator", "private_evaluator",
                                              "private-eval", "private_eval", "agent-memory", "agent_memories",
                                              "verifier-only", "mom-postiz"})


def _tree(entries):
    """Require canonical order, no duplicate, implicit or file-as-parent path."""
    _require(type(entries) is tuple and len(entries) <= COUNT)
    seen = {}
    for entry in entries:
        _require(type(entry) is tuple and len(entry) == 2)
        name, value = entry
        _name(name)
        parent = name.rpartition("/")[0]
        _require(name not in seen and (not parent or parent in seen and seen[parent] is None))
        seen[name] = value
    _require(list(seen) == sorted(seen))
    return seen


def _pack(members: Members) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, data in members:
            folder = data is None
            info = zipfile.ZipInfo(name + ("/" if folder else ""))  # fixed DOS epoch
            info.create_system = 3
            info.external_attr = (0o40700 << 16 | 16) if folder else 0o100600 << 16
            method = zipfile.ZIP_STORED if folder else zipfile.ZIP_DEFLATED
            archive.writestr(info, data or b"", compress_type=method, compresslevel=6)
    raw = buf.getvalue()
    _require(len(raw) <= ARCHIVE)
    return raw


def _unpack(raw: bytes) -> Members:
    # Bound the central directory *before* ZipFile constructs any entry objects.
    _require(22 <= len(raw) <= ARCHIVE and raw[-42:-38] != b"PK\x06\x07")
    sig, disk, start, count, total, size, offset, comment = struct.unpack("<4s4H2IH", raw[-22:])
    _require(sig == b"PK\x05\x06" and disk == start == comment == 0 and count == total <= COUNT
             and size <= count * (46 + 97) and offset + size == len(raw) - 22)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        infos = archive.infolist()
        _require(len(infos) == count and sum(i.file_size for i in infos) <= TOTAL)
        entries = []
        for info in infos:
            folder = info.is_dir()
            _require(info.filename == info.orig_filename and not (info.extra or info.comment or info.flag_bits)
                     and info.compress_size <= ARCHIVE and info.file_size <= FILE and info.create_system == 3
                     and info.external_attr == ((0o40700 << 16 | 16) if folder else 0o100600 << 16)
                     and info.compress_type == (zipfile.ZIP_STORED if folder else zipfile.ZIP_DEFLATED)
                     and (not folder or info.file_size == info.compress_size == 0))
            entries.append((info.filename.removesuffix("/"), None if folder else info))
        members = []
        for name, info in _tree(tuple(entries)).items():
            if info is None:
                members.append((name, None))
            else:
                with archive.open(info) as stream:
                    data = stream.read(FILE + 1)
                _require(len(data) == info.file_size)
                members.append((name, data))
    result = tuple(members)
    _require(_pack(result) == raw)  # local headers, CRCs, offsets and compressed bytes
    return result


def _duplicates(files):
    # Hash buckets are only candidates. A digest collision cannot merge groups.
    buckets = defaultdict(list)
    for name, data in files.items():
        buckets[hashlib.sha256(data).digest()].append(name)
    groups = []
    for names in buckets.values():
        exact = defaultdict(list)
        for name in names:
            exact[files[name]].append(name)
        groups.extend(tuple(group) for group in exact.values() if len(group) > 1)
    return tuple(sorted(groups))


def _evaluate(operation, argument, manifest, members):
    files = {name: data for name, data in members if data is not None}
    match operation:
        case "file_list":
            return manifest
        case "file_find":
            return tuple(name for name in files if name.rpartition("/")[2] == argument)
        case "file_pack":
            return _pack(members)
        case "file_unpack":
            return _unpack(files["archive.zip"])
        case "file_checksum":
            return hashlib.sha256(files[argument]).hexdigest()
        case "file_duplicates":
            return _duplicates(files)
        case "file_usage":
            return Usage(sum(map(len, files.values())))
        case _:
            raise ValueError


def _identity(info):
    _require(stage._plain(info) and info.st_ino)
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size


def _regular(path, limit):
    info = path.lstat()
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit)
    return _identity(info)


def _scope(directory, manifest, unpack):
    """Compare exact physical names before opening any approved file."""
    top = _identity(stage._directory(directory))
    _require(str(directory.resolve(strict=True)) == str(directory))
    with os.scandir(directory) as children:
        _require(next(children).name == "source" and next(children, None) is None)
    root = directory / "source"
    found = {"": _identity(stage._directory(root))}
    expected = dict(manifest)
    total = 0

    def walk(folder, prefix):
        nonlocal total
        with os.scandir(folder) as children:
            for entry in children:
                name = prefix + entry.name
                _require(name in expected and name not in found)
                path = root / name
                if expected[name] is None:
                    found[name] = _identity(stage._directory(path))
                    walk(path, name + "/")
                else:
                    found[name] = _regular(path, ARCHIVE if unpack else FILE)
                    total += found[name][-1]
                    _require(total <= (ARCHIVE if unpack else TOTAL))

    walk(root, "")
    _require(len(found) == len(expected) + 1)
    return top, found


def _read(path, identity):
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        _require(os.path.samestat(info, path.lstat()) and info.st_nlink == 1 and info.st_size == identity[-1])
        data = stream.read(info.st_size + 1)
    _require(len(data) == identity[-1] and _regular(path, len(data)) == identity)
    return data


def _snapshot(directory, manifest, identities, grant):
    """Read only the approved names and verify every input before evaluation."""
    members = []
    for name, digest in manifest:
        data = None
        if digest is not None:
            _require(grant.active())
            data = _read(directory / "source" / name, identities[name])
            _require(hashlib.sha256(data).hexdigest() == digest)
        members.append((name, data))
    return tuple(members)


def _authority(workspace):
    root = stage._directory(workspace)
    for stop in (LEDGER_STOP, workspace / "STOP"):
        try:
            stop.lstat()
        except FileNotFoundError:
            continue
        raise ValueError
    policy = workspace / "policy.yaml"
    identity = _regular(policy, 20)
    _require(_read(policy, identity) in (b"policy_version: 1\n", b"policy_version: 1\r\n"))
    return root.st_dev, root.st_ino, identity


def _matches(request, approved):
    if type(request) is not dict or len(request) != len(approved):
        return False
    return all(type(k) is str and type(v) is str and len(k) <= 16 and len(v) <= 96
               and approved.get(k) == v for k, v in request.items())


def input_digest(directory: Path, manifest: Manifest, request: dict) -> str:
    """Trusted driver only. Compute this from the independently approved inputs."""
    body = dict(scope=directory.name, manifest=manifest, request=request)
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


class FileHost(stage.ReceiptHost):
    """One W04 host in a fresh interpreter. Its receipt binding stays separate."""

    def __init__(self, workspace):
        self._authority = _authority(workspace)
        super().__init__(workspace)
        self._owner = self._gateway

    def _check(self, grant):
        _require(self._gateway is self._owner and self._authority == _authority(self._root) and grant.active())

    def _permit(self, grant):
        m = self._module
        check = dict(kind="PERMISSION_CHECK", tool=grant.operation, allowed_tools=[grant.operation],
                     path=str(grant.destination), allowed_roots=[str(grant.destination.parent)],
                     input_digest=grant.input_digest)
        digest = m.DecisionRequest.from_mapping(check).sha256()
        answer = self._gateway.decide(check)
        _require(type(answer) is m.Decision and answer.kind is m.DecisionKind.PERMISSION_CHECK
                 and type(answer.outcome) is str and answer.outcome == "ALLOW"
                 and type(answer.inputs_sha256) is str and answer.inputs_sha256 == digest
                 and type(answer.policy_version) is int and answer.policy_version == 1)

    def bind_files(self, *, directory: Path, grant: stage.Grant, manifest: Manifest, argument: str = ""):
        try:
            _require(type(grant) is stage.Grant and grant.vault_ref is None
                     and type(directory) is type(self._root) and str(directory.parent) == str(self._root)
                     and re.fullmatch(r"files-[a-f0-9]{16}", directory.name)
                     and type(grant.destination) is type(directory) and str(grant.destination) == str(directory / "result")
                     and type(grant.operation) is str and grant.operation in OPERATIONS
                     and type(grant.work_id) is str and re.fullmatch(r"HX-[A-Z0-9][A-Z0-9_-]{0,70}", grant.work_id)
                     and type(grant.input_digest) is str and type(argument) is str)
            approved = dict(operation=grant.operation, work_id=grant.work_id,
                            capability=OPERATIONS[grant.operation], argument=argument)
            entries = _tree(manifest)
            for digest in entries.values():
                _require(digest is None or type(digest) is str and re.fullmatch("[a-f0-9]{64}", digest))
            if grant.operation == "file_find":
                _name(argument)
                _require("/" not in argument)
            elif grant.operation == "file_checksum":
                _require(entries.get(argument) is not None)
            else:
                _require(argument == "")
            unpack = grant.operation == "file_unpack"
            _require(not unpack or len(entries) == 1 and entries.get("archive.zip") is not None)
            _require(grant.input_digest == input_digest(directory, manifest, approved))
            self._check(grant)
            original = _scope(directory, manifest, unpack)
        except Exception:
            raise ValueError("invalid file binding") from None

        def submit(request):
            try:
                _require(_matches(request, approved))
                self._check(grant)
                _require(_scope(directory, manifest, unpack) == original)
                self._permit(grant)
                self._check(grant)
                _require(_scope(directory, manifest, unpack) == original)
                members = _snapshot(directory, manifest, original[1], grant)
                value = _evaluate(grant.operation, argument, manifest, members)
                _require(_scope(directory, manifest, unpack) == original)
                self._check(grant)
                return Result(approved["capability"], grant.operation, value)
            except Exception:
                return "denied"

        return submit
