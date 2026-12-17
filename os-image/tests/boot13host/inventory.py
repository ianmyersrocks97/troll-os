"""Independent, bounded readback of Builder8's two direct-boot files. No extraction.

The caller supplies the authenticated image+transfer receipt and the parsed
read-only overlay. All checks are local. No member is opened as a host path.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import zlib

MIB = 1 << 20
DISK = 512 * MIB
CHUNK = 256 << 10
GZIP = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x03"
# Builder8 package-plan.json at 7e43425b58ba965bbd331977b623d4350977b28cb40b0836646f7a1a7946ed22
KERNEL = (b"boot/vmlinuz-6.12.121+deb13-amd64", 12195776,
          "1d041a799fbe403db42d6f7f5b446bf8f8ae61266b7884690fab0d84dcb144b0")
SYSTEMD = (133504, "799fd89964a716fb5f26c4506047190b6e842ac2745b473bd45351c4d8cbd929")
INIT = b"/lib/systemd/systemd"
NODES = {b"dev/console": (0o20600, 5, 1), b"dev/null": (0o20666, 1, 3)}
EMPTY = frozenset((b"dev", b"sys", b"proc", b"run", b"tmp"))
PRUNED = EMPTY | {b"var/log", b"var/cache", b"var/tmp"}
SECRET = {b"random-seed", b"credential.secret", b"id_rsa", b"id_dsa", b"id_ecdsa",
          b"id_ed25519", b"authorized_keys", b"authorized_keys2", b".netrc", b".git-credentials", b".pgpass"}
ACCOUNTS = {b"etc/" + name + end: allowed for end in (b"", b"-")
            for name, allowed in ((b"passwd", (b"x", b"*")), (b"shadow", (b"*", b"!", b"!*", b"!!")),
                                  (b"gshadow", (b"*", b"!", b"!*", b"!!")))}
IDS = (b"etc/machine-id", b"var/lib/dbus/machine-id")
PRIVATE = (b"usr/lib/hexgenie", b"usr/lib/hexgenie-runtime13", b"usr/lib/hexgenie-linux-notes13",
           b"usr/lib/hexgenie-boot13", b"usr/libexec/hexgenie-product-probe", b"usr/share/hexgenie-offline")
PREFIXES = tuple(path + b"/" for path in PRIVATE)
PARSER = b"usr/sbin/apparmor_parser"
REQUIRED = {PARSER, b"usr/share/doc/apparmor/copyright", b"etc/systemd/system/hexgenie-check.service",
            b"etc/systemd/system/hexgenie-emitter.service", b"etc/systemd/system/hexgenie-policy.service",
            b"etc/apparmor.d/hexgenie-emitter", b"usr/libexec/hexgenie-product-probe/guest_emit.py",
            b"usr/libexec/hexgenie-product-probe/image-id", b"usr/lib/hexgenie-boot13/stamp.py",
            b"usr/share/hexgenie-offline/HexGenieOS.html"}
DESKTOP = re.compile(rb"(?:usr/share/applications/hexgenie-[A-Za-z0-9_-]+\.desktop|"
                     rb"usr/lib/systemd/user/hexgenie-[A-Za-z0-9_-]+\.service)")
HASH = re.compile("[a-f0-9]{64}")


def need(ok, code):
    if not ok:
        raise ValueError(code)


def dimensions(record):
    limits = {"kernel_bytes": (1024, 32 * MIB), "initrd_bytes": (1024, 480 * MIB),
              "newc_bytes": (1024, 1 << 30), "entries": (100, 200001), "verified_bytes": (1024, 1 << 30)}
    hashes = {"kernel_sha256", "initrd_sha256", "media_sha256", "disk_sha256", "newc_sha256"}
    need(type(record) is dict and record.keys() == hashes | limits.keys(), "transfer fields")
    for name, (minimum, end) in limits.items():
        n = record[name]
        need(type(n) is int and minimum <= n < end, "transfer bounds")
    for name in hashes:
        h = record[name]
        need(type(h) is str and HASH.fullmatch(h) and h != "0" * 64, "transfer digest")
    need((record["kernel_bytes"], record["kernel_sha256"]) == KERNEL[1:]
         and record["verified_bytes"] == record["newc_bytes"] and record["newc_bytes"] % 4 == 0
         and record["entries"] * 112 < record["newc_bytes"]
         and record["kernel_bytes"] + record["initrd_bytes"] < DISK, "transfer dimensions")


def projection(overlay):
    """Reconstruct hx_payload's canonical index without trusting the input digests."""
    need(type(overlay) is dict and 0 < len(overlay) <= 1024, "overlay count")
    rows, files, parents, total = [], {}, set(), 0
    for name, value in overlay.items():
        need(type(name) is str and re.fullmatch("[a-zA-Z0-9.+_/-]{1,250}", name)
             and type(value) is tuple and len(value) == 3, "overlay fields")
        key = name.encode("ascii")
        parts = key.split(b"/")
        need(len(parts) <= 64 and not {b"", b".", b".."}.intersection(parts)
             and (key in REQUIRED or key.startswith(PREFIXES) or DESKTOP.fullmatch(key)), "overlay path")
        mode, body, digest = value
        need(type(mode) is int and mode == (0o555 if key == PARSER else 0o444)
             and type(digest) is str and HASH.fullmatch(digest)
             and type(body) in (memoryview, bytes), "overlay metadata")
        view = memoryview(body)
        need(view.ndim == 1 and view.c_contiguous and view.format == "B" and view.readonly
             and type(view.obj) is bytes and view.nbytes <= 8 * MIB, "overlay byte extent")
        total += view.nbytes
        need(total <= 64 * MIB and sha256(view).hexdigest() == digest, "overlay source")
        files[key] = (mode, view.nbytes, digest)
        rows.append([name, mode, view.nbytes, digest])
        for i in range(1, len(parts)):
            parents.add(b"/".join(parts[:i]))
    need(REQUIRED <= files.keys() and set(PRIVATE) <= parents and not parents.intersection(files),
         "missing or colliding overlay paths")
    raw = json.dumps(sorted(rows), separators=(",", ":"), sort_keys=True).encode("ascii")
    need(len(raw) <= 256000 and total + len(raw) + 4 <= 64 * MIB, "overlay index bounds")
    return files, parents, sha256(raw).hexdigest()


