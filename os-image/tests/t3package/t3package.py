"""Offline, bounded, read-only verifier for one installed T3 Linux payload (personal use only).

The archive is read once as a stream and everything stays in memory: nothing is
extracted, written, executed, imported, installed or sent anywhere. No network,
subprocess, registry, credential or user-data access. Results are descriptive
evidence only. They are NOT license clearance and NOT a launch approval.

Small API (all read-only):
    identify(path_or_file)        -> Identity(size, sha256)       cheap whole-file check
    snapshot(path)                -> Snapshot                    identity + stat key
    check_unchanged(before, path) -> Snapshot                    before/after attachment
    iter_verified(path)           -> chunks, raising at the end if the bytes differ
    StreamCheck()                 -> update()/finish()           hash a stream sent to a guest
    scan(path_or_file)            -> Scan                        safety + classification
    validate(path_or_file)        -> Scan                        scan + pinned digests required
    compare_plan(scan)            -> dict                        Debian 13 package plan comparison
    catalog(scan)                 -> dict                        sanitized deterministic catalog
The index digest (sha256 of index_bytes) is used only to validate that the same
member list, modes, sizes and per-file hashes are seen again. It grants nothing.
"""
from collections import Counter
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys
import unicodedata
import zlib

HERE = Path(__file__).absolute().parent
PLAN_PATH = HERE.parent / "builder8/package-plan.json"
CATALOG_PATH = HERE / "catalog.json"
INDEX_PATH = HERE / "index.tsv"

ROOT_DIR = "t3-0.1.16-linux-x64"
ARCHIVE_SIZE = 199321355
ARCHIVE_SHA256 = "f1ba7ef3a640126cfdffd328e2ddbc3d634aa251189889f10b2242a481d413ca"
T3_SHA256 = "2b1bf68473172390ea36885fb73cb5ef1c93e1d5f8d6afcfc380ae607a1f3957"
INDEX_SHA256 = "8ea6e15547b74b9eee75cde106e7f9f1dde7252d2a99d4dcd016afc280b87cd1"
PLAN_SHA256 = "7e43425b58ba965bbd331977b623d4350977b28cb40b0836646f7a1a7946ed22"

MiB = 1 << 20
MAX_ARCHIVE = 256 * MiB       # compressed bytes read from the source
MAX_STREAM = 1024 * MiB       # decompressed bytes, headers and padding included
MAX_MEMBERS = 8192
MAX_FILE = 192 * MiB
MAX_ELF = 192 * MiB           # an ELF is held whole in memory to read its dynamic table
MAX_EVIDENCE = 1 * MiB        # small text kept for license/package.json evidence
MAX_NAME = 512
MAX_DEPTH = 24
MAX_LONGNAME = 4096
CHUNK = MiB
HEAD = 8192                   # bytes kept for magic, shebang and banner classification

DIR, FILE = "d", "f"
EVIDENCE_NAME = re.compile(r"(^|/)([^/]*[._-])?(licen[cs]es?|copying|notice|unlicense|patents)([._-][^/]*)?$", re.I)
NAME_CHARS = re.compile(r"[^\x00-\x1f\x7f\\:*?\"<>|]+\Z")
LICENSE_MARKERS = {
    "mit": b"Permission is hereby granted, free of charge",
    "apache-2.0": b"Licensed under the Apache License, Version 2.0",
    "bsd": b"Redistribution and use in source and binary forms",
    "isc": b"Permission to use, copy, modify, and/or distribute this software",
    "gpl": b"GNU General Public License",
    "lgpl": b"GNU Lesser General Public License",
    "mpl": b"Mozilla Public License",
    "spdx-tag": b"SPDX-License-Identifier",
}
COPYLEFT = re.compile(r"(^|[^A-Za-z])(A?GPL|LGPL|MPL|EPL|CDDL|SSPL|OSL|CC-BY-(NC|SA)|BUSL)", re.I)
WEAK = re.compile(r"UNLICENSED|SEE LICENSE|CUSTOM|PROPRIETARY|COMMERCIAL", re.I)

