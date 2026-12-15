"""Create a new, source-only /usr overlay from the reviewed W28 pins and this tree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "os-image/hive/payload.json"
APP = Path("usr/lib/hexgenie")
DEST = {".desktop": Path("usr/share/applications"), ".service": Path("usr/lib/systemd/user")}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def source(root, key):
    name = Path(key)
    require(not name.is_absolute() and ".." not in name.parts and name.as_posix() == key, "invalid source")
    path = root / name
    require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1,
            "indirect source " + key)
    return path.read_bytes()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stage(cmp, target):
    require(sys.flags.isolated and sys.dont_write_bytecode and os.getuid() != 0, "use unprivileged python3 -IB")
    require(cmp.is_absolute() and target.is_absolute() and target.parent.resolve(strict=True) == target.parent
            and not os.path.lexists(target), "need an absent absolute output path")
    raw = source(ROOT, "os-image/hive/payload.json").replace(b"\r\n", b"\n")
    manifest = json.loads(raw)
    files = {APP / "os-image/hive/payload.json": raw}
    for group, base in (("project", ROOT), ("cmp", cmp)):
        for key, pin in manifest[group].items():
            data = source(base, key)
            if group == "project":
                data = data.replace(b"\r\n", b"\n")
            require(sha(data) == pin, "pin mismatch " + key)
            path = Path(key)
            out = DEST[path.suffix] / path.name if path.suffix in DEST else APP / path
            require(out not in files, "duplicate destination")
            files[out] = data
    target.mkdir(mode=0o700)
    entries = {}
    for name, data in sorted(files.items()):
        path = target / name
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as f:
            f.write(data)
        path.chmod(0o444)
        entries[name.as_posix()] = sha(path.read_bytes())
        require(entries[name.as_posix()] == sha(data), "write verification " + str(name))
    for folder, _, _ in os.walk(target / "usr", topdown=False):
        Path(folder).chmod(0o555)
    return {"files": len(files), "manifest_sha256": sha(raw),
            "payload_sha256": sha(json.dumps(entries, sort_keys=True, separators=(",", ":")).encode())}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cmp", type=Path, required=True)
    p.add_argument("--target", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(stage(args.cmp, args.target)))
