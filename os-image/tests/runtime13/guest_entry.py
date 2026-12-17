"""Guest-only import checks. The media builder replaces one inventory digest."""
import hashlib
import os
from pathlib import Path
import stat
import sys

BASE = Path("/usr/lib/hexgenie-runtime13")
APP = Path("/usr/lib/hexgenie")
PIN = "@INVENTORY_SHA256@"


def need(ok):
    if not ok:
        raise RuntimeError("runtime profile rejected")


def directory(path):
    attrs = path.lstat()
    need(stat.S_ISDIR(attrs.st_mode) and attrs.st_uid == attrs.st_gid == 0 and not attrs.st_mode & 0o022
         and path.resolve(strict=True) == path and not os.access(path, os.W_OK))


def file_bytes(path, expected):
    attrs = path.lstat()
    need(attrs.st_uid == attrs.st_gid == 0 and attrs.st_mode == 0o100444 and attrs.st_nlink == 1
         and attrs.st_size <= 8 << 20 and path.resolve(strict=True) == path and not os.access(path, os.W_OK))
    data = path.read_bytes()
    need(len(data) == attrs.st_size and hashlib.sha256(data).hexdigest() == expected)
    return data


def tree(root, expected, extras=()):
    expected_dirs = {str(p) for f in expected for p in Path(f).parents if str(p) != "."}
    seen, visited = set(), set()

    def failed(_):
        raise RuntimeError("unreadable runtime tree")

    for folder, dirs, files in os.walk(root, onerror=failed, followlinks=False):
        directory(Path(folder))
        for name in dirs:
            p = Path(folder) / name
            rel = p.relative_to(root).as_posix()
            need(rel in expected_dirs and rel not in visited)
            directory(p)
            visited.add(rel)
        for name in files:
            p = Path(folder) / name
            rel = p.relative_to(root).as_posix()
            if rel in extras:
                continue
            need(rel in expected and rel not in seen)
            file_bytes(p, expected[rel])
            seen.add(rel)
    need(seen == expected.keys() and visited == expected_dirs)


def deny(event, args):
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.posix_spawn", "os.spawn", "os.system",
                         "os.remove", "os.mkdir", "os.rmdir", "os.symlink", "os.link", "os.rename",
                         "os.chmod", "os.chown", "os.truncate", "os.fork", "sqlite3.connect")):
        raise PermissionError("offline import check")
    if event == "open" and args[2] & (os.O_CREAT | os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_TRUNC):
        raise PermissionError("read-only import check")


def main():
    need(sys.platform == "linux" and os.uname().machine == "x86_64" and os.getuid() == os.geteuid() == 1000
         and sys.implementation.name == "cpython" and sys.version_info[:3] == (3, 13, 5)
         and getattr(sys, "_is_gil_enabled", lambda: False)() is True
         and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and not sys.flags.optimize
         and Path(sys.executable).resolve() == Path("/usr/bin/python3.13")
         and Path(__file__).resolve() == BASE / "probe.py" and Path.cwd() == Path("/")
         and len(sys.argv) == 2 and sys.argv[1] in ("hive", "dbos"))
    phase = sys.argv[1]
    directory(BASE)
    os.environ.clear()
    os.environ.update(PATH="/usr/bin", HOME="/nonexistent", TMPDIR="/nonexistent", DO_NOT_TRACK="1",
                      DBOS_DISABLE_TELEMETRY="true", OTEL_SDK_DISABLED="true", PSYCOPG_IMPL="binary",
                      HIVE_RESOURCE_FIXTURE="1")
    sys.path[:] = ["/usr/lib/python3.13", "/usr/lib/python3.13/lib-dynload"]
    sys.addaudithook(deny)
    import json
    from importlib import metadata, import_module

    doc = json.loads(file_bytes(BASE / "inventory.json", PIN))
    need(doc["schema"] == "runtime13-v1")
    tree(BASE, doc["files"], ("inventory.json", "probe.py"))
    tree(APP, doc["app"])
    for name, sha in doc["desktop"].items():
        file_bytes(Path("/") / name, sha)
    current = BASE / phase / "site"
    sys.path.insert(0, str(current))
    if phase == "hive":
        sys.path[:0] = [str(APP / "src"), str(APP)]
    profile = doc["profiles"][phase]
    for dist, version in profile["versions"].items():
        need(metadata.version(dist) == version)
    for mod in profile["imports"]:
        loaded = import_module(mod)
        need(Path(loaded.__file__).resolve().is_relative_to(current))
    import yaml
    need(yaml.__version__ == ("6.0.3" if phase == "hive" else "6.0.4") and yaml.__with_libyaml__ is True)
    if phase == "hive":
        from scaffold.durable.linux_journey import connect
        need(callable(connect) and "dbos" not in sys.modules and "psutil" not in sys.modules)
    else:
        from dbos import DBOS, SetWorkflowID
        from dbos._serialization import DBOSPortableJSON
        import psycopg
        need(DBOS is not None and SetWorkflowID is not None and DBOSPortableJSON is not None
             and psycopg.pq.__impl__ == "binary" and "hive" not in sys.modules and "scaffold" not in sys.modules)
    for mod in tuple(sys.modules.values()):
        origin = getattr(mod, "__file__", None)
        if not origin or origin.startswith("<"):
            continue
        resolved = Path(origin).resolve()
        need(resolved.is_relative_to(Path("/usr/lib/python3.13")) or resolved == BASE / "probe.py"
             or resolved.is_relative_to(current) or phase == "hive" and resolved.is_relative_to(APP))
    print(json.dumps(dict(profile=phase, yaml=yaml.__version__, inventory=PIN, imports="PASS",
                          workflow="NOT_RUN"), sort_keys=True))


if __name__ == "__main__":
    main()