def identity(st):
    return (st.st_dev, st.st_ino, st.st_mode, st.st_nlink, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


@contextmanager
def regular(path, size):
    """Reject redirected or shared files and recheck their identity after reading."""
    need(isinstance(path, Path) and path.is_absolute() and ".." not in path.parts, "boot input path")
    for parent in path.parents:
        st = parent.lstat()
        need(stat.S_ISDIR(st.st_mode) and not getattr(st, "st_file_attributes", 0) & 1024, "boot input directory")
    st = path.lstat()
    need(path.resolve(strict=True) == path and stat.S_ISREG(st.st_mode) and st.st_nlink == 1
         and st.st_size == size and not getattr(st, "st_file_attributes", 0) & 1024, "boot file extent")
    flags = os.O_RDONLY
    for flag in ("O_NOFOLLOW", "O_NOCTTY", "O_NONBLOCK", "O_CLOEXEC", "O_BINARY"):
        flags |= getattr(os, flag, 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        need(identity(os.fstat(stream.fileno())) == identity(st), "input changed on open")
        yield stream
        need(identity(os.fstat(stream.fileno())) == identity(st) == identity(path.lstat())
             and path.resolve(strict=True) == path, "input changed during verification")


def chunks(stream, size, joined, pin):
    part = sha256()
    while size:
        data = stream.read(min(size, CHUNK))
        need(0 < len(data) <= size, "short transfer")
        joined.update(data)
        part.update(data)
        size -= len(data)
        yield data
    need(not stream.read(1) and part.hexdigest() == pin, "transfer hash or trailing bytes")


def inflated(stream, record, joined):
    """One Builder8 gzip member, CRC and ISIZE checked by zlib. No unbounded flush."""
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
    newc, remaining = sha256(), record["newc_bytes"]
    for index, data in enumerate(chunks(stream, record["initrd_bytes"], joined, record["initrd_sha256"])):
        need(index or data.startswith(GZIP), "gzip header")
        while data:
            need(not inflater.eof, "extra gzip member")
            block = inflater.decompress(data, min(CHUNK, remaining + 1))
            need(not inflater.unused_data and (block or len(inflater.unconsumed_tail) < len(data)),
                 "gzip suffix or stall")
            data = inflater.unconsumed_tail
            remaining -= len(block)
            need(remaining >= 0, "expanded archive too large")
            if block:
                newc.update(block)
                yield block
    need(inflater.eof and not remaining and newc.hexdigest() == record["newc_sha256"], "newc extent or digest")


class Cursor:
    """Buffer at most one inflate block plus one bounded account file."""
    def __init__(self, blocks, size):
        self.source = iter(blocks)
        self.buf = memoryview(b"")
        self.left = size

    def pieces(self, n):
        need(0 <= n <= self.left, "member exceeds newc")
        self.left -= n
        while n:
            if not self.buf:
                self.buf = memoryview(next(self.source, b""))
                need(self.buf, "truncated newc")
            part = self.buf[:n]
            self.buf = self.buf[len(part):]
            n -= len(part)
            yield part

    def read(self, n):
        need(n <= MIB, "bounded read")
        return b"".join(self.pieces(n))

    def consume(self, n, expected=None):
        h = sha256() if expected else None
        for part in self.pieces(n):
            if h is not None:
                h.update(part)
        need(h is None or h.hexdigest() == expected, "member digest")

    def padding(self, n):
        need(self.read(-n % 4) == bytes(-n % 4), "newc padding")

    def finish(self):
        # Resume the decompressor after the trailer to force its final checks.
        need(not self.left and not self.buf and next(self.source, None) is None, "extra newc data")


def header(reader):
    data = reader.read(110)
    need(re.fullmatch(rb"070701[0-9A-F]{104}", data), "noncanonical newc header")
    values = tuple(int(data[p:p + 8], 16) for p in range(6, 110, 8))
    name_size = values[11]
    need(2 <= name_size <= 4096 and not (values[7] or values[8] or values[12]), "newc fields")
    raw = reader.read(name_size)
    need(raw[-1] == 0 and b"\0" not in raw[:-1], "newc name terminator")
    reader.padding(110 + name_size)
    return raw[:-1], values


def path_parts(name, is_dir):
    name.decode("utf-8")
    parts = tuple(name.split(b"/"))
    need(len(parts) <= (63 if is_dir else 64) and not re.search(rb"[\x00-\x1f\x7f]", name)
         and all(part not in (b"", b".", b"..") and len(part) <= 255 for part in parts), "unsafe newc name")
    base = parts[-1]
    need(not (base in SECRET or base.endswith(b"_history") or b".ssh" in parts or b".gnupg" in parts
              or (base.startswith(b"ssh_host_") and not base.endswith(b".pub"))
              or name.startswith((b"etc/ssl/private/", b"var/lib/systemd/credential"))
              or name == b"etc/initrd-release"), "forbidden boot content")
    need(name in NODES or not any(name.startswith(p + b"/") for p in PRUNED), "nonempty pruned tree")
    return parts


class Inodes:
    """Only outstanding regular-file hardlink groups need to be remembered."""
    def __init__(self):
        self.last = self.promised = 0
        self.groups = {}

    def accept(self, fields, remaining):
        ino, mode, uid, gid, links, mtime, size = fields[:7]
        metadata = mode, uid, gid, links, mtime
        if ino == self.last + 1:
            self.last = ino
            if stat.S_ISREG(mode):
                need(1 <= links <= remaining + 1, "hardlink count")
                if links > 1:
                    need(not size, "early hardlink data")
                    self.groups[ino] = metadata, links - 1
                    self.promised += links - 1
            else:
                need(links == (2 if stat.S_ISDIR(mode) else 1), "unexpected link count")
        else:
            need(ino in self.groups, "newc inode sequence")
            expected, count = self.groups[ino]
            need(metadata == expected and (count == 1 or not size), "inconsistent hardlink group")
            self.promised -= 1
            if count == 1:
                del self.groups[ino]
            else:
                self.groups[ino] = metadata, count - 1
        need(self.promised <= remaining, "incomplete hardlink group")


def account(name, reader, size):
    need(size <= MIB, "account extent")
    for line in reader.read(size).split(b"\n"):
        if line and not line.startswith(b"#"):
            fields = line.split(b":", 2)
            need(len(fields) > 1 and fields[1] in ACCOUNTS[name], "unsafe account credential")


def inspect(reader, entries, files, parents):
    # Directory stack follows the writer's component-wise lexical ordering.
    # This rejects duplicates and children placed under a file or a symlink
    # without retaining up to 200,000 paths or resolving a target on the host.
    stack, previous = [], ()
    inodes = Inodes()
    missing = set(EMPTY) | set(NODES) | {b"init", b"lib", b"etc", b"boot", KERNEL[0]}
    expected = dict(files)
    systemd = None
    for i in range(entries):
        name, values = header(reader)
        ino, mode, uid, gid, links, mtime, size, _, _, major, minor, _, _ = values
        directory, regular_file = stat.S_ISDIR(mode), stat.S_ISREG(mode)
        need(name != b"TRAILER!!!" and mode <= 0o177777, "bad entry or premature trailer")
        if i == 0:
            need(name == b"." and directory, "missing root")
            parts = ()
        else:
            parts = path_parts(name, directory)
            need(parts > previous, "unordered or duplicate entry")
            del stack[len(parts):]
            need(stack and stack[-1] == parts[:-1], "missing or indirect parent")
        previous = parts
        if directory:
            stack.append(parts)
        inodes.accept(values, entries - i - 1)
        if name in NODES:
            need((mode, major, minor) == NODES[name] and not (uid or gid or mtime or size), "device mismatch")
        else:
            need(not (major or minor) and (directory or regular_file or stat.S_ISLNK(mode)), "special file")
        if name in PRUNED:
            need(directory, "pruned path is not a directory")
        if name in parents or name in (b".", b"etc", b"boot", b"lib/systemd", b"usr/lib/systemd"):
            need(directory and not (uid or gid or mode & 0o022) and mode & 0o100, "unsafe boot directory")
        if name in PRIVATE or name.startswith(PREFIXES):
            need(name in files or (name in parents and mode == 0o40555), "unexpected private content")
        if DESKTOP.fullmatch(name):
            need(name in files, "unexpected application registration")
        if name == b"lib":
            need((directory or stat.S_ISLNK(mode)) and not (uid or gid)
                 and (not directory or mode & 0o100 and not mode & 0o022), "invalid systemd parent")
            systemd = b"lib/systemd/systemd" if directory else b"usr/lib/systemd/systemd"
            missing.add(systemd)
        if name == b"init":
            need(mode == 0o120777 and not (uid or gid or mtime), "invalid init link")
        if name in ACCOUNTS:
            need(regular_file and links == 1, "account file type")
        if name in IDS:
            need(links == 1 and (regular_file or (name == IDS[1] and stat.S_ISLNK(mode))), "identity file type")
        if name in expected:
            wanted, length, pin = expected.pop(name)
            need(mode == stat.S_IFREG | wanted and not (uid or gid) and links == 1 and size == length,
                 "overlay metadata mismatch")
            reader.consume(size, pin)
        elif name in (KERNEL[0], systemd):
            length, pin = SYSTEMD if name == systemd else KERNEL[1:]
            need(regular_file and links == 1 and not (uid or gid or mode & 0o7022)
                 and mode & 0o400 and size == length and (name != systemd or mode & 0o100),
                 "untrusted boot binary")
            reader.consume(size, pin)
        elif stat.S_ISLNK(mode):
            need(mode == 0o120777 and 0 < size < 4096, "link metadata")
            target = reader.read(size)
            need(b"\0" not in target, "invalid link body")
            if name == b"init":
                need(target == INIT, "init destination")
            elif name == b"lib":
                need(target == b"usr/lib", "merged library destination")
            elif name in IDS:
                need(target in (b"/etc/machine-id", b"../../../etc/machine-id"), "identity alias")
        elif name in ACCOUNTS:
            account(name, reader, size)
        elif name in IDS:
            need(size <= 64 and reader.read(size) in (b"", b"uninitialized", b"uninitialized\n"),
                 "machine identity set")
        elif regular_file:
            reader.consume(size)
        else:
            need(size == 0, "unexpected body")
        reader.padding(size)
        missing.discard(name)
    name, tail = header(reader)
    need(name == b"TRAILER!!!" and tail == (0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 11, 0), "newc trailer")
    reader.finish()
    need(not inodes.groups and not missing and not expected and systemd is not None, "incomplete boot tree")


def check(kernel: Path, initrd: Path, transfer: dict, overlay: dict) -> dict:
    """Return static JSON evidence only. Any mismatch, unsafe input or I/O failure is a ValueError."""
    try:
        dimensions(transfer)
        record = transfer.copy()
        files, parents, index = projection(overlay)
        joined = sha256()
        with regular(kernel, record["kernel_bytes"]) as k, regular(initrd, record["initrd_bytes"]) as z:
            for n, data in enumerate(chunks(k, record["kernel_bytes"], joined, record["kernel_sha256"])):
                if not n:
                    need(data[0x1FE:0x200] == b"\x55\xaa" and data[0x202:0x206] == b"HdrS", "kernel signature")
            inspect(Cursor(inflated(z, record, joined), record["newc_bytes"]), record["entries"], files, parents)
            need(joined.hexdigest() == record["media_sha256"], "combined media digest")
            # Builder8 verified that the rest of the fixed export disk was all zero.
            tail = DISK - record["kernel_bytes"] - record["initrd_bytes"]
            zeros = bytes(MIB)
            while tail:
                n = min(MIB, tail)
                joined.update(zeros[:n])
                tail -= n
            need(joined.hexdigest() == record["disk_sha256"], "padded disk digest")
        return dict(static="PASS", entries=record["entries"], overlay_files=len(files), overlay_index_sha256=index,
                    checked_bytes=record["newc_bytes"], media_sha256=record["media_sha256"],
                    newc_sha256=record["newc_sha256"], kernel_sha256=record["kernel_sha256"],
                    initrd_sha256=record["initrd_sha256"], disk_sha256=record["disk_sha256"])
    except (OSError, UnicodeError, TypeError, KeyError, BufferError, OverflowError, zlib.error) as exc:
        raise ValueError("invalid boot input") from exc
