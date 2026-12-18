"""Confined Deterministic Utility Suite (SymPy, Hashing, Archives, Diff, CSPRNG, Dates, Files).

Charter enforcement (Charter §12):
- §3A (On-device state): 100% deterministic local computation; zero network calls; $0 spend.
- §3B (Graceful degradation): Pure stdlib + SymPy 1.14.0 offline execution.
- §5.1 (Data classes): Local files default to P1; secrets are never echoed into logs.
- §5A (Inspectable triggers): Every file/archive/rename plan emits deterministic digests
  and reversible plans; zero destructive defaults (batch rename defaults to dry-run).
- §10.2 / §12 (Registry metadata): Declares HANDSFREE_LEVEL, DATA_CLASS_MAX,
  emits_provenance, interruption_class, and risk_tier.
- Path safety: All file, archive, diff, and folder utilities strictly block '..' traversal,
  Zip-Slip archive members, and symlink escapes outside workspace_root.
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import difflib
import hashlib
import math
import os
from pathlib import Path
import re
import secrets
import string
from typing import Any
import zipfile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import sympy as sp
from sympy.parsing.sympy_parser import (
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

from scaffold.adapters_factory.media_3d import (
    UnsafeMediaPathError,
    confine_path,
    sha256_file,
    validate_workspace_root,
)

CHARTER_SECTION = "§12"
HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P1"

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "adapters_factory.utility_suite",
    "role_id": "craft",
    "charter_section": CHARTER_SECTION,
    "charter_subsections": ["3A", "3B", "5.1", "5A", "10.2", "12"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "timely",
    "risk_tier": 0,
    "tools": {
        "sympy": {
            "version": getattr(sp, "__version__", "1.14.0"),
            "license": "BSD-3-Clause",
            "mode": "in-process",
        },
        "stdlib": {
            "modules": ["hashlib", "zipfile", "difflib", "secrets", "datetime", "pathlib"],
        },
    },
}


class UnsafeUtilityPathError(UnsafeMediaPathError):
    """Raised on path traversal, workspace escape, or Zip-Slip archive member."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 1. SymPy 1.14.0 Calculator, Symbolic Calculus & Financial Math
# ---------------------------------------------------------------------------

_ALLOWED_SYMPY_LOCALS: dict[str, Any] = {
    "pi": sp.pi,
    "E": sp.E,
    "e": sp.E,
    "I": sp.I,
    "oo": sp.oo,
    "sqrt": sp.sqrt,
    "sin": sp.sin,
    "cos": sp.cos,
    "tan": sp.tan,
    "asin": sp.asin,
    "acos": sp.acos,
    "atan": sp.atan,
    "sinh": sp.sinh,
    "cosh": sp.cosh,
    "tanh": sp.tanh,
    "exp": sp.exp,
    "log": sp.log,
    "ln": sp.log,
    "abs": sp.Abs,
    "Abs": sp.Abs,
    "factorial": sp.factorial,
    "floor": sp.floor,
    "ceiling": sp.ceiling,
    "Rational": sp.Rational,
    "x": sp.Symbol("x"),
    "y": sp.Symbol("y"),
    "z": sp.Symbol("z"),
    "t": sp.Symbol("t"),
}

_FORBIDDEN_EXPR_RE = re.compile(r"__|import|exec|eval|open|lambda|getattr|setattr|class|globals|locals", re.IGNORECASE)
_SYMPY_TRANSFORMS = standard_transformations + (implicit_multiplication_application,)


_SYMPY_SAFE_GLOBALS: dict[str, Any] = {
    "__builtins__": {},
    "Integer": sp.Integer,
    "Float": sp.Float,
    "Rational": sp.Rational,
    "Symbol": sp.Symbol,
    "Function": sp.Function,
}


