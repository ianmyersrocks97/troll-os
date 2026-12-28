"""RT-X02 Thin-Client Pairing, RT-X03 Signed Portable Task Packet, and RT-X04 Two-Worker Lease Dispatch.

Spec v4 §7.3 (RT-X02, RT-X03, RT-X04, U26, AX14) & D-PHONE honesty contract:
- Pure local SQLite WAL + Ed25519 cryptography. Zero network sockets opened, zero paid spend.
- Honesty contract (D-PHONE): status payloads always report ``hardware_tested=False`` and the
  explicit D-PHONE deferral note (software protocol verified; physical Pixel 10 pairing deferred).
- M3 enforcement: pairing issuance, confirmation, and device revocation require ``actor="user"``
  and refuse ``guest_mode=True``.
- Single-use random 32-byte hex challenges with finite positive TTL (1 <= ttl_s <= 600), domain-
  separated Ed25519 signatures (``DOMAIN_DEVICE_PAIR``), and immediate revocation that cancels
  active leases and rejects future task packets from revoked devices.
- Two-worker single-owner lease dispatch with strict crash failover to a different healthy worker,
  new lease token invalidating the crashed worker's stale token (``StaleLeaseError``), idempotent
  zero-duplicate completion receipts, and global ``stop_latched`` refusal.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
import shutil
import sqlite3
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Iterable

try:
    from scaffold.v4_governance.sqlite_ledger import (
        DEFAULT_BUSY_TIMEOUT_MS,
        assert_local_sqlite_path,
    )
    from scaffold.v4_governance.trust_ladder import (
        BadSignatureError,
        Ed25519Signer,
        Ed25519Verifier,
        _is_link,
        canonical_bytes,
    )
    from scaffold.v4_runtime.node_capability import (
        NodeReport,
        VisualModeState,
        advise_mesh_duties,
        is_offload_data_class_allowed,
        validate_report_payload,
    )
except ImportError:  # pragma: no cover - fallback for direct script invocation
    from v4_governance.sqlite_ledger import (  # type: ignore
        DEFAULT_BUSY_TIMEOUT_MS,
        assert_local_sqlite_path,
    )
    from v4_governance.trust_ladder import (  # type: ignore
        BadSignatureError,
        Ed25519Signer,
        Ed25519Verifier,
        _is_link,
        canonical_bytes,
    )
    from v4_runtime.node_capability import (  # type: ignore
        NodeReport,
        VisualModeState,
        advise_mesh_duties,
        is_offload_data_class_allowed,
        validate_report_payload,
    )

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

DOMAIN_DEVICE_PAIR = b"hive.v4.device-pair\x00"
DOMAIN_TASK_PACKET = b"hive.v4.task-packet\x00"
DOMAIN_REMOTE_REQUEST = b"hive.v4.remote-request\x00"
DOMAIN_NODE_REPORT = b"hive.v4.node-report\x00"

DEFAULT_DB_NAME = "v4_device_mesh.sqlite"
VALID_DEVICE_ROLES = ("phone_companion", "tv_client", "worker_node")
MIN_CHALLENGE_TTL_S = 1.0
MAX_CHALLENGE_TTL_S = 600.0
DEFAULT_REPORT_TTL_S = 120.0
MAX_REPORT_TTL_S = 3600.0
CONSUMED_PACKET_RETENTION_S = 3600.0
MAX_ALLOWED_SKEW_S = 900.0
DEFAULT_REQUEST_WINDOW_S = 60.0
MAX_REQUEST_WINDOW_S = 300.0
MAX_REQUEST_NONCE_LEN = 128
_MODEL_SERVER_PORTS = frozenset({8080, 8081, 1234, 11434, 4000})
# IR2-2: Strict allowlist for off-PC device requests (closes all model-server / llama-swap / Ollama endpoints).
ALLOWED_REMOTE_PATH_PREFIXES: tuple[str, ...] = ("/api/v4/",)
_VALID_HTTP_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_NONCE_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_CTRL_OR_WS_RE = re.compile(r"[\x00-\x1f\x7f\s]")

HARDWARE_TESTED = False
HARDWARE_NOTE = "software protocol verified; physical Pixel 10 pairing deferred per D-PHONE"

_TASK_PACKET_REQUIRED_KEYS = frozenset(
    ("packet_id", "task_id", "step_index", "payload", "source_device_id", "ts")
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pairing_challenges (
    challenge_id          TEXT PRIMARY KEY,
    device_name           TEXT NOT NULL,
    device_role           TEXT NOT NULL CHECK (device_role IN ('phone_companion','tv_client','worker_node')),
    nonce                 TEXT NOT NULL UNIQUE,
    issued_at             REAL NOT NULL,
    expires_at            REAL NOT NULL,
    consumed              INTEGER NOT NULL DEFAULT 0 CHECK (consumed IN (0, 1)),
    consumed_at           REAL,
    consumed_by_device_id TEXT,
    pairing_secret_hash   TEXT
);

CREATE TABLE IF NOT EXISTS devices (
    device_id     TEXT PRIMARY KEY,
    device_name   TEXT NOT NULL,
    device_role   TEXT NOT NULL CHECK (device_role IN ('phone_companion','tv_client','worker_node')),
    pubkey_hex    TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('paired','revoked')),
    paired_at     REAL NOT NULL,
    revoked_at    REAL,
    revoke_reason TEXT
);

CREATE TABLE IF NOT EXISTS workers (
    worker_id         TEXT PRIMARY KEY,
    capabilities_json TEXT NOT NULL,
    device_id         TEXT,
    status            TEXT NOT NULL CHECK (status IN ('healthy','offline','revoked')),
    registered_at     REAL NOT NULL,
    last_heartbeat_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS job_leases (
    job_id              TEXT PRIMARY KEY,
    payload_digest      TEXT NOT NULL,
    required_capability TEXT NOT NULL,
    state               TEXT NOT NULL CHECK (state IN ('active','completed','cancelled','orphaned')),
    worker_id           TEXT,
    lease_token         TEXT,
    attempt             INTEGER NOT NULL DEFAULT 1 CHECK (attempt >= 1),
    lease_ttl_s         REAL NOT NULL CHECK (lease_ttl_s > 0),
    leased_at           REAL,
    expires_at          REAL,
    completed_at        REAL,
    result_digest       TEXT,
    cancel_reason       TEXT,
    data_class          TEXT NOT NULL DEFAULT 'P0',
    allow_p1_offload    INTEGER NOT NULL DEFAULT 0 CHECK (allow_p1_offload IN (0, 1))
);

CREATE TABLE IF NOT EXISTS consumed_packets (
    packet_id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    packet_ts REAL NOT NULL,
    seen_ts   REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_consumed_packets_ts ON consumed_packets(packet_ts);

CREATE TABLE IF NOT EXISTS consumed_request_nonces (
    nonce     TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    req_ts    REAL NOT NULL,
    seen_ts   REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_consumed_request_nonces_ts ON consumed_request_nonces(req_ts);

CREATE TABLE IF NOT EXISTS node_reports (
    device_id    TEXT PRIMARY KEY,
    report_json  TEXT NOT NULL,
    nonce        TEXT NOT NULL,
    reported_ts  REAL NOT NULL,
    received_at  REAL NOT NULL,
    expires_at   REAL NOT NULL
);
"""


class DeviceMeshError(RuntimeError):
    """Base error for device pairing and lease dispatch operations."""


class DataClassPolicyError(DeviceMeshError):
    """Mesh dispatch or failover refused by Charter §5.1 data-class policy."""


class PairingError(DeviceMeshError):
    """Pairing challenge missing, expired, replayed, or malformed."""


class DeviceRevokedError(DeviceMeshError):
    """Operation refused because the device or bound worker has been revoked."""


class StaleLeaseError(DeviceMeshError):
    """Lease token is stale, expired, unknown, or owned by a different worker."""


class StopLatchedError(DeviceMeshError):
    """Operation refused because global stop is latched."""


class UnsafePathError(ValueError):
    """SQLite database path or sidecar traverses a symlink or junction."""


def _reject_links(path: str | Path) -> Path:
    """Refuse symlinks and Windows junctions/reparse points on path and its ancestors."""
    p = Path(path)
    for ancestor in (p, *p.parents):
        if ancestor.is_symlink() or (ancestor.exists() and _is_link(ancestor)):
            raise UnsafePathError(f"refusing symlink/junction path: {ancestor}")
    return p


def _require_user_not_guest(actor: str, guest_mode: bool) -> None:
    if guest_mode:
        raise PermissionError("guest_mode_forbidden")
    if actor != "user":
        raise PermissionError("user_only")


def _require_nonempty_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    cleaned = value.strip()
    try:
        cleaned.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(f"{name} contains invalid UTF-8 / lone surrogate") from exc
    return cleaned


def _validate_finite_positive(
    value: Any,
    name: str,
    *,
    min_val: float | None = None,
    max_val: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite positive number (got {type(value).__name__})")
    try:
        fval = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} overflows float") from exc
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f"{name} must be a finite positive number (got {value!r})")
    if min_val is not None and fval < min_val:
        raise ValueError(f"{name} must be >= {min_val} (got {fval})")
    if max_val is not None and fval > max_val:
        raise ValueError(f"{name} must be <= {max_val} (got {fval})")
    return fval


def _validate_finite_ts(value: Any, name: str = "now_ts") -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    try:
        fval = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} overflows float") from exc
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be finite")
    return fval


def _normalize_pubkey_hex(pubkey_hex: Any) -> tuple[str, Ed25519Verifier]:
    if not isinstance(pubkey_hex, str) or not pubkey_hex.strip():
        raise PairingError("pubkey_hex must be a non-empty hex string")
    cleaned = pubkey_hex.strip().lower()
    try:
        raw = bytes.fromhex(cleaned)
    except ValueError as exc:
        raise PairingError("pubkey_hex is not valid hex") from exc
    if len(raw) != 32:
        raise PairingError(f"Ed25519 public key must be 32 bytes (got {len(raw)})")
    try:
        verifier = Ed25519Verifier(raw)
    except Exception as exc:  # pragma: no cover - defensive
        raise PairingError("invalid Ed25519 public key") from exc
    return raw.hex(), verifier


