"""Focus 12 Wave 1 — Lane 3 (`W13`): Weight Foundry & LoRA Adapter Admission / Gated Serving Engine.

Spec v4 §5.1, §7.1 W13, U25, DEC-26, DEC-27, T15, AX10, D10, D-LOCAL-MODEL-QWEN4:
- Strict honesty: always reports ``hardware_live_trained=False`` and never fabricates trained
  weights; live LoRA weight training is deferred.
- Supply-chain admission security (DEC-26 / DEC-27):
  - Format allowlist: ONLY ``.safetensors`` (valid 8-byte little-endian header length + UTF-8 JSON
    tensor metadata with bounded offsets) and ``.gguf`` (valid ``b"GGUF"`` magic + header).
    Unconditionally refuses ``.pt``, ``.pth``, ``.bin``, ``.pkl``, ``.pickle``, ``.ckpt``,
    ``.onnx``, spoofed/corrupt headers, and ``trust_remote_code=True``.
  - License gate: requires an allowlisted SPDX license (``Apache-2.0``, ``MIT``, ``BSD-3-Clause``,
    ``BSD-2-Clause``, ``ISC``, ``CC-BY-4.0``) AND refuses any adapter targeting a license-blocked
    seat (specifically ``long_context_video`` / ``Qwen4-35B-A3B`` while
    ``drafter_license_cleared=False`` in ``MODEL_SEATS``).
  - Non-symlink / non-junction artifact verification and real streaming SHA-256 digesting from
    a single opened file descriptor, pinning exact ``base_model_id``, ``base_model_sha256``,
    ``adapter_sha256``, and ``eval_receipt_sha256``.
- VRAM budget & seat fit check (B4 / B7 / 16 GB RTX 5070 Ti):
  - Validates ``base_vram_mib + adapter_vram_mib`` stays within ``SAFE_VRAM_CEILING_GIB``
    (14.7 GiB) and preserves ``>= MIN_FREE_VRAM_MIB`` (2048 MiB) free headroom.
- Durable SQLite WAL registry (``v4_adapter_foundry.sqlite``, ``synchronous=FULL``,
  ``BEGIN IMMEDIATE``, ``busy_timeout=30000``, ``assert_local_sqlite_path``, ``_reject_links``):
  - Adapters register only in ``REGISTERED`` (never directly ``SERVING``).
  - Promotion to ``SERVING`` strictly requires a domain-separated Ed25519 user-signed grant
    (``DOMAIN_ADAPTER_PROMOTE``), replay-protected in ``adapter_grants``, with pre-promotion
    on-disk re-hashing to block post-registration tampering (``AdapterTamperError``).
  - Automatic regression demotion (B5) demotes ``SERVING`` -> ``DEMOTED`` and restores
    ``previous_adapter_id`` if valid and untampered, else falls back to ``base_model_only``.
  - Revocation permanently marks ``REVOKED``, removes from serving, and refuses re-promotion.
- Zero network calls, zero auto-signing inside ``AdapterFoundryRegistry``.
"""
from __future__ import annotations

import errno
import hashlib
import json
import math
import os
import re
import sqlite3
import stat
import struct
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

try:
    from .model_fit_trial import (
        MIN_FREE_VRAM_MIB,
        MODEL_SEATS,
        SAFE_VRAM_CEILING_GIB,
    )
except ImportError:  # pragma: no cover - top-level import fallback
    from scaffold.gateway.model_fit_trial import (
        MIN_FREE_VRAM_MIB,
        MODEL_SEATS,
        SAFE_VRAM_CEILING_GIB,
    )

try:
    from ..v4_governance.sqlite_ledger import assert_local_sqlite_path
    from ..v4_governance.trust_ladder import (
        BadSignatureError,
        DOMAIN_EPISODE,
        DOMAIN_STORE_WRITE,
        DOMAIN_USER_GRANT,
        Ed25519Signer,
        Ed25519Verifier,
        StoreWriteRejected,
        _is_link,
        canonical_bytes,
    )
except ImportError:  # pragma: no cover - top-level import fallback
    from scaffold.v4_governance.sqlite_ledger import assert_local_sqlite_path
    from scaffold.v4_governance.trust_ladder import (
        BadSignatureError,
        DOMAIN_EPISODE,
        DOMAIN_STORE_WRITE,
        DOMAIN_USER_GRANT,
        Ed25519Signer,
        Ed25519Verifier,
        StoreWriteRejected,
        _is_link,
        canonical_bytes,
    )

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

HARDWARE_LIVE_TRAINED = False
HARDWARE_NOTE = (
    "W13 contract, admission, VRAM budget & Ed25519 gated-serving verified; "
    "live LoRA weight training deferred"
)

DEFAULT_DB_NAME = "v4_adapter_foundry.sqlite"
DEFAULT_BUSY_TIMEOUT_MS = 30_000
DEFAULT_GPU_VRAM_MIB = 16_384.0  # 16 GB RTX 5070 Ti nominal VRAM ceiling
RTX_5070_TI_VRAM_MIB = DEFAULT_GPU_VRAM_MIB
MIN_ADAPTER_VRAM_MIB = 0.01
MAX_GRANT_TTL_S = 86_400
MAX_GRANT_CLOCK_SKEW_S = 60
MAX_ADAPTER_ARTIFACT_BYTES = 4 * 1024 * 1024 * 1024  # 4 GiB hard upper bound
MAX_SAFETENSORS_HEADER_BYTES = 16 * 1024 * 1024  # 16 MiB JSON header cap
MAX_GGUF_TENSORS = 100_000
MAX_GGUF_KV_COUNT = 100_000
MAX_GGUF_STRING_BYTES = 1_048_576  # 1 MiB per GGUF string value
MAX_GGUF_KEY_BYTES = 1_024         # 1 KiB per GGUF metadata key / tensor name
MAX_GGUF_ARRAY_DEPTH = 4
MAX_GGUF_ARRAY_ELEMENTS = 1_000_000
MAX_GGUF_ALIGNMENT = 4096
DEFAULT_GGUF_ALIGNMENT = 32
MAX_GGUF_DIMS = 8
MAX_GGML_TYPE_ID = 39              # Standard GGML tensor type enum upper bound (0..39)
MAX_LORA_RANK = 256
GGUF_MAGIC = b"GGUF"
GGUF_SUPPORTED_VERSIONS: frozenset[int] = frozenset({2, 3})

# Domain-separated from store-write, user-grant, episode, and reforge-grant domains.
DOMAIN_ADAPTER_PROMOTE = b"hive.v4.adapter-promote\x00"
_DOMAIN_REFORGE_GRANT_BYTES = b"hive.v4.reforge-r3-grant\x00"
assert DOMAIN_ADAPTER_PROMOTE not in (
    DOMAIN_STORE_WRITE,
    DOMAIN_USER_GRANT,
    DOMAIN_EPISODE,
    _DOMAIN_REFORGE_GRANT_BYTES,
)

ALLOWED_ARTIFACT_EXTENSIONS: frozenset[str] = frozenset({".safetensors", ".gguf"})
FORBIDDEN_ARTIFACT_EXTENSIONS: frozenset[str] = frozenset(
    {".pt", ".pth", ".bin", ".pkl", ".pickle", ".ckpt", ".onnx"}
)

ALLOWED_SPDX_LICENSES: frozenset[str] = frozenset(
    {
        "Apache-2.0",
        "MIT",
        "BSD-3-Clause",
        "BSD-2-Clause",
        "ISC",
        "CC-BY-4.0",
    }
)

ADAPTER_STATES: tuple[str, ...] = ("REGISTERED", "SERVING", "DEMOTED", "REVOKED")
BASE_MODEL_ONLY = "base_model_only"

# Conservative spec-level base seat VRAM estimates (GiB) used when MODEL_SEATS omits vram_8k_gib.
# These are static budget ceilings (not live GPU measurements).
SEAT_BASE_VRAM_GIB_DEFAULTS: dict[str, float] = {
    "evicted_on_demand": 14.9,
    "overnight_dreaming": 3.5,
    "daily_coexistence": 3.2,
    "heavy_reasoning": 13.0,
    "long_context_video": 13.0,
    "local_embeddings": 0.6,
}

_SAFETENSORS_DTYPE_BYTES: dict[str, int] = {
    "BOOL": 1,
    "U8": 1,
    "I8": 1,
    "F8_E5M2": 1,
    "F8_E4M3": 1,
    "I16": 2,
    "U16": 2,
    "F16": 2,
    "BF16": 2,
    "I32": 4,
    "U32": 4,
    "F32": 4,
    "I64": 8,
    "U64": 8,
    "F64": 8,
}
_VALID_SAFETENSORS_DTYPES: frozenset[str] = frozenset(_SAFETENSORS_DTYPE_BYTES.keys())

_GGUF_SCALAR_FORMATS: dict[int, tuple[str, int]] = {
    0: ("<B", 1),   # UINT8
    1: ("<b", 1),   # INT8
    2: ("<H", 2),   # UINT16
    3: ("<h", 2),   # INT16
    4: ("<I", 4),   # UINT32
    5: ("<i", 4),   # INT32
    6: ("<f", 4),   # FLOAT32
    7: ("<B", 1),   # BOOL
    10: ("<Q", 8),  # UINT64
    11: ("<q", 8),  # INT64
    12: ("<d", 8),  # FLOAT64
}
_GGUF_INT_TYPES: frozenset[int] = frozenset({0, 1, 2, 3, 4, 5, 10, 11})
_GGUF_TYPE_STRING = 8
_GGUF_TYPE_ARRAY = 9
_GGUF_VALID_TYPES: frozenset[int] = frozenset(range(13))

_UNSAFE_METADATA_MARKERS: tuple[str, ...] = (
    "__reduce__",
    "__reduce_ex__",
    "os.system",
    "subprocess.",
    "eval(",
    "exec(",
    "importlib",
)

_SHA256_LOWER_RE = re.compile(r"[0-9a-f]{64}")
_CANONICAL_SIG_HEX_RE = re.compile(r"[0-9a-f]{128}")
_ADAPTER_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
_MODULE_NAME_RE = re.compile(r"[A-Za-z0-9_.*-]{1,128}")

_GRANT_PAYLOAD_KEYS: tuple[str, ...] = (
    "adapter_id",
    "adapter_sha256",
    "base_seat_id",
    "base_model_id",
    "base_model_sha256",
    "eval_receipt_sha256",
    "issued_at",
    "expires_at",
)
_GRANT_ALL_KEYS: frozenset[str] = frozenset((*_GRANT_PAYLOAD_KEYS, "sig_hex"))