# Debian 13 (trixie) package names for the shared-object names this payload may ask for.
# This table is the only outside knowledge here; presence/version come from the pinned plan.
SONAME_PACKAGE = {
    "ld-linux-x86-64.so.2": "libc6", "libc.so.6": "libc6", "libm.so.6": "libc6", "libdl.so.2": "libc6",
    "libpthread.so.0": "libc6", "librt.so.1": "libc6", "libresolv.so.2": "libc6", "libutil.so.1": "libc6",
    "libgcc_s.so.1": "libgcc-s1", "libstdc++.so.6": "libstdc++6", "libz.so.1": "zlib1g",
    "libcrypt.so.1": "libcrypt1", "libatomic.so.1": "libatomic1", "libgomp.so.1": "libgomp1",
    "libvulkan.so.1": "libvulkan1", "libssl.so.3": "libssl3t64", "libcrypto.so.3": "libssl3t64",
    "libudev.so.1": "libudev1", "libasound.so.2": "libasound2t64",
}


class Reject(ValueError):
    """The archive or its source breaks a bounded read-only rule."""


def need(ok, why):
    if not ok:
        raise Reject(why)


def guard():
    need(sys.flags.isolated and sys.dont_write_bytecode, "run with python -IB")
    for folder in (HERE, HERE.parents[2]):
        need(not os.path.lexists(folder / "STOP"), "STOP present")


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


# ---------------------------------------------------------------- source identity

class Identity(tuple):
    """(size, sha256) of a whole file or stream."""
    __slots__ = ()

    def __new__(cls, size, digest):
        return tuple.__new__(cls, (size, digest))

    size = property(lambda s: s[0])
    sha256 = property(lambda s: s[1])


class Snapshot(tuple):
    """Identity plus the stat key seen on the open handle. Compare before/after attachment."""
    __slots__ = ()

    def __new__(cls, identity, key):
        return tuple.__new__(cls, (tuple(identity), tuple(key)))

    identity = property(lambda s: Identity(*s[0]))
    key = property(lambda s: s[1])


def _stat_key(st):
    return (st.st_size, st.st_mtime_ns, st.st_ino, st.st_dev)


def _open(path):
    """Open one regular, non-link file read-only and prove it is the file that was named."""
    path = os.fspath(path)
    before = os.lstat(path)
    need(stat.S_ISREG(before.st_mode) and not stat.S_ISLNK(before.st_mode), "source is not a regular file")
    need(not getattr(before, "st_file_attributes", 0) & 0x400, "source is a reparse point")
    need(before.st_size <= MAX_ARCHIVE, "source too large")
    handle = open(path, "rb", buffering=0)
    try:
        opened = os.fstat(handle.fileno())
        need(_stat_key(before) == _stat_key(opened) or (before.st_size, before.st_mtime_ns) == (opened.st_size, opened.st_mtime_ns),
             "source changed while opening")
        return handle, opened
    except BaseException:
        handle.close()
        raise


class _Hashing:
    """File-like reader over the compressed bytes that hashes and counts what passes."""

    def __init__(self, raw):
        self.raw, self.size, self.digest = raw, 0, hashlib.sha256()

    def read(self, n=-1):
        n = CHUNK if n is None or n < 0 else min(n, CHUNK)
        blob = self.raw.read(n)
        self.size += len(blob)
        need(self.size <= MAX_ARCHIVE, "source exceeds bound")
        self.digest.update(blob)
        return blob

    def drain(self):
        while self.read(CHUNK):
            pass
        return Identity(self.size, self.digest.hexdigest())


def identify(source):
    """Whole-file size and SHA-256 of a path or binary file object, read-only and bounded."""
    if isinstance(source, (str, os.PathLike)):
        handle, _ = _open(source)
        with handle:
            return _Hashing(handle).drain()
    return _Hashing(source).drain()


def snapshot(path):
    handle, opened = _open(path)
    with handle:
        identity = _Hashing(handle).drain()
        after = os.fstat(handle.fileno())
    need(_stat_key(opened) == _stat_key(after) and identity.size == opened.st_size, "source changed while reading")
    return Snapshot(identity, _stat_key(after))


def check_unchanged(before, path):
    """Re-read after attachment. Raises unless identity AND stat key match the earlier snapshot."""
    after = snapshot(path)
    need(after.identity == before.identity, "source bytes changed")
    need(after.key == before.key, "source file metadata changed")
    return after


