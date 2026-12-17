"""Private inert T3 initramfs layer. Importing this module does no input or output."""
from collections import namedtuple
from contextlib import contextmanager
import gzip
from hashlib import sha256
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys
import zlib

ROOT = "t3-0.1.16-linux-x64"
APP = b"opt/hexgenie-t3"
LIB = b"usr/lib/hexgenie-t3"
PROBE = LIB + b"/probe.py"
UNIT = b"etc/systemd/system/hexgenie-t3.service"
TRAILER = b"TRAILER!!!"
HEADER = b"\x1f\x8b\x08\0\0\0\0\0\x04\xff"  # gzip, no options, mtime 0, fast, OS neutral
MIB = 1 << 20
STEP = 256 << 10
RAW_MAX = 576 * MIB
WIRE_MAX = 256 * MIB
MAX_NAME = 512
MAX_FILE = 192 * MIB
DIR = stat.S_IFDIR | 0o555
READ = stat.S_IFREG | 0o444
EXEC = stat.S_IFREG | 0o555
TOOL_HASH = "d6f510170c25d6cab3b0286ab64ba608316b3f634c98748dbe289cc38fabfdb3"
CATALOG_HASH = "d82f86889b55e6a06a6904096ebb42ac37ce62c4f6ea94246adfb82857954d00"
INDEX_HASH = "8ea6e15547b74b9eee75cde106e7f9f1dde7252d2a99d4dcd016afc280b87cd1"
# Independent tarfile scan of the original, SHA-256 of each ASCII name and LF
# in physical tar order, omitting directory slashes and GNU extension headers.
ORDER_HASH = "6c73dcca1a017b3e57e9195fc1f8a7db222820c3e12a749fdf8270ed3da7d111"
_Plan = namedtuple("_Plan", "tool archive_size archive_hash index_hash order_hash entries")


class Reject(ValueError):
    """The input, stream or reviewed layout did not match."""


def _need(value, reason):
    if not value:
        raise Reject(reason)


def _regular(path):
    _need(isinstance(path, Path) and path.is_absolute() and ".." not in path.parts and
          not path.anchor.startswith(("//", "\\\\")), "absolute local path required")
    for part in (*reversed(path.parents), path):
        st = part.lstat()
        _need(not stat.S_ISLNK(st.st_mode) and not getattr(st, "st_file_attributes", 0) & 0x400,
              "link or reparse point")
        if part != path:
            _need(stat.S_ISDIR(st.st_mode), "non-directory parent")
    _need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and str(path.resolve(strict=True)) == str(path),
          "regular file with exact spelling required")
    return st


def _metadata(path, pin):
    st = _regular(path)
    _need(0 < st.st_size <= MIB, "metadata size")
    with path.open("rb") as handle:
        _need(os.path.samestat(st, os.fstat(handle.fileno())), "metadata changed while opening")
        data = handle.read(MIB + 1)
    _need(len(data) == st.st_size and sha256(data).hexdigest() == pin, "metadata pin")
    return data


def _tool():
    _need(sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize, "use Python -IB")
    base = Path(__file__).absolute().parent
    _need(not os.path.lexists(base / "STOP"), "STOP present")
    path = base.parent / "t3package" / "t3package.py"
    reviewed = _metadata(path, TOOL_HASH)

    # Compile exactly the checked verifier source. Neither a cached .pyc nor
    # a second open of a changed module can replace it between validation and use.
    class CheckedLoader(importlib.machinery.SourceFileLoader):
        def get_code(self, fullname):
            return self.source_to_code(reviewed, self.path)

    name = "_reviewed_t3package"
    spec = importlib.util.spec_from_file_location(name, path, loader=CheckedLoader(name, str(path)))
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    tool.guard()
    _need(tool.INDEX_SHA256 == INDEX_HASH and tool.ROOT_DIR == ROOT, "package constants")
    return tool


def _name(path):
    parts = path.split("/")
    _need(parts[0] == ROOT and len(parts) <= 24 and len(path) <= MAX_NAME and
          all(re.fullmatch(r"[-A-Za-z0-9_$@+.]{1,255}", p) and p not in (".", "..")
              and not p.endswith(".") for p in parts), "noncanonical member name")
    return APP + path[len(ROOT):].encode("ascii")


