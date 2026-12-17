"""Fixed WSL-side builder6 rehearsal. --preflight never starts QEMU."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import guest as b6
import host_library
from evidence import (OBSERVED, ORACLE, SEED, canonical, make_seed, need, parse, pin, roster,
                      sha, verify_stream)

HIVE = Path("/mnt/d/hive-work")
SOURCE = HIVE / "genesis-1217"
CHECKS = HIVE / "genesis-checks-1217"
FROZEN = HIVE / "hx-resume-20261213/integration"
PACKETS = FROZEN / "ledger/overseer/packets"
DUAL = PACKETS / "W14-DUAL/a1"
GUEST = PACKETS / "W14-GUEST/a1"
BUILDER = DUAL / "builder5"
PACKAGES = DUAL / "deb1/packages.raw"
MIRROR = CHECKS / "mirror/full-a/mirror.tar"
LIBRARY_DEB = CHECKS / "builder6-inputs" / host_library.DEB
HOME = Path("/home/hexgenie")
QROOT = HOME / "hx-probe/root"
QEMU = QROOT / "usr/bin/qemu-system-x86_64"
IMAGE = QROOT / "usr/bin/qemu-img"
BASE = HOME / "hx-vm/dl/Fedora-Cloud-Base-Generic-44-1.7.x86_64.qcow2"
PREVIOUS = HOME / "hx-vm/build/build.qcow2"
VERIFIER = HERE.parent / "mirror_media.py"
GPGV = Path("/usr/bin/gpgv")
BASE_HASH = "28680fe5b371a5a82ebf43a31926e086a168e59949d03969c5093e7071f90b7f"
RAW_HASH = "3fffe2261211d266888b284397f5012fc0453474a56504892325747860a92451"
PINS = {
    GUEST / "approval.md": "d0b54a7f0e02b528966589aeb57e0894e89ed3412fded00941d3d29e4477b07e",
    GUEST / "inputs.json": "7025644884c1ca9a0c360a84ad24ae4d90f231f2ddaeff2ec455c3af6ba89cfa",
    GUEST / "host.json": "c102512ceb3f110f0834d9805f8ee71b7c2425ab61be41ee764dbafdd9d7f924",
    GUEST / "debian/debian-2025.gpg": b6.B6_PINS["usr/share/keyrings/debian-archive-keyring.pgp"],
    GUEST / "debian/offline-plans.json": "f212a312dd38d5b6d0c2e4910940100e7239fa236148fe7fad99b5fa42b07e49",
    DUAL / "meta1/locks2.json": "08c0b66afaa539e0fc72cc9717a13117f700707eaee371b70b1c6538d72e7c59",
    DUAL / "configuration-gate.md": "f8d34e3e4a05a9e678ecd310bd698f7c39ec0c519339e46907cdba69f3f4918c",
    DUAL / "builder-review.md": "2279f2f2806a4e8e476cbef13b6310d50a2f81e1f7c74771bb5fdbf4e517b502",
    BUILDER / "checked-seed.json": SEED, BUILDER / "verified.json": ORACLE,
    BUILDER / "host-observed.json": OBSERVED,
    FROZEN / "os-image/tests/guest_probe.py": "18e14419d11da49757796f57ce1fe543c7e9b3c33e1c1409b117ba6e48e59580",
    GPGV: "f14d026b9eae172c432e015bce227483293b4966f2f3fdcfa582f71d3dbb2ae8",
    VERIFIER: "6d7368ffd71eb09c1d41ec2cdc695d8cc55d0456551fcfed034a29b89beb7bec",
}
EXPIRES = datetime.datetime(2026, 12, 22, 14, 12, 13, tzinfo=datetime.timezone.utc)
LIMIT = 250
SAFE_ENV = dict(HOME="/nonexistent", PATH="/usr/bin:/bin", LANG="C", LC_ALL="C")


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def guard(trial=None):
    locations = [FROZEN, FROZEN / "ledger/overseer", GUEST, DUAL, BUILDER,
                 SOURCE, SOURCE / "ledger/overseer", HERE, CHECKS, MIRROR.parent, MIRROR.parent.parent,
                 LIBRARY_DEB.parent]
    if trial:
        locations.append(trial)
    need(all(p.resolve() == p and not os.path.lexists(p / "STOP") for p in locations), "STOP or redirection")
    need(now() < EXPIRES, "expired signed inputs")


def launch_context():
    need(sys.platform == "linux" and "microsoft" in platform.release().lower()
         and os.getuid() == os.geteuid() == 1000 and Path.home() == HOME == HOME.resolve()
         and Path.cwd() == SOURCE and HERE == SOURCE / "os-image/tests/builder6"
         and sys.executable == "/usr/bin/python3" and sys.flags.isolated and sys.flags.no_site
         and sys.dont_write_bytecode and not sys.flags.optimize, "wrong launcher")
    guard()


def review():
    sources = {}
    for path in (HERE / "run.py", HERE / "guest.py", HERE / "evidence.py", HERE / "host_library.py", VERIFIER):
        need(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1, "code path")
        sources[path.name] = sha(path.read_bytes())
    return sha(canonical(sources)), sources


def stamp(file):
    need(file.resolve(strict=True) == file and file.is_file() and file.stat().st_nlink == 1, "disk " + file.name)
    st = file.stat()
    return dict(inode=st.st_ino, mtime_ns=st.st_mtime_ns, size=st.st_size)


def disks():
    pin(BASE, BASE_HASH)
    pin(PACKAGES, RAW_HASH, 62238720)
    pin(MIRROR, b6.B6_MEDIA, b6.B6_BYTES)
    return {p.name: stamp(p) for p in (BASE, PREVIOUS, PACKAGES, MIRROR)}


def resources(host):
    need(os.access("/dev/kvm", os.R_OK | os.W_OK) and shutil.disk_usage(CHECKS).free > 102000000000
         and host["reserved_conservative"] + 7000000000 + 3000000000 < 60000000000, "KVM or space")
    available = re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())
    need(available and int(available[1]) > 5000000, "memory")


def toolchain(host):
    refs = parse((GUEST / "inputs.json").read_bytes())
    for name, digest in refs["files"].items():
        file = QROOT / name
        need(file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(QROOT), "tool path")
        with file.open("rb") as f:
            need(hashlib.file_digest(f, "sha256").hexdigest() == digest, "tool hash")
    for name, target in refs["symlinks"].items():
        file = QROOT / name
        need(file.is_symlink() and os.readlink(file) == target, "tool link")
    present = {str(p.relative_to(QROOT)) for p in QROOT.rglob("*") if p.is_symlink() or not p.is_dir()}
    need(present == set(refs["files"]) | set(refs["symlinks"]), "tool inventory")
    update = None
    for library in host["libraries"].values():
        for name, digest in library.items():
            path = Path(name)
            if path == host_library.LIBRARY and digest == host_library.OLD and sha(path.read_bytes()) == host_library.NEW:
                if update is None:
                    update = host_library.verify(LIBRARY_DEB, GPGV, SAFE_ENV)
            else:
                pin(path, digest)
    return update


def preflight():
    launch_context()
    for path, digest in PINS.items():
        pin(path, digest)
    guard()
    host = parse((GUEST / "host.json").read_bytes())
    resources(host)
    update = toolchain(host)
    before = disks()
    need(before[PREVIOUS.name] == host["prior"], "old guest changed")
    guard()
    # The verifier uses short-lived files for gpgv and does not stage or update a mirror.
    command = [sys.executable, "-IB", "-S", str(VERIFIER), "verify", str(MIRROR),
               "--gpgv", str(GPGV), "--require-signature"]
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, env=SAFE_ENV,
                            timeout=100, check=True)
    signed = parse(result.stdout)
    need(signed == dict(errors=[], expected=391, files=391, signature="verified"), "signed media")
    guard()
    names = roster(MIRROR)
    review_id, sources = review()
    token = secrets.token_hex(16)
    seed = make_seed(BUILDER, token)
    guard()
    witness = dict(scope="offline trixie minbase resolver only", product_boot=False, challenge=token,
                   review=review_id, sources=sources, signed=signed, signed_command=command, library_update=update,
                   media_sha256=b6.B6_MEDIA, media_bytes=b6.B6_BYTES, deb_sha256=RAW_HASH,
                   base_sha256=BASE_HASH, input_sha256={str(p): h for p, h in PINS.items()},
                   guest_command=b6.B6_COMMAND, environment=b6.B6_ENV, seed_sha256=sha(canonical(seed)),
                   expected_names_sha256=b6.B6_NAMES, expected_count=len(names), checked=now().isoformat(),
                   expires=EXPIRES.isoformat(), before=before)
    return witness, seed, names, host


def argv(scratch):
    args = [str(QEMU), "-no-user-config", "-nodefaults", "-no-reboot", "-machine",
            "pc,accel=kvm,usb=off", "-cpu", "host", "-smp", "2", "-m", "2048",
            "-display", "none", "-monitor", "none", "-qmp", "stdio", "-nic", "none",
            "-serial", "file:" + str(scratch / "console"), "-sandbox",
            "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny"]
    for name in ("usr/share/qemu", "usr/share/seabios", "usr/lib/ipxe/qemu"):
        args.extend(["-L", str(QROOT / name)])
    args += ["-drive", f"file={scratch / 'overlay.qcow2'},format=qcow2,if=virtio,cache=writeback"]
    for raw in (scratch / "cidata.raw", PACKAGES, MIRROR):
        args += ["-drive", f"file={raw},format=raw,if=virtio,readonly=on"]
    return args


def prepare(scratch, seed, env):
    def image(*args):
        guard(scratch.parent)
        return subprocess.run([IMAGE, *args], cwd=scratch, env=env, check=True,
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=25).stdout
    src = scratch / "src"
    src.mkdir(mode=0o700)
    for name, data in seed.items():
        with (src / name).open("xb") as f:
            f.write(data.encode("ascii"))
    cd = scratch / "cidata.raw"
    options = dict(driver="vvfat", dir=str(src), label="CIDATA", floppy=True, rw=False)
    options["fat-type"] = 12
    image("convert", "-O", "raw", "json:" + json.dumps(options), cd)
    need(stamp(cd)["size"] == 1474560, "NoCloud size")
    content = cd.read_bytes()
    need(content[43:54] == b"CIDATA     " and all(v.encode("ascii") in content for v in seed.values()),
         "NoCloud readback")
    overlay = scratch / "overlay.qcow2"
    image("create", "-q", "-f", "qcow2", "-F", "qcow2", "-b", BASE, overlay)
    info = parse(image("info", "--output=json", "-f", "qcow2", overlay))
    need(stamp(overlay)["size"] < 6000000000 and info["virtual-size"] == 5368709120
         and info["format"] == "qcow2" and info["backing-filename"] == str(BASE)
         and info["backing-filename-format"] == "qcow2", "overlay properties")
    return sha(content)


def restrictions():
    import resource
    resource.setrlimit(resource.RLIMIT_FSIZE, (6100000000, 6100000000))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.nice(8)


def qmp(raw, scratch):
    messages = [parse(line) for line in raw.splitlines() if line.strip()]
    need(all("error" not in m for m in messages), "QMP error")
    replies = [m for m in messages if "return" in m]
    need(len(replies) == 4, "QMP replies")
    status = {m["id"]: m["return"] for m in replies}
    need(canonical(status["query-kvm"]) == canonical(dict(enabled=True, present=True))
         and status["query-status"]["running"] is True, "no active KVM guest")
    shutdown = [m.get("data") for m in messages if m.get("event") == "SHUTDOWN"]
    need(canonical(shutdown) == canonical([dict(guest=True, reason="guest-shutdown")]), "shutdown")
    drives = [(d["inserted"]["file"], d["inserted"]["ro"], d["inserted"]["drv"])
              for d in status["query-block"]]
    expected = [(str(scratch / "overlay.qcow2"), False, "qcow2")]
    expected.extend((str(p), True, "raw") for p in (scratch / "cidata.raw", PACKAGES, MIRROR))
    need(canonical(sorted(drives)) == canonical(sorted(expected)), "drive layout")
    return dict(kvm=True, drives=drives, shutdown=shutdown, events=[m["event"] for m in messages if "event" in m])


def monitor(scratch, env, witness):
    import selectors
    console, overlay = scratch / "console", scratch / "overlay.qcow2"
    guard(scratch.parent)
    started = time.monotonic()
    witness.update(started=now().isoformat(), argv=argv(scratch))
    out, err = bytearray(), bytearray()
    with subprocess.Popen(witness["argv"], env=env, cwd=scratch, preexec_fn=restrictions,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          close_fds=True) as vm, selectors.DefaultSelector() as selector:
        try:
            selector.register(vm.stdout, selectors.EVENT_READ, out)
            selector.register(vm.stderr, selectors.EVENT_READ, err)
            for op in ("qmp_capabilities", "query-kvm", "query-status", "query-block"):
                vm.stdin.write(canonical(dict(execute=op, id=op)) + b"\n")
            vm.stdin.flush()
            while vm.poll() is None or selector.get_map():
                guard(scratch.parent)
                need(time.monotonic() - started < LIMIT and stamp(overlay)["size"] <= 6000000000
                     and (not console.exists() or stamp(console)["size"] <= 4194304), "guest limits")
                for key, _ in selector.select(timeout=0.35):
                    chunk = os.read(key.fd, 8192)
                    if chunk:
                        key.data.extend(chunk)
                        need(len(key.data) <= 1048576, "QEMU output limit")
                    else:
                        selector.unregister(key.fd)
        finally:
            if vm.poll() is None:
                vm.terminate()
                try:
                    vm.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    vm.kill()
                    vm.wait(timeout=6)
            witness.update(exit=vm.returncode, elapsed_seconds=round(time.monotonic() - started, 3),
                           stderr_sha256=sha(err), qmp_sha256=sha(out))
    need(vm.returncode == 0 and stamp(console)["size"] <= 4194304, "guest exit")
    witness.update(qmp=qmp(bytes(out), scratch), overlay_bytes=stamp(overlay)["size"])
    with overlay.open("rb") as src:
        witness["discarded_overlay_sha256"] = hashlib.file_digest(src, "sha256").hexdigest()
    raw = console.read_bytes()
    stages = re.findall(rb"(?m)^HX_B6_STAGE:(layout|tools|media|resolver|results|complete)\r?$", raw)
    witness.update(console_sha256=sha(raw), console_bytes=len(raw), stages=[s.decode() for s in stages[:6]],
                   diagnostics={s: raw.lower().count(s.encode()) for s in
                                ("failed to start", "preset", "sshd", "traceback", "kernel panic", "error:",
                                 "hive_w14_", "hx_env:", "hx_deb:", "hx_lb:", "hx_b6:")})
    need(stages == [b"layout", b"tools", b"media", b"resolver", b"results", b"complete"]
         and raw.count(b"HX_B6_STAGE:") == 6, "incomplete guest stages")
    return raw


def clean(scratch, parent):
    """Never recurse. Only remove this invocation's known, unlinked scratch files."""
    need(scratch == parent / "tmp" and scratch.resolve(strict=True) == scratch, "scratch path")
    for name in ("src/meta-data", "src/user-data", "console", "cidata.raw", "overlay.qcow2"):
        path = scratch / name
        if os.path.lexists(path):
            stamp(path)
            path.unlink()
    src = scratch / "src"
    if os.path.lexists(src):
        need(src.is_dir() and src.resolve() == src, "seed directory")
        src.rmdir()
    scratch.rmdir()
    need(not os.path.lexists(scratch), "scratch residue")