def _safe_parse_sympy(expression: str) -> sp.Expr:
    expr_str = str(expression or "").strip()
    if not expr_str or len(expr_str) > 512:
        raise ValueError("expression must be 1..512 characters")
    if _FORBIDDEN_EXPR_RE.search(expr_str):
        raise ValueError("expression contains forbidden identifier")
    return parse_expr(
        expr_str,
        local_dict=dict(_ALLOWED_SYMPY_LOCALS),
        global_dict=dict(_SYMPY_SAFE_GLOBALS),
        transformations=standard_transformations,
        evaluate=True,
    )


def evaluate_expression(expression: str, *, precision: int = 12) -> dict[str, Any]:
    """Safely evaluate arithmetic/scientific expressions with SymPy 1.14.0."""
    expr = _safe_parse_sympy(expression)
    simplified = sp.simplify(expr)
    if simplified in (sp.zoo, sp.nan, sp.oo, -sp.oo):
        raise ZeroDivisionError(f"domain/singularity error evaluating {expression!r}: {simplified}")
    numeric_eval = simplified.evalf(int(precision))
    if numeric_eval.is_number and numeric_eval.is_real is False:
        raise ValueError(f"non-real domain result for {expression!r}: {numeric_eval}")
    numeric_float = float(numeric_eval) if numeric_eval.is_number else None
    return {
        "expression": expression,
        "exact": str(simplified),
        "numeric_str": str(numeric_eval),
        "numeric": numeric_float,
        "precision": int(precision),
        "sympy_version": sp.__version__,
    }


def symbolic_calculus(
    expression: str,
    operation: str,
    *,
    variable: str = "x",
) -> dict[str, Any]:
    """Evaluate symbolic diff, integrate, simplify, solve, factor, or expand via SymPy."""
    if variable not in {"x", "y", "z", "t"}:
        raise ValueError(f"unsupported variable {variable!r}; use one of x, y, z, t")
    var = sp.Symbol(variable)
    expr = _safe_parse_sympy(expression)
    op = str(operation).strip().lower()
    if op == "diff":
        res: Any = sp.diff(expr, var)
    elif op == "integrate":
        res = sp.integrate(expr, var)
    elif op == "simplify":
        res = sp.simplify(expr)
    elif op == "expand":
        res = sp.expand(expr)
    elif op == "factor":
        res = sp.factor(expr)
    elif op == "solve":
        res = sp.solve(expr, var)
    else:
        raise ValueError(f"unsupported symbolic operation: {operation!r}")
    return {
        "expression": expression,
        "operation": op,
        "variable": variable,
        "result": [str(r) for r in res] if isinstance(res, list) else str(res),
        "sympy_version": sp.__version__,
    }


def compute_loan_amortization(
    principal: float,
    annual_rate_pct: float,
    term_months: int,
) -> dict[str, Any]:
    """Compute exact fixed-rate loan payment, total interest, and ending balance."""
    p = float(principal)
    n = int(term_months)
    if p <= 0 or n <= 0 or annual_rate_pct < 0:
        raise ValueError("principal and term_months must be positive; rate must be non-negative")
    r = (float(annual_rate_pct) / 100.0) / 12.0
    if r == 0.0:
        payment = p / n
    else:
        payment = p * (r * (1.0 + r) ** n) / (((1.0 + r) ** n) - 1.0)
    balance = p
    total_interest = 0.0
    schedule_preview: list[dict[str, float | int]] = []
    for m in range(1, n + 1):
        interest = balance * r
        principal_paid = min(balance, payment - interest)
        balance = max(0.0, balance - principal_paid)
        total_interest += interest
        if m <= 3 or m == n:
            schedule_preview.append({
                "month": m,
                "payment": round(payment, 2),
                "principal": round(principal_paid, 2),
                "interest": round(interest, 2),
                "ending_balance": round(balance, 2),
            })
    return {
        "principal": round(p, 2),
        "annual_rate_pct": float(annual_rate_pct),
        "term_months": n,
        "monthly_payment": round(payment, 2),
        "total_paid": round(payment * n, 2),
        "total_interest": round(total_interest, 2),
        "ending_balance": round(balance, 2),
        "schedule_preview": schedule_preview,
    }