class StreamCheck:
    """Hash a stream while it is sent to the guest; finish() proves it was the pinned original."""

    def __init__(self, size=ARCHIVE_SIZE, digest=ARCHIVE_SHA256):
        self.want, self.size, self.digest = (size, digest), 0, hashlib.sha256()

    def update(self, chunk):
        self.size += len(chunk)
        need(self.size <= self.want[0], "stream longer than the original")
        self.digest.update(chunk)
        return chunk

    def finish(self):
        got = Identity(self.size, self.digest.hexdigest())
        need(got == Identity(*self.want), "stream is not the pinned original")
        return got


def iter_verified(path, chunk=CHUNK, size=ARCHIVE_SIZE, digest=ARCHIVE_SHA256):
    """Yield the file in chunks; the last step raises Reject if the bytes were not the pinned original."""
    need(0 < chunk <= 8 * MiB, "chunk bound")
    handle, opened = _open(path)
    check = StreamCheck(size, digest)
    with handle:
        while blob := handle.read(chunk):
            yield check.update(blob)
        need(_stat_key(os.fstat(handle.fileno())) == _stat_key(opened), "source changed while streaming")
    check.finish()


# ---------------------------------------------------------------- tar reader (own, strict)

def _octal(field, what):
    raw = field.split(b"\0", 1)[0].strip(b" ")
    need(re.fullmatch(rb"[0-7]{1,12}", raw), f"tar field {what}")
    return int(raw, 8)


class _Tar:
    """Bounded reader of the decompressed stream. Counts every byte, refuses past the bound."""

    def __init__(self, gz):
        self.gz, self.total = gz, 0

    def take(self, n):
        out = bytearray()
        while len(out) < n:
            try:
                piece = self.gz.read(min(CHUNK, n - len(out)))
            except (EOFError, OSError, zlib.error) as exc:
                raise Reject(f"gzip: {exc}") from None
            need(piece, "truncated stream")
            out += piece
        self.total += n
        need(self.total <= MAX_STREAM, "decompressed bound")
        return bytes(out)


def _header(block, longname):
    need(block[257:263] in (b"ustar\0", b"ustar ") and block[263:265] in (b"00", b" \0"), "tar magic")
    mine = sum(block[:148]) + 256 + sum(block[156:])
    need(_octal(block[148:156], "checksum") == mine, "tar checksum")
    kind = block[156:157]
    need(kind in (b"0", b"\0", b"5", b"L"), f"member type {kind!r}")
    size = _octal(block[124:136], "size")
    mode = _octal(block[100:108], "mode")
    uid, gid = _octal(block[108:116], "uid"), _octal(block[116:124], "gid")
    need(block[157:257].strip(b"\0") == b"", "link name")
    need(block[329:345].strip(b"\0 0") == b"", "device numbers")
    raw = block[:100].split(b"\0", 1)[0]
    prefix = block[345:500].split(b"\0", 1)[0]
    return kind, size, mode, uid, gid, (prefix + b"/" + raw if prefix else raw)


def _name(raw, kind):
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Reject("name encoding") from None
    if kind == b"5":
        text = text[:-1] if text.endswith("/") else text
    parts = text.split("/")
    need(0 < len(text) <= MAX_NAME and len(parts) <= MAX_DEPTH, "name bounds")
    need(all(p and p not in (".", "..") for p in parts), "path traversal or empty segment")
    need(all(NAME_CHARS.match(p) and p[-1] not in " ." for p in parts), "unsafe name characters")
    need(unicodedata.normalize("NFC", text) == text, "name not NFC")
    need(parts[0] == ROOT_DIR, "unexpected archive root")
    return text


class Scan:
    """Everything learned from one pass. Holds no file bytes except small evidence and ELF facts."""

    def __init__(self):
        self.identity = None
        self.entries = []      # (path, 'd'|'f', size, mode, sha256-or-'')
        self.elf = {}          # path -> facts
        self.scripts = {}      # path -> interpreter line
        self.licenses = {}     # path -> {"markers": [...], "sha256": ...}
        self.packages = {}     # package.json path -> facts
        self.banners = {}      # path -> markers seen in the first 8 KiB
        self.markers_in_elf = {}
        self.owners = set()
        self.stream_bytes = 0

    def index_bytes(self):
        return index_bytes(self.entries)

    def index_sha256(self):
        return sha(self.index_bytes())


