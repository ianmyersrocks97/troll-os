"""Shared paths and helpers for the Focus 6 Debian 13 desktop image (stdlib only)."""
from __future__ import annotations

import hashlib
import json
import os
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
EVIDENCE = RUNTIME / "focus6-kvm-evidence.json"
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
WORK = Path("/home/hexgenie/hx-focus19-work")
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
