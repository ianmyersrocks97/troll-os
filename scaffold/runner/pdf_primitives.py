"""W08 in-memory vector PDF profile. Only bound submit takes producer data."""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

from scaffold.runner import file_primitives as files, stage_receipt as stage
from scaffold.runner.file_primitives import _require
from scaffold.runner.media_primitives import _scope

OPERATIONS = MappingProxyType({
    "pdf_create": "HIVE-043", "pdf_read": "HIVE-043",
    "pdf_split": "HIVE-044", "pdf_merge": "HIVE-044",
})
MAX_PAGES, MAX_BYTES = 8, 4096
Pages = tuple[tuple[int, int, int, int], ...]


@dataclass(frozen=True, slots=True)
class Result:
    capability: str
    operation: str
    value: bytes | Pages = field(repr=False)


def input_digest(directory: Path, request: dict, docs: tuple[bytes, ...]) -> str:
    """Trusted driver only. Hash the approved parameters and ordered artifacts."""
    body = dict(scope=directory.name, request=request,
                documents_sha256=[hashlib.sha256(raw).hexdigest() for raw in docs])
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def _pages(pages):
    _require(type(pages) is tuple and 1 <= len(pages) <= MAX_PAGES)
    for page in pages:
        _require(type(page) is tuple and len(page) == 4
                 and all(type(bar) is int and 1 <= bar <= 8 for bar in page))


def _request(request, docs, grant):
    op = grant.operation
    args = {"pdf_create": ("pages",), "pdf_read": (), "pdf_split": ("start", "end"), "pdf_merge": ()}[op]
    _require(type(request) is dict and len(request) == 3 + len(args))
    data = {}
    for key, value in request.items():
        _require(type(key) is str and len(key) <= 16)
        if key not in args:
            _require(type(value) is str and len(value) <= 74)
        elif key == "pages":
            _pages(value)
        else:
            _require(type(value) is int and 0 <= value <= MAX_PAGES)
        data[key] = value
    _require(data.keys() == {"work_id", "operation", "capability", *args}
             and data["work_id"] == grant.work_id and data["operation"] == op
             and data["capability"] == OPERATIONS[op])
    if op == "pdf_split":
        _require(data["start"] < data["end"])
    _require(type(docs) is tuple)
    if op == "pdf_merge":
        _require(2 <= len(docs) <= MAX_PAGES)
    else:
        _require(len(docs) == (0 if op == "pdf_create" else 1))
    _require(all(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES for raw in docs))
    return data


def _encode(pages: Pages) -> bytes:
    _pages(pages)
    kids = b" ".join(b"%d 0 R" % (3 + 2*i) for i in range(len(pages)))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(pages), kids)]
    for page in pages:
        stream = b"0 g\n" + b"".join(b"%d 12 9 %d re f\n" % (9 + 15*i, 6*bar)
                                     for i, bar in enumerate(page))
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 72 72] "
                       b"/Resources << >> /Contents %d 0 R >>" % (len(objects) + 2))
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))

    raw = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(raw))
        raw.extend(b"%d 0 obj\n%s\nendobj\n" % (number, obj))
    start = len(raw)
    size = len(objects) + 1
    raw.extend(b"xref\n0 %d\n0000000000 65535 f \n" % size)
    for offset in offsets:
        raw.extend(b"%010d 00000 n \n" % offset)
    raw.extend(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (size, start))
    _require(len(raw) <= MAX_BYTES)
    return bytes(raw)


def _decode(raw: bytes) -> Pages:
    """Extract bounded candidates only. Exact reserialization checks every other byte."""
    _require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES)
    streams = raw.split(b"\nstream\n", MAX_PAGES + 1)[1:]
    _require(1 <= len(streams) <= MAX_PAGES)
    pages = []
    for stream in streams:
        lines = stream.partition(b"\nendstream")[0].split(b"\n")
        _require(len(lines) == 6 and lines[0] == b"0 g" and lines[-1] == b"")
        heights = []
        for line in lines[1:5]:
            match = re.fullmatch(rb"[0-9]{1,2} 12 9 ([0-9]{1,2}) re f", line)
            _require(match is not None)
            heights.append(int(match[1]) // 6)
        pages.append(tuple(heights))
    result = tuple(pages)
    _require(_encode(result) == raw)  # Includes bar geometry, lengths, tree, xref and EOF.
    return result


def _evaluate(data, docs):
    op = data["operation"]
    if op == "pdf_create":
        expected = data["pages"]
    elif op == "pdf_merge":
        expected = tuple(page for raw in docs for page in _decode(raw))
        _require(len(expected) <= MAX_PAGES)
    else:
        pages = _decode(docs[0])
        if op == "pdf_read":
            return pages
        _require(op == "pdf_split" and data["end"] <= len(pages))
        expected = pages[data["start"]:data["end"]]
    raw = _encode(expected)
    _require(_decode(raw) == expected)
    return raw


class PdfHost(files.FileHost):
    """One trusted driver, one empty private scope and independent grant per step."""

    def bind_pdf(self, *, directory: Path, grant: stage.Grant):
        try:
            _require(type(grant) is stage.Grant and grant.vault_ref is None
                     and type(directory) is type(self._root) and str(directory.parent) == str(self._root)
                     and re.fullmatch(r"pdf-[a-f0-9]{16}", directory.name)
                     and type(grant.destination) is type(directory) and str(grant.destination) == str(directory / "result")
                     and type(grant.operation) is str and grant.operation in OPERATIONS
                     and type(grant.work_id) is str and re.fullmatch(r"HX-[A-Z0-9][A-Z0-9_-]{0,70}", grant.work_id)
                     and type(grant.input_digest) is str and re.fullmatch("[a-f0-9]{64}", grant.input_digest))
            self._check(grant)
            original = _scope(directory)
        except Exception:
            raise ValueError("invalid PDF binding") from None

        def submit(request, docs):
            try:
                deadline = time.monotonic_ns() + 10_000_000_000

                def check():
                    _require(original == _scope(directory))
                    self._check(grant)
                    _require(time.monotonic_ns() < deadline)

                data = _request(request, docs, grant)
                _require(grant.input_digest == input_digest(directory, data, docs))
                check()
                self._permit(grant)
                check()
                value = _evaluate(data, docs)
                check()
                return Result(data["capability"], grant.operation, value)
            except Exception:
                return "denied"

        return submit