# -- RT-X03 Signed Portable Task Packet -------------------------------------------------------
def sign_task_packet(
    signer: Ed25519Signer,
    *,
    packet_id: str,
    task_id: str,
    step_index: int,
    payload: Any,
    source_device_id: str,
    ts: float | None = None,
) -> dict[str, Any]:
    """Create an Ed25519-signed portable task packet under ``DOMAIN_TASK_PACKET``."""
    if not isinstance(signer, Ed25519Signer):
        raise TypeError("signer must be an Ed25519Signer")
    pid = _require_nonempty_str(packet_id, "packet_id")
    tid = _require_nonempty_str(task_id, "task_id")
    src = _require_nonempty_str(source_device_id, "source_device_id")
    if isinstance(step_index, bool) or not isinstance(step_index, int) or step_index < 0:
        raise ValueError("step_index must be a non-negative integer")
    ts_val = time.time() if ts is None else _validate_finite_ts(ts, "ts")

    body: dict[str, Any] = {
        "packet_id": pid,
        "task_id": tid,
        "step_index": step_index,
        "payload": payload,
        "source_device_id": src,
        "ts": ts_val,
    }
    # Ensure payload is canonically JSON-serializable before signing.
    canonical_bytes(body)
    sig_hex = signer.sign(DOMAIN_TASK_PACKET, body)
    return {**body, "signature_hex": sig_hex}


def _validate_request_nonce(nonce: Any) -> str:
    n = _require_nonempty_str(nonce, "nonce")
    if len(n) > MAX_REQUEST_NONCE_LEN or not _SAFE_NONCE_RE.fullmatch(n):
        raise ValueError(
            f"nonce must be 1-{MAX_REQUEST_NONCE_LEN} safe hex/base64url characters, got length {len(n)}"
        )
    return n


def _check_single_path_variant(candidate: str, raw_for_err: str) -> None:
    if not candidate.startswith("/"):
        raise ValueError(f"request path must be a relative '/...' path, got {raw_for_err!r}")
    if candidate.startswith("//") or "://" in candidate or "\\" in candidate:
        raise PermissionError(f"refusing proxy/scheme/backslash request path: {raw_for_err!r}")
    if _CTRL_OR_WS_RE.search(candidate):
        raise ValueError(f"refusing control or whitespace characters in request path: {raw_for_err!r}")
    path_only = candidate.split("?", 1)[0].split("#", 1)[0]
    if "//" in path_only or ";" in path_only:
        raise PermissionError(f"refusing duplicate-slash/matrix-param/proxy request path: {raw_for_err!r}")
    segs = path_only.split("/")
    if any(seg in ("..", ".") for seg in segs[1:]):
        raise PermissionError(f"refusing path traversal in request path: {raw_for_err!r}")
    if not any(path_only.startswith(prefix) and len(path_only) > len(prefix) for prefix in ALLOWED_REMOTE_PATH_PREFIXES):
        raise PermissionError(
            f"refusing remote device request outside allowlisted prefixes {ALLOWED_REMOTE_PATH_PREFIXES}: {raw_for_err!r}"
        )


def _validate_request_path(path: Any) -> str:
    """Validate an internal API request path (no scheme, open proxy, encoded traversal, or model API prefixes)."""
    if not isinstance(path, str) or not path.startswith("/"):
        raise ValueError(f"request path must be a relative '/...' path, got {path!r}")
    _check_single_path_variant(path, path)
    cur = path
    for _ in range(4):
        nxt = urllib.parse.unquote(cur)
        _check_single_path_variant(nxt, path)
        if nxt == cur:
            break
        cur = nxt
    else:
        if urllib.parse.unquote(cur) != cur:
            raise PermissionError(f"refusing deeply nested percent-encoded request path: {path!r}")
    return path


def _validate_request_method(method: Any) -> str:
    m = _require_nonempty_str(method, "method").upper()
    if m not in _VALID_HTTP_METHODS:
        raise ValueError(f"unsupported HTTP method {method!r}; expected one of {sorted(_VALID_HTTP_METHODS)}")
    return m


def _body_sha256_hex(body: bytes | str) -> str:
    if isinstance(body, str):
        raw = body.encode("utf-8")
    elif isinstance(body, (bytes, bytearray, memoryview)):
        raw = bytes(body)
    else:
        raise TypeError("body must be bytes or str")
    return hashlib.sha256(raw).hexdigest()


def sign_device_request(
    signer: Ed25519Signer,
    *,
    device_id: str,
    method: str,
    path: str,
    body: bytes | str = b"",
    nonce: str | None = None,
    ts: float | None = None,
) -> dict[str, Any]:
    """Sign an off-PC device request under ``DOMAIN_REMOTE_REQUEST`` (Focus 14 / S1)."""
    if not isinstance(signer, Ed25519Signer):
        raise TypeError("signer must be an Ed25519Signer")
    did = _require_nonempty_str(device_id, "device_id")
    meth = _validate_request_method(method)
    clean_path = _validate_request_path(path)
    digest = _body_sha256_hex(body)
    req_nonce = secrets.token_hex(16) if nonce is None else _validate_request_nonce(nonce)
    ts_val = time.time() if ts is None else _validate_finite_ts(ts, "ts")

    envelope: dict[str, Any] = {
        "device_id": did,
        "method": meth,
        "path": clean_path,
        "body_sha256": digest,
        "nonce": req_nonce,
        "ts": ts_val,
    }
    sig_hex = signer.sign(DOMAIN_REMOTE_REQUEST, envelope)
    return {**envelope, "signature_hex": sig_hex}


def sign_node_report(
    signer: Ed25519Signer,
    *,
    device_id: str,
    report: dict[str, Any],
    nonce: str | None = None,
    ts: float | None = None,
) -> dict[str, Any]:
    """Sign a normalized node presence/capability report under ``DOMAIN_NODE_REPORT``.

    External signers must normalize ``report`` via ``validate_report_payload`` before signing.
    """
    if not isinstance(signer, Ed25519Signer):
        raise TypeError("signer must be an Ed25519Signer")
    did = _require_nonempty_str(device_id, "device_id")
    norm_report = validate_report_payload(report)
    if "device_id" in norm_report and norm_report["device_id"] != did:
        raise ValueError(
            f"report device_id {norm_report['device_id']!r} does not match envelope device_id {did!r}"
        )
    req_nonce = secrets.token_hex(16) if nonce is None else _validate_request_nonce(nonce)
    ts_val = time.time() if ts is None else _validate_finite_ts(ts, "ts")
    envelope: dict[str, Any] = {
        "device_id": did,
        "report": norm_report,
        "nonce": req_nonce,
        "ts": ts_val,
    }
    canonical_bytes(envelope)
    sig_hex = signer.sign(DOMAIN_NODE_REPORT, envelope)
    return {**envelope, "signature_hex": sig_hex}


def verify_task_packet(packet: Any, pubkey_hex: str) -> bool:
    """Verify a signed task packet against ``pubkey_hex`` under ``DOMAIN_TASK_PACKET``."""
    if not isinstance(packet, dict):
        return False
    sig_hex = packet.get("signature_hex")
    if not isinstance(sig_hex, str) or not sig_hex:
        return False
    body = {k: v for k, v in packet.items() if k != "signature_hex"}
    if not _TASK_PACKET_REQUIRED_KEYS.issubset(body.keys()):
        return False
    if set(body.keys()) != _TASK_PACKET_REQUIRED_KEYS:
        return False
    step_index = body.get("step_index")
    if isinstance(step_index, bool) or not isinstance(step_index, int) or step_index < 0:
        return False
    for key in ("packet_id", "task_id", "source_device_id"):
        if not isinstance(body.get(key), str) or not body[key].strip():
            return False
    ts_val = body.get("ts")
    if isinstance(ts_val, bool) or not isinstance(ts_val, (int, float)) or not math.isfinite(ts_val):
        return False
    try:
        _, verifier = _normalize_pubkey_hex(pubkey_hex)
        verifier.verify(DOMAIN_TASK_PACKET, body, sig_hex)
    except (PairingError, BadSignatureError, TypeError, ValueError):
        return False
    return True


