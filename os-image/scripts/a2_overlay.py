"""Combine reviewed HIVE, transfer and T3 fragments in a new guest build directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile
import sys

SOURCE = Path(__file__).resolve().parents[1]
APP = Path("usr/lib/hexgenie")
USER = Path("usr/lib/systemd/user")


# Reviewed integration inputs (normalized LF). A change here requires a fresh review.
# hive 2d26554d359effd1266e3e0c51129e7d626404fe
# t3   d59b31e30e32bcdee889b855b81122b439908854
PINS = {
    "hive/stage.py": "cebb91d59004dd96b0a4899e1d3b52c5fcc6fc5cebb2fbac300e46c7084759da",
    "hive/payload.json": "409aaf96383232fa67215e4328c38790ad0585ee3278850230254ff1f2f06d10",
    "hive/hive": "1bf151b76128654fad24ff0219d8d24cac9cfb27e16a2417d89af1ca02689e74",
    "hive/hexgenie-selftest.service": "933ae19c3880d9a845cfb971f6d062fb64012afd52a4bf192d7fb3155ec872f7",
    "t3/stage.py": "b13ddb65e1484ab24153fae8a4fbf25adb32675f42f3c16b534ac28e438c10bc",
    "t3/lock.json": "26a40c54faf80a035dec70e3ea744fcd426968c5849edd07ab535e43e8871016",
    "t3/hexgenie-t3.service": "2d3f98fcb99a455b31351fe4420d133780a0419da0d507d2d3f6e40c0e4c125e",
    "t3/supervised.py": "519aeabb71cb83e4c5f64e61cf71da94d6d9092d1442db77bb111d7f79b7256c",
    "t3/LICENSE.t3": "935d8f2af0c703f9c39517ee57cc4930b19d02d533be930b63f0e82f93614b43",
}


def checked(path, expected):
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("indirect input")
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("input pin mismatch " + path.name)
    return data


def snapshot(hive, t3):
    sources = {"hive": hive, "t3": t3}
    inputs = {}
    for key, digest in PINS.items():
        group, name = key.split("/")
        inputs["os-image/" + key] = checked(sources[group] / name, digest)
    manifest = json.loads(inputs["os-image/hive/payload.json"])
    for key, digest in manifest["project"].items():
        if Path(key).is_absolute() or ".." in Path(key).parts or key in inputs:
            raise ValueError("ambiguous project input")
        inputs[key] = checked(SOURCE.parent / key, digest)
    return inputs


def plan(hive, t3):
    return {name: hashlib.sha256(data).hexdigest() for name, data in snapshot(hive, t3).items()}


def prepare(hive, t3, destination):
    # Both programs and their local input files are checked before either runs.
    # Use an exclusive private copy so subsequent source edits cannot change the code loaded.
    inputs = snapshot(hive, t3)
    for name, data in inputs.items():
        path = destination / name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
        if path.read_bytes() != data:
            raise ValueError("snapshot readback failed")
    return {name: hashlib.sha256(data).hexdigest() for name, data in inputs.items()}

def combine(root, cache, cmp):
    if os.name != "posix" or os.getuid() == 0 or root.resolve() != root or root.exists():
        raise ValueError("need an unprivileged disposable Linux builder and absent target")
    if not Path("/run/hexgenie-offline-builder").is_file():
        raise ValueError("builder marker missing")
    if not sys.flags.isolated or not sys.dont_write_bytecode:
        raise ValueError("use isolated python3 -IB")
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        work = Path(tmp)
        pins = prepare(SOURCE / "hive", SOURCE / "t3", work)
        return stage_copy(root, cache, cmp, work / "os-image", pins)


def checked_destination(root, name):
    if name.is_absolute() or ".." in name.parts or name.parts[:1] != ("usr",) or len(name.parts) < 2:
        raise ValueError("invalid overlay destination")
    dest = root / name
    if dest.resolve() != dest or dest.is_symlink():
        raise ValueError("indirect overlay destination")
    return dest


def directory_modes(root):
    def fail(error):
        raise error
    tree = root / "usr"
    if tree.resolve(strict=True) != tree or not tree.is_dir():
        raise ValueError("invalid usr directory")
    for directory, dirs, files in os.walk(tree, onerror=fail):
        folder = Path(directory)
        for name in dirs + files:
            if (folder / name).is_symlink():
                raise ValueError("indirect overlay entry")
        folder.chmod(0o755)


def stage_copy(root, cache, cmp, image, pins):
    hive, t3 = image / "hive", image / "t3"
    payload = runpy.run_path(str(hive / "stage.py"))["stage"](cmp, root)
    directory_modes(root)
    package = runpy.run_path(str(t3 / "stage.py"))
    files = {}
    def add(name, data, executable=False):
        dest = checked_destination(root, name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as stream:
            stream.write(data)
        dest.chmod(0o755 if executable else 0o644)
        if dest.read_bytes() != data:
            raise ValueError("readback failed")
        files[name.as_posix()] = hashlib.sha256(data).hexdigest()

    for entry in package["entries"](cache):
        if entry[0].is_relative_to(APP):
            raise ValueError("T3 collision with reserved HIVE payload")
        add(*entry)
    add(Path("usr/bin/hive"), (hive / "hive").read_bytes().replace(b"\r\n", b"\n"), True)
    add(USER / "hexgenie-selftest.service",
        (hive / "hexgenie-selftest.service").read_bytes().replace(b"\r\n", b"\n"))
    add(Path("usr/share/applications/hexgenie-t3.desktop"),
        b"[Desktop Entry]\nType=Application\nName=T3 Code\nExec=xdg-open http://127.0.0.1:3773/\n")
    directory_modes(root)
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
