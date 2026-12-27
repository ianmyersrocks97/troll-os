"""Private English OCR for selected images, scanned documents and receipts.

Only a re-encoded raster crosses stdin. The two installations use identical
English data and TSV configuration from the approved workstation and image.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .core import Blocked
from .execution import cancelled, stopped
from .process_lease import captured

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_WIN = Path("C:/Program Files/Tesseract-OCR")
_EXECUTABLE = _WIN / "tesseract.exe" if os.name == "nt" else Path("/usr/bin/tesseract")
_DATA = _WIN / "tessdata" if os.name == "nt" else Path("/usr/share/tesseract-ocr/5/tessdata")
_BIN_SHA = ("babb405f4366b480d02cd8ff2bac8d497170f6c1711ce6f3d5d8bf0fb7fa6ed9" if os.name == "nt" else
            "74b76a5b994adcc18be362bf64ed5118082b2401d5d9a35242e92fc4c62e2b4b")
_ENG_SHA = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
_TSV_SHA = "59d079bb75d8b3d7c839a3564580cb559e362c93a9d70f234e421c0c3e767e04"
_MISSING = "This system needs the approved local Tesseract program and English data."


def _check(path, digest):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 32 << 20:
        raise Blocked(_MISSING)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise Blocked(_MISSING)


def recognize(root, png, *, boxes=False, stop=cancelled):
    if type(png) is not bytes or not png.startswith(b"\x89PNG\r\n\x1a\n") or len(png) > 64 << 20:
        raise ValueError("Supply a decoded still image.")
    stopped(stop)
    try:
        _check(_EXECUTABLE, _BIN_SHA)
        _check(_DATA / "eng.traineddata", _ENG_SHA)
        command = [_EXECUTABLE, "stdin", "stdout", "-l", "eng"]
        if boxes:
            _check(_DATA / "configs/tsv", _TSV_SHA)
            command.extend(["--psm", "6", "tsv"])
        with TemporaryDirectory(dir=root, prefix="ocr-") as tmp:
            env = {k: v for k, v in os.environ.items() if k.upper() in ("WINDIR", "SYSTEMROOT")}
            env.update(TESSDATA_PREFIX=str(_DATA), OMP_THREAD_LIMIT="1", HOME=tmp, TMPDIR=tmp, TEMP=tmp, TMP=tmp)
            run = captured(command, tmp, env, 45, data=png, check=stop, max_mib=1024)
    except InterruptedError:
        raise
    except subprocess.TimeoutExpired:
        raise Blocked("The local OCR time limit was reached. Try a smaller image.") from None
    except OSError:
        raise Blocked(_MISSING) from None
    if run.returncode or len(run.stdout) > 4 << 20:
        raise Blocked("The local OCR engine did not return usable text.")
    stopped(stop)
    # Match the text produced by Office Studio on every OS. A CR before
    # a line break would change field recognition for invoice line endings.
    return run.stdout.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n").strip()
