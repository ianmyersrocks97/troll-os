"""W14 disposable product guest. Linux stdlib, run once as uid/gid 65534 with python3 -IB -S.

The host owns the signed media, challenge issuance, boot freshness and replay
ledger. This script only observes its local system, tests the pinned SQL fixture
and emits one canonical record on the supervisor-provided serial output.
"""
import base64
from hashlib import sha256
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile
import uuid

APP = "usr/lib/hexgenie"
MANIFEST = APP + "/os-image/hive/payload.json"
DEST = {".desktop": "usr/share/applications", ".service": "usr/lib/systemd/user"}
RIG = "usr/libexec/hexgenie-product-probe"
RUNTIME = "run/hexgenie-product-probe"
FW = "sys/firmware/qemu_fw_cfg"
RAW = FW + "/by_name/opt/hexgenie/challenge/raw"
KEY = b"hexgenie.challenge"
PREFIX = b"HIVE_PRODUCT_V1:"
PROFILES = {"fedora:44": ("fedora44", "3.14.3", "3.51.2"),
            "debian:13": ("debian13", "3.13.5", "3.46.1")}

# Mirrored from the reviewed stage and W14 controller. Host tests cross-check all pins.
MANIFEST_HASH = "409aaf96383232fa67215e4328c38790ad0585ee3278850230254ff1f2f06d10"
PAYLOAD = "b4d9bc63e51a3a83eb41ff6f84621624db7ff0e0948472d3f36d7d30aa991c20"
ARCHIVE = "4b8cc3d638745bc469d55ec0888e70815ebf8dadd5c4aafb2ac97f4417f443df"
ORACLE = "16020698eac74ba0f043671ad47776882c394dbf58d36167680a73e4e013b9c8"
FILES = {
    "comparison_fixture.py": "2c45773a531ecee1f61fcfd6a9c345fb10ea7c7714976b0cccb4ba236088cfd0",
    "cases.json": "3de9d461156ee49a183318752bd03fadbd602b541e4d5f803a9cb90d31a96ec5",
    "sqlcheck.py": "f238c18a5785de9ac762baa4a0c853e315d2a9da8e712b7316678bd08ad840ac",
    "shop.sqlite": "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392",
}


def require(condition):
    if not condition:
        raise ValueError("invalid guest proof")


def wire(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def digest(data):
    return sha256(data).hexdigest()


def guard(root):
    for item in ("STOP", "ledger/overseer/STOP", RIG + "/STOP", RUNTIME + "/STOP"):
        require(not os.path.lexists(root / item))


def plain(info):
    require(not getattr(info, "st_file_attributes", 0) & 1024)
    require(not stat.S_ISLNK(info.st_mode))


def protection(info, immutable=False):
    # Production code only enters on Linux. The portable checks also run on test trees.
    require(info.st_uid == 0 and not info.st_mode & (0o222 if immutable else 0o022))


def directory(root, relative, *, installed=False):
    path = root
    for part in PurePosixPath(relative).parts:
        require(part not in ("", ".", "..", "/") and "\\" not in part and ":" not in part)
        path = path / part
        info = path.lstat()
        plain(info)
        require(stat.S_ISDIR(info.st_mode))
        if installed:
            protection(info)
    return path


def read(path, limit, *, installed=False):
    info = path.lstat()
    plain(info)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    if installed:
        protection(info, immutable=True)
        require(0 < info.st_size <= limit)
    # procfs and sysfs may report zero or page-sized st_size. Bound the actual read.
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags | getattr(os, "O_BINARY", 0)), "rb") as f:
        require(os.path.samestat(info, os.fstat(f.fileno())))
        data = f.read(limit + 1)
    require(len(data) <= limit and os.path.samestat(info, path.lstat()))
    if installed:
        require(len(data) == info.st_size)
    return data


def installed_file(root, relative, limit):
    key = PurePosixPath(relative)
    folder = directory(root, key.parent, installed=True)
    return read(folder / key.name, limit, installed=True)


def token(raw):
    require(re.fullmatch(b"[0-9a-f]{32}", raw))
    value = raw.decode("ascii")
    require(len(set(bytes.fromhex(value))) > 1)
    return value


