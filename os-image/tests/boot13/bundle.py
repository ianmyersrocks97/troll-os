"""Assemble only the reviewed test overlay. No guest program is run or imported."""
import ast
import io
import json
import os
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import frames as f

ROOT = Path("D:/hive-work/genesis-1217" if os.name == "nt" else "/mnt/d/hive-work/genesis-1217")
SCRATCH = ROOT.parent / "genesis-checks-1217/boot13"
TARGET = SCRATCH / "boot13-fix3.tar"  # create-only; boot13.tar and boot13-fix2.tar are spent overlays
LOCK = HERE / "boot.lock.json"
APPROVAL = ROOT / "ledger/overseer/packets/W14-GUEST/a1/approval.md"
EMITTER = "usr/libexec/hexgenie-product-probe/"
CONTROLS = "usr/lib/hexgenie-boot13/"
SERVICES = "etc/systemd/system/"


def data(path, limit, digest=None, lf=True):
    f.need(path.is_file() and path.resolve(strict=True) == path and path.stat().st_nlink == 1
           and 0 < path.stat().st_size <= limit, "input-path")
    raw = path.read_bytes()
    if lf:
        raw = raw.replace(b"\r\n", b"\n")
    f.need(0 < len(raw) <= limit and (digest is None or f.sha(raw) == digest), "input-hash")
    return raw


def guard():
    f.need(HERE == ROOT / "os-image/tests/boot13" and Path.cwd() == ROOT and sys.flags.isolated
           and sys.flags.no_site and sys.dont_write_bytecode and not sys.flags.optimize, "builder")
    for folder in (ROOT, HERE, ROOT / "ledger/overseer", APPROVAL.parent,
                   ROOT / "ledger/overseer/packets/W14-DUAL/a1", SCRATCH, SCRATCH.parent):
        f.need(folder.resolve() == folder and not os.path.lexists(folder / "STOP"), "STOP")
    data(APPROVAL, 65536, "d0b54a7f0e02b528966589aeb57e0894e89ed3412fded00941d3d29e4477b07e")


def measurement():
    plan = json.loads(data(HERE.parent / "builder8/package-plan.json", 262144, f.PLAN))
    f.need(len(plan["target"]) == 111 and plan["target_sha256"] == f.TARGET and plan["kernel"] == f.KERNEL
           and len(plan["payload"]) == 29 and plan["arch"] == "amd64", "package-plan")
    packages = {row["name"]: [row["version"], row["arch"]] for row in plan["target"]}
    paths = {k: {a: b for a, b in v.items() if a != "package"} for k, v in plan["payload"].items()}
    raw = f.wire(dict(packages=packages, paths=paths)) + b"\n"
    f.need(len(packages) == 111 and f.sha(raw) == f.MEASURE and f.sha(f.wire(paths)) == f.RUNTIME_PATHS,
           "package-evidence")
    return raw


def product_files():
    # Match guest_emit_bundle.bundle without running the guest or its SQL fixture.
    source = data(HERE.parent / "guest_emit.py", 65536,
                  "ed60dc62b1c5980ae70f1fba951f6dd6b75d4445be4c8f6a58bfd0ba49e68d4f")
    controller = data(HERE.parent / "test_comparison_fixture.py", 131072,
                      "a487ec8a902377fc807823690fcd1230b974f2c81065097a79d831bd89534ef2")
    cases, = (ast.literal_eval(n.value) for n in ast.parse(controller).body if isinstance(n, ast.Assign)
              and len(n.targets) == 1 and getattr(n.targets[0], "id", None) == "CASES")
    fixture = {
        "comparison_fixture.py": data(ROOT / "os-image/scripts/comparison_fixture.py", 32768),
        "cases.json": f.wire(cases),
        "sqlcheck.py": data(ROOT / "evals/hive_sql/sqlcheck.py", 32768),
        "shop.sqlite": data(ROOT / "evals/hive_sql/data/shop.sqlite", 32768, lf=False),
    }
    f.need(f.sha(f.wire({k: f.sha(v) for k, v in fixture.items()})) == f.SQL_FILES, "fixture-files")
    f.need(f.sha(archive(fixture)) == f.FIXTURE, "fixture-archive")
    return {EMITTER + "guest_emit.py": source, EMITTER + "image-id": (f.IMAGE + "\n").encode("ascii"),
            **{EMITTER + "fixture/" + name: raw for name, raw in fixture.items()}}