# ---------------------------------------------------------------------------
# 2. Unit Conversion (Dimension-Checked, Exact Round-Trip)
# ---------------------------------------------------------------------------

_LINEAR_UNITS: dict[str, tuple[str, float]] = {
    # length -> meter
    "m": ("length", 1.0),
    "km": ("length", 1000.0),
    "cm": ("length", 0.01),
    "mm": ("length", 0.001),
    "mi": ("length", 1609.344),
    "yd": ("length", 0.9144),
    "ft": ("length", 0.3048),
    "in": ("length", 0.0254),
    # mass -> kilogram
    "kg": ("mass", 1.0),
    "g": ("mass", 0.001),
    "mg": ("mass", 1e-6),
    "lb": ("mass", 0.45359237),
    "oz": ("mass", 0.028349523125),
    # time -> second
    "s": ("time", 1.0),
    "ms": ("time", 0.001),
    "min": ("time", 60.0),
    "h": ("time", 3600.0),
    "d": ("time", 86400.0),
    # data -> byte
    "B": ("data", 1.0),
    "KB": ("data", 1000.0),
    "MB": ("data", 1_000_000.0),
    "GB": ("data", 1_000_000_000.0),
    "KiB": ("data", 1024.0),
    "MiB": ("data", 1024.0 ** 2),
    "GiB": ("data", 1024.0 ** 3),
    # volume -> liter
    "L": ("volume", 1.0),
    "mL": ("volume", 0.001),
    "gal": ("volume", 3.785411784),
    # speed -> m/s
    "m/s": ("speed", 1.0),
    "km/h": ("speed", 1.0 / 3.6),
    "mph": ("speed", 0.44704),
}
_TEMP_UNITS = frozenset({"C", "F", "K"})


def convert_units(value: float, from_unit: str, to_unit: str) -> dict[str, Any]:
    """Convert value between compatible physical/data units; rejects dimension mismatches."""
    val = float(value)
    src = str(from_unit).strip()
    dst = str(to_unit).strip()
    if src in _TEMP_UNITS and dst in _TEMP_UNITS:
        if src == "C":
            kelvin = val + 273.15
        elif src == "F":
            kelvin = (val - 32.0) * (5.0 / 9.0) + 273.15
        else:
            kelvin = val
        if kelvin < 0.0:
            raise ValueError("temperature below absolute zero (0 K)")
        if dst == "C":
            converted = kelvin - 273.15
        elif dst == "F":
            converted = (kelvin - 273.15) * (9.0 / 5.0) + 32.0
        else:
            converted = kelvin
        return {
            "input_value": val,
            "from_unit": src,
            "to_unit": dst,
            "dimension": "temperature",
            "converted_value": round(converted, 9),
        }

    if src not in _LINEAR_UNITS or dst not in _LINEAR_UNITS:
        raise ValueError(f"unsupported unit conversion: {src!r} -> {dst!r}")
    dim_src, factor_src = _LINEAR_UNITS[src]
    dim_dst, factor_dst = _LINEAR_UNITS[dst]
    if dim_src != dim_dst:
        raise ValueError(f"incompatible dimensions: {src} ({dim_src}) vs {dst} ({dim_dst})")
    converted = (val * factor_src) / factor_dst
    return {
        "input_value": val,
        "from_unit": src,
        "to_unit": dst,
        "dimension": dim_src,
        "converted_value": round(converted, 12),
    }


# ---------------------------------------------------------------------------
# 3. Number Base & Text Encoding Conversion
# ---------------------------------------------------------------------------