def challenge(root):
    # Allow one matching value per channel. Reject ambiguous, quoted or duplicate arguments.
    cmd = read(directory(root, "proc") / "cmdline", 8192)
    require(re.fullmatch(rb"[\x20-\x7e\t]+\n?", cmd))
    args = [part for part in cmd.split() if KEY in part]
    require(len(args) <= 1)
    values = []
    if args:
        require(args[0].startswith(KEY + b"="))
        values.append(token(args[0][len(KEY) + 1:]))
    fw = root / RAW
    # QEMU's by_name entry may be a symlink to the kernel's corresponding by_key record.
    if os.path.lexists(fw) or os.path.lexists(fw.parent):
        base = directory(root, FW)
        target = fw.resolve(strict=True)
        relative = target.relative_to(base).as_posix()
        require(relative == "by_name/opt/hexgenie/challenge/raw"
                or re.fullmatch(r"by_key/(?:0x)?[0-9a-fA-F]{1,8}/raw", relative))
        raw = read(target, 33)
        values.append(token(raw.removesuffix(b"\x00")))
    require(values and len(set(values)) == 1)
    return values[0]


def inventory(root):
    raw = installed_file(root, MANIFEST, 65536)
    require(digest(raw) == MANIFEST_HASH)
    declared = json.loads(raw)
    require(set(declared) == {"cmp", "project"})
    measured = {MANIFEST: digest(raw)}
    for group in ("project", "cmp"):
        for key, expected in declared[group].items():
            p = PurePosixPath(key)
            require(not p.is_absolute() and ".." not in p.parts and p.as_posix() == key)
            name = (DEST[p.suffix] + "/" + p.name) if p.suffix in DEST else APP + "/" + key
            require(name not in measured)
            measured[name] = digest(installed_file(root, name, 1 << 20))
            require(measured[name] == expected)
    require(len(measured) == 89 and digest(wire(measured)) == PAYLOAD)
    # Inspect every private directory, including empty extras. Never descend through links.
    tree = {}
    for item in measured:
        if item.startswith(APP + "/"):
            path = PurePosixPath(item)
            while path != PurePosixPath(APP):
                tree.setdefault(path.parent, set()).add(path.name)
                path = path.parent
    for relative, wanted in tree.items():
        folder = directory(root, relative, installed=True)
        protection(folder.lstat(), immutable=True)
        require(set(os.listdir(folder)) == wanted)
    # The applications and user-unit directories also contain unrelated OS files.
    for destination in DEST.values():
        folder = directory(root, destination, installed=True)
        require({destination + "/" + p for p in os.listdir(folder) if p.startswith("hexgenie-")} ==
                {name for name in measured if name.startswith(destination + "/")})
    return measured


def fixture(root):
    folder = directory(root, RIG + "/fixture", installed=True)
    protection(folder.lstat(), immutable=True)
    require(set(os.listdir(folder)) == set(FILES))
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, pin in FILES.items():
            data = read(folder / name, 32768, installed=True)
            require(digest(data) == pin)
            entry = tarfile.TarInfo(name)
            entry.mode, entry.size = 0o444, len(data)
            tar.addfile(entry, io.BytesIO(data))
    value = digest(archive.getvalue())
    require(value == ARCHIVE)
    return folder, value


def identity(root):
    require(root == Path("/") and sys.platform == "linux" and sys.flags.isolated
            and sys.dont_write_bytecode and sys.flags.no_site and __debug__
            and sys.implementation.name == "cpython" and sys.executable == "/usr/bin/python3")
    require(os.getresuid() == os.getresgid() == (65534,) * 3 and set(os.getgroups()) <= {65534})
    release = platform.freedesktop_os_release()
    return dict(os=release["ID"] + ":" + release["VERSION_ID"], machine=os.uname().machine,
                python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                uid=os.getuid(), gid=os.getgid())


def kernel_controls(root, profile):
    # No elevation, policy manipulation or securityfs mount. Failure to observe is a rejection.
    process = directory(root, "proc/" + str(os.getpid()))
    status = read(process / "status", 32768).splitlines()
    for field in (b"CapInh", b"CapPrm", b"CapEff", b"CapAmb"):
        lines = [line for line in status if line.startswith(field + b":")]
        require(len(lines) == 1 and re.fullmatch(rb"0{16}", lines[0].split(b":", 1)[1].strip()))
    if profile == "fedora44":
        require(read(directory(root, "sys/fs/selinux") / "enforce", 2).removesuffix(b"\n") == b"1")
    elif profile == "debian13":
        params = directory(root, "sys/module/apparmor/parameters")
        require(read(params / "enabled", 2).removesuffix(b"\n") == b"Y")
        mode = read(directory(process, "attr/apparmor") / "current", 1024)
        require(re.fullmatch(rb"[^\x00\r\n]+ \(enforce\)\n?", mode))
    else:
        raise ValueError("unknown guest kernel profile")