def _inventory():
    tool = _tool()
    catalog = json.loads(_metadata(tool.CATALOG_PATH, CATALOG_HASH))
    raw = _metadata(tool.INDEX_PATH, INDEX_HASH)
    source = catalog["source"]
    _need((source["file_name"], source["size"], source["sha256"], source["index_sha256"],
           source["t3_member_sha256"]) ==
          ("wsl-runtime.tar.gz", tool.ARCHIVE_SIZE, tool.ARCHIVE_SHA256, INDEX_HASH, tool.T3_SHA256),
          "catalog source")
    entries, folded, dirs = {}, set(), set()
    for line in raw.decode("ascii").splitlines():
        fields = line.split("\t")
        _need(len(fields) == 5, "index row")
        path, kind, count, permissions, digest = fields
        _name(path)
        _need(path.casefold() not in folded and len(entries) < 8192, "colliding index entry")
        folded.add(path.casefold())
        _need((not entries and path == ROOT and kind == "d") or path.rpartition("/")[0] in dirs,
              "index parent")
        _need(re.fullmatch("[0-9]{1,9}", count) and permissions in ("0644", "0755"), "index fields")
        size, mode = int(count), int(permissions, 8)
        if kind == "d":
            _need(size == 0 and mode == 0o755 and digest == "-", "index directory")
            dirs.add(path)
            digest = ""
        else:
            _need(kind == "f" and size <= MAX_FILE and re.fullmatch("[a-f0-9]{64}", digest), "index file")
        entries[path] = (kind, size, mode, digest)
    counts = catalog["archive"]
    _need(len(entries) == source["index_rows"] == counts["members"] == 4698 and
          len(dirs) == counts["directories"] == 286 and
          sum(r[1] for r in entries.values()) == counts["file_bytes"] == 538983982 and
          entries[ROOT + "/t3"][2:] == (0o755, tool.T3_SHA256), "index totals")
    _need(tool.index_bytes([(p, *r) for p, r in entries.items()]) == raw, "index encoding")
    return _Plan(tool, tool.ARCHIVE_SIZE, tool.ARCHIVE_SHA256, INDEX_HASH, ORDER_HASH, entries)


def _extras(probe, unit):
    _need(type(probe) is bytes and 0 < len(probe) <= MIB, "probe bytes")
    _need(type(unit) is bytes and 0 < len(unit) <= 65536, "unit bytes")
    return ((LIB, DIR, b""), (PROBE, READ, probe), (UNIT, READ, unit))


def _check_index(plan, observed):
    _need(len(observed) == len(plan.entries) and
          plan.tool.sha(plan.tool.index_bytes(observed)) == plan.index_hash, "observed package index")
    order = sha256()
    for name, *_ in observed:
        order.update(name.encode("ascii") + b"\n")
    _need(order.hexdigest() == plan.order_hash, "package order")


def _position(stream):
    tell = getattr(stream, "tell", None)
    try:
        if not callable(tell):
            return None
        pos = tell()
    except io.UnsupportedOperation:
        return None
    _need(type(pos) is int and pos >= 0, "stream position")
    return pos


def _evidence(plan, special, stream_hash, gzip_hash, newc_hash, compressed, raw, prefix, suffix):
    files = sum(kind == "f" for kind, *_ in plan.entries.values())
    return dict(schema="hexgenie-t3-layer-v1", sha256=stream_hash.hexdigest(),
                size=prefix + compressed + suffix, leading_padding=prefix, trailing_padding=suffix,
                gzip_size=compressed, gzip_sha256=gzip_hash.hexdigest(),
                cpio_size=raw, cpio_sha256=newc_hash.hexdigest(),
                members=len(plan.entries) + 3, files=files + 2, directories=len(plan.entries) - files + 1,
                executables=sum(k == "f" and m == 0o755 for k, _, m, _ in plan.entries.values()),
                file_bytes=sum(r[1] for r in plan.entries.values()) + sum(len(r[2]) for r in special),
                archive_size=plan.archive_size, archive_sha256=plan.archive_hash, index_sha256=plan.index_hash,
                probe_sha256=sha256(special[1][2]).hexdigest(), unit_sha256=sha256(special[2][2]).hexdigest())