_BASE_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def convert_number_base(value: str | int, from_base: int, to_base: int) -> dict[str, Any]:
    """Convert integer representation between any bases in 2..36."""
    fb, tb = int(from_base), int(to_base)
    if not (2 <= fb <= 36 and 2 <= tb <= 36):
        raise ValueError("bases must be in range 2..36")
    raw = str(value).strip()
    if not raw:
        raise ValueError("value must be non-empty")
    num = int(raw, fb)
    neg = num < 0
    rem = abs(num)
    if rem == 0:
        out = "0"
    else:
        chars: list[str] = []
        while rem > 0:
            rem, digit = divmod(rem, tb)
            chars.append(_BASE_DIGITS[digit])
        out = ("-" if neg else "") + "".join(reversed(chars))
    return {
        "input": raw,
        "from_base": fb,
        "to_base": tb,
        "decimal": num,
        "output": out,
    }


def convert_text_encoding(
    data: str | bytes,
    *,
    source_format: str = "utf-8",
    target_format: str = "base64",
) -> dict[str, Any]:
    """Convert bytes/text across utf-8, utf-16, ascii, latin-1, hex, base64, urlsafe_base64."""
    sf = str(source_format).strip().lower()
    tf = str(target_format).strip().lower()

    if isinstance(data, bytes):
        raw_bytes = data
    else:
        text = str(data)
        if sf == "base64":
            raw_bytes = base64.b64decode(text.encode("ascii"), validate=True)
        elif sf == "urlsafe_base64":
            raw_bytes = base64.urlsafe_b64decode(text.encode("ascii"))
        elif sf == "hex":
            raw_bytes = bytes.fromhex(text)
        elif sf in {"utf-8", "utf-16", "ascii", "latin-1"}:
            raw_bytes = text.encode(sf)
        else:
            raise ValueError(f"unsupported source_format: {source_format!r}")

    if tf == "base64":
        out = base64.b64encode(raw_bytes).decode("ascii")
    elif tf == "urlsafe_base64":
        out = base64.urlsafe_b64encode(raw_bytes).decode("ascii")
    elif tf == "hex":
        out = raw_bytes.hex()
    elif tf in {"utf-8", "utf-16", "ascii", "latin-1"}:
        out = raw_bytes.decode(tf)
    else:
        raise ValueError(f"unsupported target_format: {target_format!r}")

    return {
        "source_format": sf,
        "target_format": tf,
        "byte_length": len(raw_bytes),
        "output": out,
    }


# ---------------------------------------------------------------------------
# 4. CSPRNG Secret Generation (secrets stdlib; no secret in logs)
# ---------------------------------------------------------------------------

def generate_secret(
    length: int = 24,
    *,
    mode: str = "alphanumeric",
    include_symbols: bool = False,
) -> dict[str, Any]:
    """Generate cryptographically strong secrets using stdlib secrets (CSPRNG)."""
    n = int(length)
    if n < 8 or n > 256:
        raise ValueError("secret length must be in 8..256")
    m = str(mode).strip().lower()
    if m == "hex":
        secret_val = secrets.token_hex(n)[:n]
        alphabet_size = 16
    elif m == "urlsafe":
        secret_val = secrets.token_urlsafe(n)[:n]
        alphabet_size = 64
    elif m == "alphanumeric":
        alphabet = string.ascii_letters + string.digits
        if include_symbols:
            alphabet += "!@#$%^&*-_=+"
        secret_val = "".join(secrets.choice(alphabet) for _ in range(n))
        alphabet_size = len(alphabet)
    else:
        raise ValueError(f"unsupported secret mode: {mode!r}")

    entropy_bits = round(n * math.log2(alphabet_size), 2)
    return {
        "secret": secret_val,
        "length": len(secret_val),
        "mode": m,
        "csprng": "python.secrets",
        "entropy_bits": entropy_bits,
        "redacted_log_summary": f"<redacted_secret mode={m} len={len(secret_val)} entropy_bits={entropy_bits}>",
    }


# ---------------------------------------------------------------------------
# 5. Date, Duration & Timezone Math
# ---------------------------------------------------------------------------