def snapshot(root):
    guard(root)
    fields = identity(root)
    pid, python, sqlite = PROFILES[fields["os"]]
    require(fields["machine"] == "x86_64" and fields["python"] == python and fields["sqlite"] == sqlite)
    require(fields["uid"] == fields["gid"] == 65534)
    kernel_controls(root, pid)
    network = os.listdir(directory(root, "sys/class/net"))
    require(network == ["lo"])
    raw = read(directory(root, "proc/sys/kernel/random") / "boot_id", 37)
    boot = raw.removesuffix(b"\n").decode("ascii")
    require(str(uuid.UUID(boot)) == boot and uuid.UUID(boot).version == 4)
    image = installed_file(root, RIG + "/image-id", 129).removesuffix(b"\n").decode("ascii")
    require(re.fullmatch("[A-Za-z0-9._:+-]{1,128}", image))
    files = inventory(root)
    return dict(fields, profile=pid, image_id=image, boot_id=boot, network=network,
                challenge=challenge(root), inventory=files, payload_sha256=digest(wire(files)))


def claim(root, challenge_value):
    # /run is volatile. The coordinator, not this marker, owns cross-boot replay prevention.
    folder = directory(root, RUNTIME)
    info = folder.lstat()
    require(info.st_uid == info.st_gid == 65534 and stat.S_IMODE(info.st_mode) == 0o700)
    return create_marker(folder, challenge_value)


def create_marker(folder, challenge_value):
    marker = folder / "challenge-used"
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(marker, flags, 0o600), "wb") as stream:
        stream.write(challenge_value.encode("ascii"))
        stream.flush()
        os.fsync(stream.fileno())
    require(read(marker, 32) == challenge_value.encode("ascii"))
    return marker


def restrict():
    import resource
    for kind, cap in ((resource.RLIMIT_AS, 128 << 20), (resource.RLIMIT_CPU, 10),
                      (resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 2048)):
        hard = resource.getrlimit(kind)[1]
        limit = cap if hard == resource.RLIM_INFINITY else min(cap, hard)
        resource.setrlimit(kind, (limit, limit))


def sql(folder, scratch, challenge_value):
    # The service runs the entire probe unprivileged. The child inherits that identity.
    with tempfile.TemporaryFile(dir=scratch) as output:
        subprocess.run([sys.executable, "-IB", "-S", "comparison_fixture.py", "recheck"],
                       cwd=folder, env={}, input=(challenge_value + "\n").encode("ascii"),
                       stdout=output, stderr=subprocess.STDOUT, preexec_fn=restrict, check=True, timeout=30)
        output.seek(0)
        return output.read(2049)


def result(raw, challenge_value):
    require(0 < len(raw) <= 2048)
    item = json.loads(raw)
    require(type(item) is dict and set(item) == {"trial", "observed", "files"} and wire(item) == raw)
    require(item["trial"] == challenge_value and item["files"] == FILES)
    require(type(item["observed"]) is list and len(item["observed"]) == 6
            and digest(wire(item["observed"])) == ORACLE)
    return item


def collect(root):
    fields = snapshot(root)
    folder, archive = fixture(root)
    marker = claim(root, fields["challenge"])
    observed = result(sql(folder, marker.parent, fields["challenge"]), fields["challenge"])
    require(fixture(root) == (folder, archive) and snapshot(root) == fields)
    require(read(marker, 32) == fields["challenge"].encode("ascii"))
    record = dict(fields, archive=archive, result=observed, fresh_marker=True)
    body = base64.b64encode(wire(record))
    require(0 < len(body) <= 98304)
    guard(root)
    return PREFIX + body + b"\n"


def main():
    require(len(sys.argv) == 1 and sys.platform == "linux" and
            Path(__file__) == Path("/") / RIG / "guest_emit.py")
    line = collect(Path("/"))
    require(sys.stdout.buffer.write(line) == len(line))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("guest evidence unavailable")
