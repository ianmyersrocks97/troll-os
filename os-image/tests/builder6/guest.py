"""Builder6 guest functions. Only the pinned NoCloud seed invokes these in Fedora."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tarfile


B6_ROOT = Path("/var/tmp/hx-lb-tool")
B6_MEDIA = "814cda2f81d0a26f9195d4e561f9e5ca0e142508eb596e0a867792ee86bec45a"
B6_BYTES = 424202240
B6_INVENTORY = "6edf6c15d645f4bddf96f7d8c9f498c21ab316a3908e282561ee63e44d015425"
B6_NAMES = "ea2650348db3a7daa4381394459d6e122369d4aa541116373098c2090b376630"
B6_SIGNERS = ("4CB50190207B4758A3F73A796ED0E7B82643E131",
              "B8E5F13176D2A7A75220028078DBA3BC47EF2265",
              "41587F7DB8C774BCCF131416762F67A0B2C39DE4")
B6_PINS = {
    "usr/sbin/debootstrap": "3c39f9298f2d259687a4fe4eaa5c5ad3366e6e7139106f5e79a32b17f8d587fe",
    "usr/share/debootstrap/functions": "e142a1e7abcf60d994a3f6dfca2bee5403691e8669056be82b9accac9476052f",
    "usr/share/debootstrap/scripts/debian-common": "ecec534a61cbc18edfd4fb25c815822f4506a1ac0f0cbed23bfdf6cad62a7dd5",
    "usr/share/debootstrap/scripts/sid": "6b9cbda309ce1b8fbff227d199c52c72b83c0f309cfd212d57fae117fe64f5dc",
    "usr/share/keyrings/debian-archive-keyring.pgp": "506b815cbb32d9b6066b4a2aa524071e071761e7e7f68c3ac74f3061ba852017",
}
B6_COMMAND = ("/usr/sbin/debootstrap", "--print-debs", "--force-check-sig",
              "--keyring=/usr/share/keyrings/debian-archive-keyring.pgp", "--arch=amd64",
              "--variant=minbase", "--components=main", "trixie", "/lab/builder6-target",
              "file:///mirror/debian")
B6_ENV = dict(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LC_ALL="C", LANG="C", HOME="/lab",
              TMPDIR="/tmp", SOURCE_DATE_EPOCH="1797292800", NO_COLOR="1")


def b6_require(ok, code):
    if not ok:
        raise ValueError(code)


def b6_layout():
    b6_require(os.getuid() == os.geteuid() == 0 and os.listdir("/sys/class/net") == ["lo"], "guest")
    devices = {"vda": (0, 5368709120), "vdb": (1, 1474560),
               "vdc": (1, 62238720), "vdd": (1, B6_BYTES)}
    block = Path("/sys/block")
    b6_require({p.name for p in block.glob("vd*")} == devices.keys(), "device inventory")
    mounts = [line.split() for line in Path("/proc/self/mountinfo").read_text().splitlines()]
    b6_require(not any(row[4] == str(B6_ROOT) or row[4].startswith(str(B6_ROOT) + "/")
                       for row in mounts), "chroot mount")
    for name, (ro, size) in devices.items():
        disk = block / name
        st = (Path("/dev") / name).lstat()
        number = f"{os.major(st.st_rdev)}:{os.minor(st.st_rdev)}"
        b6_require(stat.S_ISBLK(st.st_mode) and number == (disk / "dev").read_text().strip()
                   and int((disk / "ro").read_text()) == ro
                   and int((disk / "size").read_text()) * 512 == size, "device properties")
        if name in ("vdc", "vdd"):
            b6_require(not any(row[2] == number for row in mounts)
                       and not any(disk.glob(name + "*")) and not any((disk / "holders").iterdir()),
                       "media mounted or partitioned")


def b6_source(stream):
    h, size = hashlib.sha256(), 0
    while chunk := stream.read(1 << 20):
        size += len(chunk)
        b6_require(size <= B6_BYTES, "long mirror")
        h.update(chunk)
    b6_require(size == B6_BYTES and h.hexdigest() == B6_MEDIA, "mirror pin")
    stream.seek(0)


def b6_member(item, previous):
    parts = item.name.split("/")
    b6_require(item.type == tarfile.REGTYPE and not item.pax_headers and not item.linkname
               and item.sparse is None and (item.mode, item.uid, item.gid, item.mtime) == (0o444, 0, 0, 0)
               and not item.uname and not item.gname and 0 < item.size <= 110000000
               and previous < item.name and len(parts) >= 5 and parts[0] == "mirror"
               and parts[1] in ("debian", "debian-security") and parts[2] in ("pool", "dists")
               and all(re.fullmatch(r"[A-Za-z0-9_+~-][A-Za-z0-9_+~.-]*", p) for p in parts),
               "archive member")


def b6_stage(stream, root):
    """Reflect only exact regular files into a new, root-owned, unmounted subtree."""
    b6_source(stream)
    b6_require(root.resolve(strict=True) == root and not os.path.lexists(root / "mirror"), "mirror path")
    (root / "mirror").mkdir(mode=0o755)
    previous, count, packages, total = "", 0, 0, 0
    inventory = hashlib.sha256()
    with tarfile.open(fileobj=stream, mode="r:") as archive:
        for item in archive:
            b6_member(item, previous)
            count += 1
            packages += item.name.endswith(".deb")
            total += item.size
            b6_require(count <= 391 and total <= 423904193, "inventory limit")
            previous = item.name
            path = root / item.name
            path.parent.mkdir(parents=True, exist_ok=True)
            b6_require(path.parent.resolve(strict=True) == path.parent, "mirror directory")
            with archive.extractfile(item) as src, path.open("xb") as dst:
                while chunk := src.read(1 << 20):
                    b6_require(dst.write(chunk) == len(chunk), "short write")
            path.chmod(0o444)
            meta = path.lstat()
            b6_require(meta.st_mode == 0o100444 and meta.st_uid == 0 and meta.st_nlink == 1
                       and meta.st_size == item.size, "file readback")
            with path.open("rb") as src:
                digest = hashlib.file_digest(src, "sha256").hexdigest()
            inventory.update(f"{item.name}\0{item.size}\0{digest}\n".encode("ascii"))
    b6_require((count, packages, total) == (391, 379, 423904193)
               and inventory.hexdigest() == B6_INVENTORY, "media readback")
    for path in [root / "mirror", *(root / "mirror").rglob("*")]:
        if path.is_dir():
            b6_require(path.lstat().st_uid == 0 and path.resolve() == path, "directory owner")
            path.chmod(0o555)


def b6_drop():
    import resource
    os.chroot(B6_ROOT)
    os.chdir("/lab")
    os.setgroups([])
    os.setresgid(65534, 65534, 65534)
    os.setresuid(65534, 65534, 65534)
    b6_require(os.getresuid() == os.getresgid() == (65534,) * 3 and not os.getgroups(), "uid")
    for name, n in (("CORE", 0), ("CPU", 15), ("FSIZE", 64 << 20), ("AS", 512 << 20),
                    ("NOFILE", 64), ("NPROC", 64)):
        resource.setrlimit(getattr(resource, "RLIMIT_" + name), (n, n))


def b6_run():
    import selectors
    import signal
    import subprocess
    import time
    deadline = time.monotonic() + 80
    with subprocess.Popen(B6_COMMAND, env=B6_ENV, stdin=subprocess.DEVNULL, close_fds=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                          preexec_fn=b6_drop) as proc, selectors.DefaultSelector() as selector:
        try:
            streams = [bytearray(), bytearray()]
            for i, stream in enumerate((proc.stdout, proc.stderr)):
                selector.register(stream, selectors.EVENT_READ, i)
            while selector.get_map():
                remaining = deadline - time.monotonic()
                b6_require(remaining > 0, "resolver timeout")
                for key, _ in selector.select(timeout=remaining):
                    chunk = os.read(key.fd, 8192)
                    if not chunk:
                        selector.unregister(key.fd)
                    else:
                        streams[key.data].extend(chunk)
                        b6_require(len(streams[key.data]) <= 65536, "resolver output")
            return proc.wait(timeout=max(0, deadline - time.monotonic())), *map(bytes, streams)
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass


def b6_result(code, stdout, stderr):
    b6_require(code == 0 and len(stdout) <= 65536 and len(stderr) <= 65536, "resolver exit")
    keys = re.findall(rb"(?m)^I: Valid Release signature \(key id ([0-9A-F]{40})\)$", stderr)
    b6_require(len(keys) == 1 and keys[0].decode() in B6_SIGNERS
               and b"I: Validating Packages " in stderr and b"I: Resolving dependencies of required packages..." in stderr
               and b"I: Resolving dependencies of base packages..." in stderr
               and b"I: Deleting target directory" in stderr and not re.search(rb"(?m)^[EW]:", stderr),
               "resolver verification")
    packages = sorted(stdout.split())
    roster = hashlib.sha256(b"\n".join(packages) + b"\n").hexdigest()
    b6_require(len(packages) == len(set(packages)) == 78 and roster == B6_NAMES, "resolver roster")
    return dict(exit=code, packages=[p.decode('ascii') for p in packages],
                names_sha256=roster, count=len(packages), signer=keys[0].decode(),
                stdout_sha256=hashlib.sha256(stdout).hexdigest(), stderr_sha256=hashlib.sha256(stderr).hexdigest())


def b6_checkpoint(stage):
    # Report fixed stage names only. Package output and guest logs stay in the VM.
    b6_require(stage in ("layout", "tools", "media", "resolver", "results", "complete"), "stage")
    line = b"\nHX_B6_STAGE:" + stage.encode("ascii") + b"\n"
    with open("/dev/ttyS0", "wb", buffering=0) as serial:
        b6_require(serial.write(line) == len(line), "serial")


def b6_closure(challenge, boot_id):
    import shutil
    b6_checkpoint("tools")
    b6_layout()
    root = B6_ROOT
    b6_require(root.resolve(strict=True) == root and root.stat().st_uid == 0
               and not root.stat().st_mode & 0o022 and shutil.disk_usage(root).free > 900000000,
               "tool root")
    for name, digest in B6_PINS.items():
        path = root / name
        b6_require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_uid == 0
                   and not path.stat().st_mode & 0o222 and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
                   "tool pin")
    # Builder5 intentionally skipped usr/share links. Restore exactly the archive's trixie -> sid.
    (root / "usr/share/debootstrap/scripts/trixie").symlink_to("sid")
    for name in ("bin/sh", "usr/bin/unxz", "usr/bin/perl", "usr/bin/gpgv", "usr/bin/sha256sum"):
        p = (root / name).resolve(strict=True)
        b6_require(p.is_relative_to(root) and p.is_file() and p.stat().st_mode & 0o111, "command")
    target = root / "lab/builder6-target"
    b6_require(not os.path.lexists(target), "target exists")
    b6_checkpoint("media")
    with open("/dev/vdd", "rb") as stream:
        b6_stage(stream, root)
    b6_layout()
    b6_checkpoint("resolver")
    output = b6_run()
    b6_checkpoint("results")
    result = b6_result(*output)
    b6_require(not os.path.lexists(target), "target residue")
    b6_layout()
    result.update(challenge=challenge, boot_id=boot_id, uid=65534, gid=65534, source=B6_MEDIA,
                  inventory=B6_INVENTORY, read_only=True, network=["lo"], target_removed=True)
    line = b"\nHX_B6:" + base64.b64encode(json.dumps(result, sort_keys=True).encode("ascii")) + b"\n"
    with open("/dev/ttyS0", "wb", buffering=0) as serial:
        b6_require(len(line) < 3000 and serial.write(line) == len(line), "serial")
    b6_checkpoint("complete")