class _Source:
    """Count and authenticate the same compressed bytes that the tar parser sees."""

    def __init__(self, raw, plan):
        self.raw = raw
        self.check = plan.tool.StreamCheck(plan.archive_size, plan.archive_hash)

    def read(self, size=-1):
        return self.check.update(self.raw.read(STEP if size < 0 else min(size, STEP)))


@contextmanager
def _original(archive, stream, plan):
    _need(isinstance(archive, Path) and archive.name == "wsl-runtime.tar.gz", "reviewed archive path")
    before = _regular(archive)
    _need(before.st_size == plan.archive_size, "archive size")
    try:
        fd = stream.fileno()
    except (AttributeError, io.UnsupportedOperation):
        fd = None
    if fd is not None:
        _need(not os.path.samestat(before, os.fstat(fd)), "output aliases input")
    raw, opened = plan.tool._open(archive)
    with raw:
        _need(os.path.samestat(before, opened), "archive changed while opening")
        # Refuse an unrecognized package before writing even a gzip header.
        identity = plan.tool.identify(raw)
        _need(identity == (plan.archive_size, plan.archive_hash), "archive pin")
        raw.seek(0)
        yield raw
        end = os.fstat(raw.fileno())
        _need(plan.tool._stat_key(opened) == plan.tool._stat_key(end) == plan.tool._stat_key(_regular(archive)),
              "archive changed during read")


class _Writer:
    def __init__(self, stream, prefix):
        self.stream, self.prefix = stream, prefix
        self.wire, self.gz, self.newc = sha256(), sha256(), sha256()
        self.raw = self.compressed = self.crc = self.ino = 0
        self.zip = zlib.compressobj(1, zlib.DEFLATED, -15)
        self._write(bytes(prefix))
        self._emit(HEADER)

    def _write(self, blob):
        self.wire.update(blob)
        view = memoryview(blob)
        while view:
            n = self.stream.write(view)
            _need(type(n) is int and 0 < n <= len(view), "invalid sink write")
            view = view[n:]

    def _emit(self, data):
        self.compressed += len(data)
        _need(self.compressed <= WIRE_MAX, "gzip size")
        self.gz.update(data)
        self._write(data)

    def add(self, data):
        self.raw += len(data)
        _need(self.raw <= RAW_MAX, "cpio size")
        self.newc.update(data)
        self.crc = zlib.crc32(data, self.crc)
        self._emit(self.zip.compress(data))

    def begin(self, name, mode, size):
        _need(len(name) <= MAX_NAME and 0 <= size <= MAX_FILE and self.raw % 4 == 0, "entry bounds")
        self.ino += 1
        inode = 0 if name == TRAILER else self.ino
        fields = (inode, mode, 0, 0, 1, 0, size, 0, 0, 0, 0, len(name) + 1, 0)
        head = b"070701" + b"".join(b"%08X" % value for value in fields) + name + b"\0"
        self.add(head + bytes(-len(head) % 4))

    def finish(self, plan, special):
        for name, mode, body in special:
            self.begin(name, mode, len(body))
            self.add(body + bytes(-len(body) % 4))
        self.begin(TRAILER, 0, 0)
        self._emit(self.zip.flush() + struct.pack("<II", self.crc, self.raw))
        suffix = -self.compressed % 4
        self._write(bytes(suffix))
        if callable(getattr(self.stream, "flush", None)):
            self.stream.flush()
        return _evidence(plan, special, self.wire, self.gz, self.newc, self.compressed, self.raw, self.prefix, suffix)


