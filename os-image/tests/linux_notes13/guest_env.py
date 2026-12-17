"""Guest-only boot checks for builder8. The controller authenticates this code first."""
import ctypes
import json
import os
from pathlib import Path
import re
import signal
import stat
import sys

import contract as c

PYTHON = "/usr/bin/python3"
SOURCES = ("contract.py", "guest_env.py", "guest_test.py", "hive_phase.py", "recovery.py", "workflow.py")
VARS = dict(PATH="/usr/bin", HOME="/nonexistent", TMPDIR="/nonexistent", LANG="C.UTF-8",
            DO_NOT_TRACK="1", DBOS_DISABLE_TELEMETRY="true", OTEL_SDK_DISABLED="true", PSYCOPG_IMPL="binary")


def bootstrap(script, child):
    c.need(sys.platform == "linux" and os.uname().machine == "x86_64" and sys.implementation.name == "cpython"
           and sys.version_info[:3] == (3, 13, 5) and sys._is_gil_enabled()
           and os.getuid() == os.geteuid() == os.getgid() == os.getegid() == 65534
           and set(os.getgroups()) <= {65534} and sys.flags.isolated and sys.flags.no_site
           and sys.dont_write_bytecode and not sys.flags.optimize and sys.executable == PYTHON
           and Path(PYTHON).resolve(strict=True) == Path("/usr/bin/python3.13")
           and sys.argv == [str(c.BRIDGE / script)] and Path(__file__).resolve().parent == c.BRIDGE,
           "guest-only")
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(VARS)
    sys.path[:] = [str(c.BRIDGE), "/usr/lib/python3.13", "/usr/lib/python3.13/lib-dynload"]
    linux = ctypes.CDLL(None, use_errno=True)
    if child:
        parent = os.getppid()
        c.need(parent > 1 and linux.prctl(1, signal.SIGKILL, 0, 0, 0) == 0 and os.getppid() == parent, "parent")
    c.need(linux.prctl(38, 1, 0, 0, 0) == 0, "no-new-privileges")
    signal.alarm(90 if child else 570)
    if child:
        home = Path.cwd()
        c.need(home.name == "work" and home.parent.parent == Path("/tmp")
               and re.fullmatch(r"hx-notes13-[a-f0-9]{16}", home.parent.name), "state-root")
        private(home.parent)
        private(home)
        c.stop(home)
    else:
        c.need(Path.cwd() == Path("/"), "cwd")
    frozen_dir(c.BRIDGE)
    c.need(sorted(p.name for p in c.BRIDGE.iterdir()) == list(SOURCES), "bridge-layout")
    return c.sha(c.encode({name: c.sha(frozen(c.BRIDGE / name)) for name in SOURCES}))


def spawn(name, home):
    import subprocess
    c.need(name in ("hive_phase.py", "workflow.py") and home.parent.parent == Path("/tmp")
           and home.name == "work" and re.fullmatch("hx-notes13-[a-f0-9]{16}", home.parent.name), "child-path")
    private(home.parent)
    private(home)
    c.stop(home)
    frozen(c.BRIDGE / name)
    return subprocess.Popen([PYTHON, "-IB", "-S", str(c.BRIDGE / name)], cwd=home, env=VARS,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            close_fds=True, shell=False)


def finish(child):
    if child is None:
        return
    if child.poll() is None:
        child.kill()
    child.wait(timeout=4)
    child.stdin.close()
    child.stdout.close()


def frozen_dir(path):
    attr = path.lstat()
    c.need(stat.S_ISDIR(attr.st_mode) and attr.st_uid == attr.st_gid == 0 and not attr.st_mode & 0o022
           and path.resolve(strict=True) == path and not os.access(path, os.W_OK), "mutable-directory")


def frozen(path, digest=None):
    attr = path.lstat()
    c.need(attr.st_mode == 0o100444 and attr.st_uid == attr.st_gid == 0 and attr.st_nlink == 1
           and attr.st_size <= 8 << 20 and path.resolve(strict=True) == path and not os.access(path, os.W_OK),
           "mutable-source")
    raw = path.read_bytes()
    c.need(len(raw) == attr.st_size and (digest is None or c.sha(raw) == digest), "source-digest")
    return raw


def unique_tree(root, pins):
    seen = set()
    allowed_dirs = {parent for name in pins for parent in Path(name).parents}

    def fail(_):
        raise ValueError("unreadable-directory")

    for current, dirs, files in os.walk(root, onerror=fail, followlinks=False):
        here = Path(current)
        frozen_dir(here)
        for name in dirs:
            sub = here / name
            c.need(sub.relative_to(root) in allowed_dirs, "unexpected-directory")
            frozen_dir(sub)
        for name in files:
            sub = here / name
            key = sub.relative_to(root).as_posix()
            c.need(key in pins and key not in seen, "unexpected-file")
            frozen(sub, pins[key])
            seen.add(key)
    c.need(seen == pins.keys(), "missing-file")


