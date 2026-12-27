"""Shared paths and helpers for the Focus 6 Debian 13 desktop image (stdlib only)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
UNIFIED = HERE.parents[1]
POSIX = os.name != "nt"


def host_path(windows: str) -> Path:
    """'D:/x' on Windows, '/mnt/d/x' under WSL."""
    if not POSIX:
        return Path(windows)
    drive, rest = windows.split(":", 1)
    return Path(f"/mnt/{drive.lower()}{rest}")


RUNTIME = host_path("D:/Plans/hexGenieOS/runtime/debian13-focus6/focus19")
APT_LISTS = RUNTIME.parent / "apt-lists"
DEBS = RUNTIME / "deb-cache"
# A verification run may keep immutable package caches while isolating all
# writable disks and evidence from the previous standalone proof.
def build_paths(slot):
    if not slot:
        return Path("/home/hexgenie/hx-focus19-work"), RUNTIME
    if not re.fullmatch("[a-z][a-z0-9-]{1,63}", slot):
        raise ValueError("Use a simple local build slot name.")
    work = Path("/home/hexgenie") / ("hx-isolated-" + slot)
    reports = RUNTIME / "proofs" / slot
    return work, reports


WORK, REPORTS = build_paths(os.environ.get("HX_BUILD_SLOT", ""))
EVIDENCE = REPORTS / "focus6-kvm-evidence.json"
KEYRING = host_path("D:/hive-work/hx-resume-20261213/integration/ledger/overseer/packets/W14-GUEST/a1/debian/debian-2025.gpg")
BUILDER8 = host_path("D:/hive-work/genesis-checks-1217/builder8-49b7231e7b6577982c044131b1b03f08/unbooted")
BASE_PLAN = UNIFIED / "os-image/tests/builder8/package-plan.json"
HIVE_SRC = host_path("D:/Repos/hive-ai/src/hive")
SCAFFOLD = UNIFIED / "scaffold"
GENESIS_HTML = SCAFFOLD / "interface/genesis/HexGenieOS.html"
# The kiosk page: the 3D Home Room build (node build.mjs --spatial). It is a git-ignored local output, so the
# packager only accepts it if it matches the tracked pin (never a stale file). HX_ROOM_HTML points a clean WSL
# checkout at the host's build.
ROOM_HTML = Path(os.environ.get("HX_ROOM_HTML") or SCAFFOLD / "interface/genesis/Pantheon.local.html")
ROOM_PIN = SCAFFOLD / "interface/genesis/spatial/kiosk-room.pin.json"
ROOM_INSTALL = "usr/lib/hexgenie/interface/genesis/HomeRoom.html"
OVERLAY = HERE / "rootfs_overlay"
GUEST = HERE / "guest"
LOCK = HERE / "trixie-desktop.lock.json"
MIRROR = "https://deb.debian.org/debian/"
COMPATIBLE = "hexgenie-debian13-x86_64"
KERNEL = "6.12.121+deb13-amd64"


def sha256_bytes(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def need(ok, message: str) -> None:
    if not ok:
        raise ValueError(message)


def check_build_slot():
    """A local-tools payload, audit and disk must all select the same isolated build."""
    if not os.environ.get("HX_LOCAL_TOOLS"):
        return
    slot = os.environ.get("HX_BUILD_SLOT", "")
    need(slot and (WORK, REPORTS) == build_paths(slot), "local tools require an isolated HX_BUILD_SLOT")
    for root in (WORK, REPORTS):
        need(not root.is_symlink() and root.resolve() == root.absolute(), "linked build slot")


def checked_output(path):
    """Validate the parent and the leaf, including dangling symlinks, before writing anything."""
    check_build_slot()
    path = Path(path).absolute()
    need(path.parent.is_dir() and path.parent.resolve() == path.parent and not path.is_symlink()
         and path.resolve() == path and (not path.exists() or path.is_file() and path.stat().st_nlink == 1),
         "unsafe output file " + str(path))
    if os.environ.get("HX_LOCAL_TOOLS"):
        # A separate preflight destination is allowed, never the shared output or another build.
        shared, _ = build_paths("")
        need(not path.is_relative_to(shared.absolute()) and
             (not path.is_relative_to(RUNTIME.absolute()) or path.is_relative_to(REPORTS.absolute())),
             "use a separate output path for local tools")
    return path


def write_output(path, data):
    target = checked_output(path)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
        tmp.replace(checked_output(target))
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
