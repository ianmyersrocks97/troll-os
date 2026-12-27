"""A bounded reader for small, flat-metadata ZIP and Office packages.

Never extract paths. Verify the complete inventory, local header agreement and
actual bytes of every member, including those the document renderer ignores.
No ZIP64, multi-volume, streaming descriptors, encryption, extra fields or
comments. The supported subset uses just stored bytes or raw DEFLATE.
"""
from __future__ import annotations

from io import BytesIO
from pathlib import PureWindowsPath
import stat
import struct
import unicodedata
import zipfile
import zlib

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


class ArchiveError(ValueError):
    """Public reasons never contain filenames, metadata, or decompressed text."""


def _need(condition, message="Unsupported ZIP structure or metadata."):
    if not condition:
        raise ArchiveError(message)


def check_directory(raw: bytes, *, max_files: int):
    """Bound central-directory work before constructing any ZipInfo objects."""
    end = struct.Struct("<4s4H2IH")
    _need(isinstance(raw, bytes) and len(raw) >= end.size)
    magic, disk, owner, disk_count, count, size, start, comment = end.unpack_from(raw, len(raw) - end.size)
    _need(magic == b"PK\x05\x06" and disk == owner == 0 and not comment)
    _need(0 < count == disk_count <= max_files, "ZIP entry count exceeds the supported limit.")
    _need(count * 46 <= size <= count * (46 + 512) and start + size == len(raw) - end.size)
    # No alternate directory, extra headers, split entries or trailing payload.
    at = start
    for _ in range(count):
        _need(at + 46 <= len(raw) - end.size and raw[at:at+4] == b"PK\x01\x02")
        name, extra, note, volume = struct.unpack_from("<4H", raw, at + 28)
        _need(0 < name <= 512 and not (extra or note or volume))
        at += 46 + name
    _need(at == start + size)
    return start


def check_entry(info: zipfile.ZipInfo):
    """Reject unusual names and filesystem object types regardless of host OS."""
    name = info.filename
    parts = name.split("/")
    _need(name and name == info.orig_filename and len(parts) <= 32
          and not any(c in '<>:"\\|?*' or unicodedata.category(c).startswith("C") for c in name)
          and all(part and part not in (".", "..") and part == part.strip()
                  and not part.endswith(".") and not PureWindowsPath(part).is_reserved() for part in parts),
          "Zip-Slip path or ambiguous member name rejected.")
    kind = stat.S_IFMT(info.external_attr >> 16)
    _need(kind != stat.S_IFLNK, "Zip-Slip symlink entry rejected.")
    _need(kind in (0, stat.S_IFREG) and not info.is_dir() and not info.external_attr & 0x41e,
          "Only ordinary ZIP files are supported.")
    _need(info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
          "Choose a ZIP with stored or DEFLATE entries only.")
    allowed = 0x0800 | (6 if info.compress_type == zipfile.ZIP_DEFLATED else 0)
    _need(not info.flag_bits & ~allowed and not info.extra and not info.comment and not info.volume
          and not info.reserved and info.extract_version <= 20)
    _need(info.compress_type != zipfile.ZIP_STORED or info.compress_size == info.file_size)


def _member(raw, info, at, boundary):
    header = struct.Struct("<4s5H3I2H")
    _need(at == info.header_offset and at + header.size <= boundary)
    magic, version, flags, method, _, _, crc, length, size, name_size, extra = header.unpack_from(raw, at)
    _need(magic == b"PK\x03\x04" and version == info.extract_version and not extra
          and flags == info.flag_bits and method == info.compress_type
          and (crc, length, size) == (info.CRC, info.compress_size, info.file_size))
    start = at + header.size
    offset = start + name_size
    end = offset + length
    _need(0 < name_size <= 512 and end <= boundary
          and raw[start:offset] == info.filename.encode("utf-8" if flags & 0x800 else "cp437"))
    data = raw[offset:end]
    if method == zipfile.ZIP_DEFLATED:
        inflater = zlib.decompressobj(-zlib.MAX_WBITS)
        # ZipExtFile exposes no more than the declared size. A capped raw
        # inflate checks the actual end of the stream as well as the length.
        data = inflater.decompress(data, size + 1)
        _need(inflater.eof and not inflater.unused_data and not inflater.unconsumed_tail)
    _need(len(data) == size and zlib.crc32(data) == crc, "ZIP content failed length or integrity checks.")
    return data, end


def read_archive(path, *, max_files, max_total, max_member=None, max_input=None, max_ratio=None):
    """Return verified, in-memory regular members under caller's fixed limits."""
    if max_member is None:
        max_member = max_total
    if max_input is None:
        max_input = max_total
    with path.open("rb") as stream:
        raw = stream.read(max_input + 1)
    _need(len(raw) <= max_input, "Compressed ZIP exceeds the local limit.")
    boundary = check_directory(raw, max_files=max_files)
    try:
        with zipfile.ZipFile(BytesIO(raw), "r", allowZip64=False) as archive:
            rows = sorted(archive.infolist(), key=lambda info: info.header_offset)
            _need(0 < len(rows) <= max_files and archive.start_dir == boundary and not archive.comment)
            seen = set()
            total = 0
            for info in rows:
                check_entry(info)
                key = unicodedata.normalize("NFC", info.filename).casefold()
                _need(key not in seen, "Repeated ZIP entry rejected.")
                seen.add(key)
                total += info.file_size
                _need(0 <= info.file_size <= max_member and total <= max_total,
                      "ZIP uncompressed size exceeds the local limit.")
                if max_ratio is not None and info.file_size > 1 << 20:
                    _need(info.file_size <= max_ratio * info.compress_size, "ZIP compression exceeds the local limit.")
            for name in seen:
                parts = name.split("/")
                _need(all("/".join(parts[:i]) not in seen for i in range(1, len(parts))))
            result, at = {}, 0
            for info in rows:
                result[info.filename], at = _member(raw, info, at, boundary)
            _need(at == boundary)
            return result
    except (zipfile.BadZipFile, UnicodeError, NotImplementedError, struct.error, EOFError, zlib.error) as exc:
        raise ArchiveError("Unreadable or incomplete ZIP package.") from exc