def _parse_iso_dt(iso_str: str) -> datetime:
    dt = datetime.fromisoformat(str(iso_str).strip())
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def calculate_date_duration(start_iso: str, end_iso: str) -> dict[str, Any]:
    """Calculate exact elapsed duration between two ISO-8601 timestamps (leap/DST aware)."""
    start = _parse_iso_dt(start_iso)
    end = _parse_iso_dt(end_iso)
    delta = end - start
    total_sec = delta.total_seconds()
    sign = -1 if total_sec < 0 else 1
    abs_sec = abs(total_sec)
    days, rem = divmod(int(abs_sec), 86400)
    hours, rem = divmod(rem, 3600)
    minutes, seconds = divmod(rem, 60)
    return {
        "start_iso": start.isoformat(),
        "end_iso": end.isoformat(),
        "sign": sign,
        "total_seconds": total_sec,
        "total_hours": round(total_sec / 3600.0, 6),
        "total_days": round(total_sec / 86400.0, 6),
        "breakdown": {
            "days": days,
            "hours": hours,
            "minutes": minutes,
            "seconds": seconds,
        },
    }


def convert_timezone(iso_timestamp: str, target_tz: str) -> dict[str, Any]:
    """Convert ISO-8601 timestamp to an IANA timezone or fixed UTC offset (e.g., UTC+02:00)."""
    dt = _parse_iso_dt(iso_timestamp)
    tz_label = str(target_tz).strip()
    m = re.fullmatch(r"UTC([+-])(\d{2}):?(\d{2})", tz_label, re.IGNORECASE)
    if tz_label.upper() == "UTC":
        tz_obj: Any = timezone.utc
    elif m:
        sign = 1 if m.group(1) == "+" else -1
        offset = timedelta(hours=int(m.group(2)), minutes=int(m.group(3))) * sign
        tz_obj = timezone(offset)
    else:
        try:
            tz_obj = ZoneInfo(tz_label)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"unknown timezone {target_tz!r}") from exc
    converted = dt.astimezone(tz_obj)
    return {
        "source_iso": dt.isoformat(),
        "target_tz": tz_label,
        "converted_iso": converted.isoformat(),
        "utc_offset_seconds": int(converted.utcoffset().total_seconds()) if converted.utcoffset() else 0,
    }


def shift_timestamp(
    start_iso: str,
    *,
    days: int = 0,
    hours: int = 0,
    minutes: int = 0,
    seconds: int = 0,
) -> dict[str, Any]:
    """Shift an ISO-8601 timestamp by a deterministic timedelta."""
    dt = _parse_iso_dt(start_iso)
    shifted = dt + timedelta(days=int(days), hours=int(hours), minutes=int(minutes), seconds=int(seconds))
    return {
        "start_iso": dt.isoformat(),
        "shifted_iso": shifted.isoformat(),
        "delta_seconds": (shifted - dt).total_seconds(),
    }


# ---------------------------------------------------------------------------
# 6. Confined File Utilities (Zero Destructive Defaults, Traversal Blocked)
# ---------------------------------------------------------------------------

def _confine_utility(
    path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    must_exist: bool = False,
    allow_dir: bool = False,
) -> Path:
    try:
        return confine_path(path, workspace_root, must_exist=must_exist, allow_dir=allow_dir)
    except UnsafeMediaPathError as exc:
        raise UnsafeUtilityPathError(str(exc)) from exc


def file_checksum(
    file_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    algorithm: str = "sha256",
) -> dict[str, Any]:
    """Compute a confined file checksum (sha256, sha512, blake2b, sha1, md5)."""
    alg = str(algorithm).strip().lower()
    if alg not in {"sha256", "sha512", "blake2b", "sha1", "md5"}:
        raise ValueError(f"unsupported checksum algorithm: {algorithm!r}")
    src = _confine_utility(file_path, workspace_root, must_exist=True)
    h = hashlib.new(alg)
    with src.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return {
        "path": str(src),
        "algorithm": alg,
        "digest": h.hexdigest(),
        "bytes": src.stat().st_size,
    }


