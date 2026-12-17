"""Reconstruct the Debian boot guest from B6/B7 and the offline W14 locks.

Only host-side file reads. The already authenticated media digest is the trust
boundary. No package or archive member is extracted to the filesystem or run.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import stat
import tarfile


HERE = Path(__file__).absolute().parent
ROOT = HERE.parents[2]
HIVE = Path("D:/hive-work" if os.name == "nt" else "/mnt/d/hive-work")
CHECKS = HIVE / "genesis-checks-1217"
PACKETS = HIVE / "hx-resume-20261213/integration/ledger/overseer/packets"
DUAL = PACKETS / "W14-DUAL/a1"
GUEST = PACKETS / "W14-GUEST/a1/debian"
LOCK = DUAL / "meta1/locks2.json"
KEY = GUEST / "debian-2025.gpg"
MEDIA = CHECKS / "mirror/full-a/mirror.tar"
PLAN = HERE / "package-plan.json"
B6 = ROOT / "receipts/g1_builder6-result.json"
B7 = HERE.parent / "builder7/preflight.json"
B6_HASH = "774d4344f65e5ba90742a11b82f0e2bfd804e6497453f01f99441c22d5040f13"
LOCK_HASH = "08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59"
KEY_HASH = "506b815cbb32d9b6066b4a2aa524071e071761e7e7f68c3ac74f3061ba852017"
MEDIA_HASH = "814cda2f81d0a26f9195d4e561f9e5ca0e142508eb596e0a867792ee86bec45a"
MEDIA_SIZE = 424202240
INVENTORY = "6edf6c15d645f4bddf96f7d8c9f498c21ab316a3908e282561ee63e44d015425"
BASE_NAMES = "ea2650348db3a7daa4381394459d6e122369d4aa541116373098c2090b376630"
BASE_VERSIONS = "f1b2c678586af74bec0f4a8bc099b90495d3d21a6b9a2d43e1902b6990618021"
BASE_ARCHIVES = "87f895c8f98c64009522a7046ac0df04315c65a09d9171cbd3f7c72219aa1ae9"
INDEX = "main/binary-amd64/Packages"
KERNEL = "6.12.121+deb13-amd64"
SEEDS = ("busybox", "initramfs-tools", "libsqlite3-0", "linux-image-amd64",
         "python3", "python3.13", "systemd-sysv", "udev")
MIB = 1 << 20


def need(ok, message):
    if not ok:
        raise ValueError(message)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def fingerprint(rows):
    return sha("".join(k + "\0" + v + "\n" for k, v in sorted(rows.items())).encode("ascii"))


def guard():
    for folder in (ROOT, HERE, ROOT / "ledger/overseer", PACKETS.parents[1],
                   PACKETS.parent, PACKETS, DUAL, GUEST.parent, CHECKS, MEDIA.parent.parent, MEDIA.parent):
        need(not os.path.lexists(folder / "STOP"), f"STOP present under {folder}")


def regular(path):
    need(path.is_absolute() and ".." not in path.parts, f"unsafe path {path}")
    for part in (*reversed(path.parents), path):
        st = part.lstat()
        need(not stat.S_ISLNK(st.st_mode) and not (getattr(st, "st_file_attributes", 0) & 0x400),
             f"link or reparse point {part}")
        if part != path:
            need(stat.S_ISDIR(st.st_mode), f"bad directory {part}")
    need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, f"expected single regular file {path}")
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


@contextmanager
def checked(path, limit, digest=None):
    before = regular(path)
    need(0 < before[2] <= limit, f"input size {path}")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as f:
        st = os.fstat(f.fileno())
        need(before == (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns), f"changed input {path}")
        if digest:
            need(hashlib.file_digest(f, "sha256").hexdigest() == digest, f"hash drift {path}")
            f.seek(0)
        yield f
        need(before == regular(path), f"file changed during verification {path}")


def load(path, digest=None):
    def unique(pairs):
        data = dict(pairs)
        need(len(data) == len(pairs), f"duplicate field in {path}")
        return data
    with checked(path, 2 * MIB, digest) as f:
        return json.loads(f.read(), object_pairs_hook=unique)


def verify_evidence():
    b6 = load(B6, B6_HASH)
    b7 = load(B7)
    with checked(KEY, 2 * MIB, KEY_HASH):
        pass
    for report in (b6, b7):
        need(report["media_sha256"] == MEDIA_HASH and report["expected_count"] == 78
             and report["signed"] == dict(errors=[], expected=391, files=391, signature="verified"),
             "missing B6/B7 authentication evidence")
    need(b6["status"] == "resolver-verified" and b6["expected_names_sha256"] == BASE_NAMES
         and b6["media_bytes"] == MEDIA_SIZE and b7["package_sha256"] == BASE_VERSIONS
         and b7["archives_sha256"] == BASE_ARCHIVES, "B6/B7 minbase identity")
    return b6["expires"]


def inventory(tar):
    rows, digest, last = {}, hashlib.sha256(), ""
    for member in tar:
        name = member.name
        need(member.type == tarfile.REGTYPE and not member.linkname and not member.pax_headers
             and name.startswith("mirror/") and name > last and "\\" not in name
             and not {"", ".", ".."}.intersection(name.split("/"))
             and 0 < member.size <= 128 * MIB
             and (member.mode, member.mtime, member.uid, member.gid, member.uname, member.gname)
             == (0o444, 0, 0, 0, "", ""), "invalid or duplicate mirror member " + name)
        last = name
        with tar.extractfile(member) as f:
            hexdigest = hashlib.file_digest(f, "sha256").hexdigest()
        digest.update(f"{name}\0{member.size}\0{hexdigest}\n".encode("ascii"))
        rows[name[7:]] = (hexdigest, member.size)
    need(len(rows) == 391 and digest.hexdigest() == INVENTORY
         and sum(p.endswith(".deb") for p in rows) == 379, "mirror inventory")
    return rows


def group(suite):
    return "debian-security" if suite == "trixie-security" else "debian"


def dates(inputs, now):
    need(set(inputs) == {"trixie", "trixie-security", "trixie-updates"}, "missing Debian suite")
    until = []
    for suite, pin in inputs.items():
        need(parsedate_to_datetime(pin["date"]) <= now, f"future release {suite}")
        if pin["until"]:
            end = parsedate_to_datetime(pin["until"])
            need(now < end, f"expired release {suite}")
            until.append(end)
        else:
            need(suite == "trixie", f"undated release {suite}")
    return min(until).isoformat()


def index(tar, suite, pin, wanted):
    """The complete InRelease and indexes are hash-pinned by the authenticated W14 snapshot."""
    prefix = f"mirror/{group(suite)}/dists/{suite}/"
    need(pin["keys"] == KEY_HASH and sha(tar.extractfile(prefix + "InRelease").read()) == pin["release"],
         f"release drift {suite}")
    compressed = tar.extractfile(prefix + INDEX + ".xz").read()
    need([sha(compressed), len(compressed)] == pin["files"][INDEX + ".xz"], f"compressed index {suite}")
    raw = lzma.decompress(compressed)
    need([sha(raw), len(raw)] == pin["files"][INDEX], f"index {suite}")
    rows = {}
    for block in raw.split(b"\n\n"):
        name = block.partition(b"\n")[0][9:].decode("ascii")
        if name not in wanted:
            continue
        need(block.startswith(b"Package: ") and name not in rows, "ambiguous package " + name)
        fields = re.findall(rb"(?m)^([a-zA-Z0-9-]+): (.*)$", re.sub(rb"\n[ \t]+", b" ", block))
        row = {k.decode("ascii"): v.decode("utf-8") for k, v in fields}
        need(len(row) == len(fields) and row["Package"] == name, "duplicate Debian field " + name)
        rows[name] = row
    return rows


def archive(row, suite, files):
    path = group(suite) + "/" + row["Filename"]
    need(re.fullmatch(r"(?:debian/pool|debian-security/pool/updates)/main/[a-z0-9+./_~%-]+\.deb", path)
         and not {"", ".", ".."}.intersection(path.split("/"))
         and row["Architecture"] in ("amd64", "all"), "bad package path or architecture " + path)
    need(files.get(path) == (row["SHA256"], int(row["Size"])), "missing or changed package " + path)
    return dict(name=row["Package"], version=row["Version"], arch=row["Architecture"],
                path=path, size=int(row["Size"]), sha256=row["SHA256"],
                installed_kib=int(row["Installed-Size"]), suite=suite)


def minbase(trixie, files):
    # Reproduce B6's debootstrap 1.0.141 first-alternative policy, then require
    # both B6 names and B7 exact package versions and archive fingerprints.
    names = {n for n, r in trixie.items() if r.get("Priority") == "required"} | {"apt"}
    todo = list(names)
    while todo:
        row = trixie[todo.pop()]
        for field in ("Pre-Depends", "Depends"):
            for clause in row.get(field, "").split(","):
                name = re.split(r"[|(:]", clause, 1)[0].strip()
                if name in trixie and name != "usrmerge" and name not in names:
                    names.add(name)
                    todo.append(name)
    need(len(names) == 78 and sha(("\n".join(sorted(names)) + "\n").encode("ascii")) == BASE_NAMES,
         "minbase name drift")
    base = {name: archive(trixie[name], "trixie", files) for name in sorted(names)}
    need(fingerprint({n: r["version"] for n, r in base.items()}) == BASE_VERSIONS
         and fingerprint({n + "_" + r["version"].replace(":", "%3a") + "_" + r["arch"] + ".deb":
                          r["sha256"] for n, r in base.items()}) == BASE_ARCHIVES,
         "minbase version or archive drift")
    return base


def version_cmp(left, right):
    """Debian epoch, upstream version and last '-' revision. Inputs are Package field values."""
    def parts(v):
        epoch, sep, tail = v.partition(":")
        if not sep:
            epoch, tail = "0", v
        upstream, sep, revision = tail.rpartition("-")
        if not sep:
            upstream, revision = tail, "0"
        need(epoch.isdigit() and upstream and revision, "invalid Debian version " + v)
        return int(epoch), upstream, revision

    def order(c):
        if c == "~":
            return -1
        if not c or c.isdigit():
            return 0
        return ord(c) if c.isalpha() else ord(c) + 256

    def compare(a, b):
        while a or b:
            while (a and not a[0].isdigit()) or (b and not b[0].isdigit()):
                d = order(a[:1]) - order(b[:1])
                if d:
                    return d
                a, b = a[1:], b[1:]
            x, y = re.match(r"\d*", a)[0], re.match(r"\d*", b)[0]
            d = int(x or "0") - int(y or "0")
            if d:
                return d
            a, b = a[len(x):], b[len(y):]
        return 0

    e1, v1, r1 = parts(left)
    e2, v2, r2 = parts(right)
    return e1 - e2 or compare(v1, v2) or compare(r1, r2)


def spec(text):
    m = re.fullmatch(r"([a-z0-9][a-z0-9+.-]+)(?::(any|native|amd64))?"
                     r"(?: \((<<|<=|=|>=|>>) ([0-9a-zA-Z.+~:-]+)\))?", text.strip())
    need(m, "unsupported package relation " + text)
    return m.groups()


def providers(rows):
    table = {name: [(name, rows[name]["Version"])] for name in sorted(rows)}
    for name, r in sorted(rows.items()):
        if r.get("Provides"):
            for clause in r["Provides"].split(","):
                virtual, qualifier, op, version = spec(clause)
                need(not qualifier and op in (None, "="), "invalid Provides " + clause)
                table.setdefault(virtual, []).append((name, version))
    return table


def candidates(rows, table, clause):
    for term in clause.split("|"):
        dep, qualifier, op, version = spec(term)
        for name, actual in table.get(dep, ()):
            if qualifier == "any" and rows[name].get("Multi-Arch") != "allowed":
                continue
            if op:
                if not actual:
                    continue
                d = version_cmp(actual, version)
                if not {"<<": d < 0, "<=": d <= 0, "=": d == 0, ">=": d >= 0, ">>": d > 0}[op]:
                    continue
            yield name


def clauses(row, fields):
    for field in fields:
        if row.get(field):
            for clause in row[field].split(","):
                yield field, clause.strip()


def closure(rows, roots):
    """Project only hard relations from the pinned W14 guest candidate set."""
    selected = set(roots)
    need(selected <= rows.keys(), "missing required packages " + str(sorted(selected - rows.keys())))
    table = providers(rows)
    pending = sorted(selected)
    absent = []
    for name in pending:
        for field, clause in clauses(rows[name], ("Pre-Depends", "Depends")):
            choices = list(candidates(rows, table, clause))
            if not choices:
                absent.append(f"{name} {field} {clause}")
            elif selected.isdisjoint(choices):
                selected.add(choices[0])
                pending.append(choices[0])
    need(not absent, "unsatisfied dependencies: " + ", ".join(absent))
    for name in sorted(selected):
        for field, clause in clauses(rows[name], ("Breaks", "Conflicts")):
            bad = selected.intersection(candidates(rows, table, clause)) - {name}
            need(not bad, f"{name} {field} {clause}: {sorted(bad)}")
    return sorted(selected)


def projection(lock, indexes, files):
    guest = lock["plans"]["guest"]
    need(len(set(guest["packages"])) == len(guest["packages"]) == 155, "W14 guest roster")
    approved, rows = {}, {}
    for name in sorted(guest["packages"]):
        record = lock["packages"][name]
        suite = record["suite"]
        row = indexes[suite].get(name)
        need(row and all(record[k] == row[k] for k in
                         ("Version", "Architecture", "Filename", "SHA256", "Size", "Installed-Size")),
             "Debian index differs from W14 lock " + name)
        approved[name] = archive(row, suite, files)
        rows[name] = row
    need(sum(r["size"] for r in approved.values()) == guest["bytes"]
         and sum(r["installed_kib"] for r in approved.values()) == guest["installed_KiB"],
         "W14 guest totals")
    closure(rows, rows)  # Also check every hard dependency of the historical 155-package selection.
    base = minbase(indexes["trixie"], files)
    names = closure(rows, set(base) | set(SEEDS))
    need("linux-image-" + KERNEL in names and not any(n.startswith(("cloud-init", "live-")) for n in names),
         "unexpected kernel or live/cloud dependency")
    target = {n: approved[n] for n in names}
    changed = []
    for n, old in base.items():
        new = target[n]
        if old != new:
            need(old["arch"] == new["arch"] and version_cmp(new["version"], old["version"]) > 0,
                 "downgrade or same-version repack " + n)
            changed.append(n)
    install = [r for n, r in target.items() if n not in base or n in changed]
    return base, target, changed, install


MODULES = "/usr/lib/modules/" + KERNEL + "/kernel/"
OS_RELEASE = "/usr/lib/os-release"
EXTENSION = "/usr/lib/python3.13/lib-dynload/_sqlite3.cpython-313-x86_64-linux-gnu.so"
CONFIG, IMAGE = "/boot/config-" + KERNEL, "/boot/vmlinuz-" + KERNEL
# Links in a Debian package are data. Require their exact destinations and never follow them.
PAYLOAD = {
    "base-files": {OS_RELEASE: "text", "/etc/os-release": "../usr/lib/os-release", "/sbin": "usr/sbin"},
    "gzip": {"/usr/bin/gzip": "elf"},
    "busybox": {"/usr/bin/busybox": "elf"},
    "systemd-sysv": {"/usr/sbin/init": "../lib/systemd/systemd"},
    "systemd": {"/usr/lib/systemd/systemd": "elf", "/usr/lib/systemd/system/sysinit.target": "text"},
    "udev": {"/usr/bin/udevadm": "elf", "/usr/lib/systemd/systemd-udevd": "../../bin/udevadm",
             "/usr/lib/systemd/system/systemd-udevd.service": "text", "/usr/share/initramfs-tools/hooks/udev": "script"},
    "kmod": {"/usr/bin/kmod": "elf", "/usr/sbin/modprobe": "../bin/kmod",
             "/usr/share/initramfs-tools/hooks/kmod": "script"},
    "initramfs-tools-core": {"/usr/sbin/mkinitramfs": "script", "/usr/bin/lsinitramfs": "script",
                             "/usr/share/initramfs-tools/init": "script"},
    "initramfs-tools": {"/usr/sbin/update-initramfs": "script"},
    "python3-minimal": {"/usr/bin/python3": "python3.13"},
    "python3.13-minimal": {"/usr/bin/python3.13": "elf"},
    "libpython3.13-stdlib": {"/usr/lib/python3.13/sqlite3/__init__.py": "text", EXTENSION: "elf"},
    "libsqlite3-0": {"/usr/lib/x86_64-linux-gnu/libsqlite3.so.0": "libsqlite3.so.0.8.6",
                     "/usr/lib/x86_64-linux-gnu/libsqlite3.so.0.8.6": "elf"},
    "linux-image-" + KERNEL: {CONFIG: "text", IMAGE: "kernel",
                              MODULES + "drivers/block/virtio_blk.ko.xz": "module",
                              MODULES + "fs/ext4/ext4.ko.xz": "module"},
}
KCONFIG = ("CONFIG_RD_GZIP=y", "CONFIG_DEVTMPFS=y", "CONFIG_SERIAL_8250_CONSOLE=y",
           "CONFIG_VIRTIO=y", "CONFIG_VIRTIO_PCI=y", "CONFIG_VIRTIO_BLK=m", "CONFIG_EXT4_FS=m")


def data_stream(blob, size):
    """Locate data.tar.xz inside one pinned Debian ar file without allocating its full payload."""
    need(blob.read(8) == b"!<arch>\n", "wrong Debian ar magic")
    for expected in (b"debian-binary", b"control.tar.xz", b"data.tar.xz"):
        header = blob.read(60)
        need(len(header) == 60 and header[:16].strip() == expected and header[58:] == b"\x60\n",
             "wrong Debian ar member")
        length = int(header[48:58])
        end = blob.tell() + length + length % 2
        need(length > 0 and end <= size, "Debian ar member overrun")
        if expected == b"debian-binary":
            need(length == 4 and blob.read(4) == b"2.0\n", "unsupported Debian format")
        if expected == b"data.tar.xz":
            need(end == size, "unexpected Debian ar suffix")
            return tarfile.open(fileobj=blob, mode="r|xz", bufsize=MIB)
        blob.seek(end)


def validate_file(path, kind, data):
    if kind in ("elf", "module"):
        body = lzma.decompress(data) if kind == "module" else data
        need(body.startswith(b"\x7fELF\x02\x01") and body[18:20] == b">\0", "not x86-64 ELF " + path)
        if kind == "module":
            need(("vermagic=" + KERNEL + " ").encode("ascii") in body, "module/kernel mismatch " + path)
    elif kind == "kernel":
        need(data[0x1fe:0x200] == b"\x55\xaa" and data[0x202:0x206] == b"HdrS", "kernel boot signature")
    elif kind == "script":
        need(data.startswith(b"#!"), "missing interpreter " + path)
    else:
        need(kind == "text" and b"\0" not in data, "expected text " + path)
    if path == CONFIG:
        need(set(KCONFIG) <= set(data.decode("ascii").splitlines()), "kernel configuration")
    if path == EXTENSION:
        need(b"libsqlite3.so.0\0" in data and b"sqlite3_open_v2\0" in data, "SQLite extension linkage")
    if path == OS_RELEASE:
        need(sha(data) == "dc9c3051d3ba0ff2fd430e1698fa4e223e4a20625fbc200975cb5c3ed56dff79",
             "unexpected Debian os-release")


def payload(tar, target):
    found, release = {}, None
    for pkg, required in PAYLOAD.items():
        need(pkg in target, "missing runtime package " + pkg)
        row = target[pkg]
        with tar.extractfile("mirror/" + row["path"]) as blob, data_stream(blob, row["size"]) as archive:
            for m in archive:
                path = m.name[1:] if m.name.startswith("./") else m.name
                if path not in required:
                    continue
                kind = required[path]
                need(path not in found, "duplicate runtime file " + path)
                if m.issym():
                    need(kind not in ("text", "elf", "module", "kernel", "script") and m.linkname == kind,
                         "unexpected runtime symlink " + path)
                    found[path] = dict(package=pkg, link=m.linkname)
                    continue
                executable = kind == "script" or path.startswith(("/usr/bin/", "/usr/sbin/")) or (
                    path == "/usr/lib/systemd/systemd")
                need(m.isreg() and 0 < m.size < 32 * MIB and
                     (not executable or m.mode & 0o111), "invalid runtime file " + path)
                data = archive.extractfile(m).read()
                validate_file(path, kind, data)
                if path == OS_RELEASE:
                    release = data.decode("ascii")
                found[path] = dict(package=pkg, size=m.size, sha256=sha(data))
        need(required.keys() <= found.keys(), "missing payload " + str(sorted(required.keys() - found.keys())))
    return found, release


def budget(base, target, install):
    # Conservative gate for a single target filesystem after the B7 bootstrap.
    # Reserve one full cache even if apt can read the archives directly.
    parts = dict(archives=sum(r["size"] for r in install),
                 unpacked=sum(r["installed_kib"] for r in install) * 1024,
                 initramfs_workspace=128 * MIB, initrd=96 * MIB, metadata_margin=64 * MIB)
    round_to = 64 * MIB
    minimum = (sum(parts.values()) + round_to - 1) // round_to * round_to
    return dict(base_kib=sum(r["installed_kib"] for r in base.values()),
                target_kib=sum(r["installed_kib"] for r in target.values()),
                install_bytes=parts, min_free_bytes=minimum,
                largest_deb_bytes=max(r["size"] for r in install))


def derive():
    guard()
    expiry = verify_evidence()
    lock = load(LOCK, LOCK_HASH)
    inputs, guest = lock["inputs"], lock["plans"]["guest"]
    need(dates(inputs, datetime.now(timezone.utc)) == expiry, "expiry mismatch")
    with checked(MEDIA, MEDIA_SIZE, MEDIA_HASH) as src, tarfile.open(fileobj=src, mode="r:") as tar:
        files = inventory(tar)
        indexes = {s: index(tar, s, pin, set(guest["packages"])) for s, pin in inputs.items()}
        base, target, upgrades, install = projection(lock, indexes, files)
        proof, release = payload(tar, target)
    guard()
    dates(inputs, datetime.now(timezone.utc))
    return dict(schema="hexgenie.debian-guest.v1", arch="amd64", expires=expiry,
                media_sha256=MEDIA_HASH, lock_sha256=LOCK_HASH, base_sha256=BASE_VERSIONS,
                target_sha256=fingerprint({n: r["version"] for n, r in target.items()}),
                kernel=KERNEL, os_release=release, payload=proof, kernel_config=list(KCONFIG),
                roots=list(SEEDS), disk=budget(base, target, install),
                w14_guest=dict(count=len(guest["packages"]), bytes=guest["bytes"],
                               installed_kib=guest["installed_KiB"],
                               excluded=sorted(set(guest["packages"]) - target.keys())),
                upgrades=upgrades, base=list(base.values()), install=install, target=list(target.values()))


def encode(plan):
    return (json.dumps(plan, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def read_plan():
    """Re-derive from fixed inputs every time. Never accept a stale or edited plan."""
    with checked(PLAN, MIB) as f:
        raw = f.read()
    plan = derive()
    need(raw == encode(plan), "stale or edited package plan")
    return plan


if __name__ == "__main__":
    result = read_plan()
    print(json.dumps(dict(sha256=sha(encode(result)), expires=result["expires"],
                          base=len(result["base"]), install=len(result["install"]),
                          target=len(result["target"]), disk=result["disk"]), sort_keys=True))
