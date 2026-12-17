"""Builder8 guest exporter. Injected after builder7's guest code; defines b8_archive().

Writes the planned kernel, then one gzip-compressed bounded newc cpio of the
audited root, to a caller-owned sink. Read-only on the root: nothing is
followed, executed, mounted, created or changed. ASCII only, b8_/B8_ names only.
"""
import hashlib
import os
from pathlib import Path
import re
import stat
import struct
import zlib

B8_MIB = 1 << 20
B8_NEWC_MAX = 1 << 30            # uncompressed newc, exclusive
B8_GZ_MAX = 480 * B8_MIB         # compressed initrd, exclusive
B8_KERNEL_MAX = 32 * B8_MIB      # kernel image, exclusive
B8_MAX_ENTRIES = 200000
B8_MAX_DEPTH = 64
B8_CHUNK = B8_MIB
B8_SMALL = B8_MIB                # largest account or machine-id file that is inspected
B8_LSTAT = os.lstat              # the only way the tree is stat'ed
# Present as real directories, empty in the archive except the safe nodes below.
B8_EMPTY = (b"dev", b"sys", b"proc", b"run", b"tmp")
# Present when found, archived empty: logs, caches and scratch are never exported.
B8_PRUNE = frozenset(B8_EMPTY + (b"var/log", b"var/cache", b"var/tmp"))
B8_INIT = b"/lib/systemd/systemd"
B8_NODES = ((b"dev/console", 0o20600, 5, 1), (b"dev/null", 0o20666, 1, 3))
B8_SECRET = frozenset((b"random-seed", b"credential.secret", b"id_rsa", b"id_dsa", b"id_ecdsa", b"id_ed25519",
                       b"authorized_keys", b"authorized_keys2", b".netrc", b".git-credentials", b".pgpass"))
B8_SECRET_DIRS = frozenset((b".ssh", b".gnupg"))
B8_LOCKED = frozenset((b"*", b"!", b"!*", b"!!"))
B8_CREDS = {b"etc/shadow": B8_LOCKED, b"etc/shadow-": B8_LOCKED, b"etc/gshadow": B8_LOCKED,
            b"etc/gshadow-": B8_LOCKED, b"etc/passwd": frozenset((b"x", b"*")),
            b"etc/passwd-": frozenset((b"x", b"*"))}
B8_IDS = (b"etc/machine-id", b"var/lib/dbus/machine-id")
B8_KERNEL_RE = re.compile(r"[0-9][0-9A-Za-z.+~_-]{0,63}")
B8_HEX_RE = re.compile(r"[0-9a-f]{64}")


class B8Error(ValueError):
    """Message is a short fixed code (the guest reports only its first 30 characters)."""
    def __init__(self, code, detail=None):
        super().__init__(code)
        self.detail = detail


def b8_need(ok, code, detail=None):
    if not ok:
        raise B8Error(code, detail)


def b8_name(name):
    raw = os.fsencode(name)
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        raise B8Error("b8 name not utf-8", raw)
    b8_need(raw not in (b"", b".", b"..") and b"/" not in raw and len(raw) <= 255
            and not any(c < 32 or c == 127 for c in raw), "b8 bad name", raw)
    return raw


def b8_denied(rel):
    parts = rel.split(b"/")
    base = parts[-1]
    return (base in B8_SECRET or base.endswith(b"_history") or B8_SECRET_DIRS.intersection(parts)
            or (base.startswith(b"ssh_host_") and not base.endswith(b".pub"))
            or rel.startswith((b"etc/ssl/private/", b"var/lib/systemd/credential")))


def b8_open(path, row):
    """Open a regular file without following links and re-check it is the inode the scan saw."""
    flags = os.O_RDONLY
    for flag in ("O_BINARY", "O_NOFOLLOW", "O_NONBLOCK", "O_NOCTTY", "O_CLOEXEC"):
        flags |= getattr(os, flag, 0)
    fd = os.open(path, flags)
    try:
        st = os.fstat(fd)
        b8_need(stat.S_ISREG(st.st_mode) and (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns) == row["ident"],
                "b8 file changed", row["rel"])
    except BaseException:
        os.close(fd)
        raise
    return fd