def find_duplicates(
    target_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Find byte-identical duplicate files inside a confined folder (strictly read-only, zero delete)."""
    root = validate_workspace_root(workspace_root)
    scan_dir = _confine_utility(target_dir, root, must_exist=True, allow_dir=True)
    if not scan_dir.is_dir():
        raise UnsafeUtilityPathError(f"target_dir is not a directory: {scan_dir}")

    by_size: dict[int, list[Path]] = {}
    scanned = 0
    for item in sorted(scan_dir.rglob("*")):
        if not item.is_file():
            continue
        confined = _confine_utility(item, root, must_exist=True)
        scanned += 1
        by_size.setdefault(confined.stat().st_size, []).append(confined)

    groups: list[dict[str, Any]] = []
    reclaimable_bytes = 0
    for size, paths in sorted(by_size.items()):
        if len(paths) < 2:
            continue
        by_hash: dict[str, list[Path]] = {}
        for p in paths:
            by_hash.setdefault(sha256_file(p), []).append(p)
        for digest, dup_paths in sorted(by_hash.items()):
            if len(dup_paths) < 2:
                continue
            # Byte-exact verification against first file
            first_bytes = dup_paths[0].read_bytes()
            verified = [p for p in dup_paths if p.read_bytes() == first_bytes]
            if len(verified) >= 2:
                reclaimable_bytes += size * (len(verified) - 1)
                groups.append({
                    "sha256": digest,
                    "bytes_each": size,
                    "count": len(verified),
                    "files": [p.relative_to(root).as_posix() for p in verified],
                })

    return {
        "scanned_files": scanned,
        "duplicate_group_count": len(groups),
        "reclaimable_bytes": reclaimable_bytes,
        "deleted_files": 0,
        "groups": groups,
    }


def create_zip_archive(
    source_paths: list[str | os.PathLike[str]],
    archive_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Compress confined files into a confined ZIP archive with member SHA-256 manifest."""
    root = validate_workspace_root(workspace_root)
    dst = _confine_utility(archive_path, root, must_exist=False)
    if dst.suffix.lower() != ".zip":
        raise UnsafeUtilityPathError(f"archive_path must end with .zip: {dst.name}")
    dst.parent.mkdir(parents=True, exist_ok=True)

    members: list[dict[str, Any]] = []
    with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for spath in source_paths:
            src = _confine_utility(spath, root, must_exist=True)
            arcname = src.relative_to(root).as_posix()
            zf.write(src, arcname=arcname)
            members.append({
                "arcname": arcname,
                "bytes": src.stat().st_size,
                "sha256": sha256_file(src),
            })

    return {
        "archive_path": str(dst),
        "archive_sha256": sha256_file(dst),
        "archive_bytes": dst.stat().st_size,
        "member_count": len(members),
        "members": members,
    }


def extract_zip_archive(
    archive_path: str | os.PathLike[str],
    destination_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Extract a ZIP archive into a confined folder while strictly blocking Zip-Slip traversal."""
    root = validate_workspace_root(workspace_root)
    src = _confine_utility(archive_path, root, must_exist=True)
    dest = _confine_utility(destination_dir, root, must_exist=False, allow_dir=True)
    dest.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest.resolve(strict=True)

    extracted: list[dict[str, Any]] = []
    with zipfile.ZipFile(src, "r") as zf:
        infos = zf.infolist()
        # First pass: validate EVERY member before writing anything (fail closed!)
        validated_targets: list[tuple[zipfile.ZipInfo, Path]] = []
        for info in infos:
            name = info.filename
            if "\x00" in name or name.startswith(("/", "\\")) or ":" in name:
                raise UnsafeUtilityPathError(f"Zip-Slip absolute or colon member rejected: {name!r}")
            member_path = Path(name)
            if ".." in member_path.parts:
                raise UnsafeUtilityPathError(f"Zip-Slip traversal member rejected: {name!r}")
            target = (dest_resolved / member_path).resolve(strict=False)
            if not target.is_relative_to(dest_resolved) or not target.is_relative_to(root):
                raise UnsafeUtilityPathError(f"Zip-Slip destination escape rejected: {name!r}")
            # Reject Unix symlink entries inside zip
            unix_mode = info.external_attr >> 16
            if (unix_mode & 0o170000) == 0o120000:
                raise UnsafeUtilityPathError(f"Zip symlink member rejected: {name!r}")
            validated_targets.append((info, target))

        for info, target in validated_targets:
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            data = zf.read(info)
            target.write_bytes(data)
            extracted.append({
                "arcname": info.filename,
                "path": str(target),
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            })

    return {
        "archive_path": str(src),
        "destination_dir": str(dest_resolved),
        "extracted_count": len(extracted),
        "extracted": extracted,
    }


def inspect_file_metadata(
    target_path: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Return typed metadata and SHA-256 for a confined file."""
    root = validate_workspace_root(workspace_root)
    src = _confine_utility(target_path, root, must_exist=True)
    st = src.stat()
    return {
        "path": str(src),
        "relative_path": src.relative_to(root).as_posix(),
        "name": src.name,
        "suffix": src.suffix.lower(),
        "bytes": st.st_size,
        "mtime_iso": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(timespec="seconds"),
        "sha256": sha256_file(src),
    }


def plan_batch_rename(
    target_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    prefix: str = "",
    suffix: str = "",
    replace_from: str = "",
    replace_to: str = "",
    glob: str = "*",
    apply: bool = False,
) -> dict[str, Any]:
    """Build (and optionally apply) a collision-checked reversible batch rename plan.

    Defaults to `apply=False` (non-destructive dry-run).
    """
    root = validate_workspace_root(workspace_root)
    folder = _confine_utility(target_dir, root, must_exist=True, allow_dir=True)
    if not folder.is_dir():
        raise UnsafeUtilityPathError(f"target_dir is not a directory: {folder}")

    for part in (prefix, suffix, replace_to):
        if any(ch in part for ch in ("/", "\\", "..", "\x00")):
            raise UnsafeUtilityPathError(f"unsafe rename fragment rejected: {part!r}")

    plan: list[dict[str, str]] = []
    seen_targets: set[str] = set()
    for item in sorted(folder.glob(glob)):
        if not item.is_file():
            continue
        src = _confine_utility(item, root, must_exist=True)
        stem = src.stem
        if replace_from:
            stem = stem.replace(replace_from, replace_to)
        new_name = f"{prefix}{stem}{suffix}{src.suffix}"
        dst = _confine_utility(src.parent / new_name, root, must_exist=False)
        norm_dst = os.path.normcase(str(dst))
        if norm_dst in seen_targets:
            raise ValueError(f"batch rename collision detected on target: {new_name!r}")
        seen_targets.add(norm_dst)
        if dst != src:
            plan.append({
                "source": src.relative_to(root).as_posix(),
                "target": dst.relative_to(root).as_posix(),
                "source_abs": str(src),
                "target_abs": str(dst),
            })

    applied = False
    if apply and plan:
        # Ensure no pre-existing untouched file would be overwritten
        planned_sources = {os.path.normcase(p["source_abs"]) for p in plan}
        for entry in plan:
            t_path = Path(entry["target_abs"])
            if t_path.exists() and os.path.normcase(entry["target_abs"]) not in planned_sources:
                raise FileExistsError(f"refusing to overwrite existing file: {t_path}")
        for entry in plan:
            Path(entry["source_abs"]).rename(Path(entry["target_abs"]))
        applied = True

    return {
        "dry_run": not applied,
        "applied": applied,
        "rename_count": len(plan),
        "plan": [{"source": p["source"], "target": p["target"]} for p in plan],
        "reverse_map": {p["target"]: p["source"] for p in plan},
    }


def diff_texts(
    text_a: str,
    text_b: str,
    *,
    label_a: str = "a",
    label_b: str = "b",
    context_lines: int = 3,
) -> dict[str, Any]:
    """Compute a unified diff and line-change summary between two strings."""
    lines_a = str(text_a).splitlines(keepends=True)
    lines_b = str(text_b).splitlines(keepends=True)
    diff_lines = list(
        difflib.unified_diff(lines_a, lines_b, fromfile=label_a, tofile=label_b, n=int(context_lines))
    )
    added = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
    return {
        "identical": len(diff_lines) == 0,
        "added_lines": added,
        "removed_lines": removed,
        "diff": "".join(diff_lines),
    }


def diff_text_files(
    path_a: str | os.PathLike[str],
    path_b: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
    *,
    context_lines: int = 3,
) -> dict[str, Any]:
    """Compute a unified diff between two confined text files."""
    root = validate_workspace_root(workspace_root)
    fa = _confine_utility(path_a, root, must_exist=True)
    fb = _confine_utility(path_b, root, must_exist=True)
    res = diff_texts(
        fa.read_text(encoding="utf-8", errors="replace"),
        fb.read_text(encoding="utf-8", errors="replace"),
        label_a=fa.relative_to(root).as_posix(),
        label_b=fb.relative_to(root).as_posix(),
        context_lines=context_lines,
    )
    res["file_a_sha256"] = sha256_file(fa)
    res["file_b_sha256"] = sha256_file(fb)
    return res


def measure_folder_usage(
    target_dir: str | os.PathLike[str],
    workspace_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Measure logical disk usage by folder and extension inside workspace_root (read-only)."""
    root = validate_workspace_root(workspace_root)
    folder = _confine_utility(target_dir, root, must_exist=True, allow_dir=True)
    if not folder.is_dir():
        raise UnsafeUtilityPathError(f"target_dir is not a directory: {folder}")

    total_bytes = 0
    file_count = 0
    dir_count = 0
    by_ext: dict[str, int] = {}
    by_subdir: dict[str, int] = {}
    inaccessible: list[str] = []

    for item in sorted(folder.rglob("*")):
        try:
            if item.is_dir():
                dir_count += 1
                continue
            confined = _confine_utility(item, root, must_exist=True)
            size = confined.stat().st_size
        except (OSError, UnsafeUtilityPathError) as exc:
            inaccessible.append(f"{item}: {exc}")
            continue
        file_count += 1
        total_bytes += size
        ext = confined.suffix.lower() or "<no_ext>"
        by_ext[ext] = by_ext.get(ext, 0) + size
        rel_parts = confined.relative_to(folder).parts
        bucket = rel_parts[0] if len(rel_parts) > 1 else "."
        by_subdir[bucket] = by_subdir.get(bucket, 0) + size

    return {
        "folder": str(folder),
        "total_logical_bytes": total_bytes,
        "file_count": file_count,
        "dir_count": dir_count,
        "by_extension_bytes": dict(sorted(by_ext.items())),
        "by_subdir_bytes": dict(sorted(by_subdir.items())),
        "inaccessible_paths": inaccessible,
    }


__all__ = [
    "CHARTER_SECTION",
    "DATA_CLASS_MAX",
    "HANDSFREE_LEVEL",
    "REGISTRY_ENTRY",
    "UnsafeUtilityPathError",
    "calculate_date_duration",
    "compute_loan_amortization",
    "convert_number_base",
    "convert_text_encoding",
    "convert_timezone",
    "convert_units",
    "create_zip_archive",
    "diff_text_files",
    "diff_texts",
    "evaluate_expression",
    "extract_zip_archive",
    "file_checksum",
    "find_duplicates",
    "generate_secret",
    "inspect_file_metadata",
    "measure_folder_usage",
    "plan_batch_rename",
    "shift_timestamp",
    "symbolic_calculus",
]
