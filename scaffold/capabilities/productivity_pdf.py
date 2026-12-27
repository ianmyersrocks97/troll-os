"""Bounded transport for the fixed offline PDF child, and trusted static PDF writing.

Only base64 data crosses the pipes. No path, module name or command is accepted
from a job. The interpreter and worker are selected by the installation.
"""
from __future__ import annotations

from base64 import b64decode, b64encode
from contextlib import contextmanager, suppress
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time

from .core import Blocked
from .execution import cancelled, stopped
from .productivity_base import BUDGET, require, text

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_START_SECONDS = 60
_RUN_SECONDS = 15
_WIRE_LIMIT = 24 << 20
_PROGRAM = Path(__file__).with_name("productivity_pdf_worker.py")
_DENIED = "PDF processing needs the installed restricted worker. It could not start safely."
_REFUSED = "The restricted PDF reader refused this document. Use static, unencrypted PDFs of up to 40 pages and 8 MiB."


@contextmanager
def _restricted_worker(cwd):
    """Reap the complete owned job before any pipe or scratch cleanup."""
    from .process_lease import launch
    if os.name != "nt" and sys.platform != "linux":
        raise Blocked(_DENIED)
    program = _PROGRAM.resolve(strict=True)
    env = {"LC_ALL": "C.UTF-8"}
    if os.name == "nt":
        program = program.with_name("productivity_pdf_windows.py").resolve(strict=True)
        for key in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE"):
            if os.environ.get(key):
                env[key] = os.environ[key]
        env.update(TMP=cwd, TEMP=cwd)
    proc = None
    interrupted = None
    try:
        with launch([sys.executable, "-I", "-B", "-u", program], cwd, env, max_mib=384, max_processes=3,
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            try:
                yield proc
            except InterruptedError as exc:
                interrupted = exc
                raise
    except (OSError, subprocess.SubprocessError):
        if interrupted is not None:
            raise interrupted from None
        raise
    finally:
        if proc is not None:
            thread = getattr(proc, "_hive_transfer", None)
            if thread is not None:
                thread.join(timeout=2)
            for pipe in (proc.stdin, proc.stdout):
                with suppress(OSError, ValueError):
                    pipe.close()


def _isolated_exchange(payload):
    # A short-lived launcher can still hold a cwd handle while exiting. Always
    # retire the job first. Never turn a requested cancellation into a parser error.
    scratch = TemporaryDirectory(prefix="hive-pdf-")
    interrupted = None
    try:
        with _restricted_worker(scratch.name) as proc:
            return _transfer(proc, payload)
    except InterruptedError as exc:
        interrupted = exc
        raise
    finally:
        for attempt in range(12):
            try:
                scratch.cleanup()
                break
            except PermissionError:
                if attempt == 11:
                    if interrupted is None:
                        raise
                else:
                    time.sleep(.05)


def _transfer(proc, payload):
    stopped(cancelled)
    ready = threading.Event()
    result = []

    def exchange():
        try:
            if proc.stdout.readline(7) != b"READY\n":
                return
            ready.set()
            proc.stdin.write(payload)
            proc.stdin.close()
            result.append(proc.stdout.read(_WIRE_LIMIT + 1))
        except (OSError, ValueError):
            return

    thread = threading.Thread(target=exchange, daemon=True)
    proc._hive_transfer = thread
    thread.start()
    active = False
    deadline = time.monotonic() + _START_SECONDS
    while thread.is_alive() or proc.poll() is None:
        stopped(cancelled)
        if ready.is_set() and not active:
            deadline, active = time.monotonic() + _RUN_SECONDS, True
        if result and len(result[0]) > _WIRE_LIMIT:
            raise Blocked("The PDF output exceeds the restricted reader's limit.")
        if time.monotonic() >= deadline:
            raise Blocked("The restricted PDF worker reached its time limit. Choose a smaller document.")
        if thread.is_alive():
            thread.join(.04)
        else:
            try:
                proc.wait(.04)
            except subprocess.TimeoutExpired:
                pass
    stopped(cancelled)
    if not ready.is_set():
        raise Blocked(_DENIED)
    if proc.returncode != 0 or not result or not 0 < len(result[0]) <= _WIRE_LIMIT:
        raise ValueError(_REFUSED)
    return result[0]


def pdf_job(op, files, **settings):
    stopped(cancelled)
    require(op in {"inspect", "merge", "checkmerge", "fill", "checkfill", "images", "overlay", "checkocr"})
    require(type(files) is list and 1 <= len(files) <= 13)
    require(all(isinstance(raw, bytes) and 0 < len(raw) <= BUDGET for raw in files))
    inputs = files[:-1] if op.startswith("check") else files
    require(sum(map(len, inputs)) <= BUDGET and sum(map(len, files)) <= 2*BUDGET)
    payload = json.dumps({"op": op, "files": [b64encode(raw).decode("ascii") for raw in files], "settings": settings},
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    require(0 < len(payload) <= _WIRE_LIMIT)
    try:
        raw = _isolated_exchange(payload)
    except InterruptedError:
        raise
    except (OSError, ImportError, subprocess.SubprocessError):
        raise Blocked(_DENIED) from None
    data = json.loads(raw)
    require(type(data) is dict)
    if op in ("inspect", "checkocr"):
        pages = data["pages"]
        require(isinstance(pages, list) and 0 < len(pages) <= 40 and all(type(t) is str for t in pages)
                and sum(map(len, pages)) <= 300000)
        return pages
    if op == "images":
        require(type(data["images"]) is list and 0 < len(data["images"]) <= 5)
        images = [b64decode(value, validate=True) for value in data["images"]]
        require(sum(map(len, images)) <= BUDGET and all(raw.startswith(b"\x89PNG\r\n\x1a\n") for raw in images))
        return images
    if op.startswith("check"):
        require(data.get("valid") is True)
        return True
    out = b64decode(data["pdf"], validate=True)
    require(out.startswith(b"%PDF-") and out.rstrip().endswith(b"%%EOF") and 0 < len(out) <= BUDGET)
    return out


def _literal(value):
    require(isinstance(value, str) and value.isascii() and all(" " <= c <= "~" for c in value))
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _assemble(objects):
    """Emit only locally constructed PDF objects and fresh offsets."""
    raw = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(raw))
        raw.extend(f"{i} 0 obj\n{obj}\nendobj\n".encode("ascii"))
    offset = len(raw)
    raw.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode("ascii"))
    for location in offsets:
        raw.extend(f"{location:010d} 00000 n \n".encode("ascii"))
    raw.extend(f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{offset}\n%%EOF\n".encode("ascii"))
    return bytes(raw)


def _stream(body):
    return f"<< /Length {len(body)} >>\nstream\n{body}endstream"


def proof_pdf(pages, *, invisible=False):
    """Write bounded, fixed page boxes or invisible OCR overlays from literal lines."""
    require(1 <= len(pages) <= 40)
    children = " ".join(f"{4 + 2*i} 0 R" for i in range(len(pages)))
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Count {len(pages)} /Kids [{children}] >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, lines in enumerate(pages):
        require(1 <= len(lines) <= 40)
        boxes = "" if invisible else "/TrimBox [9 9 603 783] /BleedBox [0 0 612 792] "
        objects.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] " + boxes
                       + "/Resources << /Font << /F1 3 0 R >> >> " + f"/Contents {5 + 2*i} 0 R >>")
        body = "BT\n" + ("3 Tr\n" if invisible else "") + "/F1 11 Tf\n54 750 Td\n15 TL\n"
        body += "".join(f"({_literal(v)}) Tj\nT*\n" for v in lines)
        objects.append(_stream(body + "ET\n"))
    return _assemble(objects)


def local_form(value=""):
    """One portable AcroForm template for a text field. No URL, scripts, actions or signature."""
    if value:
        text(value, 120)
    label = _literal(value)
    return _assemble([
        "<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [6 0 R] /DR << /Font << /F1 3 0 R >> >> /DA (/F1 11 Tf 0 g) >> >>",
        "<< /Type /Pages /Count 1 /Kids [4 0 R] >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Annots [6 0 R] /Resources << /Font << /F1 3 0 R >> >> /Contents 5 0 R >>",
        _stream("BT\n/F1 11 Tf\n54 750 Td\n(Name) Tj\nET\n"),
        f"<< /Type /Annot /Subtype /Widget /Rect [54 694 550 725] /FT /Tx /MaxLen 120 /T (name) /V ({label}) "
        "/DA (/F1 11 Tf 0 g) /AP << /N 7 0 R >> /P 4 0 R /F 4 >>",
        _stream(f"BT\n/F1 11 Tf\n3 10 Td\n({label}) Tj\nET\n").replace(
            "<< /Length", "<< /Type /XObject /Subtype /Form /BBox [0 0 496 31] /Resources << /Font << /F1 3 0 R >> >> /Length"),
    ])