def archive(payload):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:", format=tarfile.USTAR_FORMAT) as tar:
        for name, raw in payload.items():
            info = tarfile.TarInfo(name)
            info.mode, info.size = 0o444, len(raw)
            tar.addfile(info, io.BytesIO(raw))
    return stream.getvalue()


def build():
    guard()
    entries = product_files()
    entries[CONTROLS + "measure.json"] = measurement()
    for src in ("accept.py", "frames.py", "stamp.py"):
        body = data(HERE / src, 65536)
        ast.parse(body)
        entries[CONTROLS + src] = body
    for name in ("hexgenie-check.service", "hexgenie-emitter.service"):
        entries[SERVICES + name] = data(HERE / name, 4096)
    f.need(tuple(sorted(entries)) == f.FILES and len(entries) == 12, "overlay-files")
    raw = archive({"image/" + name: entries[name] for name in f.FILES})
    pins = {k: f.sha(v) for k, v in entries.items()}
    expected = dict(schema="hexgenie-boot13-overlay-v1", image_id=f.IMAGE, prefix="image/", members=pins,
                    media_bytes=len(raw), media_sha256=f.sha(raw), overlay_sha256=f.sha(f.wire(pins)),
                    package_plan_sha256=f.PLAN, runtime_media_sha256=f.RUNTIME, notes_media_sha256=f.BRIDGE)
    return raw, expected


def check(raw, expected):
    f.need(0 < len(raw) == expected["media_bytes"] <= 196608 and f.sha(raw) == expected["media_sha256"],
           "archive")
    offset, pins = 0, {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as reader:
        for item, name in zip(reader, f.FILES, strict=True):
            f.need(item.type == tarfile.REGTYPE and item.mode == 0o444 and item.uid == item.gid == item.mtime == 0
                   and not item.pax_headers and not item.linkname and item.name == "image/" + name
                   and 0 < item.size <= 65536 and item.offset == offset and item.offset_data == offset + 512,
                   "entry")
            with reader.extractfile(item) as stream:
                payload = stream.read(65537)
            f.need(len(payload) == item.size and f.sha(payload) == expected["members"][name], "entry-content")
            pins[name] = f.sha(payload)
            offset += 512 + item.size + (-item.size % 512)
    f.need(1024 <= len(raw) - offset < 11264 and raw[offset:] == bytes(len(raw) - offset)
           and pins == expected["members"] and f.sha(f.wire(pins)) == expected["overlay_sha256"], "readback")


def run(action):
    f.need(action in ("--verify", "--build"), "mode")
    raw, expected = build()
    f.need(f.wire(json.loads(data(LOCK, 8192))) == f.wire(expected), "frozen-lock")
    check(raw, expected)
    if action == "--build":
        SCRATCH.mkdir(exist_ok=True)
        guard()
        f.need(not os.path.lexists(TARGET), "create-only")
        with TARGET.open("xb") as stream:
            f.need(stream.write(raw) == len(raw), "write")
            stream.flush()
            os.fsync(stream.fileno())
    guard()
    stored = data(TARGET, 196608, lf=False)
    f.need(stored == raw, "different-output")
    check(stored, expected)
    return expected


if __name__ == "__main__":
    f.need(len(sys.argv) == 2, "explicit-mode")
    print(json.dumps(run(sys.argv[1]), sort_keys=True, indent=2))
