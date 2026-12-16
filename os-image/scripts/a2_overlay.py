"""Combine reviewed HIVE, transfer and T3 fragments in a new guest build directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy

SOURCE = Path(__file__).resolve().parents[1]
APP = Path("usr/lib/hexgenie")
USER = Path("usr/lib/systemd/user")


def plan(hive, t3):
    manifest = json.loads((hive / "payload.json").read_bytes())
    result = {}
    for key, pin in manifest["project"].items():
        path = SOURCE.parent / key
        data = path.read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != pin:
            raise ValueError("project pin mismatch " + key)
        result[key] = pin
    for path in [hive / "hive", hive / "hexgenie-selftest.service", t3 / "lock.json",
                 t3 / "hexgenie-t3.service", t3 / "stage.py", t3 / "supervised.py"]:
        if path.resolve() != path or not path.is_file():
            raise ValueError("indirect input")
        result[path.name] = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return result


def combine(root, cache, cmp):
    if os.name != "posix" or os.getuid() == 0 or root.resolve() != root or root.exists():
        raise ValueError("need an unprivileged disposable Linux builder and absent target")
    if not Path("/run/hexgenie-offline-builder").is_file():
        raise ValueError("builder marker missing")
    hive, t3 = SOURCE / "hive", SOURCE / "t3"
    pins = plan(hive, t3)
    payload = runpy.run_path(str(hive / "stage.py"))["stage"](cmp, root)
    for directory, _, _ in os.walk(root / "usr"):
        Path(directory).chmod(0o755)
    package = runpy.run_path(str(t3 / "stage.py"))
    files = {}
    def add(name, data, executable=False):
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as stream:
            stream.write(data)
        dest.chmod(0o755 if executable else 0o644)
        if dest.read_bytes() != data:
            raise ValueError("readback failed")
        files[name.as_posix()] = hashlib.sha256(data).hexdigest()

    for entry in package["entries"](cache):
        add(*entry)
    add(Path("usr/bin/hive"), (hive / "hive").read_bytes().replace(b"\r\n", b"\n"), True)
    add(USER / "hexgenie-selftest.service",
        (hive / "hexgenie-selftest.service").read_bytes().replace(b"\r\n", b"\n"))
    add(Path("usr/share/applications/hexgenie-t3.desktop"),
        b"[Desktop Entry]\nType=Application\nName=T3 Code\nExec=xdg-open http://127.0.0.1:3773/\n")
    return dict(hive=payload, pins=pins, files=len(files),
                sha256=hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
                status="STAGED_ONLY", enabled=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--hive", type=Path, default=SOURCE / "hive")
    parser.add_argument("--t3", type=Path, default=SOURCE / "t3")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--cmp", type=Path)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    if args.output:
        if not args.cmp or not args.cache or args.hive != SOURCE / "hive" or args.t3 != SOURCE / "t3":
            parser.error("integrated checkout, --cmp and --cache required")
        print(json.dumps(combine(args.output, args.cache, args.cmp)))
    else:
        print(json.dumps(plan(args.hive.resolve(), args.t3.resolve()), sort_keys=True))