def index_bytes(entries):
    rows = sorted(entries, key=lambda e: e[0].encode("utf-8"))
    return "".join(f"{p}\t{t}\t{s}\t{m:04o}\t{h or '-'}\n" for p, t, s, m, h in rows).encode("utf-8")


def scan(source):
    """One bounded pass over the gzip tar. Raises Reject on any unsafe or unexpected structure."""
    if isinstance(source, (str, os.PathLike)):
        handle, opened = _open(source)
        with handle:
            result = _scan(handle)
            need(_stat_key(os.fstat(handle.fileno())) == _stat_key(opened), "source changed while reading")
        return result
    return _scan(source)


def _scan(raw):
    out, src = Scan(), _Hashing(raw)
    tar = _Tar(gzip.GzipFile(fileobj=src, mode="rb"))
    seen, folded, dirs, pending, zeros = set(), set(), set(), None, 0
    while True:
        block = tar.take(512)
        if block == b"\0" * 512:
            zeros += 1
            if zeros == 2:
                break
            continue
        need(zeros == 0, "data after first zero block")
        kind, size, mode, uid, gid, rawname = _header(block, pending)
        padded = -size % 512
        if kind == b"L":
            need(pending is None and 0 < size <= MAX_LONGNAME, "GNU long name")
            blob = tar.take(size)
            need(tar.take(padded) == b"\0" * padded and blob.endswith(b"\0") and b"\0" not in blob[:-1], "long name data")
            pending = blob[:-1]
            continue
        out.owners.add((uid, gid))  # real members only; GNU long-name records carry their own ids
        if pending is not None:
            rawname, pending = pending, None
        need(len(out.entries) < MAX_MEMBERS, "member count bound")
        path = _name(rawname, kind)
        need(path not in seen, "duplicate member")
        fold = unicodedata.normalize("NFC", path).casefold()
        need(fold not in folded, "case-fold collision")
        seen.add(path), folded.add(fold)
        parent = path.rpartition("/")[0]
        need(path == ROOT_DIR and kind == b"5" and not seen - {path} or parent in dirs, "parent directory not yet declared")
        need(mode & 0o7000 == 0 and mode & 0o022 == 0 and mode & 0o400, "unsafe mode")
        if kind == b"5":
            need(size == 0 and mode == 0o755, "directory shape")
            dirs.add(path)
            out.entries.append((path, DIR, 0, mode, ""))
            continue
        need(0 <= size <= MAX_FILE and mode in (0o644, 0o755), "file size or mode")
        digest, kept, head, got = hashlib.sha256(), bytearray(), b"", 0
        while got < size:
            piece = tar.take(min(CHUNK, size - got))
            if got == 0:
                head = piece[:HEAD]
            elf = head[:4] == b"\x7fELF"
            if (elf and size <= MAX_ELF) or (size <= MAX_EVIDENCE and (EVIDENCE_NAME.search(path) or path.endswith("/package.json"))):
                kept += piece
            digest.update(piece)
            got += len(piece)
        need(tar.take(padded) == b"\0" * padded, "member padding")
        hexed = digest.hexdigest()
        out.entries.append((path, FILE, size, mode, hexed))
        _classify(out, path, size, mode, head, bytes(kept), hexed)
    need(len(out.entries) > 1, "empty archive")
    need(zeros == 2, "missing end marker")
    tail = 0
    while True:
        try:
            piece = tar.gz.read(CHUNK)
        except (EOFError, OSError, zlib.error) as exc:
            raise Reject(f"gzip: {exc}") from None
        if not piece:
            break
        need(not piece.strip(b"\0"), "data after end marker")
        tail += len(piece)
        need(tail <= 16 * MiB and tar.total + tail <= MAX_STREAM, "padding bound")
    out.stream_bytes = tar.total + 1024 + tail
    out.identity = src.drain()
    return out


