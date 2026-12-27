"""S0-02 scoped tool lock for the two separate Sculta command-line binaries."""
from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import stat
import tarfile
import zipfile
from pathlib import Path

PIN_SHA = "0dc81d1f2c8b91898d08bb417985f79ef7bffc07947684143220403d2bbef21d"
ROOT = Path(__file__).resolve().parents[3]
LOCAL = ROOT / "runtime" / "sculta" / "0.4.7"
SYSTEM = Path("/usr/libexec/hexgenie/sculta")


def digest(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def lock(raw=None):
    data = json.loads(raw if raw is not None else Path(__file__).with_name("pins.yaml").read_bytes())
    if digest(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()) != PIN_SHA:
        raise ValueError("Sculta release pin changed.")
    return data["tools"]["sculta"]


def checked(path: Path, expected: str, limit=8_000_000) -> bytes:
    s = path.lstat()
    if (not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_size > limit
            or getattr(s, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Invalid Sculta resource.")
    data = path.read_bytes()
    if len(data) > limit or digest(data) != expected:
        raise ValueError("Sculta file does not match the reviewed release.")
    return data


def resolve() -> Path:
    if platform.machine().lower() not in ("x86_64", "amd64"):
        raise ValueError("No Sculta build has been verified on this CPU.")
    target = {"Windows": "windows-x86_64", "Linux": "linux-x86_64"}.get(platform.system())
    if not target:
        raise ValueError("Sculta is unavailable on this operating system.")
    pin = lock()["platforms"][target]
    path = SYSTEM if ROOT == Path("/usr/lib/hexgenie") and target == "linux-x86_64" else LOCAL / pin["member"]
    if path.resolve(strict=True) != path.absolute():
        raise ValueError("Linked Sculta binaries are disabled.")
    checked(path, pin["binary_sha256"], pin["bytes"])
    return path


def bundle(source: Path, target: str, raw_lock=None) -> dict[str, bytes]:
    """Verify all bytes before materializing an executable. Never extract an archive tree."""
    meta = lock(raw_lock)
    pin = meta["platforms"][target]
    archive = checked(source / pin["archive"], pin["sha256"])
    name = pin["member"]
    if pin["archive"].endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            binary = z.read(name)
    else:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as z:
            if not z.getmember(name).isfile():
                raise ValueError("The archive lacks the stand-alone CLI.")
            binary = z.extractfile(name).read()
    if digest(binary) != pin["binary_sha256"] or len(binary) != pin["bytes"]:
        raise ValueError("Sculta executable changed.")
    checksums = checked(source / (pin["archive"].split(".")[0] + ".sha256"), pin["checksums_sha256"])
    if pin["sha256"] + "  " + pin["archive"] not in checksums.decode("ascii").splitlines():
        raise ValueError("Sculta checksums do not match the GitHub asset digest.")
    code = checked(source / "source.tar.gz", meta["source_sha256"])
    with tarfile.open(fileobj=io.BytesIO(code), mode="r:gz") as z:
        license_text = z.extractfile("sculta-" + meta["revision"] + "/LICENSE").read()
    if digest(license_text) != meta["license_sha256"]:
        raise ValueError("Sculta license changed.")
    return {name: binary, "COPYING": license_text, "source.tar.gz": code}


def provision(source: Path, target: str) -> Path:
    """Local development only. No installers, path search, shell, services or network."""
    assets = bundle(source, target)
    name = lock()["platforms"][target]["member"]
    LOCAL.mkdir(mode=0o700, parents=True, exist_ok=True)
    if LOCAL.resolve(strict=True) != LOCAL.absolute():
        raise ValueError("Use an unlinked runtime directory.")
    for file in ("COPYING", "source.tar.gz", name):
        dst = LOCAL / file
        if not dst.exists():
            with dst.open("xb") as stream:
                stream.write(assets[file])
        checked(dst, digest(assets[file]))
        if file == name and os.name != "nt":
            dst.chmod(0o700)
    return LOCAL / name
