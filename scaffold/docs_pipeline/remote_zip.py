"""Partial-Read Remote/Large-ZIP Reader via Targeted Byte Ranges (Phase 2 #34 Sonniss).

Reads a ZIP archive's Central Directory and extracts individual named files using ONLY
targeted byte-range fetches (`Range: bytes=start-end`) without downloading or reading the
entire multi-GB archive! Supports:
- Local large archives (`LocalFileRangeReader` — great for multi-GB Sonniss SFX packs on HDD).
- Loopback HTTP Range servers (`HttpRangeReader` — strict loopback by default per Charter P0,
  with opt-in `allow_remote=True` only when explicitly authorized by the caller).
- Path-traversal protection and strict per-member decompression size caps (ZIP-bomb safe).
"""
from __future__ import annotations

import struct
import urllib.parse
import urllib.request
import zlib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

_EOCD_SIG = b"PK\x05\x06"
_CD_SIG = b"PK\x01\x02"
_LFH_SIG = b"PK\x03\x04"
_LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None:
        return None


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


class ByteRangeReader(Protocol):
    def size(self) -> int: ...
    def read_range(self, start: int, length: int) -> bytes: ...


class LocalFileRangeReader:
    """Byte-range reader over a local file that tracks exact bytes read (for verification)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.bytes_read = 0
        self.range_calls = 0

    def size(self) -> int:
        return self.path.stat().st_size

    def read_range(self, start: int, length: int) -> bytes:
        if start < 0 or length < 0:
            raise ValueError("invalid range")
        with self.path.open("rb") as fh:
            fh.seek(start)
            data = fh.read(length)
        self.bytes_read += len(data)
        self.range_calls += 1
        return data


class HttpRangeReader:
    """HTTP Range byte reader (loopback-only by default per Charter P0)."""

    def __init__(self, url: str, *, allow_remote: bool = False, timeout_s: float = 10.0) -> None:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise ValueError("URL must be http or https")
        if not allow_remote and (parsed.hostname or "").lower() not in _LOOPBACK:
            raise ValueError("Charter P0: HttpRangeReader defaults to loopback only (pass allow_remote=True if T2-approved)")
        self.url = url
        self.timeout_s = timeout_s
        self.bytes_read = 0
        self.range_calls = 0
        self._size: int | None = None

    def size(self) -> int:
        if self._size is not None:
            return self._size
        req = urllib.request.Request(self.url, method="HEAD")
        with _NO_PROXY_OPENER.open(req, timeout=self.timeout_s) as resp:
            cl = resp.headers.get("Content-Length")
            if not cl:
                raise ValueError("server did not report Content-Length")
            self._size = int(cl)
        return self._size

    def read_range(self, start: int, length: int) -> bytes:
        if start < 0 or length <= 0:
            return b""
        end = start + length - 1
        req = urllib.request.Request(self.url, headers={"Range": f"bytes={start}-{end}"}, method="GET")
        with _NO_PROXY_OPENER.open(req, timeout=self.timeout_s) as resp:
            status = getattr(resp, "status", 0)
            if status != 206:
                raise ValueError(f"server did not honor Range request (HTTP {status}; expected 206)")
            data = resp.read(length + 1)
        if len(data) > length:
            raise ValueError("server ignored Range header and returned more bytes than requested")
        self.bytes_read += len(data)
        self.range_calls += 1
        return data


@dataclass(frozen=True)
class ZipEntry:
    filename: str
    compress_type: int
    compressed_size: int
    uncompressed_size: int
    local_header_offset: int
    crc32: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _safe_member_name(name: str) -> str:
    norm = name.replace("\\", "/")
    if norm.startswith("/") or ".." in norm.split("/"):
        raise ValueError(f"unsafe ZIP member path: {name!r}")
    return norm


class PartialZipReader:
    """Inspect Central Directory and extract individual files via byte ranges only."""

    def __init__(self, reader: ByteRangeReader, *, max_extract_bytes: int = 32 << 20) -> None:
        self.reader = reader
        self.max_extract_bytes = max_extract_bytes
        self._entries: dict[str, ZipEntry] | None = None

    def list_entries(self) -> list[ZipEntry]:
        if self._entries is None:
            self._load_central_directory()
        assert self._entries is not None
        return list(self._entries.values())

    def _load_central_directory(self) -> None:
        total = self.reader.size()
        if total < 22:
            raise ValueError("archive too small to be a valid ZIP")
        # Probe a compact 4 KiB tail first (covers >99% of archives with short comments); widen to 65557 only if needed.
        idx = -1
        tail = b""
        for probe in (4096, 65557):
            tail_len = min(total, probe)
            tail = self.reader.read_range(total - tail_len, tail_len)
            idx = tail.rfind(_EOCD_SIG)
            if idx >= 0 or tail_len == total:
                break
        if idx < 0:
            raise ValueError("ZIP End-of-Central-Directory signature not found")
        if idx + 22 > len(tail):
            raise ValueError("truncated EOCD record")

        _, _, _, _, total_entries, cd_size, cd_offset, _ = struct.unpack("<4sHHHHIIH", tail[idx : idx + 22])
        if cd_offset == 0xFFFFFFFF or cd_size == 0xFFFFFFFF:
            raise ValueError("ZIP64 archives are not yet supported by PartialZipReader")
        if cd_size > 32 << 20:
            raise ValueError("central directory exceeds 32 MiB safety cap")

        cd_bytes = self.reader.read_range(cd_offset, cd_size)
        entries: dict[str, ZipEntry] = {}
        pos = 0
        for _ in range(total_entries):
            if pos + 46 > len(cd_bytes) or cd_bytes[pos : pos + 4] != _CD_SIG:
                break
            fields = struct.unpack("<4sHHHHHHIIIHHHHHII", cd_bytes[pos : pos + 46])
            comp_method = fields[4]
            crc = fields[7]
            comp_size = fields[8]
            uncomp_size = fields[9]
            name_len = fields[10]
            extra_len = fields[11]
            comment_len = fields[12]
            lh_offset = fields[16]
            raw_name = cd_bytes[pos + 46 : pos + 46 + name_len].decode("utf-8", errors="replace")
            pos += 46 + name_len + extra_len + comment_len
            safe_name = _safe_member_name(raw_name)
            entries[safe_name] = ZipEntry(
                filename=safe_name,
                compress_type=comp_method,
                compressed_size=comp_size,
                uncompressed_size=uncomp_size,
                local_header_offset=lh_offset,
                crc32=crc,
            )
        self._entries = entries

    def read_member(self, filename: str) -> bytes:
        if self._entries is None:
            self._load_central_directory()
        assert self._entries is not None
        safe_name = _safe_member_name(filename)
        entry = self._entries.get(safe_name)
        if entry is None:
            raise KeyError(f"member not found in ZIP: {filename!r}")
        if entry.uncompressed_size > self.max_extract_bytes or entry.compressed_size > self.max_extract_bytes:
            raise ValueError(f"member {filename!r} exceeds max_extract_bytes ({self.max_extract_bytes})")

        lh_fixed = self.reader.read_range(entry.local_header_offset, 30)
        if len(lh_fixed) < 30 or lh_fixed[:4] != _LFH_SIG:
            raise ValueError("invalid ZIP local file header")
        _, _, _, _, _, _, _, _, _, name_len, extra_len = struct.unpack("<4sHHHHHIIIHH", lh_fixed)
        data_offset = entry.local_header_offset + 30 + name_len + extra_len
        compressed = self.reader.read_range(data_offset, entry.compressed_size)

        if entry.compress_type == 0:
            if len(compressed) > self.max_extract_bytes:
                raise ValueError("stored payload exceeded max_extract_bytes")
            raw = compressed
        elif entry.compress_type == 8:
            decomp = zlib.decompressobj(-zlib.MAX_WBITS)
            raw = decomp.decompress(compressed, self.max_extract_bytes + 1)
            if len(raw) > self.max_extract_bytes:
                raise ValueError("decompressed payload exceeded max_extract_bytes (ZIP bomb guard)")
            raw += decomp.flush()
        else:
            raise ValueError(f"unsupported ZIP compression method: {entry.compress_type}")

        if (zlib.crc32(raw) & 0xFFFFFFFF) != entry.crc32:
            raise ValueError(f"CRC32 mismatch extracting {filename!r}")
        return raw