def b8_chunks(path, row):
    """Exactly row['size'] bytes in chunks; any growth, shrink or swap is an error."""
    fd = b8_open(path, row)
    try:
        left = row["size"]
        while left:
            blob = os.read(fd, min(left, B8_CHUNK))
            b8_need(blob, "b8 file shrank", row["rel"])
            left -= len(blob)
            yield blob
        b8_need(not os.read(fd, 1), "b8 file grew", row["rel"])
    finally:
        os.close(fd)


def b8_slurp(path, row, limit):
    b8_need(row["size"] <= limit, "b8 file too large", row["rel"])
    return b"".join(b8_chunks(path, row))


def b8_row(rel, st, kind, **more):
    row = dict(rel=rel, kind=kind, mode=st.st_mode, uid=st.st_uid, gid=st.st_gid,
               mtime=max(0, min(0xFFFFFFFF, st.st_mtime_ns // 10 ** 9)), size=0, target=b"", links=1,
               data=False, rdev=(0, 0), expect=None, key=None,
               ident=(st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns))
    row.update(more)
    return row


def b8_walk(root, top):
    rows, todo = [b8_row(b"", top, "d")], [(b"", os.fspath(root), 0)]
    while todo:
        rel, path, depth = todo.pop()
        b8_need(depth < B8_MAX_DEPTH, "b8 tree too deep", rel)
        for name in os.listdir(path):
            sub = (rel + b"/" if rel else b"") + b8_name(name)
            full = os.path.join(path, name)
            st = B8_LSTAT(full)
            b8_need(len(rows) < B8_MAX_ENTRIES and len(sub) < 4096, "b8 entry limit", sub)
            b8_need(st.st_dev == top.st_dev, "b8 mount crossing", sub)
            b8_need(not b8_denied(sub), "b8 secret path", sub)
            mode = st.st_mode
            if stat.S_ISDIR(mode):
                rows.append(b8_row(sub, st, "d"))
                if sub not in B8_PRUNE:
                    todo.append((sub, full, depth + 1))
            elif stat.S_ISLNK(mode):
                target = os.fsencode(os.readlink(full))
                b8_need(0 < len(target) < 4096, "b8 bad link target", sub)
                rows.append(b8_row(sub, st, "l", target=target, size=len(target)))
            elif stat.S_ISREG(mode):
                rows.append(b8_row(sub, st, "f", size=st.st_size,
                                   key=(st.st_dev, st.st_ino) if st.st_nlink > 1 else None))
            else:
                raise B8Error("b8 special file", sub)   # fifo, socket, device: never opened
    return rows


def b8_layout(root, rows):
    """Add the synthetic entries, order parents before children, fix hardlink groups, size the archive."""
    by = {r["rel"]: r for r in rows}
    for name in B8_EMPTY:
        b8_need(name in by and by[name]["kind"] == "d", "b8 missing system dir", name)
    b8_need(b"init" not in by, "b8 init already exists")
    top = rows[0]
    synth = dict(top, uid=0, gid=0, mtime=0, ident=None)
    rows.append(dict(synth, rel=b"init", kind="l", mode=0o120777, target=B8_INIT, size=len(B8_INIT)))
    for rel, mode, major, minor in B8_NODES:
        rows.append(dict(synth, rel=rel, kind="c", mode=mode, rdev=(major, minor)))
    rows.sort(key=lambda r: r["rel"].split(b"/"))
    b8_need(len({r["rel"] for r in rows}) == len(rows), "b8 duplicate entry")
    groups = {}
    for row in rows:
        if row["key"]:
            groups.setdefault(row["key"], []).append(row)
    for group in groups.values():
        for row in group:
            row["links"] = len(group) if len(group) > 1 else 1
        group[-1]["data"] = True     # newc convention: only the last link carries the data
    for row in rows:
        row["data"] = row["data"] or (row["kind"] in "fl" and row["key"] is None)
        row["links"] = 2 if row["kind"] == "d" else row["links"]
    ino, seen = 0, {}
    for row in rows:
        if row["key"] and row["key"] in seen:
            row["ino"] = seen[row["key"]]
            continue
        ino += 1
        row["ino"] = ino
        if row["key"]:
            seen[row["key"]] = ino
    return by


def b8_span(name, size):
    head = 110 + len(name) + 1
    return head + -head % 4 + size + -size % 4


def b8_inspect(root, rows):
    """Reject password hashes and a real machine id; a regular file is read through the same checked path."""
    for row in rows:
        rel = row["rel"]
        allowed = B8_CREDS.get(rel)
        if allowed is not None:
            b8_need(row["kind"] == "f", "b8 account file kind", rel)
            for line in b8_slurp(os.path.join(os.fspath(root), os.fsdecode(rel)), row, B8_SMALL).split(b"\n"):
                if line and not line.startswith(b"#"):
                    fields = line.split(b":")
                    b8_need(len(fields) > 1 and fields[1] in allowed, "b8 account credential", rel)
        elif rel in B8_IDS and row["kind"] != "l":
            b8_need(row["kind"] == "f", "b8 machine-id kind", rel)
            body = b8_slurp(os.path.join(os.fspath(root), os.fsdecode(rel)), row, 64)
            b8_need(body in (b"", b"uninitialized", b"uninitialized\n"), "b8 machine-id set", rel)


def b8_scan(root):
    top = B8_LSTAT(root)
    b8_need(stat.S_ISDIR(top.st_mode), "b8 root not a directory")
    rows = b8_walk(root, top)
    by = b8_layout(root, rows)
    b8_inspect(root, rows)
    total = b8_span(b"TRAILER!!!", 0)
    for row in rows:
        total += b8_span(row["rel"] or b".", row["size"] if row["data"] else 0)
    b8_need(total < B8_NEWC_MAX, "b8 newc limit")
    # /init must land on a real systemd binary; lib is either usr-merged or a real directory.
    exe = by.get(b"usr/lib/systemd/systemd")
    lib = by.get(b"lib")
    merged = lib is not None and lib["kind"] == "l" and lib["target"] == b"usr/lib"
    direct = by.get(b"lib/systemd/systemd")
    ok = (exe if merged else direct)
    b8_need(ok is not None and ok["kind"] == "f" and ok["mode"] & 0o111, "b8 systemd missing")
    return rows, by, total


def b8_head(row):
    kind, size = row["kind"], row["size"] if row["data"] else 0
    major, minor = row["rdev"]
    name = row["rel"] or b"."
    fields = (row["ino"], row["mode"], row["uid"], row["gid"], row["links"], row["mtime"], size,
              0, 0, major, minor, len(name) + 1, 0)
    b8_need(all(0 <= v <= 0xFFFFFFFF for v in fields), "b8 field overflow", name)
    head = b"070701" + b"".join(b"%08X" % v for v in fields) + name + b"\0"
    return head + b"\0" * (-len(head) % 4)


def b8_write(stream, data):
    view = memoryview(data)
    while view:
        n = stream.write(view)
        b8_need(type(n) is int and 0 < n <= len(view), "b8 short write")
        view = view[n:]


class B8Out:
    """newc bytes in; gzip framing, limits, hashes and sink writes out. Framing is built by hand so
    the bytes do not depend on the platform's zlib OS code."""
    def __init__(self, stream):
        self.stream, self.buf = stream, bytearray()
        self.zip = zlib.compressobj(6, zlib.DEFLATED, -15)
        self.newc = self.crc = self.gz = 0
        self.newc_hash, self.gz_hash = hashlib.sha256(), hashlib.sha256()
        self.emit(b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x03")

    def emit(self, blob):
        self.gz += len(blob)
        b8_need(self.gz < B8_GZ_MAX, "b8 compressed limit")
        self.gz_hash.update(blob)
        self.buf += blob
        if len(self.buf) >= B8_CHUNK:
            self.drain()

    def drain(self):
        b8_write(self.stream, bytes(self.buf))
        self.buf.clear()

    def put(self, data):
        self.newc += len(data)
        b8_need(self.newc < B8_NEWC_MAX, "b8 newc limit")
        self.newc_hash.update(data)
        self.crc = zlib.crc32(data, self.crc)
        self.emit(self.zip.compress(data))

    def finish(self):
        self.emit(self.zip.flush() + struct.pack("<II", self.crc, self.newc & 0xFFFFFFFF))
        self.drain()


def b8_plan(plan):
    b8_need(type(plan) is dict and type(plan.get("kernel")) is str
            and B8_KERNEL_RE.fullmatch(plan["kernel"]), "b8 plan kernel")
    rel = "boot/vmlinuz-" + plan["kernel"]
    payload = plan.get("payload")
    entry = payload.get("/" + rel) if type(payload) is dict else None
    b8_need(type(entry) is dict and type(entry.get("sha256")) is str and B8_HEX_RE.fullmatch(entry["sha256"]),
            "b8 plan kernel hash")
    b8_need(entry.get("size", 1) is not False and type(entry.get("size", 1)) is int, "b8 plan kernel size")
    return rel.encode("ascii"), entry["sha256"], entry.get("size")


def b8_kernel(root, by, rel, digest, size):
    row = by.get(rel)
    b8_need(row is not None and row["kind"] == "f" and 0 < row["size"] < B8_KERNEL_MAX, "b8 kernel file", rel)
    b8_need(size is None or size == row["size"], "b8 kernel size", rel)
    blob = b8_slurp(os.path.join(os.fspath(root), os.fsdecode(rel)), row, B8_KERNEL_MAX)
    b8_need(hashlib.sha256(blob).hexdigest() == digest, "b8 kernel hash", rel)
    b8_need(blob[0x1FE:0x200] == b"\x55\xaa" and blob[0x202:0x206] == b"HdrS", "b8 kernel signature", rel)
    row["expect"] = digest      # the cpio copy of the same file must match too
    return blob


def b8_archive(root, plan, stream):
    b8_need(isinstance(root, Path) and root.is_absolute(), "b8 root path")
    b8_need(callable(getattr(stream, "write", None)) and callable(getattr(stream, "seek", None))
            and getattr(stream, "writable", lambda: True)(), "b8 stream")
    rel, digest, size = b8_plan(plan)
    rows, by, expected = b8_scan(root)          # every policy and size limit is decided before any write
    kernel = b8_kernel(root, by, rel, digest, size)
    stream.seek(0)
    b8_write(stream, kernel)
    out = B8Out(stream)
    base = os.fspath(root)
    for row in rows:
        out.put(b8_head(row))
        if row["kind"] == "l" and row["data"]:
            out.put(row["target"] + b"\0" * (-row["size"] % 4))
        elif row["kind"] == "f" and row["data"]:
            check = hashlib.sha256() if row["expect"] else None
            for blob in b8_chunks(os.path.join(base, os.fsdecode(row["rel"])), row):
                if check:
                    check.update(blob)
                out.put(blob)
            b8_need(check is None or check.hexdigest() == row["expect"], "b8 kernel drift", row["rel"])
            out.put(b"\0" * (-row["size"] % 4))
    out.put(b8_head(dict(rel=b"TRAILER!!!", kind="t", mode=0, uid=0, gid=0, mtime=0, size=0, links=1,
                         data=False, rdev=(0, 0), ino=0)))
    b8_need(out.newc == expected, "b8 size drift")
    out.finish()
    flush, tell = getattr(stream, "flush", None), getattr(stream, "tell", None)
    if callable(flush):
        flush()
    b8_need(not callable(tell) or tell() == len(kernel) + out.gz, "b8 stream position")
    return dict(kernel_bytes=len(kernel), kernel_sha256=digest, initrd_bytes=out.gz,
                initrd_sha256=out.gz_hash.hexdigest(), newc_bytes=out.newc,
                newc_sha256=out.newc_hash.hexdigest(), entries=len(rows))