_BOUND_TXN_FIELDS: tuple[str, ...] = (
    "adapter_id",
    "base_seat_id",
    "base_model_id",
    "base_model_sha256",
    "artifact_path",
    "artifact_format",
    "artifact_size_bytes",
    "adapter_sha256",
    "spdx_license",
    "adapter_vram_mib",
    "eval_receipt_sha256",
    "state",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS adapters (
    adapter_id          TEXT PRIMARY KEY,
    base_seat_id        TEXT NOT NULL,
    base_model_id       TEXT NOT NULL,
    base_model_sha256   TEXT NOT NULL,
    artifact_path       TEXT NOT NULL,
    artifact_format     TEXT NOT NULL CHECK (artifact_format IN ('safetensors', 'gguf')),
    artifact_size_bytes INTEGER NOT NULL CHECK (artifact_size_bytes > 0),
    adapter_sha256      TEXT NOT NULL,
    spdx_license        TEXT NOT NULL,
    adapter_vram_mib    REAL NOT NULL CHECK (adapter_vram_mib > 0),
    base_vram_mib       REAL NOT NULL CHECK (base_vram_mib >= 0),
    projected_vram_mib  REAL NOT NULL CHECK (projected_vram_mib > 0),
    rank                INTEGER NOT NULL CHECK (rank > 0),
    target_modules_json TEXT NOT NULL,
    eval_receipt_sha256 TEXT NOT NULL,
    state               TEXT NOT NULL CHECK (state IN ('REGISTERED', 'SERVING', 'DEMOTED', 'REVOKED')),
    previous_adapter_id TEXT,
    actor               TEXT NOT NULL,
    registered_utc      REAL NOT NULL,
    promoted_utc        REAL,
    demoted_utc         REAL,
    revoked_utc         REAL,
    status_reason       TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_adapters_one_serving_per_seat
    ON adapters(base_seat_id) WHERE state = 'SERVING';
CREATE TABLE IF NOT EXISTS adapter_grants (
    sig_hex             TEXT PRIMARY KEY,
    grant_digest        TEXT NOT NULL UNIQUE,
    adapter_id          TEXT NOT NULL,
    adapter_sha256      TEXT NOT NULL,
    base_seat_id        TEXT NOT NULL DEFAULT '',
    base_model_id       TEXT NOT NULL DEFAULT '',
    base_model_sha256   TEXT NOT NULL,
    eval_receipt_sha256 TEXT NOT NULL DEFAULT '',
    used_utc            REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS adapter_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    adapter_id  TEXT NOT NULL,
    event       TEXT NOT NULL,
    from_state  TEXT,
    to_state    TEXT,
    actor       TEXT NOT NULL,
    detail_json TEXT NOT NULL,
    ts_utc      REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS revoked_registry (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    adapter_id      TEXT NOT NULL,
    artifact_sha256 TEXT NOT NULL,
    reason          TEXT NOT NULL,
    actor           TEXT NOT NULL,
    revoked_utc     REAL NOT NULL,
    UNIQUE(adapter_id, artifact_sha256)
);
CREATE INDEX IF NOT EXISTS idx_revoked_registry_adapter_id
    ON revoked_registry(adapter_id);
CREATE INDEX IF NOT EXISTS idx_revoked_registry_artifact_sha256
    ON revoked_registry(artifact_sha256);
"""


# -- Exceptions -------------------------------------------------------------------------------
class AdapterFoundryError(Exception):
    """Base exception for W13 Adapter Foundry operations."""


class AdapterRefused(PermissionError, AdapterFoundryError):
    """Operation refused by Charter M3, guest mode, stop latch, symlink guard, or lifecycle state."""


class AdapterAdmissionError(ValueError, AdapterFoundryError):
    """Adapter failed supply-chain, format, license, metadata, or VRAM admission checks."""


class AdapterFormatError(AdapterAdmissionError):
    """Adapter artifact uses a forbidden extension, spoofed/corrupt header, or unsafe code-exec flag."""


class AdapterLicenseError(AdapterAdmissionError):
    """Adapter SPDX license is not allowlisted or target base seat is license-blocked."""


class AdapterVramBudgetError(AdapterAdmissionError):
    """Adapter + base seat(s) exceeds RTX 5070 Ti VRAM ceiling or breaches MIN_FREE_VRAM_MIB headroom."""


VramBudgetExceededError = AdapterVramBudgetError


class AdapterGrantError(StoreWriteRejected, AdapterFoundryError):
    """Ed25519 promotion grant is missing, malformed, forged, wrong-domain, expired, mismatched, or replayed."""


class AdapterTamperError(AdapterRefused):
    """On-disk adapter artifact was modified, corrupted, deleted, or swapped since registration."""


# -- Low-level validation & filesystem helpers ------------------------------------------------
def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_finite_number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def _reject_json_constant(token: str) -> Any:
    raise AdapterFormatError(f"non-finite JSON constant prohibited in safetensors header: {token}")


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, val in pairs:
        if key in obj:
            raise AdapterFormatError(f"duplicate JSON key prohibited in safetensors header: {key!r}")
        obj[key] = val
    return obj


def _validate_sha256_hex(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str) or _SHA256_LOWER_RE.fullmatch(value) is None:
        raise AdapterAdmissionError(
            f"{field_name} must be a canonical 64-char lowercase hex SHA-256 digest, got {value!r}"
        )
    return value


def _path_or_ancestor_is_link(path: Path) -> Path | None:
    """Return the first symlink or Windows junction/reparse point in path or any ancestor, else None."""
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    for q in (path, *path.parents):
        if q.is_symlink() or os.path.islink(q):
            return q
        try:
            st = os.lstat(q)
        except FileNotFoundError:
            continue
        except OSError:
            return q
        if stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & reparse_attr):
            return q
        if _is_link(q):
            return q
    return None


def _reject_links(path: Path) -> None:
    """Fail closed on symlinks, Windows junctions/reparse points, or directory targets."""
    link = _path_or_ancestor_is_link(path)
    if link is not None:
        raise AdapterRefused(f"symlink/junction refused: {link}")
    if path.exists() and path.is_dir():
        raise AdapterFormatError(f"path points to a directory, expected regular file: {path}")


def _validate_artifact_path_input(artifact_path: str | Path) -> Path:
    if not isinstance(artifact_path, (str, Path)):
        raise AdapterFormatError(f"artifact_path must be str or Path, got {type(artifact_path).__name__}")
    raw = str(artifact_path)
    if not raw or not raw.strip():
        raise AdapterFormatError("artifact_path must be non-empty")
    if "\x00" in raw or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise AdapterFormatError(f"artifact_path contains prohibited NUL/control characters: {raw!r}")

    norm_slashes = raw.replace("\\", "/")
    raw_upper = raw.upper()
    norm_upper = norm_slashes.upper()

    # Reject Windows device / extended-length / NT object prefixes BEFORE any path resolution.
    if (
        norm_upper.startswith(("//?/", "//./", "/??/"))
        or raw_upper.startswith(("\\\\?\\", "\\\\.\\", "\\??\\"))
        or "GLOBALROOT" in raw_upper
    ):
        raise AdapterFormatError(f"artifact_path device/extended prefix refused: {raw!r}")

    # Reject UNC network paths (\\server\share, //server/share, \/..., /\...).
    if norm_slashes.startswith("//"):
        raise AdapterFormatError(f"artifact_path UNC network path refused: {raw!r}")

    # Reject Alternate Data Stream (ADS) colons or any colon beyond a valid Windows drive prefix (e.g. C:\ or C:/).
    has_drive_prefix = (
        len(raw) >= 3
        and raw[0].isascii()
        and raw[0].isalpha()
        and raw[1] == ":"
        and raw[2] in ("\\", "/")
    )
    colon_check_tail = raw[2:] if has_drive_prefix else raw
    if ":" in colon_check_tail:
        raise AdapterFormatError(f"artifact_path contains prohibited colon / ADS specifier: {raw!r}")

    # Reject ANY parent-directory traversal ('..') path segment BEFORE resolving.
    segments = re.split(r"[\\/]", raw)
    if any(seg == ".." for seg in segments):
        raise AdapterFormatError(f"artifact_path contains prohibited '..' parent traversal segment: {raw!r}")

    abs_str = os.path.abspath(raw)
    abs_norm = abs_str.replace("\\", "/")
    if (
        abs_norm.startswith("//")
        or abs_norm.upper().startswith(("//?/", "//./", "/??/"))
        or "GLOBALROOT" in abs_str.upper()
    ):
        raise AdapterFormatError(f"resolved artifact_path uses prohibited UNC/device prefix: {abs_str!r}")
    return Path(abs_str)


# -- Artifact inspection (safetensors & GGUF magic/header + single-FD SHA-256) ----------------
def _looks_like_archive_or_unsafe_serialization(head: bytes) -> str | None:
    if head.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        return "ZIP/PyTorch archive magic bytes refused"
    if len(head) >= 2 and head[0] == 0x80 and head[1] in (2, 3, 4, 5):
        return "unsafe binary serialization protocol magic bytes refused"
    return None


def _validate_safetensors_header(header_bytes: bytes, data_section_size: int) -> dict[str, Any]:
    if b"\x00" in header_bytes:
        raise AdapterFormatError("safetensors header contains prohibited NUL byte")
    try:
        header_text = header_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise AdapterFormatError("safetensors header is not valid UTF-8") from exc

    try:
        header_obj = json.loads(
            header_text,
            parse_constant=_reject_json_constant,
            object_pairs_hook=_reject_duplicate_json_keys,
        )
    except AdapterFormatError:
        raise
    except (ValueError, TypeError) as exc:
        raise AdapterFormatError(f"safetensors header is not valid JSON: {exc}") from exc

    if not isinstance(header_obj, dict) or not header_obj:
        raise AdapterFormatError("safetensors header must be a non-empty JSON object")

    tensor_count = 0
    metadata_keys: list[str] = []
    intervals: list[tuple[int, int, str]] = []
    for key, val in header_obj.items():
        if not isinstance(key, str) or not key.strip():
            raise AdapterFormatError(f"invalid safetensors header key: {key!r}")
        if key == "__metadata__":
            if not isinstance(val, dict):
                raise AdapterFormatError("safetensors __metadata__ must be a JSON object")
            for mk, mv in val.items():
                if not isinstance(mk, str) or not isinstance(mv, str):
                    raise AdapterFormatError("safetensors __metadata__ entries must map str -> str")
                mk_low = mk.strip().lower()
                mv_low = mv.strip().lower()
                mk_norm = mk_low.replace("-", "_")
                mv_norm = mv_low.replace("-", "_")
                if mk_norm == "trust_remote_code" and mv_low in ("true", "1", "yes", "on"):
                    raise AdapterFormatError("trust_remote_code=True refused in safetensors __metadata__")
                if mk_norm == "auto_map" or "auto_map" in mk_norm or "auto_map" in mv_norm:
                    raise AdapterFormatError("auto_map refused in safetensors __metadata__")
                combined = f"{mk_low}:{mv_low}"
                for marker in _UNSAFE_METADATA_MARKERS:
                    if marker in combined:
                        raise AdapterFormatError(
                            f"unsafe code-execution marker {marker!r} refused in safetensors __metadata__"
                        )
                metadata_keys.append(mk)
            continue

        if not isinstance(val, dict):
            raise AdapterFormatError(f"safetensors tensor entry {key!r} must be a JSON object")
        dtype = val.get("dtype")
        shape = val.get("shape")
        offsets = val.get("data_offsets")
        if not isinstance(dtype, str) or dtype not in _VALID_SAFETENSORS_DTYPES:
            raise AdapterFormatError(f"safetensors tensor {key!r} has invalid dtype {dtype!r}")
        if (
            not isinstance(shape, list)
            or any(not isinstance(d, int) or isinstance(d, bool) or d < 0 for d in shape)
        ):
            raise AdapterFormatError(f"safetensors tensor {key!r} has invalid shape {shape!r}")
        if (
            not isinstance(offsets, list)
            or len(offsets) != 2
            or any(not isinstance(o, int) or isinstance(o, bool) or o < 0 for o in offsets)
        ):
            raise AdapterFormatError(f"safetensors tensor {key!r} has invalid data_offsets {offsets!r}")
        start, end = offsets
        if start > end or end > data_section_size:
            raise AdapterFormatError(
                f"safetensors tensor {key!r} data_offsets [{start}, {end}] exceed payload size {data_section_size}"
            )
        if 0 in shape:
            expected_bytes = 0
        else:
            expected_bytes = _SAFETENSORS_DTYPE_BYTES[dtype]
            for dim in shape:
                expected_bytes *= dim
                if expected_bytes > data_section_size:
                    raise AdapterFormatError(
                        f"safetensors tensor {key!r} shape {shape} * dtype {dtype} "
                        f"exceeds payload size {data_section_size}"
                    )
        actual_bytes = end - start
        if actual_bytes != expected_bytes:
            raise AdapterFormatError(
                f"safetensors tensor {key!r} byte length {actual_bytes} does not match "
                f"shape {shape} * dtype {dtype} ({expected_bytes} bytes)"
            )
        intervals.append((start, end, key))
        tensor_count += 1

    if tensor_count < 1:
        raise AdapterFormatError("safetensors header must contain at least one tensor entry")

    # Verify tensor data_offsets intervals form a contiguous packed buffer covering
    # [0, data_section_size] with zero overlaps, zero holes, and zero trailing bytes.
    intervals.sort(key=lambda item: (item[0], item[1]))
    if intervals[0][0] != 0:
        raise AdapterFormatError(
            f"safetensors tensor {intervals[0][2]!r} starts at offset {intervals[0][0]} "
            f"(expected 0; leading hole prohibited)"
        )
    prev_end = 0
    prev_name = ""
    for start, end, t_name in intervals:
        if start < prev_end:
            raise AdapterFormatError(
                f"safetensors overlapping tensor data_offsets between {prev_name!r} and {t_name!r}"
            )
        if start > prev_end:
            raise AdapterFormatError(
                f"safetensors hole in tensor data_offsets between {prev_name!r} (end {prev_end}) "
                f"and {t_name!r} (start {start})"
            )
        prev_end = end
        prev_name = t_name
    if prev_end != data_section_size:
        raise AdapterFormatError(
            f"safetensors trailing bytes prohibited: tensors end at {prev_end}, "
            f"payload size is {data_section_size}"
        )

    return {
        "tensor_count": tensor_count,
        "header_bytes": len(header_bytes),
        "metadata_keys": sorted(metadata_keys),
    }


class _HashingBoundedReader:
    """Single-FD bounded streaming reader that updates a SHA-256 hasher on every read."""

    def __init__(self, fh: Any, hasher: Any, file_size: int) -> None:
        self._fh = fh
        self._hasher = hasher
        self.file_size = file_size
        self.pos = 0

    @property
    def remaining(self) -> int:
        return self.file_size - self.pos

    def read_exact(self, n: int, *, context: str) -> bytes:
        if n < 0 or n > self.remaining:
            raise AdapterFormatError(
                f"GGUF file truncated while reading {context}: need {n} bytes, only {self.remaining} remain"
            )
        if n == 0:
            return b""
        data = self._fh.read(n)
        if len(data) != n:
            raise AdapterFormatError(
                f"GGUF file truncated while reading {context}: expected {n} bytes, got {len(data)}"
            )
        self._hasher.update(data)
        self.pos += n
        return data

    def skip_exact(self, n: int, *, context: str) -> None:
        if n < 0 or n > self.remaining:
            raise AdapterFormatError(
                f"GGUF file truncated while reading {context}: need {n} bytes, only {self.remaining} remain"
            )
        rem = n
        while rem > 0:
            chunk_sz = min(rem, 65_536)
            chunk = self._fh.read(chunk_sz)
            if len(chunk) != chunk_sz:
                raise AdapterFormatError(f"GGUF file truncated while reading {context}")
            self._hasher.update(chunk)
            self.pos += chunk_sz
            rem -= chunk_sz


def _read_gguf_string(
    reader: _HashingBoundedReader,
    *,
    max_bytes: int,
    context: str,
    allow_empty: bool = True,
) -> str:
    (slen,) = struct.unpack("<Q", reader.read_exact(8, context=f"{context} length"))
    if slen > max_bytes:
        raise AdapterFormatError(f"GGUF {context} length {slen} exceeds cap {max_bytes}")
    if not allow_empty and slen == 0:
        raise AdapterFormatError(f"GGUF {context} must be non-empty")
    raw = reader.read_exact(int(slen), context=f"{context} bytes")
    if b"\x00" in raw:
        raise AdapterFormatError(f"GGUF {context} contains prohibited NUL byte")
    try:
        return raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise AdapterFormatError(f"GGUF {context} is not valid UTF-8") from exc


def _check_gguf_string_value_safe(key: str, sval: str) -> None:
    val_low = sval.strip().lower()
    val_norm = val_low.replace("-", "_")
    if "trust_remote_code" in val_norm or "auto_map" in val_norm:
        raise AdapterFormatError(f"forbidden metadata reference refused in GGUF key {key!r}")
    for marker in _UNSAFE_METADATA_MARKERS:
        if marker in val_low:
            raise AdapterFormatError(
                f"unsafe code-execution marker {marker!r} refused in GGUF metadata {key!r}"
            )


def _read_gguf_value(
    reader: _HashingBoundedReader,
    vtype: int,
    *,
    key: str,
    depth: int,
    budget: dict[str, int],
) -> Any:
    if vtype not in _GGUF_VALID_TYPES:
        raise AdapterFormatError(f"GGUF metadata key {key!r} has invalid value type {vtype}")
    if vtype in _GGUF_SCALAR_FORMATS:
        fmt, size = _GGUF_SCALAR_FORMATS[vtype]
        (val,) = struct.unpack(fmt, reader.read_exact(size, context=f"KV {key!r} scalar"))
        if vtype == 7:
            if val not in (0, 1):
                raise AdapterFormatError(f"GGUF metadata key {key!r} has invalid bool byte {val}")
            return bool(val)
        return val
    if vtype == _GGUF_TYPE_STRING:
        sval = _read_gguf_string(
            reader,
            max_bytes=MAX_GGUF_STRING_BYTES,
            context=f"KV {key!r} string value",
            allow_empty=True,
        )
        _check_gguf_string_value_safe(key, sval)
        return sval
    # vtype == _GGUF_TYPE_ARRAY
    if depth >= MAX_GGUF_ARRAY_DEPTH:
        raise AdapterFormatError(f"GGUF metadata key {key!r} array nesting exceeds depth {MAX_GGUF_ARRAY_DEPTH}")
    elem_type, count = struct.unpack(
        "<IQ", reader.read_exact(12, context=f"KV {key!r} array header")
    )
    if elem_type not in _GGUF_VALID_TYPES:
        raise AdapterFormatError(
            f"GGUF metadata key {key!r} array has invalid element type {elem_type}"
        )
    if count > MAX_GGUF_ARRAY_ELEMENTS or (budget["array_elems"] + count) > MAX_GGUF_ARRAY_ELEMENTS:
        raise AdapterFormatError(
            f"GGUF metadata key {key!r} array element count {count} exceeds cap {MAX_GGUF_ARRAY_ELEMENTS}"
        )
    budget["array_elems"] += int(count)
    if elem_type in _GGUF_SCALAR_FORMATS:
        _, elem_size = _GGUF_SCALAR_FORMATS[elem_type]
        total_bytes = int(count) * elem_size
        if total_bytes > reader.remaining:
            raise AdapterFormatError(
                f"GGUF file truncated in KV {key!r} array: need {total_bytes} bytes, "
                f"only {reader.remaining} remain"
            )
        if elem_type == 7:
            rem = total_bytes
            while rem > 0:
                chunk_sz = min(rem, 65_536)
                chunk = reader.read_exact(chunk_sz, context=f"KV {key!r} bool array")
                if any(b not in (0, 1) for b in chunk):
                    raise AdapterFormatError(f"GGUF metadata key {key!r} bool array contains invalid byte")
                rem -= chunk_sz
        else:
            reader.skip_exact(total_bytes, context=f"KV {key!r} scalar array")
        return None
    if elem_type == _GGUF_TYPE_STRING:
        if int(count) * 8 > reader.remaining:
            raise AdapterFormatError(
                f"GGUF file truncated in KV {key!r} string array of length {count}"
            )
        for idx in range(int(count)):
            sval = _read_gguf_string(
                reader,
                max_bytes=MAX_GGUF_STRING_BYTES,
                context=f"KV {key!r}[{idx}] string",
                allow_empty=True,
            )
            _check_gguf_string_value_safe(key, sval)
        return None
    # Nested array of arrays
    if int(count) * 12 > reader.remaining:
        raise AdapterFormatError(
            f"GGUF file truncated in KV {key!r} nested array of length {count}"
        )
    for _ in range(int(count)):
        _read_gguf_value(reader, _GGUF_TYPE_ARRAY, key=key, depth=depth + 1, budget=budget)
    return None


def _validate_gguf_header(head24: bytes) -> dict[str, Any]:
    if len(head24) < 24:
        raise AdapterFormatError(f"GGUF file truncated: expected >= 24 header bytes, got {len(head24)}")
    magic = head24[:4]
    if magic != GGUF_MAGIC:
        raise AdapterFormatError(f"invalid GGUF magic bytes: expected {GGUF_MAGIC!r}, got {magic!r}")
    version, tensor_count, metadata_kv_count = struct.unpack("<IQQ", head24[4:24])
    if version not in GGUF_SUPPORTED_VERSIONS:
        raise AdapterFormatError(
            f"unsupported GGUF version {version}; supported versions: {sorted(GGUF_SUPPORTED_VERSIONS)}"
        )
    if tensor_count == 0:
        raise AdapterFormatError("GGUF tensor_count must be >= 1")
    if tensor_count > MAX_GGUF_TENSORS:
        raise AdapterFormatError(f"GGUF tensor_count {tensor_count} exceeds bound {MAX_GGUF_TENSORS}")
    if metadata_kv_count > MAX_GGUF_KV_COUNT:
        raise AdapterFormatError(
            f"GGUF metadata_kv_count {metadata_kv_count} exceeds bound {MAX_GGUF_KV_COUNT}"
        )
    return {
        "gguf_version": version,
        "tensor_count": tensor_count,
        "metadata_kv_count": metadata_kv_count,
    }


def _validate_gguf(reader: _HashingBoundedReader) -> dict[str, Any]:
    """Full bounded GGUF v2/v3 parser: header + KV metadata + tensor info table + aligned offsets."""
    # Peek / check archive or pickle spoofing even on short files (< 24 bytes).
    probe_len = min(24, reader.remaining)
    probe = reader.read_exact(probe_len, context="header")
    unsafe_reason = _looks_like_archive_or_unsafe_serialization(probe)
    if unsafe_reason is not None:
        raise AdapterFormatError(f"spoofed .gguf artifact: {unsafe_reason}")
    hdr = _validate_gguf_header(probe)

    tensor_count = int(hdr["tensor_count"])
    kv_count = int(hdr["metadata_kv_count"])

    # Fast lower-bound EOF check before iterating: each KV needs >= 13 bytes (8 key_len + 1 key + 4 vtype).
    if kv_count * 13 > reader.remaining:
        raise AdapterFormatError(
            f"GGUF file truncated: metadata_kv_count={kv_count} cannot fit in {reader.remaining} remaining bytes"
        )

    alignment = DEFAULT_GGUF_ALIGNMENT
    seen_keys: set[str] = set()
    budget = {"array_elems": 0}

    for i in range(kv_count):
        key = _read_gguf_string(
            reader,
            max_bytes=MAX_GGUF_KEY_BYTES,
            context=f"metadata[{i}] key",
            allow_empty=False,
        )
        if not key.strip() or any(ord(ch) < 32 or ord(ch) == 127 for ch in key):
            raise AdapterFormatError(f"invalid GGUF metadata key: {key!r}")
        if key in seen_keys:
            raise AdapterFormatError(f"duplicate GGUF metadata key: {key!r}")
        key_low = key.strip().lower()
        key_norm = key_low.replace("-", "_")
        if (
            "trust_remote_code" in key_norm
            or "auto_map" in key_norm
            or any(marker in key_low for marker in _UNSAFE_METADATA_MARKERS)
        ):
            raise AdapterFormatError(f"forbidden GGUF metadata key refused: {key!r}")
        seen_keys.add(key)

        (vtype,) = struct.unpack("<I", reader.read_exact(4, context=f"metadata[{i}] value type"))
        val = _read_gguf_value(reader, int(vtype), key=key, depth=0, budget=budget)
        if key == "general.alignment":
            if int(vtype) not in _GGUF_INT_TYPES or not isinstance(val, int) or isinstance(val, bool):
                raise AdapterFormatError(f"GGUF general.alignment must be an integer, got type {vtype}")
            if val <= 0 or val > MAX_GGUF_ALIGNMENT or (val & (val - 1)) != 0:
                raise AdapterFormatError(
                    f"GGUF general.alignment must be a positive power of 2 <= {MAX_GGUF_ALIGNMENT}, got {val}"
                )
            alignment = int(val)

    # Fast lower-bound EOF check for tensor info table: each entry >= 8 + 1 + 4 + 8 + 4 + 8 = 33 bytes.
    if tensor_count * 33 > reader.remaining:
        raise AdapterFormatError(
            f"GGUF file truncated: tensor_count={tensor_count} cannot fit in {reader.remaining} remaining bytes"
        )

    seen_tensors: set[str] = set()
    tensor_offsets: list[tuple[str, int]] = []
    for i in range(tensor_count):
        t_name = _read_gguf_string(
            reader,
            max_bytes=MAX_GGUF_KEY_BYTES,
            context=f"tensor[{i}] name",
            allow_empty=False,
        )
        if not t_name.strip() or any(ord(ch) < 32 or ord(ch) == 127 for ch in t_name):
            raise AdapterFormatError(f"invalid GGUF tensor name: {t_name!r}")
        if t_name in seen_tensors:
            raise AdapterFormatError(f"duplicate GGUF tensor name: {t_name!r}")
        seen_tensors.add(t_name)

        (n_dims,) = struct.unpack("<I", reader.read_exact(4, context=f"tensor[{i}] n_dims"))
        if not (1 <= n_dims <= MAX_GGUF_DIMS):
            raise AdapterFormatError(
                f"GGUF tensor {t_name!r} has invalid n_dims {n_dims} (expected 1..{MAX_GGUF_DIMS})"
            )
        dims = struct.unpack(
            f"<{n_dims}Q",
            reader.read_exact(8 * n_dims, context=f"tensor[{i}] dims"),
        )
        if any(d == 0 for d in dims):
            raise AdapterFormatError(f"GGUF tensor {t_name!r} has zero dimension in {dims!r}")

        ggml_type, offset = struct.unpack(
            "<IQ", reader.read_exact(12, context=f"tensor[{i}] type/offset")
        )
        if not (0 <= ggml_type <= MAX_GGML_TYPE_ID):
            raise AdapterFormatError(
                f"GGUF tensor {t_name!r} has invalid ggml_type {ggml_type} "
                f"(expected 0..{MAX_GGML_TYPE_ID})"
            )
        tensor_offsets.append((t_name, int(offset)))

    rem = reader.pos % alignment
    data_start = reader.pos if rem == 0 else reader.pos + (alignment - rem)
    if data_start > reader.file_size:
        raise AdapterFormatError(
            f"GGUF aligned tensor data_start ({data_start}) exceeds file size ({reader.file_size})"
        )
    data_region_size = reader.file_size - data_start
    for t_name, t_offset in tensor_offsets:
        if t_offset < 0 or t_offset >= data_region_size:
            raise AdapterFormatError(
                f"GGUF tensor {t_name!r} offset {t_offset} out of bounds for "
                f"data region size {data_region_size} (data_start={data_start}, file_size={reader.file_size})"
            )
        if t_offset % alignment != 0:
            raise AdapterFormatError(
                f"GGUF tensor {t_name!r} offset {t_offset} is not aligned to {alignment}"
            )

    sorted_tensors = sorted(tensor_offsets, key=lambda item: item[1])
    for idx, (t_name, t_offset) in enumerate(sorted_tensors):
        if idx > 0:
            prev_name, prev_offset = sorted_tensors[idx - 1]
            if t_offset == prev_offset:
                raise AdapterFormatError(
                    f"GGUF tensors {prev_name!r} and {t_name!r} share duplicate offset {t_offset}"
                )
            if t_offset - prev_offset < 1:
                raise AdapterFormatError(
                    f"GGUF tensor {prev_name!r} has empty/overlapping offset range before {t_name!r}"
                )
    last_name, last_offset = sorted_tensors[-1]
    if data_region_size - last_offset < 1:
        raise AdapterFormatError(
            f"GGUF tensor {last_name!r} at offset {last_offset} has no data bytes before EOF"
        )

    return {
        "gguf_version": hdr["gguf_version"],
        "tensor_count": tensor_count,
        "metadata_kv_count": kv_count,
        "alignment": alignment,
        "data_start": data_start,
        "metadata_keys": sorted(seen_keys),
    }


def inspect_adapter_artifact(artifact_path: str | Path) -> dict[str, Any]:
    """Validate format allowlist, non-symlink confinement, magic/header integrity, and SHA-256.

    Reads header and computes SHA-256 from a single opened file descriptor (zero TOCTOU between
    header validation and hashing).
    """
    path = _validate_artifact_path_input(artifact_path)
    ext = path.suffix.lower()
    if ext in FORBIDDEN_ARTIFACT_EXTENSIONS:
        raise AdapterFormatError(
            f"DEC-26/27: forbidden code-execution/legacy artifact format {ext!r}; "
            f"only {sorted(ALLOWED_ARTIFACT_EXTENSIONS)} are admitted"
        )
    if ext not in ALLOWED_ARTIFACT_EXTENSIONS:
        raise AdapterFormatError(
            f"DEC-26/27: unsupported artifact format {ext!r}; "
            f"only {sorted(ALLOWED_ARTIFACT_EXTENSIONS)} are admitted"
        )

    _reject_links(path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise AdapterRefused(f"symlink/junction refused: {path}") from exc
        if exc.errno == errno.ENOENT:
            raise AdapterFormatError(f"adapter artifact not found: {path}") from exc
        raise AdapterFormatError(f"unable to open adapter artifact {path}: {exc}") from exc

    try:
        # Defense-in-depth link check on Windows where O_NOFOLLOW is unavailable.
        _reject_links(path)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise AdapterFormatError(f"adapter artifact is not a regular file: {path}")
        size_bytes = int(st.st_size)
        if size_bytes <= 0:
            raise AdapterFormatError(f"adapter artifact is empty: {path}")
        if size_bytes > MAX_ADAPTER_ARTIFACT_BYTES:
            raise AdapterFormatError(
                f"adapter artifact size {size_bytes} bytes exceeds cap {MAX_ADAPTER_ARTIFACT_BYTES}"
            )

        hasher = hashlib.sha256()
        with os.fdopen(fd, "rb", closefd=False) as fh:
            if ext == ".safetensors":
                first8 = fh.read(8)
                if len(first8) < 8:
                    raise AdapterFormatError("safetensors file truncated: fewer than 8 header length bytes")
                unsafe_reason = _looks_like_archive_or_unsafe_serialization(first8)
                if unsafe_reason is not None:
                    raise AdapterFormatError(f"spoofed .safetensors artifact: {unsafe_reason}")
                header_len = struct.unpack("<Q", first8)[0]
                if header_len < 2 or header_len > MAX_SAFETENSORS_HEADER_BYTES:
                    raise AdapterFormatError(
                        f"invalid safetensors header length {header_len} (must be 2..{MAX_SAFETENSORS_HEADER_BYTES})"
                    )
                if 8 + header_len > size_bytes:
                    raise AdapterFormatError(
                        f"safetensors header length {header_len} exceeds file size {size_bytes}"
                    )
                header_bytes = fh.read(header_len)
                if len(header_bytes) != header_len:
                    raise AdapterFormatError("safetensors header truncated during read")
                header_info = _validate_safetensors_header(header_bytes, size_bytes - 8 - header_len)
                hasher.update(first8)
                hasher.update(header_bytes)
                artifact_format = "safetensors"
            else:
                reader = _HashingBoundedReader(fh, hasher, size_bytes)
                header_info = _validate_gguf(reader)
                artifact_format = "gguf"

            while True:
                chunk = fh.read(1024 * 1024)
                if not chunk:
                    break
                hasher.update(chunk)
    finally:
        os.close(fd)

    return {
        "artifact_path": str(path),
        "artifact_format": artifact_format,
        "artifact_size_bytes": size_bytes,
        "adapter_sha256": hasher.hexdigest(),
        "header_info": header_info,
    }


# -- License & VRAM budget helpers ------------------------------------------------------------
def check_seat_license_clearance(
    base_seat_id: str,
    spdx_license: str,
    *,
    seats: dict[str, dict[str, Any]] = MODEL_SEATS,
    base_model_id: str | None = None,
) -> dict[str, Any]:
    """Enforce SPDX allowlist and seat-level license clearance (including Qwen4 drafter gate)."""
    if not isinstance(spdx_license, str) or spdx_license not in ALLOWED_SPDX_LICENSES:
        raise AdapterLicenseError(
            f"DEC-26/27: SPDX license {spdx_license!r} is not allowlisted; "
            f"allowed: {sorted(ALLOWED_SPDX_LICENSES)}"
        )
    if not isinstance(base_seat_id, str) or base_seat_id not in seats:
        raise AdapterLicenseError(
            f"unknown base_seat_id {base_seat_id!r}; known seats: {sorted(seats.keys())}"
        )
    seat = seats[base_seat_id]
    gate_status = seat.get("license_gate_status", "cleared")
    drafter_cleared = seat.get("drafter_license_cleared")
    if gate_status != "cleared" or drafter_cleared is False:
        raise AdapterLicenseError(
            f"seat {base_seat_id!r} ({seat.get('model')}) is license-blocked: "
            f"license_gate_status={gate_status!r}, drafter_license_cleared={drafter_cleared!r}"
        )
    pinned_model = str(seat["model"])
    if base_model_id is not None:
        allowed_models = {pinned_model, *(str(m) for m in seat.get("models", ()))}
        if not isinstance(base_model_id, str) or base_model_id not in allowed_models:
            raise AdapterLicenseError(
                f"base_model_id {base_model_id!r} does not match seat {base_seat_id!r} "
                f"(allowed: {sorted(allowed_models)})"
            )
        pinned_model = base_model_id
    return {
        "base_seat_id": base_seat_id,
        "base_model_id": pinned_model,
        "spdx_license": spdx_license,
        "license_gate_status": gate_status,
    }


def _resolve_seat_base_vram_mib(
    base_seat_id: str,
    *,
    seats: dict[str, dict[str, Any]] = MODEL_SEATS,
) -> float:
    if not isinstance(base_seat_id, str) or base_seat_id not in seats:
        raise AdapterVramBudgetError(f"unknown base_seat_id {base_seat_id!r}")
    seat = seats[base_seat_id]
    raw_base_gib = seat.get("vram_8k_gib")
    if raw_base_gib is None:
        raw_base_gib = SEAT_BASE_VRAM_GIB_DEFAULTS.get(base_seat_id)
    if not _is_finite_number(raw_base_gib) or float(raw_base_gib) < 0.0:
        raise AdapterVramBudgetError(f"no valid base VRAM budget configured for seat {base_seat_id!r}")
    return round(float(raw_base_gib) * 1024.0, 2)


def check_adapter_vram_budget(
    base_seat_id: str,
    adapter_vram_mib: float,
    *,
    total_gpu_vram_mib: float = DEFAULT_GPU_VRAM_MIB,
    seats: dict[str, dict[str, Any]] = MODEL_SEATS,
    active_serving: Iterable[dict[str, Any]] | None = None,
    candidate_adapter_id: str | None = None,
    artifact_size_bytes: int | None = None,
) -> dict[str, Any]:
    """Validate single-seat and (when active_serving is provided) cumulative multi-seat VRAM budget.

    Sums every distinct seat that currently has a SERVING adapter (plus the candidate seat)
    along with all currently SERVING adapters (excluding any incumbent being superseded on the
    candidate seat or the candidate itself) plus the candidate adapter, enforcing GPU total cap
    (RTX_5070_TI_VRAM_MIB / 16384.0 MiB), SAFE_VRAM_CEILING_GIB (14.7 GiB), and MIN_FREE_VRAM_MIB
    (2048 MiB) headroom, as well as the on-disk artifact size lower bound.
    """
    if not _is_finite_number(adapter_vram_mib) or float(adapter_vram_mib) <= 0.0:
        raise AdapterVramBudgetError(
            f"adapter_vram_mib must be a finite positive number (not bool), got {adapter_vram_mib!r}"
        )
    raw_adapter_mib = float(adapter_vram_mib)
    if raw_adapter_mib < MIN_ADAPTER_VRAM_MIB or round(raw_adapter_mib, 2) <= 0.0:
        raise AdapterVramBudgetError(
            f"adapter_vram_mib must be >= {MIN_ADAPTER_VRAM_MIB} MiB (and > 0.0 after rounding), "
            f"got {adapter_vram_mib!r}"
        )
    artifact_mib = 0.0
    if artifact_size_bytes is not None:
        if (
            isinstance(artifact_size_bytes, bool)
            or not isinstance(artifact_size_bytes, int)
            or artifact_size_bytes <= 0
        ):
            raise AdapterVramBudgetError(
                f"artifact_size_bytes must be a positive int, got {artifact_size_bytes!r}"
            )
        artifact_mib = artifact_size_bytes / (1024.0 * 1024.0)
        min_required_vram_mib = max(MIN_ADAPTER_VRAM_MIB, artifact_mib)
        if raw_adapter_mib < min_required_vram_mib:
            raise AdapterVramBudgetError(
                f"declared adapter_vram_mib ({raw_adapter_mib} MiB) is below minimum required "
                f"{min_required_vram_mib:.4f} MiB for on-disk artifact size "
                f"{artifact_size_bytes} bytes ({artifact_mib:.4f} MiB)"
            )
    if not _is_finite_number(total_gpu_vram_mib) or float(total_gpu_vram_mib) <= 0.0:
        raise AdapterVramBudgetError(
            f"total_gpu_vram_mib must be a finite positive number, got {total_gpu_vram_mib!r}"
        )

    gpu_budget_mib = round(float(total_gpu_vram_mib), 2)
    base_vram_mib = _resolve_seat_base_vram_mib(base_seat_id, seats=seats)
    adapter_mib = round(raw_adapter_mib, 2)
    if artifact_size_bytes is not None and adapter_mib < artifact_mib:
        adapter_mib = round(math.ceil(artifact_mib * 100.0) / 100.0, 2)
    single_seat_mib = round(base_vram_mib + adapter_mib, 2)

    distinct_seats: dict[str, float] = {base_seat_id: base_vram_mib}
    other_serving_adapter_mib = 0.0
    if active_serving is not None:
        for row in active_serving:
            if not isinstance(row, dict):
                continue
            r_id = row.get("adapter_id")
            r_seat = row.get("base_seat_id")
            if candidate_adapter_id is not None and r_id == candidate_adapter_id:
                continue
            # One serving adapter per seat: promoting onto base_seat_id supersedes its incumbent.
            if r_seat == base_seat_id:
                continue
            if not isinstance(r_seat, str) or not r_seat:
                raise AdapterVramBudgetError(f"invalid base_seat_id in active_serving: {r_seat!r}")
            r_vram = row.get("adapter_vram_mib")
            if (
                not _is_finite_number(r_vram)
                or float(r_vram) < MIN_ADAPTER_VRAM_MIB
                or round(float(r_vram), 2) <= 0.0
            ):
                raise AdapterVramBudgetError(f"invalid adapter_vram_mib in active_serving: {r_vram!r}")
            r_size = row.get("artifact_size_bytes")
            if r_size is not None:
                if isinstance(r_size, bool) or not isinstance(r_size, int) or r_size <= 0:
                    raise AdapterVramBudgetError(f"invalid artifact_size_bytes in active_serving: {r_size!r}")
                if float(r_vram) < (r_size / (1024.0 * 1024.0)):
                    raise AdapterVramBudgetError(
                        f"active_serving adapter {r_id!r} adapter_vram_mib ({r_vram}) "
                        f"is below on-disk artifact size ({r_size} bytes)"
                    )
            if r_seat not in distinct_seats:
                distinct_seats[r_seat] = _resolve_seat_base_vram_mib(r_seat, seats=seats)
            other_serving_adapter_mib = round(other_serving_adapter_mib + float(r_vram), 2)

    total_base_vram_mib = round(sum(distinct_seats.values()), 2)
    total_adapter_vram_mib = round(other_serving_adapter_mib + adapter_mib, 2)
    projected_vram_mib = round(total_base_vram_mib + total_adapter_vram_mib, 2)
    projected_vram_gib = round(projected_vram_mib / 1024.0, 4)
    ceiling_mib = round(SAFE_VRAM_CEILING_GIB * 1024.0, 2)
    free_headroom_mib = round(gpu_budget_mib - projected_vram_mib, 2)
    seats_label = sorted(distinct_seats.keys())

    if projected_vram_mib > gpu_budget_mib:
        raise AdapterVramBudgetError(
            f"cumulative GPU VRAM budget exceeded across seats {seats_label}: "
            f"bases {total_base_vram_mib} MiB + adapters {total_adapter_vram_mib} MiB = "
            f"{projected_vram_mib} MiB > GPU budget {gpu_budget_mib} MiB"
        )
    if projected_vram_gib > SAFE_VRAM_CEILING_GIB:
        raise AdapterVramBudgetError(
            f"VRAM ceiling breach on seats {seats_label}: bases {total_base_vram_mib} MiB + "
            f"adapters {total_adapter_vram_mib} MiB = {projected_vram_mib} MiB ({projected_vram_gib} GiB) "
            f"> SAFE_VRAM_CEILING_GIB ({SAFE_VRAM_CEILING_GIB} GiB / {ceiling_mib} MiB)"
        )
    if free_headroom_mib < MIN_FREE_VRAM_MIB:
        raise AdapterVramBudgetError(
            f"B4 VRAM headroom breach on seats {seats_label}: projected free {free_headroom_mib} MiB "
            f"< MIN_FREE_VRAM_MIB ({MIN_FREE_VRAM_MIB} MiB) on {gpu_budget_mib} MiB GPU"
        )

    return {
        "base_seat_id": base_seat_id,
        "base_vram_mib": base_vram_mib,
        "adapter_vram_mib": adapter_mib,
        "single_seat_projected_vram_mib": single_seat_mib,
        "projected_vram_mib": projected_vram_mib,
        "projected_vram_gib": projected_vram_gib,
        "cumulative_vram_mib": projected_vram_mib,
        "cumulative_vram_gib": projected_vram_gib,
        "active_seats": seats_label,
        "total_gpu_vram_mib": gpu_budget_mib,
        "free_headroom_mib": free_headroom_mib,
        "safe_vram_ceiling_gib": SAFE_VRAM_CEILING_GIB,
        "min_free_vram_mib": MIN_FREE_VRAM_MIB,
    }


# -- Standalone user-side Ed25519 grant helpers (never called by AdapterFoundryRegistry) ------
def build_promotion_grant_payload(
    *,
    adapter_id: str,
    adapter_sha256: str,
    base_seat_id: str,
    base_model_id: str,
    base_model_sha256: str,
    eval_receipt_sha256: str,
    issued_at: float | None = None,
    expires_at: float | None = None,
    ttl_s: float = 3600.0,
) -> dict[str, Any]:
    """Build the canonical unsigned promotion grant payload binding seat, model, artifact, and eval receipt."""
    if not isinstance(adapter_id, str) or not adapter_id.strip():
        raise ValueError("adapter_id must be a non-empty string")
    if not isinstance(base_seat_id, str) or not base_seat_id.strip():
        raise ValueError("base_seat_id must be a non-empty string")
    if not isinstance(base_model_id, str) or not base_model_id.strip():
        raise ValueError("base_model_id must be a non-empty string")
    _validate_sha256_hex(adapter_sha256, field_name="adapter_sha256")
    _validate_sha256_hex(base_model_sha256, field_name="base_model_sha256")
    _validate_sha256_hex(eval_receipt_sha256, field_name="eval_receipt_sha256")

    iss = time.time() if issued_at is None else issued_at
    if not _is_finite_number(iss):
        raise ValueError(f"issued_at must be a finite number (not bool), got {issued_at!r}")
    iss_f = float(iss)

    if expires_at is None:
        if not _is_finite_number(ttl_s) or float(ttl_s) <= 0.0:
            raise ValueError(f"ttl_s must be positive and finite (not bool), got {ttl_s!r}")
        exp_f = iss_f + float(ttl_s)
    else:
        if not _is_finite_number(expires_at):
            raise ValueError(f"expires_at must be a finite number (not bool), got {expires_at!r}")
        exp_f = float(expires_at)

    return {
        "adapter_id": adapter_id,
        "adapter_sha256": adapter_sha256,
        "base_seat_id": base_seat_id,
        "base_model_id": base_model_id,
        "base_model_sha256": base_model_sha256,
        "eval_receipt_sha256": eval_receipt_sha256,
        "issued_at": iss_f,
        "expires_at": exp_f,
    }


def sign_adapter_promote_grant(
    signer: Ed25519Signer,
    *,
    adapter_id: str,
    adapter_sha256: str,
    base_seat_id: str,
    base_model_id: str,
    base_model_sha256: str,
    eval_receipt_sha256: str,
    issued_at: float | None = None,
    expires_at: float | None = None,
    ttl_s: float = 3600.0,
) -> dict[str, Any]:
    """Create a domain-separated Ed25519 user grant for adapter promotion (tests / user CLI only)."""
    if not isinstance(signer, Ed25519Signer):
        raise TypeError("signer must be an Ed25519Signer instance")
    payload = build_promotion_grant_payload(
        adapter_id=adapter_id,
        adapter_sha256=adapter_sha256,
        base_seat_id=base_seat_id,
        base_model_id=base_model_id,
        base_model_sha256=base_model_sha256,
        eval_receipt_sha256=eval_receipt_sha256,
        issued_at=issued_at,
        expires_at=expires_at,
        ttl_s=ttl_s,
    )
    sig_hex = signer.sign(DOMAIN_ADAPTER_PROMOTE, payload)
    return {**payload, "sig_hex": sig_hex}


# -- Durable SQLite WAL Registry & D10 Gated Serving Engine -----------------------------------
class AdapterFoundryRegistry:
    """Durable SQLite WAL LoRA adapter admission & Ed25519 gated-serving registry (W13 / D10)."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        user_verifier: Ed25519Verifier,
        store_verifier: Ed25519Verifier | None = None,
        clock: Callable[[], float] = time.time,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        stop_latched: bool = False,
        guest_mode: bool = False,
        forbid_container_paths: bool = True,
        total_gpu_vram_mib: float = DEFAULT_GPU_VRAM_MIB,
        seats: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        if user_verifier is None or not isinstance(user_verifier, Ed25519Verifier):
            raise TypeError("user_verifier must be an Ed25519Verifier instance")
        if store_verifier is not None:
            if not isinstance(store_verifier, Ed25519Verifier):
                raise TypeError("store_verifier must be an Ed25519Verifier instance")
            if store_verifier.public_bytes == user_verifier.public_bytes:
                raise ValueError("user_verifier must use a distinct key from store_verifier")
        if not isinstance(busy_timeout_ms, int) or isinstance(busy_timeout_ms, bool) or busy_timeout_ms <= 0:
            raise ValueError(f"busy_timeout_ms must be a positive int, got {busy_timeout_ms!r}")
        if not _is_finite_number(total_gpu_vram_mib) or float(total_gpu_vram_mib) <= 0.0:
            raise ValueError(f"total_gpu_vram_mib must be a finite positive number, got {total_gpu_vram_mib!r}")

        self.path = assert_local_sqlite_path(db_path) if forbid_container_paths else Path(db_path)
        _reject_links(self.path)
        parent_link = _path_or_ancestor_is_link(self.path.parent)
        if parent_link is not None:
            raise AdapterRefused(f"symlink/junction refused before mkdir: {parent_link}")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _reject_links(self.path)

        self.user_verifier = user_verifier
        self.store_verifier = store_verifier
        self._clock = clock
        self._busy = busy_timeout_ms
        self.stop_latched = bool(stop_latched)
        self.guest_mode = bool(guest_mode)
        self.total_gpu_vram_mib = float(total_gpu_vram_mib)
        self._seats = MODEL_SEATS if seats is None else seats

        c = self._conn()
        try:
            mode = str(c.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower()
            if mode != "wal":
                raise RuntimeError(f"SQLite WAL mode unavailable on {self.path} (got {mode!r})")
            c.executescript(_SCHEMA)
            # Upgrade legacy adapter_grants tables in-place if missing new bound columns.
            grant_cols = {
                str(r[1]) for r in c.execute("PRAGMA table_info(adapter_grants)").fetchall()
            }
            for col_name in ("base_seat_id", "base_model_id", "eval_receipt_sha256"):
                if col_name not in grant_cols:
                    c.execute(
                        f"ALTER TABLE adapter_grants ADD COLUMN {col_name} TEXT NOT NULL DEFAULT ''"
                    )
        finally:
            c.close()

    def _conn(self) -> sqlite3.Connection:
        _reject_links(self.path)
        c = sqlite3.connect(str(self.path), timeout=self._busy / 1000.0, isolation_level=None)
        c.execute(f"PRAGMA busy_timeout={self._busy}")
        c.execute("PRAGMA synchronous=FULL")
        c.execute("PRAGMA foreign_keys=ON")
        return c

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        c = self._conn()
        try:
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
            except BaseException:
                try:
                    c.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            c.execute("COMMIT")
        finally:
            c.close()

    def _check_runtime_guards(
        self,
        actor: str,
        *,
        guest_mode: bool = False,
        stop_latched: bool = False,
        check_stop_latch: bool = False,
    ) -> None:
        if actor != "user":
            raise AdapterRefused(f"Charter M3: actor='user' required, got {actor!r}")
        if self.guest_mode or bool(guest_mode):
            raise AdapterRefused("guest_mode active: adapter foundry mutation refused")
        if check_stop_latch and (self.stop_latched or bool(stop_latched)):
            raise AdapterRefused("stop_latched active: adapter promotion refused")

    def _record_event(
        self,
        conn: sqlite3.Connection,
        adapter_id: str,
        event: str,
        from_state: str | None,
        to_state: str | None,
        actor: str,
        detail: dict[str, Any],
        now: float,
    ) -> None:
        conn.execute(
            "INSERT INTO adapter_events(adapter_id, event, from_state, to_state, actor, detail_json, ts_utc) "
            "VALUES (?,?,?,?,?,?,?)",
            (adapter_id, event, from_state, to_state, actor, json.dumps(detail, sort_keys=True), now),
        )

    @staticmethod
    def _row_to_dict(row: tuple[Any, ...]) -> dict[str, Any]:
        (
            adapter_id,
            base_seat_id,
            base_model_id,
            base_model_sha256,
            artifact_path,
            artifact_format,
            artifact_size_bytes,
            adapter_sha256,
            spdx_license,
            adapter_vram_mib,
            base_vram_mib,
            projected_vram_mib,
            rank,
            target_modules_json,
            eval_receipt_sha256,
            state,
            previous_adapter_id,
            actor,
            registered_utc,
            promoted_utc,
            demoted_utc,
            revoked_utc,
            status_reason,
        ) = row
        return {
            "adapter_id": adapter_id,
            "base_seat_id": base_seat_id,
            "base_model_id": base_model_id,
            "base_model_sha256": base_model_sha256,
            "artifact_path": artifact_path,
            "artifact_format": artifact_format,
            "artifact_size_bytes": artifact_size_bytes,
            "adapter_sha256": adapter_sha256,
            "spdx_license": spdx_license,
            "adapter_vram_mib": adapter_vram_mib,
            "base_vram_mib": base_vram_mib,
            "projected_vram_mib": projected_vram_mib,
            "rank": rank,
            "target_modules": json.loads(target_modules_json),
            "eval_receipt_sha256": eval_receipt_sha256,
            "state": state,
            "previous_adapter_id": previous_adapter_id,
            "actor": actor,
            "registered_utc": registered_utc,
            "promoted_utc": promoted_utc,
            "demoted_utc": demoted_utc,
            "revoked_utc": revoked_utc,
            "status_reason": status_reason,
        }

    _SELECT_COLS = (
        "adapter_id, base_seat_id, base_model_id, base_model_sha256, artifact_path, "
        "artifact_format, artifact_size_bytes, adapter_sha256, spdx_license, "
        "adapter_vram_mib, base_vram_mib, projected_vram_mib, rank, target_modules_json, "
        "eval_receipt_sha256, state, previous_adapter_id, actor, registered_utc, "
        "promoted_utc, demoted_utc, revoked_utc, status_reason"
    )

    def _fetch_adapter(self, conn: sqlite3.Connection, adapter_id: str) -> dict[str, Any] | None:
        row = conn.execute(
            f"SELECT {self._SELECT_COLS} FROM adapters WHERE adapter_id=?",
            (adapter_id,),
        ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def _fetch_serving_adapters(self, conn: sqlite3.Connection) -> list[dict[str, Any]]:
        rows = conn.execute(
            f"SELECT {self._SELECT_COLS} FROM adapters WHERE state='SERVING'"
        ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def _check_not_durably_revoked(
        self,
        conn: sqlite3.Connection,
        *,
        adapter_id: str,
        artifact_sha256: str,
    ) -> None:
        """Fail closed if adapter_id or artifact_sha256 is recorded in revoked_registry or revocation events."""
        reg_row = conn.execute(
            "SELECT adapter_id, artifact_sha256, reason FROM revoked_registry "
            "WHERE adapter_id=? OR artifact_sha256=? LIMIT 1",
            (adapter_id, artifact_sha256),
        ).fetchone()
        if reg_row is not None:
            raise AdapterRefused(
                f"adapter {adapter_id!r} (sha256={artifact_sha256}) is durably REVOKED "
                f"in revoked_registry (matched adapter_id={reg_row[0]!r}, reason={reg_row[2]!r})"
            )

        ev_by_id = conn.execute(
            "SELECT id, event FROM adapter_events "
            "WHERE adapter_id=? AND (event IN ('revoke', 'revoked') OR to_state='REVOKED') LIMIT 1",
            (adapter_id,),
        ).fetchone()
        if ev_by_id is not None:
            raise AdapterRefused(
                f"adapter {adapter_id!r} is durably REVOKED in adapter_events audit log (event_id={ev_by_id[0]})"
            )

        ev_rows = conn.execute(
            "SELECT id, adapter_id, detail_json FROM adapter_events "
            "WHERE event IN ('revoke', 'revoked') OR to_state='REVOKED'"
        ).fetchall()
        for ev_id, ev_adapter_id, detail_json in ev_rows:
            try:
                detail = json.loads(detail_json) if detail_json else {}
            except (ValueError, TypeError):
                continue
            if not isinstance(detail, dict):
                continue
            if (
                detail.get("artifact_sha256") == artifact_sha256
                or detail.get("adapter_sha256") == artifact_sha256
            ):
                raise AdapterRefused(
                    f"artifact sha256={artifact_sha256} is durably REVOKED in adapter_events audit log "
                    f"(adapter_id={ev_adapter_id!r}, event_id={ev_id})"
                )

    # ---- Registration (admits into REGISTERED only, never directly SERVING) -----------------
    def register_adapter(
        self,
        *,
        adapter_id: str,
        base_seat_id: str,
        base_model_sha256: str,
        artifact_path: str | Path,
        spdx_license: str,
        adapter_vram_mib: float,
        rank: int,
        target_modules: Iterable[str],
        eval_receipt_sha256: str,
        actor: str = "user",
        guest_mode: bool = False,
        trust_remote_code: bool = False,
        base_model_id: str | None = None,
    ) -> dict[str, Any]:
        """Admit a verified LoRA adapter artifact into state ``REGISTERED`` (never directly ``SERVING``)."""
        self._check_runtime_guards(actor, guest_mode=guest_mode, check_stop_latch=False)

        if trust_remote_code is not False:
            raise AdapterFormatError("DEC-26/27: trust_remote_code=True is unconditionally refused")

        if not isinstance(adapter_id, str) or _ADAPTER_ID_RE.fullmatch(adapter_id) is None:
            raise AdapterAdmissionError(
                f"adapter_id must match {_ADAPTER_ID_RE.pattern!r}, got {adapter_id!r}"
            )
        if not isinstance(rank, int) or isinstance(rank, bool) or not (1 <= rank <= MAX_LORA_RANK):
            raise AdapterAdmissionError(
                f"rank must be an int in 1..{MAX_LORA_RANK} (not bool), got {rank!r}"
            )

        if isinstance(target_modules, (str, bytes)) or not isinstance(target_modules, Iterable):
            raise AdapterAdmissionError("target_modules must be a non-empty sequence of module names")
        modules_list: list[str] = []
        for m in target_modules:
            if not isinstance(m, str) or _MODULE_NAME_RE.fullmatch(m) is None:
                raise AdapterAdmissionError(f"invalid target_module entry: {m!r}")
            if m not in modules_list:
                modules_list.append(m)
        if not modules_list:
            raise AdapterAdmissionError("target_modules must contain at least one module name")

        base_sha = _validate_sha256_hex(base_model_sha256, field_name="base_model_sha256")
        eval_sha = _validate_sha256_hex(eval_receipt_sha256, field_name="eval_receipt_sha256")

        # 1. License gate & seat clearance (blocks non-allowlisted copyleft/unknown licenses & Qwen4 unlicensed drafter seat)
        lic_info = check_seat_license_clearance(
            base_seat_id,
            spdx_license,
            seats=self._seats,
            base_model_id=base_model_id,
        )

        # 2. Fast-fail VRAM sanity & ceiling check before hashing potentially large artifacts
        check_adapter_vram_budget(
            base_seat_id,
            adapter_vram_mib,
            total_gpu_vram_mib=self.total_gpu_vram_mib,
            seats=self._seats,
        )

        # 3. On-disk artifact inspection (non-symlink, format allowlist, header magic, real SHA-256)
        art_info = inspect_adapter_artifact(artifact_path)

        # 4. Authoritative VRAM budget & B4 headroom check bounded by actual on-disk artifact size
        vram_info = check_adapter_vram_budget(
            base_seat_id,
            adapter_vram_mib,
            total_gpu_vram_mib=self.total_gpu_vram_mib,
            seats=self._seats,
            artifact_size_bytes=art_info["artifact_size_bytes"],
        )

        now = float(self._clock())
        with self._tx() as conn:
            self._check_not_durably_revoked(
                conn,
                adapter_id=adapter_id,
                artifact_sha256=art_info["adapter_sha256"],
            )
            existing = self._fetch_adapter(conn, adapter_id)
            if existing is not None:
                raise AdapterAdmissionError(f"adapter_id {adapter_id!r} is already registered")
            conn.execute(
                """
                INSERT INTO adapters(
                    adapter_id, base_seat_id, base_model_id, base_model_sha256, artifact_path,
                    artifact_format, artifact_size_bytes, adapter_sha256, spdx_license,
                    adapter_vram_mib, base_vram_mib, projected_vram_mib, rank, target_modules_json,
                    eval_receipt_sha256, state, previous_adapter_id, actor, registered_utc,
                    promoted_utc, demoted_utc, revoked_utc, status_reason
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'REGISTERED', NULL, ?, ?, NULL, NULL, NULL, 'registered')
                """,
                (
                    adapter_id,
                    lic_info["base_seat_id"],
                    lic_info["base_model_id"],
                    base_sha,
                    art_info["artifact_path"],
                    art_info["artifact_format"],
                    art_info["artifact_size_bytes"],
                    art_info["adapter_sha256"],
                    lic_info["spdx_license"],
                    vram_info["adapter_vram_mib"],
                    vram_info["base_vram_mib"],
                    vram_info["projected_vram_mib"],
                    rank,
                    json.dumps(modules_list),
                    eval_sha,
                    actor,
                    now,
                ),
            )
            self._record_event(
                conn,
                adapter_id,
                "register",
                None,
                "REGISTERED",
                actor,
                {
                    "base_seat_id": lic_info["base_seat_id"],
                    "base_model_id": lic_info["base_model_id"],
                    "adapter_sha256": art_info["adapter_sha256"],
                    "artifact_format": art_info["artifact_format"],
                    "projected_vram_mib": vram_info["projected_vram_mib"],
                    "free_headroom_mib": vram_info["free_headroom_mib"],
                },
                now,
            )
            record = self._fetch_adapter(conn, adapter_id)
            assert record is not None

        return {
            "ok": True,
            **record,
            "vram_budget": vram_info,
            "header_info": art_info["header_info"],
            "hardware_live_trained": HARDWARE_LIVE_TRAINED,
            "hardware_note": HARDWARE_NOTE,
        }

    # ---- Ed25519 grant verification (DOMAIN_ADAPTER_PROMOTE, user key only) -----------------
    def _verify_promote_grant(
        self,
        grant: Any,
        adapter_row: dict[str, Any],
        now: float,
    ) -> tuple[str, str]:
        if not isinstance(grant, dict):
            raise AdapterGrantError("promotion grant must be a JSON object")

        keys = set(grant.keys())
        missing = set(_GRANT_ALL_KEYS) - keys
        extra = keys - set(_GRANT_ALL_KEYS)
        if missing:
            raise AdapterGrantError(f"promotion grant missing required fields: {sorted(missing)}")
        if extra:
            raise AdapterGrantError(f"promotion grant contains unexpected fields: {sorted(extra)}")

        sig_hex = grant.get("sig_hex")
        if not isinstance(sig_hex, str) or _CANONICAL_SIG_HEX_RE.fullmatch(sig_hex) is None:
            raise AdapterGrantError(
                "promotion grant sig_hex must be a canonical 128-char lowercase hex Ed25519 signature"
            )

        issued_at = grant["issued_at"]
        expires_at = grant["expires_at"]
        if not _is_finite_number(issued_at):
            raise AdapterGrantError(f"promotion grant issued_at must be a finite number, got {issued_at!r}")
        if not _is_finite_number(expires_at):
            raise AdapterGrantError(f"promotion grant expires_at must be a finite number, got {expires_at!r}")

        iss_f = float(issued_at)
        exp_f = float(expires_at)
        if exp_f <= iss_f:
            raise AdapterGrantError("promotion grant expires_at must be greater than issued_at")
        if (exp_f - iss_f) > MAX_GRANT_TTL_S:
            raise AdapterGrantError(
                f"promotion grant TTL exceeds maximum {MAX_GRANT_TTL_S}s (got {exp_f - iss_f}s)"
            )
        if iss_f > (now + MAX_GRANT_CLOCK_SKEW_S):
            raise AdapterGrantError(
                f"promotion grant issued_at too far in the future ({iss_f} > {now + MAX_GRANT_CLOCK_SKEW_S})"
            )
        if now >= exp_f:
            raise AdapterGrantError(f"promotion grant expired at {exp_f} (now={now})")

        if grant["adapter_id"] != adapter_row["adapter_id"]:
            raise AdapterGrantError("promotion grant adapter_id mismatch")
        if grant["adapter_sha256"] != adapter_row["adapter_sha256"]:
            raise AdapterGrantError("promotion grant adapter_sha256 mismatch")
        if grant["base_seat_id"] != adapter_row["base_seat_id"]:
            raise AdapterGrantError("promotion grant base_seat_id mismatch")
        if grant["base_model_id"] != adapter_row["base_model_id"]:
            raise AdapterGrantError("promotion grant base_model_id mismatch")
        if grant["base_model_sha256"] != adapter_row["base_model_sha256"]:
            raise AdapterGrantError("promotion grant base_model_sha256 mismatch")
        if grant["eval_receipt_sha256"] != adapter_row["eval_receipt_sha256"]:
            raise AdapterGrantError("promotion grant eval_receipt_sha256 mismatch")

        payload = {k: grant[k] for k in _GRANT_PAYLOAD_KEYS}
        try:
            self.user_verifier.verify(DOMAIN_ADAPTER_PROMOTE, payload, sig_hex)
        except (BadSignatureError, StoreWriteRejected) as exc:
            raise AdapterGrantError("promotion grant Ed25519 signature verification failed") from exc

        grant_digest = _sha256_bytes(canonical_bytes(grant))
        return sig_hex, grant_digest

    # ---- Pre-promotion / restore on-disk tamper verification --------------------------------
    @staticmethod
    def _verify_artifact_untampered(adapter_row: dict[str, Any]) -> dict[str, Any]:
        try:
            live = inspect_adapter_artifact(adapter_row["artifact_path"])
        except (AdapterFormatError, AdapterRefused) as exc:
            raise AdapterTamperError(
                f"on-disk artifact verification failed for {adapter_row['adapter_id']!r}: {exc}"
            ) from exc
        if live["adapter_sha256"] != adapter_row["adapter_sha256"]:
            raise AdapterTamperError(
                f"on-disk artifact tampered for {adapter_row['adapter_id']!r}: "
                f"expected sha256 {adapter_row['adapter_sha256']}, got {live['adapter_sha256']}"
            )
        if live["artifact_format"] != adapter_row["artifact_format"]:
            raise AdapterTamperError(
                f"on-disk artifact format changed for {adapter_row['adapter_id']!r}"
            )
        if live["artifact_size_bytes"] != adapter_row["artifact_size_bytes"]:
            raise AdapterTamperError(
                f"on-disk artifact size changed for {adapter_row['adapter_id']!r}: "
                f"expected {adapter_row['artifact_size_bytes']}, got {live['artifact_size_bytes']}"
            )
        return live

    # ---- D10 Ed25519-gated promotion to SERVING ---------------------------------------------
    def promote_to_serving(
        self,
        adapter_id: str,
        grant: Any,
        *,
        actor: str = "user",
        guest_mode: bool = False,
        stop_latched: bool = False,
    ) -> dict[str, Any]:
        """Promote a registered adapter to ``SERVING`` after Ed25519 grant & on-disk tamper verification."""
        self._check_runtime_guards(
            actor,
            guest_mode=guest_mode,
            stop_latched=stop_latched,
            check_stop_latch=True,
        )
        raw_now = self._clock()
        if not _is_finite_number(raw_now):
            raise ValueError(f"clock returned non-finite timestamp: {raw_now!r}")
        now = float(raw_now)

        c = self._conn()
        try:
            adapter_row = self._fetch_adapter(c, adapter_id)
            if adapter_row is not None:
                self._check_not_durably_revoked(
                    c,
                    adapter_id=adapter_row["adapter_id"],
                    artifact_sha256=adapter_row["adapter_sha256"],
                )
            serving_rows = self._fetch_serving_adapters(c)
        finally:
            c.close()

        if adapter_row is None:
            raise AdapterRefused(f"unknown adapter_id: {adapter_id!r}")
        if adapter_row["state"] == "REVOKED":
            raise AdapterRefused(f"adapter {adapter_id!r} is permanently REVOKED and cannot be promoted")
        if adapter_row["state"] == "SERVING":
            raise AdapterRefused(f"adapter {adapter_id!r} is already SERVING")

        # Defense-in-depth re-check of license clearance and cumulative multi-seat VRAM budget
        check_seat_license_clearance(
            adapter_row["base_seat_id"],
            adapter_row["spdx_license"],
            seats=self._seats,
            base_model_id=adapter_row["base_model_id"],
        )
        check_adapter_vram_budget(
            adapter_row["base_seat_id"],
            adapter_row["adapter_vram_mib"],
            total_gpu_vram_mib=self.total_gpu_vram_mib,
            seats=self._seats,
            active_serving=serving_rows,
            candidate_adapter_id=adapter_id,
            artifact_size_bytes=adapter_row["artifact_size_bytes"],
        )

        # 1. Verify Ed25519 user-signed grant under DOMAIN_ADAPTER_PROMOTE (bound to seat, model, eval_receipt)
        sig_hex, grant_digest = self._verify_promote_grant(grant, adapter_row, now)

        # 2. Check replay before hashing (so replayed grant fails cleanly as AdapterGrantError)
        c = self._conn()
        try:
            replayed = c.execute(
                "SELECT adapter_id FROM adapter_grants WHERE sig_hex=? OR grant_digest=?",
                (sig_hex, grant_digest),
            ).fetchone()
        finally:
            c.close()
        if replayed is not None:
            raise AdapterGrantError("promotion grant replay refused: grant has already been consumed")

        # 3. Re-hash on-disk artifact before acquiring write lock to fail fast on tamper
        self._verify_artifact_untampered(adapter_row)

        # 4. Atomically re-verify bound row fields, durable revocation, cumulative VRAM, on-disk hash,
        #    consume grant, supersede prior serving incumbent, and promote to SERVING
        with self._tx() as conn:
            cur_row = self._fetch_adapter(conn, adapter_id)
            if cur_row is None:
                raise AdapterRefused(f"unknown adapter_id: {adapter_id!r}")

            for field in _BOUND_TXN_FIELDS:
                if cur_row[field] != adapter_row[field]:
                    raise AdapterTamperError(
                        f"adapter {adapter_id!r} row modified before promotion commit: "
                        f"bound field {field!r} changed"
                    )

            if cur_row["state"] == "REVOKED":
                raise AdapterRefused(f"adapter {adapter_id!r} is permanently REVOKED")
            if cur_row["state"] == "SERVING":
                raise AdapterRefused(f"adapter {adapter_id!r} is already SERVING")

            self._check_not_durably_revoked(
                conn,
                adapter_id=cur_row["adapter_id"],
                artifact_sha256=cur_row["adapter_sha256"],
            )

            check_seat_license_clearance(
                cur_row["base_seat_id"],
                cur_row["spdx_license"],
                seats=self._seats,
                base_model_id=cur_row["base_model_id"],
            )
            cur_serving = self._fetch_serving_adapters(conn)
            vram_info = check_adapter_vram_budget(
                cur_row["base_seat_id"],
                cur_row["adapter_vram_mib"],
                total_gpu_vram_mib=self.total_gpu_vram_mib,
                seats=self._seats,
                active_serving=cur_serving,
                candidate_adapter_id=adapter_id,
                artifact_size_bytes=cur_row["artifact_size_bytes"],
            )

            replay_row = conn.execute(
                "SELECT adapter_id FROM adapter_grants WHERE sig_hex=? OR grant_digest=?",
                (sig_hex, grant_digest),
            ).fetchone()
            if replay_row is not None:
                raise AdapterGrantError("promotion grant replay refused: grant has already been consumed")

            # Re-verify artifact SHA-256 on disk INSIDE the BEGIN IMMEDIATE transaction before flipping to SERVING.
            self._verify_artifact_untampered(cur_row)

            conn.execute(
                "INSERT INTO adapter_grants(sig_hex, grant_digest, adapter_id, adapter_sha256, "
                "base_seat_id, base_model_id, base_model_sha256, eval_receipt_sha256, used_utc) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    sig_hex,
                    grant_digest,
                    adapter_id,
                    cur_row["adapter_sha256"],
                    cur_row["base_seat_id"],
                    cur_row["base_model_id"],
                    cur_row["base_model_sha256"],
                    cur_row["eval_receipt_sha256"],
                    now,
                ),
            )

            incumbent_row = conn.execute(
                "SELECT adapter_id FROM adapters WHERE base_seat_id=? AND state='SERVING'",
                (cur_row["base_seat_id"],),
            ).fetchone()
            previous_adapter_id: str | None = incumbent_row[0] if incumbent_row is not None else None
            if previous_adapter_id is not None:
                conn.execute(
                    "UPDATE adapters SET state='REGISTERED', status_reason=? WHERE adapter_id=?",
                    (f"superseded_by:{adapter_id}", previous_adapter_id),
                )
                self._record_event(
                    conn,
                    previous_adapter_id,
                    "superseded",
                    "SERVING",
                    "REGISTERED",
                    actor,
                    {"superseded_by": adapter_id, "base_seat_id": cur_row["base_seat_id"]},
                    now,
                )

            conn.execute(
                "UPDATE adapters SET state='SERVING', previous_adapter_id=?, promoted_utc=?, "
                "status_reason='promoted' WHERE adapter_id=?",
                (previous_adapter_id, now, adapter_id),
            )
            self._record_event(
                conn,
                adapter_id,
                "promote",
                cur_row["state"],
                "SERVING",
                actor,
                {
                    "base_seat_id": cur_row["base_seat_id"],
                    "base_model_id": cur_row["base_model_id"],
                    "eval_receipt_sha256": cur_row["eval_receipt_sha256"],
                    "previous_adapter_id": previous_adapter_id,
                    "grant_digest": grant_digest,
                    "adapter_sha256": cur_row["adapter_sha256"],
                    "cumulative_vram_mib": vram_info["cumulative_vram_mib"],
                    "active_seats": vram_info["active_seats"],
                },
                now,
            )
            updated = self._fetch_adapter(conn, adapter_id)
            assert updated is not None

        return {
            "ok": True,
            **updated,
            "grant_digest": grant_digest,
            "vram_budget": vram_info,
            "hardware_live_trained": HARDWARE_LIVE_TRAINED,
            "hardware_note": HARDWARE_NOTE,
        }

    # ---- Automatic B5 regression demotion + verified incumbent restoration ------------------
    def demote_on_regression(
        self,
        adapter_id: str,
        *,
        reason: str,
        regression_metric: Any = None,
    ) -> dict[str, Any]:
        """Automatic B5 demotion: SERVING -> DEMOTED and restore valid untampered incumbent or base_model_only."""
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("reason must be a non-empty string")
        if regression_metric is not None:
            if isinstance(regression_metric, bool):
                raise ValueError("regression_metric must not be a boolean")
            if isinstance(regression_metric, (int, float)) and not _is_finite_number(regression_metric):
                raise ValueError(f"regression_metric must be finite, got {regression_metric!r}")
            try:
                json.dumps(regression_metric, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"regression_metric must be finite JSON-serializable: {exc}") from exc

        now = float(self._clock())

        c = self._conn()
        try:
            target = self._fetch_adapter(c, adapter_id)
            prev_row = (
                self._fetch_adapter(c, target["previous_adapter_id"])
                if target is not None and target["previous_adapter_id"]
                else None
            )
        finally:
            c.close()

        if target is None:
            raise AdapterRefused(f"unknown adapter_id: {adapter_id!r}")
        if target["state"] != "SERVING":
            raise AdapterRefused(
                f"adapter {adapter_id!r} cannot be demoted on regression from state {target['state']!r} "
                "(must be SERVING)"
            )

        restore_adapter_id: str | None = None
        restore_skip_reason: str | None = None
        if prev_row is not None:
            if prev_row["adapter_id"] == adapter_id:
                restore_skip_reason = "previous_adapter_self_reference"
            elif prev_row["state"] != "REGISTERED":
                restore_skip_reason = f"previous_adapter_state:{prev_row['state']}"
            elif prev_row["base_seat_id"] != target["base_seat_id"]:
                restore_skip_reason = "previous_adapter_seat_mismatch"
            else:
                try:
                    check_seat_license_clearance(
                        prev_row["base_seat_id"],
                        prev_row["spdx_license"],
                        seats=self._seats,
                        base_model_id=prev_row["base_model_id"],
                    )
                    check_adapter_vram_budget(
                        prev_row["base_seat_id"],
                        prev_row["adapter_vram_mib"],
                        total_gpu_vram_mib=self.total_gpu_vram_mib,
                        seats=self._seats,
                        artifact_size_bytes=prev_row["artifact_size_bytes"],
                    )
                    self._verify_artifact_untampered(prev_row)
                    restore_adapter_id = prev_row["adapter_id"]
                except (AdapterTamperError, AdapterAdmissionError, AdapterRefused) as exc:
                    restore_skip_reason = f"previous_adapter_verification_failed:{exc}"
        elif target["previous_adapter_id"]:
            restore_skip_reason = "previous_adapter_missing"

        with self._tx() as conn:
            cur_target = self._fetch_adapter(conn, adapter_id)
            if cur_target is None or cur_target["state"] != "SERVING":
                raise AdapterRefused(f"adapter {adapter_id!r} is no longer SERVING")

            # Re-verify incumbent state, durable revocation, cumulative VRAM, and on-disk hash atomically
            if restore_adapter_id is not None:
                cur_prev = self._fetch_adapter(conn, restore_adapter_id)
                if cur_prev is None or cur_prev["state"] != "REGISTERED":
                    restore_skip_reason = (
                        f"previous_adapter_state:{cur_prev['state'] if cur_prev else 'missing'}"
                    )
                    restore_adapter_id = None
                else:
                    try:
                        self._check_not_durably_revoked(
                            conn,
                            adapter_id=cur_prev["adapter_id"],
                            artifact_sha256=cur_prev["adapter_sha256"],
                        )
                        cur_serving = self._fetch_serving_adapters(conn)
                        check_adapter_vram_budget(
                            cur_prev["base_seat_id"],
                            cur_prev["adapter_vram_mib"],
                            total_gpu_vram_mib=self.total_gpu_vram_mib,
                            seats=self._seats,
                            active_serving=cur_serving,
                            candidate_adapter_id=cur_prev["adapter_id"],
                            artifact_size_bytes=cur_prev["artifact_size_bytes"],
                        )
                        self._verify_artifact_untampered(cur_prev)
                    except (AdapterTamperError, AdapterAdmissionError, AdapterRefused) as exc:
                        restore_skip_reason = f"previous_adapter_verification_failed:{exc}"
                        restore_adapter_id = None

            conn.execute(
                "UPDATE adapters SET state='DEMOTED', demoted_utc=?, status_reason=? WHERE adapter_id=?",
                (now, reason.strip(), adapter_id),
            )
            restored_to = BASE_MODEL_ONLY
            if restore_adapter_id is not None:
                conn.execute(
                    "UPDATE adapters SET state='SERVING', promoted_utc=?, status_reason=? WHERE adapter_id=?",
                    (now, f"restored_after_regression:{adapter_id}", restore_adapter_id),
                )
                restored_to = restore_adapter_id
                self._record_event(
                    conn,
                    restore_adapter_id,
                    "auto_restore",
                    "REGISTERED",
                    "SERVING",
                    "system",
                    {
                        "triggered_by_demotion_of": adapter_id,
                        "base_seat_id": cur_target["base_seat_id"],
                    },
                    now,
                )

            self._record_event(
                conn,
                adapter_id,
                "demote_on_regression",
                "SERVING",
                "DEMOTED",
                "system",
                {
                    "reason": reason.strip(),
                    "regression_metric": regression_metric,
                    "restored_to": restored_to,
                    "restore_skip_reason": restore_skip_reason,
                },
                now,
            )
            demoted_row = self._fetch_adapter(conn, adapter_id)
            assert demoted_row is not None

        return {
            "ok": True,
            **demoted_row,
            "reason": reason.strip(),
            "regression_metric": regression_metric,
            "restored_to": restored_to,
            "fallback_mode": "previous_adapter" if restore_adapter_id is not None else BASE_MODEL_ONLY,
            "restore_skip_reason": restore_skip_reason,
            "hardware_live_trained": HARDWARE_LIVE_TRAINED,
            "hardware_note": HARDWARE_NOTE,
        }

    # ---- Permanent revocation ---------------------------------------------------------------
    def revoke_adapter(
        self,
        adapter_id: str,
        *,
        reason: str,
        actor: str = "user",
        guest_mode: bool = False,
    ) -> dict[str, Any]:
        """Permanently mark an adapter ``REVOKED``, remove from serving, and refuse future re-promotion."""
        self._check_runtime_guards(actor, guest_mode=guest_mode, check_stop_latch=False)
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("reason must be a non-empty string")
        now = float(self._clock())

        with self._tx() as conn:
            row = self._fetch_adapter(conn, adapter_id)
            if row is None:
                raise AdapterRefused(f"unknown adapter_id: {adapter_id!r}")
            prev_state = row["state"]
            was_serving = prev_state == "SERVING"
            already_revoked = prev_state == "REVOKED"
            # Always ensure durable revocation entry exists in revoked_registry.
            conn.execute(
                "INSERT OR IGNORE INTO revoked_registry(adapter_id, artifact_sha256, reason, actor, revoked_utc) "
                "VALUES (?,?,?,?,?)",
                (adapter_id, row["adapter_sha256"], reason.strip(), actor, now),
            )
            if not already_revoked:
                conn.execute(
                    "UPDATE adapters SET state='REVOKED', revoked_utc=?, status_reason=? WHERE adapter_id=?",
                    (now, reason.strip(), adapter_id),
                )
                self._record_event(
                    conn,
                    adapter_id,
                    "revoke",
                    prev_state,
                    "REVOKED",
                    actor,
                    {
                        "reason": reason.strip(),
                        "was_serving": was_serving,
                        "artifact_sha256": row["adapter_sha256"],
                        "adapter_sha256": row["adapter_sha256"],
                    },
                    now,
                )
            updated = self._fetch_adapter(conn, adapter_id)
            assert updated is not None

        return {
            "ok": True,
            **updated,
            "was_serving": was_serving,
            "already_revoked": already_revoked,
            "hardware_live_trained": HARDWARE_LIVE_TRAINED,
            "hardware_note": HARDWARE_NOTE,
        }

    # ---- Read-only inspection ---------------------------------------------------------------
    def get_adapter(self, adapter_id: str) -> dict[str, Any] | None:
        c = self._conn()
        try:
            row = self._fetch_adapter(c, adapter_id)
        finally:
            c.close()
        if row is None:
            return None
        return {
            **row,
            "hardware_live_trained": HARDWARE_LIVE_TRAINED,
            "hardware_note": HARDWARE_NOTE,
        }

    def get_serving_adapter(self, seat_id: str) -> dict[str, Any] | None:
        """Return the currently SERVING adapter for `seat_id`, or None."""
        sid = str(seat_id or "").strip()
        if not sid:
            return None
        c = self._conn()
        try:
            row = c.execute(
                f"SELECT {self._SELECT_COLS} FROM adapters WHERE base_seat_id=? AND state='SERVING' LIMIT 1",
                (sid,),
            ).fetchone()
        finally:
            c.close()
        if row is None:
            return None
        return {
            **self._row_to_dict(row),
            "hardware_live_trained": HARDWARE_LIVE_TRAINED,
            "hardware_note": HARDWARE_NOTE,
        }

    def prepare_llama_lora_launch(
        self,
        seat_id: str,
        *,
        expected_base_model_sha256: str,
        snapshot_dir: Path | str,
        scale: float = 1.0,
    ) -> dict[str, Any] | None:
        """Verify and prepare a TOCTOU-hardened llama-server LoRA launch binding for `seat_id`.

        Fails closed:
        - Returns None when no adapter is SERVING for `seat_id`.
        - Requires exact `expected_base_model_sha256` match, verified local `snapshot_dir`,
          finite scale in (0.0, 2.0], and `.gguf` artifact format.
        - Rejects UNC paths and symlink / Windows reparse-point ancestors (failing closed on any
          non-ENOENT `lstat` error).
        - Streams artifact bytes in 1 MiB chunks from a single opened file descriptor directly to
          a unique temp file while hashing against registered `adapter_sha256` (zero multi-GiB RAM
          buffering), marks read-only (0o444), replaces into `<sha256[:24]>.gguf`, verifies any
          reused snapshot is read-only and digest-identical, and re-confirms DB state == SERVING.
        """
        import stat as _stat
        import tempfile as _tempfile

        if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not math.isfinite(scale) or not (0.0 < float(scale) <= 2.0):
            raise ValueError("LoRA scale must be a finite number in (0.0, 2.0]")
        want_base = str(expected_base_model_sha256 or "").strip().lower()
        if len(want_base) != 64 or any(ch not in "0123456789abcdef" for ch in want_base):
            raise ValueError("expected_base_model_sha256 must be a 64-char lowercase hex SHA-256")
        row = self.get_serving_adapter(seat_id)
        if row is None:
            return None
        if want_base != str(row["base_model_sha256"]).lower():
            raise AdapterRefused(
                f"base_model_sha256 mismatch for seat {seat_id!r}: expected {want_base}, "
                f"adapter bound to {row['base_model_sha256']}"
            )
        self._verify_artifact_untampered(row)
        artifact_path = Path(row["artifact_path"])
        if artifact_path.suffix.lower() != ".gguf":
            raise AdapterFormatError(
                f"llama-server LoRA hot-swapping requires a .gguf adapter, got {artifact_path.suffix!r}"
            )

        def _has_reparse_or_link(p: Path) -> bool:
            cur = p
            while True:
                try:
                    st = os.lstat(cur)
                except FileNotFoundError:
                    st = None
                except OSError:
                    return True  # fail closed on PermissionError or any unreadable ancestor
                if st is not None and (
                    cur.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & 0x400)
                ):
                    return True
                if cur.parent == cur:
                    return False
                cur = cur.parent

        if _has_reparse_or_link(artifact_path):
            raise AdapterTamperError(f"Refusing symlink/reparse-point path for {row['adapter_id']!r}")

        snap_root = Path(snapshot_dir)
        if str(snap_root).startswith(("\\\\", "//")) or _has_reparse_or_link(snap_root):
            raise AdapterTamperError("Refusing UNC or symlink/reparse-point snapshot directory")
        snap_root.mkdir(parents=True, exist_ok=True)
        if _has_reparse_or_link(snap_root):
            raise AdapterTamperError("Snapshot directory became a symlink/reparse point")

        open_flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(str(artifact_path), open_flags)
        hasher = hashlib.sha256()
        total = 0
        tmp_fd = -1
        tmp_path: Path | None = None
        try:
            tmp_fd, tmp_name = _tempfile.mkstemp(prefix=".lora-", suffix=".tmp", dir=str(snap_root))
            tmp_path = Path(tmp_name)
            st_fd = os.fstat(fd)
            if st_fd.st_size != int(row["artifact_size_bytes"]):
                raise AdapterTamperError(f"on-disk size changed during launch prep for {row['adapter_id']!r}")
            with os.fdopen(tmp_fd, "wb") as out_f:
                tmp_fd = -1
                while True:
                    chunk = os.read(fd, 1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_ADAPTER_ARTIFACT_BYTES:
                        raise AdapterTamperError("adapter exceeded MAX_ADAPTER_ARTIFACT_BYTES")
                    hasher.update(chunk)
                    out_f.write(chunk)
                out_f.flush()
                os.fsync(out_f.fileno())
        except BaseException:
            if tmp_fd >= 0:
                try:
                    os.close(tmp_fd)
                except OSError:
                    pass
            if tmp_path is not None:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            raise
        finally:
            os.close(fd)

        live_sha = hasher.hexdigest()
        if live_sha != row["adapter_sha256"]:
            try:
                tmp_path.unlink()
            except OSError:
                pass
            raise AdapterTamperError(f"on-disk artifact digest changed during launch prep for {row['adapter_id']!r}")

        snap_file = snap_root / f"lora-{live_sha[:24]}.gguf"
        try:
            if snap_file.exists():
                if _has_reparse_or_link(snap_file):
                    raise AdapterTamperError("Existing snapshot file is a symlink/reparse point")
                st_snap = os.lstat(snap_file)
                if bool(st_snap.st_mode & 0o222):
                    raise AdapterTamperError("Existing snapshot file is writable; refusing non-read-only snapshot")
                # Stream-verify existing snapshot digest
                h_snap = hashlib.sha256()
                with snap_file.open("rb") as sf:
                    while True:
                        blk = sf.read(1024 * 1024)
                        if not blk:
                            break
                        h_snap.update(blk)
                if h_snap.hexdigest() != live_sha:
                    raise AdapterTamperError("Existing snapshot file failed integrity verification")
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            else:
                os.chmod(tmp_path, _stat.S_IREAD)
                os.replace(tmp_path, snap_file)
        except BaseException:
            try:
                tmp_path.unlink()
            except OSError:
                pass
            raise

        # Re-confirm DB state after snapshotting so mid-flight demotion/supersession fails closed.
        current = self.get_serving_adapter(seat_id)
        if current is None or current["adapter_id"] != row["adapter_id"] or current["adapter_sha256"] != live_sha:
            raise AdapterRefused(f"Adapter {row['adapter_id']!r} was demoted or superseded during launch prep")

        cli_args = (
            ["--lora", str(snap_file)]
            if abs(float(scale) - 1.0) < 1e-9
            else ["--lora-scaled", str(snap_file), f"{float(scale):g}"]
        )
        return {
            "adapter_id": row["adapter_id"],
            "adapter_sha256": live_sha,
            "base_seat_id": row["base_seat_id"],
            "base_model_id": row["base_model_id"],
            "base_model_sha256": row["base_model_sha256"],
            "launch_path": str(snap_file),
            "verified_readonly_snapshot": True,
            "cli_args": cli_args,
        }

    def build_llama_lora_args(
        self,
        seat_id: str,
        *,
        expected_base_model_sha256: str,
        snapshot_dir: Path | str,
        scale: float = 1.0,
    ) -> list[str]:
        """Return tamper-verified, snapshot-bound llama-server CLI flags for the SERVING GGUF LoRA on `seat_id`."""
        binding = self.prepare_llama_lora_launch(
            seat_id,
            scale=scale,
            expected_base_model_sha256=expected_base_model_sha256,
            snapshot_dir=snapshot_dir,
        )
        return [] if binding is None else list(binding["cli_args"])

    def list_adapters(self) -> dict[str, Any]:
        """Return JSON-serializable adapter inventory and currently serving adapters per seat."""
        c = self._conn()
        try:
            rows = c.execute(
                f"SELECT {self._SELECT_COLS} FROM adapters ORDER BY registered_utc ASC, adapter_id ASC"
            ).fetchall()
        finally:
            c.close()

        adapters = [self._row_to_dict(r) for r in rows]
        active_serving = {
            a["base_seat_id"]: a for a in adapters if a["state"] == "SERVING"
        }
        return {
            "ok": True,
            "adapters": adapters,
            "active_serving": active_serving,
            "hardware_live_trained": HARDWARE_LIVE_TRAINED,
            "hardware_note": HARDWARE_NOTE,
        }

    def adapter_events(self, adapter_id: str | None = None) -> list[dict[str, Any]]:
        c = self._conn()
        try:
            if adapter_id is None:
                rows = c.execute(
                    "SELECT id, adapter_id, event, from_state, to_state, actor, detail_json, ts_utc "
                    "FROM adapter_events ORDER BY id ASC"
                ).fetchall()
            else:
                rows = c.execute(
                    "SELECT id, adapter_id, event, from_state, to_state, actor, detail_json, ts_utc "
                    "FROM adapter_events WHERE adapter_id=? ORDER BY id ASC",
                    (adapter_id,),
                ).fetchall()
        finally:
            c.close()
        return [
            {
                "id": r[0],
                "adapter_id": r[1],
                "event": r[2],
                "from_state": r[3],
                "to_state": r[4],
                "actor": r[5],
                "detail": json.loads(r[6]),
                "ts_utc": r[7],
            }
            for r in rows
        ]


__all__ = [
    "ADAPTER_STATES",
    "ALLOWED_ARTIFACT_EXTENSIONS",
    "ALLOWED_SPDX_LICENSES",
    "AdapterAdmissionError",
    "AdapterFormatError",
    "AdapterFoundryError",
    "AdapterFoundryRegistry",
    "AdapterGrantError",
    "AdapterLicenseError",
    "AdapterRefused",
    "AdapterTamperError",
    "AdapterVramBudgetError",
    "BASE_MODEL_ONLY",
    "DATA_CLASS_MAX",
    "DEFAULT_BUSY_TIMEOUT_MS",
    "DEFAULT_DB_NAME",
    "DEFAULT_GPU_VRAM_MIB",
    "DOMAIN_ADAPTER_PROMOTE",
    "FORBIDDEN_ARTIFACT_EXTENSIONS",
    "GGUF_MAGIC",
    "GGUF_SUPPORTED_VERSIONS",
    "HANDSFREE_LEVEL",
    "HARDWARE_LIVE_TRAINED",
    "HARDWARE_NOTE",
    "MAX_ADAPTER_ARTIFACT_BYTES",
    "MAX_GGML_TYPE_ID",
    "MAX_GRANT_CLOCK_SKEW_S",
    "MAX_GRANT_TTL_S",
    "MAX_LORA_RANK",
    "MAX_SAFETENSORS_HEADER_BYTES",
    "MIN_ADAPTER_VRAM_MIB",
    "RTX_5070_TI_VRAM_MIB",
    "SEAT_BASE_VRAM_GIB_DEFAULTS",
    "VramBudgetExceededError",
    "build_promotion_grant_payload",
    "check_adapter_vram_budget",
    "check_seat_license_clearance",
    "inspect_adapter_artifact",
    "sign_adapter_promote_grant",
]