def _transfer(raw, plan, writer):
    """Stream the reviewed tar using t3package's strict bounded header primitives."""
    tool = plan.tool
    source = _Source(raw, plan)
    pending = None
    remaining = plan.entries.copy()
    dirs, observed = set(), []
    with gzip.GzipFile(fileobj=source, mode="rb") as zipped:
        tar = tool._Tar(zipped)
        while True:
            header = tar.take(512)
            if header == bytes(512):
                _need(not remaining and pending is None and tar.take(512) == header, "incomplete tar")
                break
            kind, size, mode, _, _, name = tool._header(header, pending)
            pad = -size % 512
            if kind == b"L":
                _need(pending is None and 1 < size <= tool.MAX_LONGNAME, "tar longname size")
                longname = tar.take(size)
                _need(longname.count(b"\0") == 1 and longname.endswith(b"\0") and
                      tar.take(pad) == bytes(pad), "tar longname data")
                pending = longname[:-1]
                continue
            path = tool._name(pending if pending is not None else name, kind)
            pending = None
            _need(path in remaining and (path == ROOT or path.rpartition("/")[0] in dirs), "tar member")
            row = remaining.pop(path)
            tag = "d" if kind == b"5" else "f"
            _need(row[:3] == (tag, size, mode), "tar type, size or mode")
            if tag == "d":
                dirs.add(path)
            writer.begin(_name(path), DIR if tag == "d" else EXEC if mode == 0o755 else READ, size)
            digest = sha256()
            left = size
            while left:
                chunk = tar.take(min(STEP, left))
                digest.update(chunk)
                writer.add(chunk)
                left -= len(chunk)
            actual = digest.hexdigest() if tag == "f" else ""
            _need(actual == row[3] and tar.take(pad) == bytes(pad), "tar payload or padding")
            writer.add(bytes(-size % 4))
            observed.append((path, tag, size, mode, actual))
        tail = 0
        while chunk := zipped.read(STEP):
            tail += len(chunk)
            _need(tail <= 16 * MIB and tar.total + tail <= tool.MAX_STREAM and not chunk.strip(b"\0"),
                  "tar tail")
    _need(not source.read(1), "unread compressed bytes")
    source.check.finish()
    _check_index(plan, observed)


def build(stream, archive, probe, unit):
    """Append one aligned layer. Discard the destination on any failure."""
    special = _extras(probe, unit)
    _need(callable(getattr(stream, "write", None)), "binary output")
    position = _position(stream)
    offset = position or 0
    if getattr(stream, "seekable", lambda: False)():
        try:
            _need(stream.seek(0, os.SEEK_END) == offset, "append only")
        finally:
            stream.seek(offset)
    plan = _inventory()
    try:
        with _original(archive, stream, plan) as raw:
            writer = _Writer(stream, -offset % 4)
            _transfer(raw, plan, writer)
    except (plan.tool.Reject, gzip.BadGzipFile, EOFError, zlib.error) as exc:
        raise Reject("source package validation") from exc
    result = writer.finish(plan, special)
    if position is not None:
        _need(_position(stream) == offset + result["size"], "output length")
    return result


class _Reader:
    """Single-frame bounded inflater. No GzipFile chaining or writer calls."""

    def __init__(self, stream):
        self.stream = stream
        self.wire, self.gz, self.newc = sha256(), sha256(), sha256()
        self.raw = self.compressed = self.crc = 0
        self.buf = bytearray()
        self.inflate = zlib.decompressobj(31)  # verifies both gzip CRC and ISIZE
        self.canonical = sha256(HEADER)
        self.encode = zlib.compressobj(1, zlib.DEFLATED, -15)
        self.position = _position(stream)
        self.prefix = -(self.position or 0) % 4
        _need(self._exact(self.prefix) == bytes(self.prefix), "bad leading alignment")
        header = self._exact(10)
        _need(header == HEADER, "noncanonical gzip header")
        self.inflate.decompress(header, STEP)
        self.compressed = len(header)
        self.gz.update(header)

    def _read(self, size):
        data = self.stream.read(size)
        _need(type(data) is bytes and len(data) <= size, "invalid input stream")
        self.wire.update(data)
        return data

    def _exact(self, size):
        out = bytearray()
        while len(out) < size:
            part = self._read(size - len(out))
            _need(part, "truncated gzip frame")
            out.extend(part)
        return bytes(out)

    def _pump(self):
        _need(not self.inflate.eof, "truncated cpio")
        data = self.inflate.unconsumed_tail or self._read(65536)
        _need(data, "unterminated gzip frame")
        body = self.inflate.decompress(data, STEP)
        left = self.inflate.unused_data if self.inflate.eof else self.inflate.unconsumed_tail
        used = len(data) - len(left)
        _need(used > 0 or body, "stalled inflater")
        self.compressed += used
        self.raw += len(body)
        _need(self.compressed <= WIRE_MAX and self.raw <= RAW_MAX, "layer byte bound")
        self.gz.update(data[:used])
        self.newc.update(body)
        self.crc = zlib.crc32(body, self.crc)
        self.canonical.update(self.encode.compress(body))
        self.buf.extend(body)

    def take(self, size):
        _need(0 <= size <= STEP, "unbounded read")
        while len(self.buf) < size:
            self._pump()
        data = bytes(self.buf[:size])
        del self.buf[:size]
        return data

    def finish(self, plan, special):
        _need(not self.buf, "data after cpio trailer")
        while not self.inflate.eof:
            self._pump()
            _need(not self.buf, "second cpio or trailing data")
        self.canonical.update(self.encode.flush())
        self.canonical.update(struct.pack("<II", self.crc, self.raw))
        _need(self.gz.digest() == self.canonical.digest(), "noncanonical deflate encoding")
        suffix = -self.compressed % 4
        extra = self.inflate.unused_data
        _need(len(extra) <= suffix and extra + self._exact(suffix - len(extra)) == bytes(suffix)
              and not self._read(1), "trailing bytes or additional frame")
        result = _evidence(plan, special, self.wire, self.gz, self.newc,
                           self.compressed, self.raw, self.prefix, suffix)
        if self.position is not None:
            _need(_position(self.stream) == self.position + result["size"], "input length")
        return result


