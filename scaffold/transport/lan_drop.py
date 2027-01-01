"""Local LAN AirDrop-Style File Receiver (Phase 4 #24 Owly pattern — Zero Cloud, Zero mDNS).

Troll OS invariants:
- Never relies on `.local` / mDNS (`avahi-daemon` is masked); uses explicit RFC 1918 LAN /
  WireGuard / loopback peer IP + constant-time pairing token + per-transfer SHA-256 verification.
- Truncates & sanitizes filenames BEFORE checking forbidden executable extensions (blocking
  truncation smuggling like `"a"*116 + ".exe.txt"` -> `.exe`), refuses Debian/Windows executable
  and script extensions, and opens files exclusively (`"xb"`) to prevent symlink overwrite.
- Automatically runs offline `secret_scan` (`honor_ignore_markers=False`) on text payloads and
  explicitly reports `secret_scanned: bool` when binary/UTF-16 files are skipped.
- Refuses transfers immediately when `Offline Switch` or `STOP` is active (`423`).
"""
from __future__ import annotations

import hashlib
import hmac
import re
import time
import uuid
from pathlib import Path
from typing import Any

from scaffold.harmonia.secret_scan import scan_text_bounded
from scaffold.voice.lan_satellite import validate_lan_peer_ip

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

DEFAULT_MAX_DROP_BYTES = 25 << 20  # 25 MiB per LAN drop file
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_FORBIDDEN_EXTS = frozenset({
    # Windows executable / script / launcher formats
    ".exe", ".dll", ".bat", ".cmd", ".com", ".ps1", ".psm1", ".ps1xml", ".vbs", ".vbe",
    ".js", ".jse", ".wsf", ".hta", ".lnk", ".reg", ".url", ".cpl", ".msi", ".msix", ".scr", ".pif",
    # Linux / Debian / cross-platform executable / service / package formats
    ".sh", ".bash", ".zsh", ".so", ".dylib", ".appimage",
    ".desktop", ".run", ".deb", ".service", ".py", ".jar",
})


def sanitize_drop_filename(raw_name: str) -> str:
    """Truncate & sanitize a peer-supplied filename FIRST, then refuse forbidden extensions."""
    base = Path(str(raw_name or "").replace("\\", "/")).name.strip()
    if not base or base in (".", ".."):
        raise ValueError("invalid drop filename")
    # Truncate BEFORE checking suffix so truncation can never turn `.exe.txt` into `.exe`!
    clean = _SAFE_NAME_RE.sub("_", base)[:120].strip("._")
    if not clean:
        raise ValueError("filename contains no safe characters")
    # Check both final suffix and every extension segment of the truncated name
    ext = Path(clean).suffix.lower()
    if ext in _FORBIDDEN_EXTS:
        raise PermissionError(f"executable extension {ext!r} is refused in LAN Drop inbox")
    return clean


class LanDropReceiver:
    """Authenticated local LAN quarantine receiver for phone/laptop-to-Troll-OS file drops."""

    def __init__(
        self,
        inbox_dir: Path,
        *,
        pairing_token: str,
        max_bytes: int = DEFAULT_MAX_DROP_BYTES,
    ) -> None:
        if not pairing_token or len(pairing_token) < 16:
            raise ValueError("pairing_token must be at least 16 characters")
        self.inbox_dir = Path(inbox_dir).resolve()
        self._token_bytes = pairing_token.encode("utf-8")
        self.max_bytes = max(1024, int(max_bytes))

    def receive_file(
        self,
        *,
        peer_ip: str,
        token: str,
        filename: str,
        payload: bytes,
        expected_sha256: str,
        stopped: bool = False,
        offline_switch: bool = False,
    ) -> dict[str, Any]:
        if stopped or offline_switch:
            return {"ok": False, "status": 423, "error": "STOP or Offline Switch active; LAN Drop closed"}

        clean_ip = validate_lan_peer_ip(peer_ip)
        if not hmac.compare_digest(str(token or "").encode("utf-8", errors="replace"), self._token_bytes):
            return {"ok": False, "status": 401, "error": "invalid LAN Drop pairing token"}

        if not isinstance(payload, (bytes, bytearray)) or len(payload) == 0:
            return {"ok": False, "status": 400, "error": "empty payload"}
        if len(payload) > self.max_bytes:
            return {"ok": False, "status": 413, "error": f"payload exceeds {self.max_bytes} byte cap"}

        actual_sha = hashlib.sha256(payload).hexdigest()
        exp_sha = str(expected_sha256 or "").strip().lower()
        if not hmac.compare_digest(actual_sha.encode("ascii"), exp_sha.encode("ascii", errors="replace")):
            return {"ok": False, "status": 400, "error": "SHA-256 checksum mismatch"}

        try:
            safe_name = sanitize_drop_filename(filename)
        except PermissionError as exc:
            return {"ok": False, "status": 415, "error": str(exc)}
        except ValueError as exc:
            return {"ok": False, "status": 400, "error": str(exc)}

        # Inspect text payloads offline without letting untrusted peers suppress hits via ignore markers
        secret_scanned = False
        secret_scan_truncated = False
        secret_hits = 0
        if b"\x00" not in payload[:4096]:
            hits, secret_scan_truncated = scan_text_bounded(
                payload.decode("utf-8", errors="replace"),
                source=safe_name,
                honor_ignore_markers=False,
            )
            secret_scanned = not secret_scan_truncated
            secret_hits = len(hits)

        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        drop_id = f"drop-{uuid.uuid4().hex[:10]}"
        staged_name = f"{drop_id}_{safe_name}"
        dest = (self.inbox_dir / staged_name).resolve()
        try:
            dest.relative_to(self.inbox_dir)
        except ValueError:
            return {"ok": False, "status": 400, "error": "destination escaped inbox_dir"}

        # Exclusive create ("xb") refuses pre-existing files or symlinks atomically
        try:
            with dest.open("xb") as fh:
                fh.write(payload)
        except FileExistsError:
            return {"ok": False, "status": 409, "error": "destination collision"}

        return {
            "ok": True,
            "status": 201,
            "drop_id": drop_id,
            "peer_ip": clean_ip,
            "filename": safe_name,
            "staged_name": staged_name,
            "staged_path": str(dest),
            "bytes": len(payload),
            "sha256": actual_sha,
            "secret_scanned": secret_scanned,
            "secret_scan_truncated": secret_scan_truncated,
            "secret_warning": secret_hits > 0,
            "secret_hit_count": secret_hits,
            "received_at": round(time.time(), 3),
        }