def material():
    for base in (Path("/usr"), Path("/usr/lib"), c.PRODUCT, c.RUNTIME):
        frozen_dir(base)
    inventory = json.loads(frozen(c.RUNTIME / "inventory.json", c.INVENTORY))
    c.need(inventory["schema"] == "runtime13-v1" and len(inventory["files"]) == 667
           and len(inventory["app"]) == 87 and len(inventory["desktop"]) == 2
           and inventory["app"]["os-image/hive/payload.json"] == c.PAYLOAD, "payload-layout")
    unique_tree(c.PRODUCT, inventory["app"])
    unique_tree(c.RUNTIME, {**inventory["files"], "inventory.json": c.INVENTORY,
                            "probe.py": "8e70b99ae4e0778dc969dd117962af3e1fd777dfcd14659ea4ea88adecffcf6d"})
    for name, pin in inventory["desktop"].items():
        frozen(Path("/") / name, pin)
    for name, pin in c.NOTES.items():
        c.need(inventory["app"][name] == pin, "fixture")
    return inventory


def activate(profile, inventory):
    c.need(profile in ("hive", "dbos"), "profile")
    from importlib import metadata, import_module
    current = c.RUNTIME / profile / "site"
    sys.path.insert(0, str(current))
    spec = inventory["profiles"][profile]
    for name, version in spec["versions"].items():
        c.need(metadata.version(name) == version, "distribution")
    for name in spec["imports"]:
        loaded = import_module(name)
        c.need(Path(loaded.__file__).resolve().is_relative_to(current), "import-origin")
    import yaml
    c.need(yaml.__version__ == ("6.0.3" if profile == "hive" else "6.0.4")
           and yaml.__with_libyaml__ is True, "yaml")
    if profile == "dbos":
        import psycopg
        c.need(psycopg.pq.__impl__ == "binary" and "hive" not in sys.modules, "psycopg")
    else:
        c.need("dbos" not in sys.modules, "profiles")
        sys.path[:0] = [str(c.PRODUCT / "src"), str(c.PRODUCT)]
    return yaml.__version__


def private(path):
    attr = path.lstat()
    c.need(attr.st_mode == 0o040700 and attr.st_uid == attr.st_gid == 65534
           and path.resolve(strict=True) == path, "state-directory")
    return attr


def state_seal(home):
    """Recompute every private byte between process restarts, including WAL and sidecars."""
    c.stop(home)
    root = private(home)
    import hashlib
    digest = hashlib.sha256()
    total, count = 0, 0

    def fail(_):
        raise ValueError("unreadable-state")

    for folder, dirs, files in os.walk(home, onerror=fail, followlinks=False):
        dirs.sort()
        for name in sorted(dirs + files):
            path = Path(folder) / name
            attr = path.lstat()
            count += 1
            c.need(count <= 4096 and path.resolve(strict=True) == path and attr.st_dev == root.st_dev
                   and attr.st_uid == attr.st_gid == 65534 and not attr.st_mode & 0o077, "state-entry")
            key = path.relative_to(home).as_posix()
            descriptor = dict(path=key, dev=attr.st_dev, ino=attr.st_ino, mode=attr.st_mode)
            if name in dirs:
                c.need(stat.S_ISDIR(attr.st_mode), "state-directory")
            else:
                total += attr.st_size
                c.need(stat.S_ISREG(attr.st_mode) and attr.st_nlink == 1 and attr.st_size <= 32 << 20
                       and total <= 96 << 20, "state-file")
                with path.open("rb") as f:
                    c.need(os.path.samestat(os.fstat(f.fileno()), attr), "state-inode")
                    descriptor["hash"] = hashlib.file_digest(f, "sha256").hexdigest()
                    c.need(f.tell() == attr.st_size and path.lstat().st_mtime_ns == attr.st_mtime_ns, "state-race")
            digest.update(c.encode(descriptor))
    return digest.hexdigest()


def confine(home, database=None):
    """Additional refusals. HIVE also installs its exact LexRank/W04 ticket guard."""
    def audit(event, args):
        if event == "socket.__new__":
            # DBOS needs the event loop's anonymous Unix socketpair. No network or bind.
            if args[1] != 1:
                raise PermissionError("address-family")
        if event.startswith(("socket.bind", "socket.connect", "socket.sendto", "socket.sendmsg",
                             "socket.getaddr", "socket.gethost", "socket.getnameinfo", "os.system",
                             "os.exec", "os.posix_spawn", "os.spawn", "os.symlink", "os.fork",
                             "pickle.find_class", "sqlite3.load_extension")):
            raise PermissionError("offline")
        if event == "subprocess.Popen":
            c.stop(home)
            if database is not None:
                # platform.architecture() handles an unavailable external file utility
                # by checking pointer width. Refuse execution with the native errno family.
                raise PermissionError("dbos-subprocess")
            args0 = ["/usr/bin/python3.13", "-I", str(c.PRODUCT / "src/hive/pantheon_operator_adapter.py")]
            end = ["pantheon.lexrank", str(c.PRODUCT / "src/hive/pantheon_operators.py")]
            c.need(args[0] == args0[0] and args[1] in [args0 + [verb] + end for verb in ("run", "verify")],
                   "operator-command")
        if database is None:
            return
        if event == "sqlite3.connect":
            c.need(str(args[0]) == str(database), "unexpected-database")
        if event in ("os.mkdir", "os.rmdir", "os.remove", "os.rename", "os.chmod", "os.link", "os.truncate"):
            raise PermissionError("dbos-mutation")
        if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC):
            if args[0] != os.devnull and type(args[0]) is not int:
                raise PermissionError("dbos-write")
    sys.addaudithook(audit)
