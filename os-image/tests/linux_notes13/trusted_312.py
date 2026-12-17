"""Optional existing S0-06 WSL runtime check. No HIVE, guest, package installation or downloads."""
import ctypes
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import signal
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import contract as c
import guest_env as env
import recovery
import workflow

ROOT = Path("/mnt/d/hive-work/genesis-1217")
OUT = ROOT.parent / "genesis-checks-1217/linux-notes13"
BASE = Path("/home/hexgenie/s0-06")
SITE = BASE / "venv-r2/lib/python3.12/site-packages"
LOCK = "ee13041e3fe3907ba983ea052275b3200dfdb00166cfabc105d185b272f20ef1"
PLAN = "00e2e384861cd7ec91085d605a7b3712eac2af90172396170c432c9f347e570d"
TREE = "1248735dc3a0238b3ea1704328aab917d15f6565b46196afe695bb55028f87f1"


def guard():
    c.need(sys.platform == "linux" and os.uname().machine == "x86_64" and sys.version_info[:3] == (3, 12, 3)
           and os.getuid() == os.geteuid() == 1000 and Path.home() == BASE.parent
           and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and not sys.flags.optimize
           and sys.pycache_prefix == str(OUT / "absent") and not os.path.lexists(OUT / "absent")
           and Path.cwd() == ROOT and HERE == ROOT / "os-image/tests/linux_notes13", "runtime")
    for folder in (ROOT, HERE, ROOT / "ledger/overseer", OUT, OUT.parent, SITE, BASE):
        c.need(folder.resolve() == folder and not os.path.lexists(folder / "STOP"), "STOP")


def read(path, maximum, pin=None):
    info = path.lstat()
    c.need(path.resolve(strict=True) == path and path.is_file() and info.st_nlink == 1
           and info.st_size <= maximum and not info.st_mode & 0o022, "untrusted-source")
    data = path.read_bytes()
    c.need(len(data) == info.st_size and (pin is None or c.sha(data) == pin), "bytes")
    return data


def trusted_site():
    guard()
    lock = (ROOT / "requirements.lock").read_bytes().replace(b"\r\n", b"\n")
    c.need(c.sha(lock) == LOCK, "requirements")
    manifest = json.loads(read(BASE / "venv-r2/hexgenie-install-manifest.json", 8192, PLAN))
    c.need(manifest["plan_lock_sha256"] == LOCK and len(manifest["wheels"]) == 11, "venv-plan")
    expected = {}
    for item in manifest["wheels"]:
        guard()
        filename = item["file"]
        c.need(Path(filename).name == filename and filename.endswith(".whl")
               and b"sha256:" + item["sha256"].encode() in lock, "wheel-pin")
        raw = read(BASE / "wheels" / filename, 8 << 20, item["sha256"])
        with zipfile.ZipFile(io.BytesIO(raw)) as whl:
            for entry in whl.infolist():
                if not entry.is_dir():
                    c.need(entry.filename not in expected, "duplicate")
                    expected[entry.filename] = c.sha(whl.read(entry))
    actual = {}
    for file in SITE.rglob("*"):
        c.need(not file.is_symlink(), "linked-site")
        if "__pycache__" not in file.parts and not file.is_dir():
            actual[str(file.relative_to(SITE))] = c.sha(read(file, 16 << 20))
    c.need(len(actual) == 648 and actual == expected
           and c.sha(json.dumps(actual, sort_keys=True, separators=(",", ":")).encode()) == TREE, "site")
    guard()
    return len(actual)


def offline():
    # Confines this one short-lived child only. asyncio uses an anonymous local socketpair.
    lib = ctypes.CDLL("/usr/lib/x86_64-linux-gnu/libseccomp.so.2", use_errno=True)
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    lib.seccomp_release.restype = None
    context = lib.seccomp_init(0x7fff0000)
    c.need(context, "filter")
    try:
        for name in (b"socket", b"connect", b"bind", b"listen", b"accept", b"accept4",
                     b"execve", b"execveat", b"io_uring_setup", b"ptrace", b"mount", b"unshare"):
            num = lib.seccomp_syscall_resolve_name(name)
            c.need(num >= 0 and lib.seccomp_rule_add(context, 0x50000 | errno.EPERM, num, 0) == 0, "rule")
        c.need(lib.seccomp_load(context) == 0, "load-filter")
    finally:
        lib.seccomp_release(context)