def _classify(out, path, size, mode, head, kept, hexed):
    if kept[:4] == b"\x7fELF":
        out.elf[path] = elf_facts(kept)
        out.markers_in_elf[path] = {k: kept.count(v) for k, v in LICENSE_MARKERS.items() if v in kept}
        return
    if head[:2] == b"#!":
        out.scripts[path] = head.split(b"\n", 1)[0][:120].decode("ascii", "replace")
    found = sorted(k for k, v in LICENSE_MARKERS.items() if v in head or v.lower() in head.lower())
    banner = re.search(rb"@license|@preserve|SPDX-License-Identifier:\s*([A-Za-z0-9.+() -]{1,60})", head)
    if banner or found:
        out.banners[path] = sorted(set(found) | ({"banner"} if banner else set()))
    if path.endswith("/package.json") and kept:
        try:
            doc = json.loads(kept.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            doc = None
        if isinstance(doc, dict):
            lic = doc.get("license", doc.get("licenses"))
            if isinstance(lic, dict):
                lic = lic.get("type")
            if isinstance(lic, list):
                lic = " OR ".join(str(x.get("type") if isinstance(x, dict) else x) for x in lic)
            scripts = doc.get("scripts") if isinstance(doc.get("scripts"), dict) else {}
            out.packages[path] = dict(
                name=doc.get("name") if isinstance(doc.get("name"), str) else None,
                version=doc.get("version") if isinstance(doc.get("version"), str) else None,
                license=lic if isinstance(lic, str) else None,
                lifecycle=sorted(k for k in scripts if k in ("preinstall", "install", "postinstall", "prepare")))
    elif EVIDENCE_NAME.search(path) and kept:
        out.licenses[path] = dict(size=size, sha256=hexed, markers=sorted(k for k, v in LICENSE_MARKERS.items() if v.lower() in kept.lower()))


# ---------------------------------------------------------------- ELF (little-endian x86-64, read-only)

def elf_facts(data):
    """Static facts from one ELF image. Never loads, maps or runs it."""
    need(len(data) >= 64 and data[:6] == b"\x7fELF\x02\x01", "ELF64 little-endian")
    (_, etype, machine, _, _, phoff, shoff, _, _, phentsize, phnum, shentsize, shnum, _) = struct.unpack_from("<16sHHIQQQIHHHHHH", data)
    need(machine == 62 and etype in (2, 3), "x86-64 executable or shared object")
    need(phentsize == 56 and 0 < phnum <= 128 and phoff + phnum * 56 <= len(data), "ELF program headers")
    loads, dynamic, interp, stack_exec, end = [], [], None, False, 0
    for i in range(phnum):
        kind, flags, off, va, _, filesz, _, _ = struct.unpack_from("<IIQQQQQQ", data, phoff + i * 56)
        need(off + filesz <= len(data), "ELF segment bounds")
        end = max(end, off + filesz)
        if kind == 1:
            loads.append((off, va, filesz))
        elif kind == 2:
            dynamic.append((off, filesz))
        elif kind == 3:
            need(0 < filesz <= 256, "interpreter")
            interp = data[off:off + filesz].split(b"\0", 1)[0].decode("ascii")
        elif kind == 0x6474e551:
            stack_exec = bool(flags & 1)
    if shnum:
        need(shentsize == 64 and shoff + shnum * 64 <= len(data), "ELF section headers")
        end = max(end, shoff + shnum * 64)
    facts = dict(type="exec" if etype == 2 else "dyn", interpreter=interp, executable_stack=stack_exec,
                 appended_bytes=len(data) - end, needed=[], soname=None, rpath=[], runpath=[],
                 glibc_max=None, version_needs={}, static=not dynamic)
    if not dynamic:
        return facts
    need(len(dynamic) == 1 and dynamic[0][1] <= 1 << 20, "ELF dynamic table")
    doff, dsize = dynamic[0]
    fields = {}
    for pos in range(doff, doff + dsize, 16):
        key, val = struct.unpack_from("<qQ", data, pos)
        if key == 0:
            break
        fields.setdefault(key, []).append(val)

    def where(addr, length=1):
        hits = [off + addr - va for off, va, size in loads if va <= addr and addr + length <= va + size]
        need(len(hits) == 1, "ELF address")
        return hits[0]

    strtab, strsz = fields.get(5, [None])[0], fields.get(10, [None])[0]
    need(strtab is not None and strsz is not None, "ELF string table")
    base = where(strtab, strsz)

    def text(i):
        need(0 <= i < strsz, "ELF string index")
        stop = data.find(b"\0", base + i, base + strsz)
        need(stop >= 0 and stop - (base + i) <= 512, "ELF string")
        return data[base + i:stop].decode("ascii")

    facts["needed"] = [text(i) for i in fields.get(1, [])]
    need(len(facts["needed"]) <= 128, "ELF needed bound")
    facts["soname"] = text(fields[14][0]) if 14 in fields else None
    facts["rpath"] = [p for i in fields.get(15, []) for p in text(i).split(":") if p]
    facts["runpath"] = [p for i in fields.get(29, []) for p in text(i).split(":") if p]
    if 0x6ffffffe in fields and 0x6fffffff in fields:
        addr, total = fields[0x6ffffffe][0], fields[0x6fffffff][0]
        need(0 < total <= 128, "ELF version table")
        needs = {}
        for _ in range(total):
            at = where(addr, 16)
            ver, count, lib, aux, nxt = struct.unpack_from("<HHIII", data, at)
            need(ver == 1 and 0 < count <= 512, "ELF version entry")
            names = []
            for _ in range(count):
                _, _, _, name, step = struct.unpack_from("<IHHII", data, where(addr + aux, 16))
                names.append(text(name))
                aux += step
            needs[text(lib)] = sorted(names)
            addr += nxt
        facts["version_needs"] = needs
        glibc = [tuple(int(x) for x in v[6:].split(".")) for vs in needs.values() for v in vs if re.fullmatch(r"GLIBC_\d+(\.\d+)*", v)]
        facts["glibc_max"] = ".".join(map(str, max(glibc))) if glibc else None
    return facts


# ---------------------------------------------------------------- validation, plan comparison, catalog

def validate(source, expect_index=None):
    """Full pinned validation: safety scan, pinned size/sha256, t3 binary hash and index digest."""
    result = scan(source)
    need(result.identity == Identity(ARCHIVE_SIZE, ARCHIVE_SHA256), "archive is not the pinned original")
    t3 = dict((e[0], e) for e in result.entries).get(f"{ROOT_DIR}/t3")
    need(t3 and t3[4] == T3_SHA256 and t3[3] == 0o755, "t3 binary is not the pinned original")
    want = expect_index or INDEX_SHA256
    need(want and result.index_sha256() == want, "index digest differs from the pinned validation digest")
    return result


def read_plan(path=PLAN_PATH):
    blob = Path(path).read_bytes()
    need(sha(blob) == PLAN_SHA256, "package plan is not the pinned one")
    plan = json.loads(blob)
    need(plan["arch"] == "amd64" and len(plan["target"]) == 111, "package plan shape")
    return plan


def _libver(version):
    return tuple(int(x) for x in re.search(r"(\d+(?:\.\d+)*)", version).group(1).split("."))


# Highest symbol versions Debian 13's GCC 14 runtime is documented to provide. These are NOT read from
# the plan bytes (the plan lists archives, not files); confirm against the guest's real libraries.
GCC14_CEILING = {"GLIBCXX": "3.4.33", "CXXABI": "1.3.15"}


def symbol_ceiling(result, prefix):
    """Highest PREFIX_x.y.z any shipped ELF needs, or None."""
    seen = {v.split("_", 1)[1] for f in result.elf.values() for vs in f["version_needs"].values() for v in vs
            if re.fullmatch(prefix + r"_\d+(\.\d+)*", v)}
    return max(seen, key=_libver, default=None)


def interpreter_of(line):
    """Program a shebang line names, looking through env and -S."""
    words = line[2:].split()
    if words and words[0].endswith("/env"):
        words = [w for w in words[1:] if not w.startswith("-")]
    return words[0] if words else ""


def compare_plan(result, plan=None):
    """Compare ELF needs with the pinned Debian 13 plan: provided by archive, by plan, or missing."""
    plan = plan or read_plan()
    target = {r["name"]: r["version"] for r in plan["target"]}
    shipped = {}
    for path, f in result.elf.items():
        shipped.setdefault(path.rsplit("/", 1)[-1], []).append(path)
        if f["soname"]:
            shipped.setdefault(f["soname"], []).append(path)
    libc = _libver(target["libc6"])
    rows, unmet, glibc_over = {}, {}, []
    musl = sorted(p for p, f in result.elf.items() if f["interpreter"] and "musl" in f["interpreter"] or "musl" in p)
    for path, f in sorted(result.elf.items()):
        if path in musl:
            continue
        miss = []
        for lib in f["needed"]:
            pkg = SONAME_PACKAGE.get(lib)
            if lib in shipped:
                continue
            if pkg in target:
                continue
            miss.append(lib)
            unmet.setdefault(lib, set()).add(pkg or "unknown")
        if f["glibc_max"] and _libver(f["glibc_max"]) > libc:
            glibc_over.append(path)
        if miss:
            rows[path] = sorted(miss)
    interpreters = sorted({f["interpreter"] for f in result.elf.values() if f["interpreter"]})
    return dict(
        plan_sha256=PLAN_SHA256, libc6=target["libc6"], libstdcxx=target.get("libstdc++6"),
        glibc_max_required=max((f["glibc_max"] for f in result.elf.values() if f["glibc_max"]), key=_libver, default=None),
        glibc_requirement_exceeds_plan=sorted(glibc_over),
        interpreters=interpreters, interpreter_provider={"/lib64/ld-linux-x86-64.so.2": "libc6"},
        musl_files_not_for_debian=musl,
        needed_by_soname={lib: "archive" if lib in shipped else SONAME_PACKAGE.get(lib, "unknown")
                          for lib in sorted({n for f in result.elf.values() for n in f["needed"]})},
        symbol_ceilings=dict(
            required={k: symbol_ceiling(result, k) for k in ("GLIBC", "GLIBCXX", "CXXABI")},
            provided={"GLIBC": ".".join(map(str, libc)), **GCC14_CEILING},
            provided_note="GLIBC from the plan's libc6 version; GLIBCXX and CXXABI from published GCC 14 tables (unverified in bytes)."),
        provided_by_plan=sorted({SONAME_PACKAGE[n] for f in result.elf.values() for n in f["needed"] if SONAME_PACKAGE.get(n) in target}),
        unmet_in_plan={lib: sorted(pkgs) for lib, pkgs in sorted(unmet.items())},
        files_with_unmet=rows,
        script_interpreters=sorted({interpreter_of(s) for s in result.scripts.values()}),
        plan_has=sorted(p for p in ("python3", "bash", "dash", "busybox", "libatomic1", "libvulkan1", "nodejs") if p in target),
    )


def guest_paths(result):
    """Paths a later RAM-only guest step would have to hold. Facts only; no layout is decided here."""
    files = [e for e in result.entries if e[1] == FILE]
    exe = sorted(p for p, f in result.elf.items() if f["type"] == "exec" or f["interpreter"])
    return dict(
        root=ROOT_DIR, directories=sum(e[1] == DIR for e in result.entries), files=len(files),
        file_bytes=sum(e[2] for e in files), largest=max((e[2] for e in files), default=0),
        main_binary=f"{ROOT_DIR}/t3", helper_binaries=[p for p in exe if p != f"{ROOT_DIR}/t3"],
        bundled_library_dir=f"{ROOT_DIR}/lib", web_assets=f"{ROOT_DIR}/client",
        native_addons=sorted(p for p in result.elf if p.endswith(".node")),
        shared_objects=sorted(p for p in result.elf if re.search(r"\.so(\.\d+)*$", p)),
        needs_exec_mapping=sorted(result.elf), executable_mode_files=sorted(e[0] for e in files if e[3] & 0o111),
        elf_in_node_modules=sorted(p for p in result.elf if "/node_modules/" in p),
        ram_arithmetic=dict(extracted_file_bytes=sum(e[2] for e in files), compressed_source=ARCHIVE_SIZE,
                            note="Sum of member sizes; page-cache, filesystem overhead and compressed copy are extra."),
    )


def license_evidence(result):
    by = Counter(p["license"] or "(none declared)" for p in result.packages.values())
    names = lambda pred: sorted({f"{p['name']}@{p['version']}" for p in result.packages.values() if p["name"] and pred(p["license"])})
    return dict(
        product_root_license_files=sorted(p for p in result.licenses if p.count("/") == 1),
        license_files=len(result.licenses),
        license_file_list={p.removeprefix(ROOT_DIR + "/"): v["markers"] for p, v in sorted(result.licenses.items())},
        package_json_files=len(result.packages),
        declared=dict(sorted(by.items())),
        copyleft_declared=names(lambda s: bool(s and COPYLEFT.search(s))),
        undeclared_or_nonstandard=names(lambda s: not s or bool(WEAK.search(s))),
        lifecycle_scripts_declared=sorted(f"{p['name']}@{p['version']}:{','.join(p['lifecycle'])}" for p in result.packages.values() if p["lifecycle"] and p["name"]),
        banner_files=len(result.banners),
        banner_markers=dict(sorted(Counter(m for v in result.banners.values() for m in v).items())),
        elf_license_markers={p.removeprefix(ROOT_DIR + "/"): m for p, m in sorted(result.markers_in_elf.items()) if m},
        statement="Descriptive evidence only. Not a license determination or clearance. Personal use only; never redistribute.",
    )


def catalog(result, plan=None):
    """Sanitized deterministic catalog: no host paths, owners, times or file bytes."""
    kinds = Counter()
    for path, kind, size, mode, _ in result.entries:
        if kind == DIR:
            kinds["directory"] += 1
        elif path in result.elf:
            kinds["elf"] += 1
        elif path in result.scripts:
            kinds["script"] += 1
        else:
            kinds[path.rsplit(".", 1)[-1] if "." in path.rsplit("/", 1)[-1] else "(none)"] += 1
    top = Counter()
    for path, kind, size, _, _ in result.entries:
        if kind == FILE:
            top[path.split("/")[1]] += size
    files = [e for e in result.entries if e[1] == FILE]
    return dict(
        schema="t3package-catalog-v1",
        source=dict(file_name="wsl-runtime.tar.gz", size=ARCHIVE_SIZE, sha256=ARCHIVE_SHA256,
                    t3_member_sha256=T3_SHA256, index_rows=len(result.entries),
                    index_sha256=result.index_sha256(),
                    index_note="Validation digest of index.tsv only. Not a signature, authority or clearance."),
        archive=dict(members=len(result.entries), files=len(files), directories=len(result.entries) - len(files),
                     file_bytes=sum(e[2] for e in files), stream_bytes=result.stream_bytes,
                     modes=dict(sorted(Counter(f"{e[1]}{e[3]:04o}" for e in result.entries).items())),
                     owner_ids_distinct=len(result.owners), types="regular files and directories only",
                     checks="no links, devices, pax/sparse headers, traversal, duplicates, case folds, overwrites or setid modes"),
        content=dict(by_kind=dict(sorted(kinds.items())), bytes_by_top_directory=dict(sorted(top.items())),
                     shebang_scripts=dict(sorted((p.removeprefix(ROOT_DIR + "/"), s) for p, s in result.scripts.items()))),
        elf={p.removeprefix(ROOT_DIR + "/"): dict(f, version_needs=f["version_needs"]) for p, f in sorted(result.elf.items())},
        packages=sorted(f"{p['name']}@{p['version']}|{p['license'] or ''}" for p in result.packages.values() if p["name"]),
        license=license_evidence(result),
        debian13=compare_plan(result, plan),
        guest=guest_paths(result),
    )


def catalog_bytes(doc):
    return (json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")


def default_archive():
    base = os.environ.get("LOCALAPPDATA")
    need(base, "LOCALAPPDATA unset; pass the path")
    return Path(base) / "Programs/t3code/resources/wsl-runtime.tar.gz"


def main(argv):
    guard()
    cmd = argv[1] if len(argv) > 1 else "verify"
    path = argv[2] if len(argv) > 2 else default_archive()
    if cmd == "identify":
        print(json.dumps(identify(path)))
    elif cmd == "verify":
        result = validate(path)
        print(json.dumps(dict(ok=True, members=len(result.entries), index_sha256=result.index_sha256()), sort_keys=True))
    elif cmd == "write":  # the only writer: the two generated files next to this module
        result = scan(path)
        INDEX_PATH.write_bytes(result.index_bytes())
        CATALOG_PATH.write_bytes(catalog_bytes(catalog(result)))
        print(result.index_sha256())
    else:
        raise SystemExit("usage: t3package.py [identify|verify|write] [archive]")


if __name__ == "__main__":
    main(sys.argv)
