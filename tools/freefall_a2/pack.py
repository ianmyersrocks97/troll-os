"""Project exact source bytes and locked Linux wheels into a non-installed test payload."""
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import tarfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from acquire import REV, ROOT, PKG, check, compatible, git, pinned, sha


def safe(name):
    path = PurePosixPath(name)
    check(not path.is_absolute() and name == path.as_posix() and ".." not in path.parts and
          re.fullmatch(r"[A-Za-z0-9_./+-]+", name) and not name.endswith((".pth", ".pyc"))
          and not any(part.endswith(".data") for part in path.parts), "unsafe member " + name)


def payload():
    parts = {}

    def add(name, data):
        safe(name)
        check(name not in parts, "duplicate member")
        parts[name] = data

    pins = pinned()
    for row in json.loads((HERE / "wheels.json").read_bytes()):
        path = PKG / row["file"]
        check(path.parent == PKG and path.resolve() == path and compatible(path.name), "wheel path")
        data = path.read_bytes()
        check(sha(data) == row["sha256"] and row["sha256"] in pins.pop(row["pin"]), "bad wheel")
        with ZipFile(io.BytesIO(data)) as wheel:
            for item in wheel.infolist():
                if item.is_dir():
                    continue
                check(stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG)
                      and item.file_size < 64 << 20, "nonregular wheel member")
                add("lib/" + item.filename, wheel.read(item))
    check(not pins, "missing wheel")
    tree = git("ls-tree", "-r", REV, "--", "src/freefall", "LICENSE", "tests/test_commands.py",
               "tests/test_mcp_decide_label.py").decode().splitlines()
    check(len(tree) == 93, "source tree")
    for entry in tree:
        meta, name = entry.split("\t")
        check(meta.startswith("100644 blob "), "source mode")
        data = git("show", REV + ":" + name)
        if name.startswith("src/"):
            add("lib/" + name[4:], data)
        else:
            add(name.split("/")[-1], data)
    for script in ["child.py", "probe.py"]:
        add(script, (HERE / script).read_bytes().replace(b"\r\n", b"\n"))
    add("hive_discovery.py", (ROOT / "scaffold/durable/freefall.py").read_bytes().replace(b"\r\n", b"\n"))
    return parts


if __name__ == "__main__":
    check(sys.flags.isolated and sys.dont_write_bytecode, "use -IB")
    parts = payload()
    output = ROOT / "artifacts/freefall-guest.tar"
    with tarfile.open(output, "x", format=tarfile.USTAR_FORMAT) as tar:
        for name, data in sorted(parts.items()):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o644
            tar.addfile(info, io.BytesIO(data))
    print(json.dumps(dict(source=REV, files=len(parts), bytes=output.stat().st_size,
                          sha256=sha(output.read_bytes()))))
