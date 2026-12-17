"""Prepare or check the fixed six-file builder8 supplemental tar. Never install it."""
import ast
import io
import json
import os
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import contract as c
import guest_env as env

ROOT = Path("D:/hive-work/genesis-1217" if os.name == "nt" else "/mnt/d/hive-work/genesis-1217")
OUT = ROOT.parent / "genesis-checks-1217/linux-notes13"
PREFIX = "image/usr/lib/hexgenie-linux-notes13/"
TAR = OUT / "notes13.tar"
LOCK = HERE / "bridge.lock.json"
RUNTIME_SHA = "586c37d7e753d20b660f9dc5250c411e07100340472ccbe3a4a511f98cfa97e2"


def guard():
    c.need(HERE == ROOT / "os-image/tests/linux_notes13" and Path.cwd() == ROOT
           and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and not sys.flags.optimize,
           "builder-path")
    for folder in (HERE, ROOT, OUT, OUT.parent, ROOT / "ledger/overseer",
                   ROOT / "ledger/overseer/packets/W14-GUEST/a1", ROOT / "ledger/overseer/packets/W14-DUAL/a1"):
        c.need(folder.resolve() == folder and not os.path.lexists(folder / "STOP"), "STOP")


def plain(path, maximum, lf=False):
    c.need(path.is_file() and path.resolve(strict=True) == path and path.stat().st_nlink == 1
           and 0 < path.stat().st_size <= maximum, "source")
    data = path.read_bytes()
    c.need(0 < len(data) <= maximum, "size")
    return data.replace(b"\r\n", b"\n") if lf else data


def build():
    guard()
    runtime = json.loads(plain(HERE.parent / "runtime13/media.lock.json", 4096))
    c.need(runtime["media_sha256"] == RUNTIME_SHA and runtime["inventory_sha256"] == c.INVENTORY
           and runtime["payload_count"] == 89 and runtime["media_bytes"] == 42250240, "runtime-lock")
    c.need(tuple(sorted(set(env.SOURCES))) == env.SOURCES and len(env.SOURCES) == 6, "sources")
    stream, pins = io.BytesIO(), {}
    with tarfile.open(fileobj=stream, mode="w:", format=tarfile.USTAR_FORMAT) as tar:
        for name in env.SOURCES:
            c.need(Path(name).name == name and name.endswith(".py"), "source-name")
            data = plain(HERE / name, 32768, lf=True)
            ast.parse(data)
            pins[name] = c.sha(data)
            item = tarfile.TarInfo(PREFIX + name)
            item.mode, item.size = 0o444, len(data)
            tar.addfile(item, io.BytesIO(data))
    raw = stream.getvalue()
    code = c.sha(c.encode(pins))
    doc = dict(schema="notes13-media-v1", code=code, application=c.version(code), prefix=PREFIX,
               members=pins, media_sha256=c.sha(raw), media_bytes=len(raw), payload=c.PAYLOAD,
               inventory=c.INVENTORY, runtime_media_sha256=RUNTIME_SHA)
    return raw, doc


def check(data, document):
    c.need(len(data) == document["media_bytes"] <= 128 << 10 and c.sha(data) == document["media_sha256"],
           "bundle-digest")
    offset = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as reader:
        for member, name in zip(reader, env.SOURCES, strict=True):
            c.need(member.name == PREFIX + name and member.type == tarfile.REGTYPE and member.mode == 0o444
                   and member.uid == member.gid == member.mtime == 0 and member.offset == offset
                   and member.offset_data == offset + 512 and not member.pax_headers and not member.linkname
                   and 0 < member.size <= 32768, "bundle-entry")
            content = reader.extractfile(member).read(32769)
            c.need(len(content) == member.size and c.sha(content) == document["members"][name], "member-hash")
            offset += 512 + member.size + (-member.size % 512)
    c.need(1024 <= len(data) - offset < 11264 and data[offset:] == bytes(len(data) - offset), "bundle-padding")


def run(action):
    c.need(action in ("--build", "--verify"), "mode")
    raw, expected = build()
    c.need(c.encode(json.loads(plain(LOCK, 4096))) == c.encode(expected), "reviewed-lock")
    check(raw, expected)
    if action == "--build":
        OUT.mkdir(exist_ok=True)
        guard()
        c.need(not os.path.lexists(TAR), "create-only")
        with TAR.open("xb") as stream:
            c.need(stream.write(raw) == len(raw), "short-write")
            stream.flush()
            os.fsync(stream.fileno())
    guard()
    data = plain(TAR, 128 << 10)
    c.need(data == raw, "readback")
    check(data, expected)
    return expected


if __name__ == "__main__":
    c.need(len(sys.argv) == 2, "explicit-mode")
    print(json.dumps(run(sys.argv[1]), sort_keys=True, indent=2))