def child(home, path, header, fixture, fresh, identity, fd):
    signal.alarm(50)
    os.chdir(home)
    os.environ.clear()
    os.environ.update(env.VARS)
    offline()
    status = Path("/proc/self/status").read_text(encoding="ascii").splitlines()
    c.need("Seccomp:\t2" in status and "NoNewPrivs:\t1" in status, "kernel-isolation")
    env.confine(home, path)
    sys.path[:] = [str(HERE), "/usr/lib/python3.12", "/usr/lib/python3.12/lib-dynload", str(SITE)]
    from importlib import metadata, import_module
    for name in ("click", "croniter", "dateutil", "dbos", "greenlet", "psycopg", "psycopg_binary",
                 "six", "sqlalchemy", "typing_extensions", "yaml"):
        c.need(Path(import_module(name).__file__).resolve().is_relative_to(SITE), "trusted-module")
    from dbos import DBOS, SetWorkflowID
    from dbos._serialization import DBOSPortableJSON
    import psycopg
    import yaml
    c.need(metadata.version("dbos") == "3.7.0" and "hive" not in sys.modules
           and yaml.__version__ == "6.0.4" and yaml.__with_libyaml__ is True
           and psycopg.pq.__impl__ == "binary", "existing-dbOS")
    expected = list(c.OPS if fresh else c.OPS[3:])

    def callback(name, pin=None):
        c.need(expected and expected.pop(0) == name and (pin == fixture[2] if name == "deliver" else pin is None),
               "out-of-order")
        os.write(fd, bytes([c.OPS.index(name)]))
        if fresh and name == "deliver":
            os._exit(75)
        return fixture[c.OPS.index(name)]

    packet = dict(phase="interrupt" if fresh else "recover", identity=identity,
                  prior=[] if fresh else fixture, submission=header)
    result = workflow.execute(DBOS, SetWorkflowID, DBOSPortableJSON, path, packet, header, callback)
    c.need(not fresh and not expected and result == fixture[3], "synthetic-replay")


def run():
    guard()
    c.need(sys.argv[1:] == ["--synthetic-recovery"], "explicit-check")
    count = trusted_site()
    os.umask(0o077)
    OUT.mkdir(exist_ok=True)
    home = OUT / ("trial-" + secrets.token_hex(8))
    home.mkdir(mode=0o700)
    jid = "wo-" + "7" * 16
    job = home / jid
    job.mkdir(mode=0o700)
    path = job / "dbos.sqlite"
    path.touch(exist_ok=False)
    stat = path.lstat()
    identity = [stat.st_dev, stat.st_ino]
    header = dict(job=jid, intent=c.sha(b"no sources"), version=c.sha(b"synthetic-312"))
    fixture = [c.sha(name.encode()) for name in c.OPS]
    checked, digest = [], None
    for fresh in (True, False):
        guard()
        c.headroom(home)
        if not fresh:
            c.need(c.sha(path.read_bytes()) == digest, "changed-db")
            recovery.verify(path, header, fixture, False)
        rd, wr = os.pipe()
        child_pid = os.fork()
        if child_pid == 0:
            os.close(rd)
            try:
                child(home, path, header, fixture, fresh, identity, wr)
            except BaseException as exc:
                import traceback
                traceback.print_exc(limit=8)
                os._exit(1)
            os._exit(0)
        os.close(wr)
        _, status = os.waitpid(child_pid, 0)
        trace = list(os.read(rd, 16))
        os.close(rd)
        c.need(os.waitstatus_to_exitcode(status) == (75 if fresh else 0)
               and trace == ([0, 1, 2, 3] if fresh else [3]), "worker")
        attempts = recovery.verify(path, header, fixture, not fresh)
        checked.append(dict(attempts=attempts, callbacks=[c.OPS[i] for i in trace],
                            durable_steps=3 if fresh else 4, status="PENDING" if fresh else "SUCCESS"))
        digest = c.sha(path.read_bytes())
    guard()
    print(json.dumps(dict(static_files=count, site_sha256=TREE, dbos="3.7.0", python="3.12.3",
                          package_source="pinned-s0-06", checks=checked, result="PASS", network="seccomp-denied",
                          fixture_sha256=fixture[3], hive="NOT_RUN", guest="NOT_RUN"), sort_keys=True))


if __name__ == "__main__":
    run()