# -- RT-X02 + RT-X04 SQLite WAL Store ---------------------------------------------------------
class DeviceMeshStore:
    """Local SQLite WAL store for thin-client pairing and two-worker crash-failover dispatch."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        clock: Callable[[], float] = time.time,
    ):
        raw_path = Path(db_path)
        _reject_links(raw_path)
        if raw_path.exists() and raw_path.is_dir():
            raw_path = raw_path / DEFAULT_DB_NAME
        _reject_links(raw_path)
        assert_local_sqlite_path(raw_path)

        raw_path.parent.mkdir(parents=True, exist_ok=True)
        _reject_links(raw_path)
        for suffix in ("-wal", "-shm"):
            sidecar = Path(f"{raw_path}{suffix}")
            if sidecar.exists() or sidecar.is_symlink():
                _reject_links(sidecar)

        self.path = raw_path
        self.busy_timeout_ms = int(busy_timeout_ms)
        self._clock = clock
        self._visual_states: dict[str, VisualModeState] = {}

        conn = self._conn()
        try:
            mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise DeviceMeshError(f"WAL mode unavailable on {self.path} (got {mode!r})")
            conn.executescript(_SCHEMA)
            cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(job_leases)").fetchall()}
            if "data_class" not in cols:
                conn.execute("ALTER TABLE job_leases ADD COLUMN data_class TEXT NOT NULL DEFAULT 'P0'")
            if "allow_p1_offload" not in cols:
                conn.execute(
                    "ALTER TABLE job_leases ADD COLUMN allow_p1_offload INTEGER NOT NULL DEFAULT 0 "
                    "CHECK (allow_p1_offload IN (0, 1))"
                )
            ch_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(pairing_challenges)").fetchall()}
            if "pairing_secret_hash" not in ch_cols:
                conn.execute("ALTER TABLE pairing_challenges ADD COLUMN pairing_secret_hash TEXT")
        finally:
            conn.close()

    def _now(self, now_ts: float | None = None) -> float:
        return float(self._clock()) if now_ts is None else _validate_finite_ts(now_ts, "now_ts")

    def _conn(self) -> sqlite3.Connection:
        _reject_links(self.path)
        for suffix in ("-wal", "-shm"):
            sidecar = Path(f"{self.path}{suffix}")
            if sidecar.exists() or sidecar.is_symlink():
                _reject_links(sidecar)
        conn = sqlite3.connect(
            str(self.path),
            timeout=self.busy_timeout_ms / 1000.0,
            isolation_level=None,
        )
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    # ---- RT-X02 Pairing -----------------------------------------------------------------
    def issue_pairing_challenge(
        self,
        device_name: str,
        device_role: str = "phone_companion",
        ttl_s: float = 120.0,
        *,
        actor: str = "user",
        guest_mode: bool = False,
        now_ts: float | None = None,
        pairing_secret_hash: str | None = None,
    ) -> dict[str, Any]:
        """Issue a single-use random 32-byte nonce pairing challenge (M3 user-only)."""
        _require_user_not_guest(actor, guest_mode)
        name = _require_nonempty_str(device_name, "device_name")
        if device_role not in VALID_DEVICE_ROLES:
            raise ValueError(
                f"invalid device_role {device_role!r}; expected one of {VALID_DEVICE_ROLES}"
            )
        ttl = _validate_finite_positive(
            ttl_s, "ttl_s", min_val=MIN_CHALLENGE_TTL_S, max_val=MAX_CHALLENGE_TTL_S
        )
        secret_hash_norm: str | None = None
        if pairing_secret_hash is not None:
            if not isinstance(pairing_secret_hash, str) or not _SHA256_HEX_RE.fullmatch(pairing_secret_hash):
                raise ValueError("pairing_secret_hash must be a 64-character lowercase hex SHA-256 digest")
            secret_hash_norm = pairing_secret_hash
        now = self._now(now_ts)
        challenge_id = f"ch_{secrets.token_hex(16)}"
        nonce = secrets.token_hex(32)
        expires_at = now + ttl

        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    "INSERT INTO pairing_challenges("
                    "challenge_id, device_name, device_role, nonce, issued_at, expires_at, consumed, pairing_secret_hash"
                    ") VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
                    (challenge_id, name, device_role, nonce, now, expires_at, secret_hash_norm),
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

        return {
            "ok": True,
            "challenge_id": challenge_id,
            "device_name": name,
            "device_role": device_role,
            "nonce": nonce,
            "issued_at": now,
            "expires_at": expires_at,
            "ttl_s": ttl,
            "hardware_tested": HARDWARE_TESTED,
            "hardware_note": HARDWARE_NOTE,
        }

    def confirm_pairing(
        self,
        challenge_id: str,
        device_id: str,
        pubkey_hex: str,
        signature_hex: str,
        *,
        now_ts: float | None = None,
        actor: str = "user",
        guest_mode: bool = False,
        pairing_secret: str | None = None,
        require_pairing_secret: bool = False,
        required_device_role: str | None = None,
    ) -> dict[str, Any]:
        """Verify secret + Ed25519 challenge signature, consume challenge (single-use), and persist device atomically."""
        _require_user_not_guest(actor, guest_mode)
        cid = _require_nonempty_str(challenge_id, "challenge_id")
        did = _require_nonempty_str(device_id, "device_id")
        sig = _require_nonempty_str(signature_hex, "signature_hex")
        pub_norm, verifier = _normalize_pubkey_hex(pubkey_hex)
        now = self._now(now_ts)

        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT challenge_id, device_name, device_role, nonce, expires_at, consumed, pairing_secret_hash "
                    "FROM pairing_challenges WHERE challenge_id = ?",
                    (cid,),
                ).fetchone()
                if row is None:
                    raise PairingError(f"unknown pairing challenge: {cid!r}")
                if int(row["consumed"]) != 0:
                    raise PairingError(f"pairing challenge already consumed (replay refused): {cid!r}")
                if now > float(row["expires_at"]):
                    raise PairingError(f"pairing challenge expired: {cid!r}")
                if required_device_role is not None and str(row["device_role"]) != required_device_role:
                    raise PairingError(
                        f"pairing challenge role mismatch: expected {required_device_role!r}, got {row['device_role']!r}"
                    )
                expected_hash = row["pairing_secret_hash"]
                if require_pairing_secret and expected_hash is None:
                    raise PairingError("pairing challenge was not issued by phone pairing protocol")
                if expected_hash is not None:
                    if not isinstance(pairing_secret, str) or not pairing_secret:
                        raise PairingError("missing pairing_secret")
                    supplied_hash = hashlib.sha256(pairing_secret.encode("utf-8")).hexdigest()
                    if not secrets.compare_digest(str(expected_hash), supplied_hash):
                        raise PairingError("invalid pairing_secret")

                signed_payload = {
                    "challenge_id": cid,
                    "device_id": did,
                    "nonce": str(row["nonce"]),
                }
                verifier.verify(DOMAIN_DEVICE_PAIR, signed_payload, sig)

                existing = conn.execute(
                    "SELECT status FROM devices WHERE device_id = ?",
                    (did,),
                ).fetchone()
                if existing is not None:
                    raise PairingError(
                        f"device_id {did!r} already registered with status={existing['status']!r}"
                    )

                conn.execute(
                    "UPDATE pairing_challenges "
                    "SET consumed = 1, consumed_at = ?, consumed_by_device_id = ? "
                    "WHERE challenge_id = ?",
                    (now, did, cid),
                )
                conn.execute(
                    "INSERT INTO devices("
                    "device_id, device_name, device_role, pubkey_hex, status, paired_at"
                    ") VALUES (?, ?, ?, ?, 'paired', ?)",
                    (did, str(row["device_name"]), str(row["device_role"]), pub_norm, now),
                )
                conn.execute("COMMIT")
                device_name = str(row["device_name"])
                device_role = str(row["device_role"])
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

        return {
            "ok": True,
            "device_id": did,
            "device_name": device_name,
            "device_role": device_role,
            "pubkey_hex": pub_norm,
            "status": "paired",
            "paired_at": now,
            "hardware_tested": HARDWARE_TESTED,
            "hardware_note": HARDWARE_NOTE,
        }

    def revoke_device(
        self,
        device_id: str,
        reason: str = "user_revoked",
        *,
        actor: str = "user",
        guest_mode: bool = False,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Immediately revoke a paired device and cancel all active leases held by it."""
        _require_user_not_guest(actor, guest_mode)
        did = _require_nonempty_str(device_id, "device_id")
        why = _require_nonempty_str(reason, "reason")
        now = self._now(now_ts)

        conn = self._conn()
        already_revoked = False
        effective_revoked_at = now
        effective_reason = why
        revoked_workers: list[str] = []
        cancelled_jobs: list[str] = []
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                dev = conn.execute(
                    "SELECT device_id, status, revoked_at, revoke_reason FROM devices WHERE device_id = ?",
                    (did,),
                ).fetchone()
                if dev is None:
                    raise PairingError(f"unknown device_id: {did!r}")

                if str(dev["status"]) == "revoked":
                    already_revoked = True
                    effective_revoked_at = (
                        float(dev["revoked_at"]) if dev["revoked_at"] is not None else now
                    )
                    effective_reason = str(dev["revoke_reason"] or why)
                    conn.execute("COMMIT")
                else:
                    conn.execute(
                        "UPDATE devices SET status = 'revoked', revoked_at = ?, revoke_reason = ? "
                        "WHERE device_id = ?",
                        (now, why, did),
                    )

                    worker_rows = conn.execute(
                        "SELECT worker_id FROM workers WHERE device_id = ?",
                        (did,),
                    ).fetchall()
                    revoked_workers = [str(r["worker_id"]) for r in worker_rows]
                    if revoked_workers:
                        conn.execute(
                            "UPDATE workers SET status = 'revoked' WHERE device_id = ?",
                            (did,),
                        )

                    target_workers = sorted(set(revoked_workers) | {did})
                    placeholders = ",".join("?" for _ in target_workers)
                    active_rows = conn.execute(
                        f"SELECT job_id FROM job_leases "
                        f"WHERE state = 'active' AND worker_id IN ({placeholders})",
                        tuple(target_workers),
                    ).fetchall()
                    cancelled_jobs = [str(r["job_id"]) for r in active_rows]
                    if cancelled_jobs:
                        conn.execute(
                            f"UPDATE job_leases "
                            f"SET state = 'cancelled', lease_token = NULL, cancel_reason = ?, expires_at = ? "
                            f"WHERE state = 'active' AND worker_id IN ({placeholders})",
                            (f"device_revoked:{why}", now, *target_workers),
                        )
                    conn.execute("DELETE FROM node_reports WHERE device_id = ?", (did,))
                    conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()
        self._visual_states.pop(did, None)

        return {
            "ok": True,
            "device_id": did,
            "status": "revoked",
            "already_revoked": already_revoked,
            "reason": effective_reason,
            "revoked_at": effective_revoked_at,
            "revoked_workers": revoked_workers,
            "cancelled_jobs": cancelled_jobs,
            "hardware_tested": HARDWARE_TESTED,
            "hardware_note": HARDWARE_NOTE,
        }

    def revoke_all_devices(
        self,
        reason: str = "user_unpair_all",
        *,
        actor: str = "user",
        guest_mode: bool = False,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Atomically unpair ALL paired devices, revoke bound workers, cancel active leases, and expire challenges."""
        _require_user_not_guest(actor, guest_mode)
        why = _require_nonempty_str(reason, "reason")
        now = self._now(now_ts)

        conn = self._conn()
        revoked_devices: list[str] = []
        revoked_workers: list[str] = []
        cancelled_jobs: list[str] = []
        expired_challenges = 0
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                dev_rows = conn.execute(
                    "SELECT device_id FROM devices WHERE status = 'paired' ORDER BY device_id"
                ).fetchall()
                revoked_devices = [str(r["device_id"]) for r in dev_rows]
                if revoked_devices:
                    conn.execute(
                        "UPDATE devices SET status = 'revoked', revoked_at = ?, revoke_reason = ? "
                        "WHERE status = 'paired'",
                        (now, why),
                    )

                worker_rows = conn.execute(
                    "SELECT worker_id FROM workers WHERE device_id IS NOT NULL AND status != 'revoked' "
                    "ORDER BY worker_id"
                ).fetchall()
                revoked_workers = [str(r["worker_id"]) for r in worker_rows]
                if revoked_workers:
                    conn.execute(
                        "UPDATE workers SET status = 'revoked' WHERE device_id IS NOT NULL AND status != 'revoked'"
                    )

                target_workers = sorted(set(revoked_workers) | set(revoked_devices))
                if target_workers:
                    placeholders = ",".join("?" for _ in target_workers)
                    active_rows = conn.execute(
                        f"SELECT job_id FROM job_leases "
                        f"WHERE state = 'active' AND worker_id IN ({placeholders}) ORDER BY job_id",
                        tuple(target_workers),
                    ).fetchall()
                    cancelled_jobs = [str(r["job_id"]) for r in active_rows]
                    if cancelled_jobs:
                        conn.execute(
                            f"UPDATE job_leases "
                            f"SET state = 'cancelled', lease_token = NULL, cancel_reason = ?, expires_at = ? "
                            f"WHERE state = 'active' AND worker_id IN ({placeholders})",
                            (f"unpair_all:{why}", now, *target_workers),
                        )

                ch_cur = conn.execute(
                    "UPDATE pairing_challenges SET consumed = 1, consumed_at = ? WHERE consumed = 0",
                    (now,),
                )
                expired_challenges = int(ch_cur.rowcount or 0)
                if revoked_devices:
                    dev_placeholders = ",".join("?" for _ in revoked_devices)
                    conn.execute(
                        f"DELETE FROM node_reports WHERE device_id IN ({dev_placeholders})",
                        tuple(revoked_devices),
                    )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()
        for revoked_id in revoked_devices:
            self._visual_states.pop(revoked_id, None)

        return {
            "ok": True,
            "reason": why,
            "revoked_at": now,
            "revoked_devices": revoked_devices,
            "revoked_workers": revoked_workers,
            "cancelled_jobs": cancelled_jobs,
            "expired_challenges": expired_challenges,
            "hardware_tested": HARDWARE_TESTED,
            "hardware_note": HARDWARE_NOTE,
        }

    def verify_device_request(
        self,
        request: Any,
        *,
        body: bytes | str | None = b"",
        headers: dict[str, Any] | None = None,
        target_port: int | None = None,
        now_ts: float | None = None,
        max_window_s: float = DEFAULT_REQUEST_WINDOW_S,
    ) -> dict[str, Any]:
        """Authenticate an off-PC signed request against a paired device with ±60s window & nonce replay table.

        Security invariants (Focus 14 / S1, S2, B5b, I1-I3):
          * Never trusts ``Tailscale-User-*`` headers for authentication.
          * Unconditionally refuses model-server API path prefixes (``/v1``, ``/api/tags``, etc.) and
            model-server ports (8080/8081/1234/11434/4000) plus raw/percent-encoded traversal/proxy paths.
          * Always verifies ``body_sha256`` against the actual body bytes (``None`` is treated as ``b""``;
            the digest check is never skipped).
          * Requires a bounded safe nonce (1-128 chars) and a live ``status='paired'`` Ed25519 device
            signature over ``(device_id, method, path, body_sha256, nonce, ts)`` under ``DOMAIN_REMOTE_REQUEST``.
          * Rejects replays via ``consumed_request_nonces`` pruned strictly by store-level retention.
          * Immediately rejects requests from revoked devices (including after ``revoke_all_devices``).
        """
        if target_port is not None:
            if isinstance(target_port, bool) or not isinstance(target_port, int):
                raise ValueError(f"invalid target_port: {target_port!r}")
            if target_port in _MODEL_SERVER_PORTS:
                raise PermissionError(
                    f"refusing remote device request targeting local model server port {target_port}"
                )

        ignored_ts_headers = sorted(
            str(k) for k in (headers or {}) if str(k).lower().startswith("tailscale-")
        )

        if not isinstance(request, dict):
            raise ValueError("request must be a dict")
        did = _require_nonempty_str(request.get("device_id"), "device_id")
        meth = _validate_request_method(request.get("method"))
        clean_path = _validate_request_path(request.get("path"))
        req_nonce = _validate_request_nonce(request.get("nonce"))
        raw_digest = request.get("body_sha256")
        if not isinstance(raw_digest, str) or not _SHA256_HEX_RE.match(raw_digest.strip().lower()):
            raise ValueError("body_sha256 must be a 64-char lowercase hex SHA-256 digest")
        digest_norm = raw_digest.strip().lower()
        actual_body = b"" if body is None else body
        actual_digest = _body_sha256_hex(actual_body)
        if not secrets.compare_digest(actual_digest, digest_norm):
            raise BadSignatureError("request body_sha256 does not match body bytes")

        sig_hex = request.get("signature_hex")
        if not isinstance(sig_hex, str) or not sig_hex.strip():
            raise BadSignatureError("request missing signature_hex")

        req_ts = _validate_finite_ts(request.get("ts"), "ts")
        if (
            isinstance(max_window_s, bool)
            or not isinstance(max_window_s, (int, float))
            or not math.isfinite(float(max_window_s))
            or float(max_window_s) < 0.0
            or float(max_window_s) > MAX_REQUEST_WINDOW_S
        ):
            raise ValueError(
                f"max_window_s must be a finite number in [0.0, {MAX_REQUEST_WINDOW_S}] (got {max_window_s!r})"
            )
        window = float(max_window_s)
        now = self._now(now_ts)

        signed_payload = {
            "device_id": did,
            "method": meth,
            "path": clean_path,
            "body_sha256": digest_norm,
            "nonce": req_nonce,
            "ts": req_ts,
        }

        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                dev = conn.execute(
                    "SELECT device_id, device_role, pubkey_hex, status FROM devices WHERE device_id = ?",
                    (did,),
                ).fetchone()
                if dev is None:
                    raise PairingError(f"unknown device_id: {did!r}")
                if str(dev["status"]) != "paired":
                    raise DeviceRevokedError(
                        f"refusing remote request from revoked device {did!r} (status={dev['status']!r})"
                    )

                _, verifier = _normalize_pubkey_hex(str(dev["pubkey_hex"]))
                verifier.verify(DOMAIN_REMOTE_REQUEST, signed_payload, sig_hex.strip())

                if abs(now - req_ts) > window:
                    raise PairingError(
                        f"remote request timestamp outside allowed window ({window}s)"
                    )

                conn.execute(
                    "DELETE FROM consumed_request_nonces WHERE req_ts < ?",
                    (now - CONSUMED_PACKET_RETENTION_S,),
                )
                already = conn.execute(
                    "SELECT 1 FROM consumed_request_nonces WHERE nonce = ?",
                    (req_nonce,),
                ).fetchone()
                if already is not None:
                    raise PairingError(f"replayed remote request nonce: {req_nonce!r}")

                conn.execute(
                    "INSERT INTO consumed_request_nonces(nonce, device_id, req_ts, seen_ts) "
                    "VALUES (?, ?, ?, ?)",
                    (req_nonce, did, req_ts, now),
                )
                conn.execute("COMMIT")
                device_role = str(dev["device_role"])
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

        return {
            "ok": True,
            "authenticated": True,
            "device_id": did,
            "device_role": device_role,
            "method": meth,
            "path": clean_path,
            "nonce": req_nonce,
            "tailscale_headers_trusted": False,
            "tailscale_headers_ignored": ignored_ts_headers,
            "hardware_tested": HARDWARE_TESTED,
            "hardware_note": HARDWARE_NOTE,
        }

    def accept_task_packet(
        self,
        packet: Any,
        *,
        now_ts: float | None = None,
        max_skew_s: float = 300.0,
    ) -> dict[str, Any]:
        """Validate a signed portable task packet against a paired device with skew and replay protection."""
        if not isinstance(packet, dict):
            raise ValueError("packet must be a dict")
        src = packet.get("source_device_id")
        if not isinstance(src, str) or not src.strip():
            raise ValueError("packet missing source_device_id")
        pid = packet.get("packet_id")
        if not isinstance(pid, str) or not pid.strip():
            raise ValueError("packet missing packet_id")
        if (
            isinstance(max_skew_s, bool)
            or not isinstance(max_skew_s, (int, float))
            or not math.isfinite(float(max_skew_s))
            or float(max_skew_s) < 0.0
            or float(max_skew_s) > MAX_ALLOWED_SKEW_S
        ):
            raise ValueError(
                f"max_skew_s must be a finite number in [0.0, {MAX_ALLOWED_SKEW_S}] (got {max_skew_s!r})"
            )
        skew_limit = float(max_skew_s)
        now = self._now(now_ts)
        src_clean = src.strip()
        pid_clean = pid.strip()

        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                dev = conn.execute(
                    "SELECT device_id, pubkey_hex, status FROM devices WHERE device_id = ?",
                    (src_clean,),
                ).fetchone()
                if dev is None:
                    raise PairingError(f"unknown source device: {src!r}")
                if str(dev["status"]) != "paired":
                    raise DeviceRevokedError(
                        f"refusing task packet from revoked device {src!r} (status={dev['status']!r})"
                    )

                raw_ts = packet.get("ts")
                if (
                    isinstance(raw_ts, bool)
                    or not isinstance(raw_ts, (int, float))
                    or not math.isfinite(float(raw_ts))
                ):
                    raise PairingError("task packet timestamp must be a finite number")
                packet_ts = float(raw_ts)

                if not verify_task_packet(packet, str(dev["pubkey_hex"])):
                    raise BadSignatureError("task packet signature verification failed")

                if abs(now - packet_ts) > skew_limit:
                    raise PairingError(
                        f"task packet timestamp outside allowed skew ({skew_limit}s)"
                    )

                # Prune replay rows strictly older than the fixed store-level retention window.
                # NEVER prune using caller-supplied max_skew_s, so a strict max_skew_s=0 call
                # cannot delete rows that a subsequent call with a larger skew window could accept.
                conn.execute(
                    "DELETE FROM consumed_packets WHERE packet_ts < ?",
                    (now - CONSUMED_PACKET_RETENTION_S,),
                )

                already = conn.execute(
                    "SELECT 1 FROM consumed_packets WHERE packet_id = ?",
                    (pid_clean,),
                ).fetchone()
                if already is not None:
                    raise PairingError("task packet replay rejected")

                try:
                    conn.execute(
                        "INSERT INTO consumed_packets(packet_id, device_id, packet_ts, seen_ts) "
                        "VALUES (?, ?, ?, ?)",
                        (pid_clean, str(dev["device_id"]), packet_ts, now),
                    )
                except sqlite3.IntegrityError as exc:
                    raise PairingError("task packet replay rejected") from exc

                conn.execute("COMMIT")
                device_id_out = str(dev["device_id"])
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

        return {
            "ok": True,
            "packet_id": packet["packet_id"],
            "task_id": packet["task_id"],
            "step_index": packet["step_index"],
            "source_device_id": device_id_out,
            "device_status": "paired",
            "seen_ts": now,
        }

    # ---- RT-X04 Node Presence Reports (in-process, Ed25519-bound) -----------------------
    def submit_node_report(
        self,
        envelope: Any,
        *,
        ttl_s: float = DEFAULT_REPORT_TTL_S,
        max_skew_s: float = DEFAULT_REQUEST_WINDOW_S,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Verify and store an Ed25519-signed node presence report strictly in-process (no sockets)."""
        if not isinstance(envelope, dict):
            raise ValueError("node report envelope must be a dict")
        if any(not isinstance(k, str) for k in envelope.keys()):
            raise ValueError("node report envelope keys must be strings")
        allowed_keys = {"device_id", "report", "nonce", "ts", "signature_hex"}
        extra_keys = sorted(k for k in envelope.keys() if k not in allowed_keys)
        if extra_keys:
            raise ValueError(f"unsupported node report envelope keys: {extra_keys}")

        did = _require_nonempty_str(envelope.get("device_id"), "device_id")
        req_nonce = _validate_request_nonce(envelope.get("nonce"))
        req_ts = _validate_finite_ts(envelope.get("ts"), "ts")
        sig_hex = envelope.get("signature_hex")
        if not isinstance(sig_hex, str) or not sig_hex.strip():
            raise BadSignatureError("node report missing signature_hex")

        ttl = _validate_finite_positive(
            ttl_s, "ttl_s", min_val=1.0, max_val=MAX_REPORT_TTL_S
        )
        if isinstance(max_skew_s, bool) or not isinstance(max_skew_s, (int, float)):
            raise ValueError(
                f"max_skew_s must be a finite number in [0.0, {MAX_REQUEST_WINDOW_S}] (got {max_skew_s!r})"
            )
        try:
            skew = float(max_skew_s)
        except OverflowError as exc:
            raise ValueError("max_skew_s overflows float") from exc
        if not math.isfinite(skew) or skew < 0.0 or skew > MAX_REQUEST_WINDOW_S:
            raise ValueError(
                f"max_skew_s must be a finite number in [0.0, {MAX_REQUEST_WINDOW_S}] (got {max_skew_s!r})"
            )

        norm_report = validate_report_payload(envelope.get("report"))
        if "device_id" in norm_report and norm_report["device_id"] != did:
            raise PairingError(
                f"node report payload device_id {norm_report['device_id']!r} "
                f"does not match authenticated device {did!r}"
            )
        now = self._now(now_ts)
        expires_at = now + ttl
        signed_body = {
            "device_id": did,
            "report": norm_report,
            "nonce": req_nonce,
            "ts": req_ts,
        }

        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                dev = conn.execute(
                    "SELECT device_id, device_role, pubkey_hex, status FROM devices WHERE device_id = ?",
                    (did,),
                ).fetchone()
                if dev is None:
                    raise PairingError(f"unknown device_id: {did!r}")
                if str(dev["status"]) != "paired":
                    raise DeviceRevokedError(
                        f"refusing node report from revoked device {did!r} (status={dev['status']!r})"
                    )
                paired_role = str(dev["device_role"])
                if "device_role" in norm_report and norm_report["device_role"] != paired_role:
                    raise PairingError(
                        f"node report device_role {norm_report['device_role']!r} "
                        f"does not match paired role {paired_role!r}"
                    )

                _, verifier = _normalize_pubkey_hex(str(dev["pubkey_hex"]))
                verifier.verify(DOMAIN_NODE_REPORT, signed_body, sig_hex.strip())

                if abs(now - req_ts) > skew:
                    raise PairingError(
                        f"node report timestamp outside allowed window ({skew}s)"
                    )

                conn.execute(
                    "DELETE FROM consumed_request_nonces WHERE req_ts < ?",
                    (now - CONSUMED_PACKET_RETENTION_S,),
                )
                already = conn.execute(
                    "SELECT 1 FROM consumed_request_nonces WHERE nonce = ?",
                    (req_nonce,),
                ).fetchone()
                if already is not None:
                    raise PairingError(f"replayed node report nonce: {req_nonce!r}")

                existing_rep = conn.execute(
                    "SELECT reported_ts FROM node_reports WHERE device_id = ?",
                    (did,),
                ).fetchone()
                if existing_rep is not None and req_ts <= float(existing_rep["reported_ts"]):
                    raise PairingError(
                        f"node report timestamp {req_ts} is not newer than last accepted report "
                        f"{float(existing_rep['reported_ts'])} for {did!r}"
                    )

                stored_report = {**norm_report, "device_id": did, "device_role": paired_role}
                stored_report_json = json.dumps(stored_report, sort_keys=True, ensure_ascii=False)
                try:
                    stored_report_json.encode("utf-8")
                except UnicodeEncodeError as exc:
                    raise ValueError("node report contains invalid UTF-8 / lone surrogate") from exc
                conn.execute(
                    "INSERT INTO consumed_request_nonces(nonce, device_id, req_ts, seen_ts) "
                    "VALUES (?, ?, ?, ?)",
                    (req_nonce, did, req_ts, now),
                )
                conn.execute(
                    "INSERT INTO node_reports(device_id, report_json, nonce, reported_ts, received_at, expires_at) "
                    "VALUES (?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(device_id) DO UPDATE SET "
                    "report_json = excluded.report_json, "
                    "nonce = excluded.nonce, "
                    "reported_ts = excluded.reported_ts, "
                    "received_at = excluded.received_at, "
                    "expires_at = excluded.expires_at",
                    (did, stored_report_json, req_nonce, req_ts, now, expires_at),
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

        return {
            "ok": True,
            "device_id": did,
            "device_role": paired_role,
            "received_at": now,
            "expires_at": expires_at,
            "ttl_s": ttl,
            "hardware_tested": HARDWARE_TESTED,
            "hardware_note": HARDWARE_NOTE,
        }

    def _compute_duties_locked(
        self,
        conn: sqlite3.Connection,
        *,
        local_report: dict[str, Any] | None = None,
        owner_overrides: dict[str, str] | None = None,
        now_ts: float,
    ) -> dict[str, Any]:
        rows = conn.execute(
            "SELECT d.device_id, d.device_role, d.status, nr.report_json, nr.expires_at "
            "FROM devices d "
            "JOIN node_reports nr ON nr.device_id = d.device_id "
            "ORDER BY d.device_id ASC"
        ).fetchall()
        # Include ALL devices (unreported paired AND revoked) so local_report never collides (N1).
        existing_ids = {
            str(r["device_id"])
            for r in conn.execute("SELECT device_id FROM devices").fetchall()
        }
        node_models: list[NodeReport] = []
        if local_report is not None:
            norm_local = validate_report_payload(local_report)
            local_id = norm_local.pop("device_id", None) or "local-host"
            norm_local.pop("device_role", None)
            if local_id in existing_ids:
                local_id = "__local_host__"
                suffix = 1
                while local_id in existing_ids:
                    local_id = f"__local_host_{suffix}__"
                    suffix += 1
            node_models.append(
                NodeReport(
                    device_id=local_id,
                    device_role="local_host",
                    fresh=True,
                    paired=True,
                    **norm_local,
                )
            )
        for row in rows:
            raw_rep = json.loads(str(row["report_json"]))
            norm_rep = validate_report_payload(raw_rep)
            norm_rep.pop("device_id", None)
            norm_rep.pop("device_role", None)
            fresh = float(row["expires_at"]) >= now_ts
            paired = str(row["status"]) == "paired"
            node_models.append(
                NodeReport(
                    device_id=str(row["device_id"]),
                    device_role=str(row["device_role"]),
                    fresh=fresh,
                    paired=paired,
                    **norm_rep,
                )
            )
        advisory = advise_mesh_duties(
            node_models,
            owner_overrides=owner_overrides,
            prev_visual_states=self._visual_states,
            now_s=max(0.0, now_ts),
            allow_remote_brain_body=(local_report is not None),
        )
        # Persist live hysteresis states in-memory across reads, then return JSON-safe dicts.
        raw_vs = advisory.get("visual_states", {})
        self._visual_states.update(raw_vs)
        advisory["visual_states"] = {
            k: {
                "mode": v.mode,
                "still_profile": v.still_profile,
                "pending_mode": v.pending_mode,
                "pending_since_s": v.pending_since_s,
            }
            for k, v in raw_vs.items()
        }
        return advisory

    def advise_duties(
        self,
        *,
        local_report: dict[str, Any] | None = None,
        owner_overrides: dict[str, str] | None = None,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Compute coordinator-advisory BRAIN/BODY/FACE duties from paired device presence reports."""
        now = self._now(now_ts)
        conn = self._conn()
        try:
            return self._compute_duties_locked(
                conn, local_report=local_report, owner_overrides=owner_overrides, now_ts=now
            )
        finally:
            conn.close()

    # ---- RT-X04 Two-Worker Lease Dispatch & Crash Failover ------------------------------
    def register_worker(
        self,
        worker_id: str,
        capabilities: Iterable[str],
        *,
        device_id: str | None = None,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Register or refresh a healthy worker node (if device_id given, must be actively paired)."""
        wid = _require_nonempty_str(worker_id, "worker_id")
        if isinstance(capabilities, (str, bytes)):
            raise ValueError("capabilities must be an iterable of strings, not a bare string")
        caps = sorted({_require_nonempty_str(c, "capability") for c in capabilities})
        if not caps:
            raise ValueError("capabilities must contain at least one capability")
        did = _require_nonempty_str(device_id, "device_id") if device_id is not None else None
        now = self._now(now_ts)

        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                prev = conn.execute(
                    "SELECT device_id, status FROM workers WHERE worker_id = ?",
                    (wid,),
                ).fetchone()
                if prev is not None and prev["device_id"] is not None:
                    prev_did = str(prev["device_id"])
                    prev_dev = conn.execute(
                        "SELECT status FROM devices WHERE device_id = ?",
                        (prev_did,),
                    ).fetchone()
                    if prev_dev is not None and str(prev_dev["status"]) != "paired":
                        raise DeviceRevokedError(
                            f"cannot re-register worker {wid!r}: bound to revoked device {prev_did!r}"
                        )
                    if did is None:
                        raise PairingError(
                            f"cannot unbind worker {wid!r} from paired device {prev_did!r}"
                        )
                    if did != prev_did:
                        raise PairingError(
                            f"cannot rebind worker {wid!r} from device {prev_did!r} to {did!r}"
                        )
                if did is not None:
                    dev = conn.execute(
                        "SELECT status FROM devices WHERE device_id = ?",
                        (did,),
                    ).fetchone()
                    if dev is None:
                        raise PairingError(f"cannot bind worker {wid!r} to unpaired device {did!r}")
                    if str(dev["status"]) != "paired":
                        raise DeviceRevokedError(
                            f"cannot bind worker {wid!r} to revoked device {did!r}"
                        )
                conn.execute(
                    "INSERT INTO workers("
                    "worker_id, capabilities_json, device_id, status, registered_at, last_heartbeat_at"
                    ") VALUES (?, ?, ?, 'healthy', ?, ?) "
                    "ON CONFLICT(worker_id) DO UPDATE SET "
                    "capabilities_json = excluded.capabilities_json, "
                    "device_id = excluded.device_id, "
                    "status = 'healthy', "
                    "last_heartbeat_at = excluded.last_heartbeat_at",
                    (wid, json.dumps(caps), did, now, now),
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

        return {
            "ok": True,
            "worker_id": wid,
            "capabilities": caps,
            "device_id": did,
            "status": "healthy",
            "registered_at": now,
        }

    def _eligible_workers(
        self,
        conn: sqlite3.Connection,
        required_capability: str,
        *,
        exclude_worker_id: str | None = None,
        now_ts: float | None = None,
        require_fresh_report: bool = False,
    ) -> list[str]:
        rows = conn.execute(
            "SELECT w.worker_id, w.capabilities_json, w.device_id, d.status AS dev_status, "
            "nr.expires_at AS nr_expires_at "
            "FROM workers w "
            "LEFT JOIN devices d ON d.device_id = w.device_id "
            "LEFT JOIN node_reports nr ON nr.device_id = w.device_id "
            "WHERE w.status = 'healthy' "
            "ORDER BY w.worker_id ASC"
        ).fetchall()
        eligible: list[str] = []
        for row in rows:
            wid = str(row["worker_id"])
            if exclude_worker_id is not None and wid == exclude_worker_id:
                continue
            if row["device_id"] is not None:
                if row["dev_status"] != "paired":
                    continue
                if row["nr_expires_at"] is not None:
                    if now_ts is not None and float(row["nr_expires_at"]) < now_ts:
                        continue
                elif require_fresh_report:
                    continue
            caps = json.loads(str(row["capabilities_json"]))
            if required_capability in caps:
                eligible.append(wid)
        return eligible

    def dispatch_job(
        self,
        job_id: str,
        payload_digest: str,
        required_capability: str,
        *,
        data_class: str | None = None,
        allow_p1_offload: bool = False,
        lease_ttl_s: float = 30.0,
        preferred_worker_id: str | None = None,
        require_fresh_report: bool = False,
        stop_latched: bool = False,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Assign a single-owner lease to a healthy capable worker; idempotent on completed jobs.

        Charter §5.1 (W4-1): untagged/None/empty and P0 jobs are strictly local and raise
        ``DataClassPolicyError``. P1 requires ``allow_p1_offload=True``. P2 is eligible.
        """
        if stop_latched:
            raise StopLatchedError("dispatch refused: stop_latched is True")
        if type(allow_p1_offload) is not bool:
            raise ValueError("allow_p1_offload must be a boolean")
        allowed_dc, dc_reason = is_offload_data_class_allowed(
            data_class, allow_p1_offload=allow_p1_offload
        )
        if not allowed_dc:
            raise DataClassPolicyError(
                f"dispatch refused ({dc_reason}): Charter §5.1 requires P0/untagged work to stay local"
            )
        dc_norm = str(data_class).strip().upper()
        p1_flag = 1 if allow_p1_offload else 0
        jid = _require_nonempty_str(job_id, "job_id")
        pdig = _require_nonempty_str(payload_digest, "payload_digest")
        req_cap = _require_nonempty_str(required_capability, "required_capability")
        ttl = _validate_finite_positive(lease_ttl_s, "lease_ttl_s", min_val=0.1, max_val=86400.0)
        pref = _require_nonempty_str(preferred_worker_id, "preferred_worker_id") if preferred_worker_id is not None else None
        now = self._now(now_ts)

        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                existing = conn.execute(
                    "SELECT * FROM job_leases WHERE job_id = ?",
                    (jid,),
                ).fetchone()
                if existing is not None:
                    state = str(existing["state"])
                    if state == "completed":
                        conn.execute("COMMIT")
                        return {
                            "ok": True,
                            "idempotent_replay": True,
                            "job_id": jid,
                            "state": "completed",
                            "worker_id": str(existing["worker_id"]),
                            "attempt": int(existing["attempt"]),
                            "result_digest": str(existing["result_digest"]),
                            "completed_at": float(existing["completed_at"]),
                            "data_class": str(existing["data_class"]),
                        }
                    if state == "cancelled":
                        cancel_reason = str(existing["cancel_reason"] or "")
                        if cancel_reason.startswith("device_revoked:"):
                            raise DeviceRevokedError(
                                f"job_id {jid!r} was cancelled due to device revocation "
                                f"({cancel_reason}); cannot revive"
                            )
                        raise StaleLeaseError(
                            f"job_id {jid!r} is cancelled ({cancel_reason or 'cancelled'}); cannot revive"
                        )
                    if state == "active" and now <= float(existing["expires_at"]):
                        if (
                            str(existing["payload_digest"]) != pdig
                            or str(existing["required_capability"]) != req_cap
                            or str(existing["data_class"]) != dc_norm
                            or bool(existing["allow_p1_offload"]) != allow_p1_offload
                        ):
                            raise DeviceMeshError(
                                f"job_id {jid!r} is already active with different payload/capability/data_class"
                            )
                        conn.execute("COMMIT")
                        return {
                            "ok": True,
                            "idempotent_replay": True,
                            "already_active": True,
                            "job_id": jid,
                            "state": "active",
                            "worker_id": str(existing["worker_id"]),
                            "lease_token": str(existing["lease_token"]),
                            "attempt": int(existing["attempt"]),
                            "leased_at": float(existing["leased_at"]),
                            "expires_at": float(existing["expires_at"]),
                            "data_class": str(existing["data_class"]),
                        }

                eligible = self._eligible_workers(
                    conn, req_cap, now_ts=now, require_fresh_report=require_fresh_report
                )
                if not eligible:
                    raise DeviceMeshError(
                        f"no healthy worker available for capability {req_cap!r}"
                    )
                chosen = pref if (pref is not None and pref in eligible) else eligible[0]
                lease_token = f"lt_{secrets.token_hex(24)}"
                expires_at = now + ttl

                if existing is None:
                    attempt = 1
                    conn.execute(
                        "INSERT INTO job_leases("
                        "job_id, payload_digest, required_capability, state, worker_id, "
                        "lease_token, attempt, lease_ttl_s, leased_at, expires_at, "
                        "data_class, allow_p1_offload"
                        ") VALUES (?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?)",
                        (jid, pdig, req_cap, chosen, lease_token, attempt, ttl, now, expires_at, dc_norm, p1_flag),
                    )
                else:
                    attempt = int(existing["attempt"]) + 1
                    conn.execute(
                        "UPDATE job_leases "
                        "SET payload_digest = ?, required_capability = ?, state = 'active', "
                        "worker_id = ?, lease_token = ?, attempt = ?, lease_ttl_s = ?, "
                        "leased_at = ?, expires_at = ?, cancel_reason = NULL, "
                        "data_class = ?, allow_p1_offload = ? "
                        "WHERE job_id = ?",
                        (pdig, req_cap, chosen, lease_token, attempt, ttl, now, expires_at, dc_norm, p1_flag, jid),
                    )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

        return {
            "ok": True,
            "idempotent_replay": False,
            "job_id": jid,
            "state": "active",
            "worker_id": chosen,
            "lease_token": lease_token,
            "attempt": attempt,
            "leased_at": now,
            "expires_at": expires_at,
            "data_class": dc_norm,
        }

    def heartbeat(
        self,
        job_id: str,
        worker_id: str,
        lease_token: str,
        *,
        extend_s: float = 30.0,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Extend an active, unexpired lease held by the matching worker and lease token."""
        jid = _require_nonempty_str(job_id, "job_id")
        wid = _require_nonempty_str(worker_id, "worker_id")
        tok = _require_nonempty_str(lease_token, "lease_token")
        ext = _validate_finite_positive(extend_s, "extend_s", min_val=0.1, max_val=86400.0)
        now = self._now(now_ts)

        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT * FROM job_leases WHERE job_id = ?",
                    (jid,),
                ).fetchone()
                if row is None:
                    raise StaleLeaseError(f"unknown job_id: {jid!r}")
                if str(row["state"]) != "active":
                    raise StaleLeaseError(
                        f"job {jid!r} is not active (state={row['state']!r})"
                    )
                if str(row["worker_id"]) != wid or not secrets.compare_digest(
                    str(row["lease_token"] or ""), tok
                ):
                    raise StaleLeaseError(f"stale or mismatched lease token for job {jid!r}")
                if now > float(row["expires_at"]):
                    raise StaleLeaseError(f"lease expired for job {jid!r}")

                wrow = conn.execute(
                    "SELECT w.status, w.device_id, d.status AS dev_status "
                    "FROM workers w LEFT JOIN devices d ON d.device_id = w.device_id "
                    "WHERE w.worker_id = ?",
                    (wid,),
                ).fetchone()
                if wrow is None or str(wrow["status"]) != "healthy" or (
                    wrow["device_id"] is not None and wrow["dev_status"] != "paired"
                ):
                    raise DeviceRevokedError(f"worker {wid!r} is not healthy/paired")

                new_expires = now + ext
                conn.execute(
                    "UPDATE job_leases SET expires_at = ? WHERE job_id = ?",
                    (new_expires, jid),
                )
                conn.execute(
                    "UPDATE workers SET last_heartbeat_at = ? WHERE worker_id = ?",
                    (now, wid),
                )
                attempt = int(row["attempt"])
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

        return {
            "ok": True,
            "job_id": jid,
            "worker_id": wid,
            "lease_token": tok,
            "attempt": attempt,
            "expires_at": new_expires,
        }

    def failover_expired_leases(
        self,
        *,
        require_fresh_report: bool = False,
        now_ts: float | None = None,
        stop_latched: bool = False,
    ) -> dict[str, Any]:
        """Reassign expired active leases strictly to a different healthy worker with a new token."""
        if stop_latched:
            raise StopLatchedError("failover refused: stop_latched is True")
        now = self._now(now_ts)
        reassigned: list[dict[str, Any]] = []
        orphaned: list[dict[str, Any]] = []

        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                expired_rows = conn.execute(
                    "SELECT * FROM job_leases "
                    "WHERE state = 'active' AND expires_at < ? "
                    "ORDER BY job_id ASC",
                    (now,),
                ).fetchall()
                for row in expired_rows:
                    jid = str(row["job_id"])
                    old_wid = str(row["worker_id"])
                    req_cap = str(row["required_capability"])
                    old_attempt = int(row["attempt"])
                    ttl = float(row["lease_ttl_s"])

                    allowed_dc, dc_reason = is_offload_data_class_allowed(
                        row["data_class"], allow_p1_offload=bool(row["allow_p1_offload"])
                    )
                    if not allowed_dc:
                        conn.execute(
                            "UPDATE job_leases "
                            "SET state = 'orphaned', lease_token = NULL, cancel_reason = ? "
                            "WHERE job_id = ?",
                            (dc_reason, jid),
                        )
                        orphaned.append(
                            {
                                "job_id": jid,
                                "previous_worker_id": old_wid,
                                "attempt": old_attempt,
                                "reason": dc_reason,
                            }
                        )
                        continue

                    candidates = self._eligible_workers(
                        conn,
                        req_cap,
                        exclude_worker_id=old_wid,
                        now_ts=now,
                        require_fresh_report=require_fresh_report,
                    )
                    if candidates:
                        new_wid = candidates[0]
                        new_attempt = old_attempt + 1
                        new_token = f"lt_{secrets.token_hex(24)}"
                        new_expires = now + ttl
                        conn.execute(
                            "UPDATE job_leases "
                            "SET worker_id = ?, lease_token = ?, attempt = ?, "
                            "leased_at = ?, expires_at = ? "
                            "WHERE job_id = ?",
                            (new_wid, new_token, new_attempt, now, new_expires, jid),
                        )
                        reassigned.append(
                            {
                                "job_id": jid,
                                "previous_worker_id": old_wid,
                                "worker_id": new_wid,
                                "attempt": new_attempt,
                                "lease_token": new_token,
                                "leased_at": now,
                                "expires_at": new_expires,
                            }
                        )
                    else:
                        conn.execute(
                            "UPDATE job_leases "
                            "SET state = 'orphaned', lease_token = NULL "
                            "WHERE job_id = ?",
                            (jid,),
                        )
                        orphaned.append(
                            {
                                "job_id": jid,
                                "previous_worker_id": old_wid,
                                "attempt": old_attempt,
                                "reason": "no_alternate_healthy_worker",
                            }
                        )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

        return {
            "ok": True,
            "checked_at": now,
            "reassigned": reassigned,
            "orphaned": orphaned,
            "reassigned_count": len(reassigned),
            "orphaned_count": len(orphaned),
        }

    def complete_job(
        self,
        job_id: str,
        worker_id: str,
        lease_token: str,
        result_digest: str,
        *,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Complete a leased job iff worker_id + lease_token match current active unexpired owner."""
        jid = _require_nonempty_str(job_id, "job_id")
        wid = _require_nonempty_str(worker_id, "worker_id")
        tok = _require_nonempty_str(lease_token, "lease_token")
        rdig = _require_nonempty_str(result_digest, "result_digest")
        now = self._now(now_ts)

        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT * FROM job_leases WHERE job_id = ?",
                    (jid,),
                ).fetchone()
                if row is None:
                    raise StaleLeaseError(f"unknown job_id: {jid!r}")
                if str(row["state"]) != "active":
                    raise StaleLeaseError(
                        f"job {jid!r} cannot be completed from state {row['state']!r}"
                    )
                if str(row["worker_id"]) != wid or not secrets.compare_digest(
                    str(row["lease_token"] or ""), tok
                ):
                    raise StaleLeaseError(
                        f"stale lease rejected for job {jid!r} from worker {wid!r}"
                    )
                if now > float(row["expires_at"]):
                    raise StaleLeaseError(
                        f"expired lease rejected for job {jid!r} from worker {wid!r}"
                    )

                wrow = conn.execute(
                    "SELECT w.status, w.device_id, d.status AS dev_status "
                    "FROM workers w LEFT JOIN devices d ON d.device_id = w.device_id "
                    "WHERE w.worker_id = ?",
                    (wid,),
                ).fetchone()
                if wrow is None or str(wrow["status"]) != "healthy" or (
                    wrow["device_id"] is not None and wrow["dev_status"] != "paired"
                ):
                    raise DeviceRevokedError(f"worker {wid!r} is not healthy/paired")

                conn.execute(
                    "UPDATE job_leases "
                    "SET state = 'completed', completed_at = ?, result_digest = ? "
                    "WHERE job_id = ?",
                    (now, rdig, jid),
                )
                attempt = int(row["attempt"])
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()

        return {
            "ok": True,
            "job_id": jid,
            "state": "completed",
            "worker_id": wid,
            "attempt": attempt,
            "result_digest": rdig,
            "completed_at": now,
        }

    def status(
        self,
        *,
        local_report: dict[str, Any] | None = None,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Return read-only mesh snapshot with mandatory D-PHONE honesty fields and advisory duties."""
        now = self._now(now_ts)
        conn = self._conn()
        try:
            dev_rows = conn.execute(
                "SELECT d.device_id, d.device_name, d.device_role, d.pubkey_hex, d.status, "
                "d.paired_at, d.revoked_at, d.revoke_reason, "
                "nr.received_at AS nr_received_at, nr.expires_at AS nr_expires_at "
                "FROM devices d "
                "LEFT JOIN node_reports nr ON nr.device_id = d.device_id "
                "ORDER BY d.device_id ASC"
            ).fetchall()
            wrk_rows = conn.execute(
                "SELECT worker_id, capabilities_json, device_id, status, "
                "registered_at, last_heartbeat_at "
                "FROM workers ORDER BY worker_id ASC"
            ).fetchall()
            lease_rows = conn.execute(
                "SELECT job_id, payload_digest, required_capability, state, worker_id, "
                "attempt, lease_ttl_s, leased_at, expires_at, completed_at, "
                "result_digest, cancel_reason, data_class "
                "FROM job_leases ORDER BY job_id ASC"
            ).fetchall()
            duties = self._compute_duties_locked(conn, local_report=local_report, now_ts=now)
        finally:
            conn.close()

        duty_map = duties.get("assignments", {})
        devices: list[dict[str, Any]] = []
        for r in dev_rows:
            did = str(r["device_id"])
            st = str(r["status"])
            recv_at = r["nr_received_at"]
            exp_at = r["nr_expires_at"]
            has_report = recv_at is not None and exp_at is not None
            report_age_s = round(max(0.0, now - float(recv_at)), 3) if has_report else None
            report_fresh = bool(st == "paired" and has_report and float(exp_at) >= now)
            advice = duty_map.get(did)
            devices.append(
                {
                    "device_id": did,
                    "device_name": str(r["device_name"]),
                    "device_role": str(r["device_role"]),
                    "pubkey_hex": str(r["pubkey_hex"]),
                    "status": st,
                    "paired_at": float(r["paired_at"]),
                    "revoked_at": float(r["revoked_at"]) if r["revoked_at"] is not None else None,
                    "revoke_reason": r["revoke_reason"],
                    "report_age_s": report_age_s,
                    "report_fresh": report_fresh,
                    "report_expires_at": float(exp_at) if has_report else None,
                    "advised_duties": list(advice["duties"]) if advice is not None else [],
                    "advised_visual_mode": advice["visual_mode"] if advice is not None else None,
                    "provenance": "paired-device" if st == "paired" else "revoked-device",
                }
            )
        workers = [
            {
                "worker_id": str(r["worker_id"]),
                "capabilities": json.loads(str(r["capabilities_json"])),
                "device_id": r["device_id"],
                "status": str(r["status"]),
                "registered_at": float(r["registered_at"]),
                "last_heartbeat_at": float(r["last_heartbeat_at"]),
            }
            for r in wrk_rows
        ]
        leases = [dict(r) for r in lease_rows]

        return {
            "ok": True,
            "devices": devices,
            "workers": workers,
            "leases": leases,
            "duties": duties,
            "hardware_tested": HARDWARE_TESTED,
            "hardware_note": HARDWARE_NOTE,
        }

    def list_offload_candidates(
        self,
        *,
        required_capability: str | None = None,
        now_ts: float | None = None,
    ) -> list[dict[str, Any]]:
        """Return read-only remote offload candidates joined with paired devices and presence reports.

        Workers without a bound ``device_id`` are treated as local-only and excluded from remote offload.
        """
        req_cap = _require_nonempty_str(required_capability, "required_capability") if required_capability is not None else None
        now = self._now(now_ts)
        conn = self._conn()
        try:
            rows = conn.execute(
                "SELECT w.worker_id, w.capabilities_json, w.device_id, w.status AS worker_status, "
                "d.device_role, d.status AS dev_status, nr.report_json, nr.expires_at "
                "FROM workers w "
                "LEFT JOIN devices d ON d.device_id = w.device_id "
                "LEFT JOIN node_reports nr ON nr.device_id = w.device_id "
                "WHERE w.status = 'healthy' AND w.device_id IS NOT NULL "
                "ORDER BY w.worker_id ASC"
            ).fetchall()
        finally:
            conn.close()

        out: list[dict[str, Any]] = []
        for row in rows:
            caps = json.loads(str(row["capabilities_json"]))
            if req_cap is not None and req_cap not in caps:
                continue
            paired = str(row["dev_status"]) == "paired"
            exp_at = row["expires_at"]
            fresh = bool(paired and exp_at is not None and float(exp_at) >= now)
            rep: dict[str, Any] = {}
            if row["report_json"] is not None:
                try:
                    parsed = json.loads(str(row["report_json"]))
                    if isinstance(parsed, dict):
                        rep = parsed
                except ValueError:
                    rep = {}
            out.append(
                {
                    "worker_id": str(row["worker_id"]),
                    "device_id": str(row["device_id"]),
                    "device_role": str(row["device_role"] or ""),
                    "paired": paired,
                    "fresh": fresh,
                    "is_mobile": bool(rep.get("is_mobile", False)),
                    "is_wearable": bool(rep.get("is_wearable", False)),
                    "bits_per_s": rep.get("bandwidth_bps"),
                    "rtt_s": rep.get("rtt_s"),
                    "capabilities": caps,
                }
            )
        return out


def collect_local_host_report(
    *,
    has_screen: bool = True,
    disk_path: str | Path | None = None,
    gpu_reader: Callable[[], dict[str, Any] | None] | None = None,
    psutil_mod: Any = None,
) -> dict[str, Any]:
    """Read local PC hardware telemetry into a validated NodeReport dict (zero sockets, no fake VRAM).

    Never raises if ``pynvml`` or ``psutil`` is absent or unreadable. Unknown GPU VRAM stays ``0.0``.
    Desktop/mains hosts keep ``battery_pct=None``; only unplugged laptops report battery percentage.
    """
    gib = float(1024 ** 3)
    vram_gb = 0.0
    thermal_penalty = 0.0

    gpu_info: dict[str, Any] | None = None
    if gpu_reader is not None:
        try:
            res = gpu_reader()
            if isinstance(res, dict):
                gpu_info = res
        except Exception:  # noqa: BLE001 - unreadable GPU stays unknown (0.0), never crashes
            gpu_info = None
    else:
        try:
            import pynvml as nv  # type: ignore

            nv.nvmlInit()
            handle = nv.nvmlDeviceGetHandleByIndex(0)
            mem = nv.nvmlDeviceGetMemoryInfo(handle)
            temp_c: float | None = None
            try:
                temp_c = float(nv.nvmlDeviceGetTemperature(handle, nv.NVML_TEMPERATURE_GPU))
            except Exception:  # noqa: BLE001 - optional thermal reading
                temp_c = None
            gpu_info = {"total_bytes": float(mem.total), "temp_c": temp_c}
        except Exception:  # noqa: BLE001 - no NVIDIA GPU or driver unavailable
            gpu_info = None

    def _safe_float(raw: Any) -> float | None:
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            return None
        try:
            fval = float(raw)
        except (OverflowError, ValueError, TypeError):
            return None
        return fval if math.isfinite(fval) else None

    if gpu_info is not None:
        ftotal = _safe_float(gpu_info.get("total_bytes"))
        fvram = _safe_float(gpu_info.get("vram_gb"))
        if ftotal is not None and ftotal > 0.0:
            vram_gb = round(min(2048.0, ftotal / gib), 3)
        elif fvram is not None and fvram >= 0.0:
            vram_gb = round(min(2048.0, fvram), 3)
        ftemp = _safe_float(gpu_info.get("temp_c"))
        if ftemp is not None:
            thermal_penalty = round(max(0.0, min(1.0, (ftemp - 55.0) / 35.0)), 3)

    ps = psutil_mod
    if ps is None:
        try:
            import psutil as _psutil  # type: ignore

            ps = _psutil
        except Exception:  # noqa: BLE001 - optional dependency
            ps = None

    ram_gb = 0.0
    mem_headroom_norm: float | None = None
    battery_pct: float | None = None
    if ps is not None:
        try:
            vm = ps.virtual_memory()
            total_b = _safe_float(vm.total)
            avail_b = _safe_float(vm.available)
            if total_b is not None and total_b > 0.0:
                ram_gb = round(min(16384.0, total_b / gib), 3)
                if avail_b is not None:
                    mem_headroom_norm = round(max(0.0, min(1.0, avail_b / total_b)), 4)
        except Exception:  # noqa: BLE001 - unreadable RAM stays 0.0 / None
            ram_gb = 0.0
            mem_headroom_norm = None
        try:
            batt = ps.sensors_battery()
            if batt is not None and getattr(batt, "power_plugged", None) is False:
                pct = _safe_float(batt.percent)
                if pct is not None:
                    battery_pct = round(max(0.0, min(100.0, pct)), 2)
        except Exception:  # noqa: BLE001 - desktops commonly lack battery sensors
            battery_pct = None

    cpu_cores = max(1, min(4096, int(os.cpu_count() or 1)))
    disk_free_gb = 0.0
    try:
        target = str(disk_path) if disk_path is not None else str(Path(__file__).resolve().anchor or "/")
        usage = shutil.disk_usage(target)
        dfree = _safe_float(usage.free)
        if dfree is not None and dfree >= 0.0:
            disk_free_gb = round(min(1_000_000.0, dfree / gib), 3)
    except Exception:  # noqa: BLE001 - unreadable disk stays 0.0
        disk_free_gb = 0.0

    raw: dict[str, Any] = {
        "device_role": "local_host",
        "vram_gb": vram_gb,
        "ram_gb": ram_gb,
        "cpu_cores": cpu_cores,
        "disk_free_gb": disk_free_gb,
        "has_screen": bool(has_screen),
        "is_mobile": False,
        "is_wearable": False,
        "battery_pct": battery_pct,
        "thermal_penalty": thermal_penalty,
    }
    if mem_headroom_norm is not None:
        raw["mem_headroom_norm"] = mem_headroom_norm
    return validate_report_payload(raw)


__all__ = [
    "CONSUMED_PACKET_RETENTION_S",
    "DATA_CLASS_MAX",
    "DEFAULT_DB_NAME",
    "DEFAULT_REPORT_TTL_S",
    "DOMAIN_DEVICE_PAIR",
    "DOMAIN_NODE_REPORT",
    "DOMAIN_TASK_PACKET",
    "DeviceMeshError",
    "DeviceMeshStore",
    "DeviceRevokedError",
    "HANDSFREE_LEVEL",
    "HARDWARE_NOTE",
    "HARDWARE_TESTED",
    "MAX_ALLOWED_SKEW_S",
    "MAX_CHALLENGE_TTL_S",
    "MAX_REPORT_TTL_S",
    "MIN_CHALLENGE_TTL_S",
    "PairingError",
    "StaleLeaseError",
    "StopLatchedError",
    "UnsafePathError",
    "VALID_DEVICE_ROLES",
    "collect_local_host_report",
    "sign_node_report",
    "sign_task_packet",
    "verify_task_packet",
]