def _record(reader):
    header = reader.take(110)
    _need(re.fullmatch(rb"070701[0-9A-F]{104}", header), "noncanonical newc header")
    fields = tuple(int(header[i:i + 8], 16) for i in range(6, 110, 8))
    n = fields[11]
    _need(2 <= n <= MAX_NAME + 1 and fields[6] <= MAX_FILE, "newc length")
    name = reader.take(n)
    _need(name.endswith(b"\0") and name.count(b"\0") == 1, "newc name")
    pad = -(110 + n) % 4
    _need(reader.take(pad) == bytes(pad), "name alignment")
    return name[:-1], fields


def _inspect(reader, plan, special):
    # Reconstruct the archive index from parsed bytes and installed modes.
    # A writable owner bit here would fail before the source-mode projection.
    remaining = plan.entries.copy()
    observed, dirs = [], set()
    for number in range(1, len(plan.entries) + 1):
        name, fields = _record(reader)
        _need(name == APP or name.startswith(APP + b"/"), "unapproved application path")
        path = ROOT + name[len(APP):].decode("ascii")
        _need(path in remaining and (number == 1 and path == ROOT or path.rpartition("/")[0] in dirs),
              "unexpected, duplicate or misordered member")
        mode, size = fields[1], fields[6]
        _need(mode in (DIR, READ, EXEC) and
              fields == (number, mode, 0, 0, 1, 0, size, 0, 0, 0, 0, len(name) + 1, 0), "newc ownership or mode")
        kind = "d" if stat.S_ISDIR(mode) else "f"
        original = stat.S_IMODE(mode) | 0o200
        indexed = remaining.pop(path)
        _need((kind, size, original) == indexed[:3], "package member type, length or mode")
        if kind == "d":
            dirs.add(path)
        digest, left = sha256(), size
        while left:
            chunk = reader.take(min(left, STEP))
            digest.update(chunk)
            left -= len(chunk)
        actual = digest.hexdigest() if kind == "f" else ""
        _need(actual == indexed[3] and reader.take(-size % 4) == bytes(-size % 4), "file bytes or alignment")
        observed.append((path, kind, size, original, actual))
    _need(not remaining, "package members missing")
    _check_index(plan, observed)

    for number, (target, mode, content) in enumerate(special, len(observed) + 1):
        name, fields = _record(reader)
        _need(name == target and fields ==
              (number, mode, 0, 0, 1, 0, len(content), 0, 0, 0, 0, len(target) + 1, 0), "extra file identity")
        for begin in range(0, len(content), STEP):
            expected = content[begin:begin + STEP]
            _need(reader.take(len(expected)) == expected, "extra file bytes")
        pad = -len(content) % 4
        _need(reader.take(pad) == bytes(pad), "extra file padding")
    name, fields = _record(reader)
    _need(name == b"TRAILER!!!" and fields == (0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 11, 0), "newc trailer")
    return reader.finish(plan, special)


def verify(stream, probe, unit):
    """Check exactly one aligned layer from the current position through EOF."""
    special = _extras(probe, unit)
    _need(callable(getattr(stream, "read", None)), "binary input")
    plan = _inventory()
    try:
        return _inspect(_Reader(stream), plan, special)
    except (UnicodeError, zlib.error) as exc:
        raise Reject("invalid encoding or compressed data") from exc