def run_reviewed(authorization):
    need(re.fullmatch("[a-f0-9]{64}", authorization) and authorization == review()[0], "review mismatch")
    witness, seed, names, host = preflight()
    need(authorization == witness["review"], "review changed")
    lock = CHECKS / "builder6-running"
    guard()
    lock.mkdir(mode=0o700)
    try:
        execute(witness, seed, host, names, authorization)
    finally:
        need(lock.resolve(strict=True) == lock, "run lock")
        lock.rmdir()


def execute(witness, seed, host, names, authorization):
    trial = CHECKS / ("builder6-" + witness["challenge"])
    guard()
    trial.mkdir(mode=0o700)
    need(trial.resolve() == trial and trial.parent == CHECKS, "trial directory")
    print("Evidence directory", trial, flush=True)
    scratch = trial / "tmp"
    scratch.mkdir(mode=0o700)
    witness.update(status="failed", cleaned=False)
    try:
        try:
            env = dict(SAFE_ENV, TMPDIR=str(scratch), HOME=str(scratch), XDG_CACHE_HOME=str(scratch),
                       LD_LIBRARY_PATH=":".join(str(QROOT / x) for x in
                                                ("usr/lib/x86_64-linux-gnu", "lib/x86_64-linux-gnu")))
            witness["seed_medium_sha256"] = prepare(scratch, seed, env)
            resources(host)
            need(authorization == review()[0] and disks() == witness["before"]
                 and toolchain(host) == witness["library_update"], "late source change")
            raw = monitor(scratch, env, witness)
            guard(trial)
            witness["observations"] = verify_stream(raw, BUILDER, witness["challenge"], names)
        finally:
            clean(scratch, trial)
            witness["cleaned"] = True
        guard(trial)
        need(disks() == witness["before"] and authorization == review()[0]
             and toolchain(host) == witness["library_update"], "postflight change")
        witness.update(preserved=True, status="resolver-verified")
    except BaseException as exc:
        witness["failure"] = type(exc).__name__
        if isinstance(exc, ValueError) and re.fullmatch(r"[a-zA-Z0-9_ /.-]{1,80}", str(exc)):
            witness["reason"] = str(exc)
        raise
    finally:
        witness["ended"] = now().isoformat()
        need(trial.resolve(strict=True) == trial, "evidence path")
        with (trial / "evidence.json").open("xb") as f:
            f.write(canonical(witness) + b"\n")
    print(witness["status"], witness["challenge"])


def main():
    launch_context()
    def abort(*_):
        raise InterruptedError("termination requested")
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, abort)
    if sys.argv[1:] == ["--preflight"]:
        witness, *_ = preflight()
        print(json.dumps({k: witness[k] for k in ("checked", "expires", "review", "sources", "signed",
                        "library_update", "media_sha256", "expected_count", "expected_names_sha256")}, indent=2))
    elif len(sys.argv) == 3 and sys.argv[1] == "--run-reviewed":
        run_reviewed(sys.argv[2])
    else:
        sys.exit("use --preflight or --run-reviewed SHA256")


if __name__ == "__main__":
    main()
