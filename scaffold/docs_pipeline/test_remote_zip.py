"""Tests for Remote/Large-ZIP Partial Byte-Range Reader (#34 Sonniss)."""
from __future__ import annotations

import http.server
import re
import threading
import zipfile
from pathlib import Path

import pytest

from scaffold.docs_pipeline.remote_zip import HttpRangeReader, LocalFileRangeReader, PartialZipReader


def _make_sample_zip(path: Path) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # One large stored audio-like filler (250 KB) + two small target files
        zf.writestr("sfx/giant_ambience.wav", bytes(range(256)) * 1000, compress_type=zipfile.ZIP_STORED)
        zf.writestr("sfx/footstep_wood.txt", b"wood-footstep-take-01-48khz-mono-clean-wav")
        zf.writestr("sfx/stored_meta.json", b'{"pack":"sonniss"}', compress_type=zipfile.ZIP_STORED)


def test_partial_zip_reads_only_small_fraction_of_local_archive(tmp_path: Path):
    zpath = tmp_path / "pack.zip"
    _make_sample_zip(zpath)
    total_size = zpath.stat().st_size

    reader = LocalFileRangeReader(zpath)
    pz = PartialZipReader(reader)
    entries = pz.list_entries()
    names = {e.filename for e in entries}
    assert names == {"sfx/giant_ambience.wav", "sfx/footstep_wood.txt", "sfx/stored_meta.json"}

    payload = pz.read_member("sfx/footstep_wood.txt")
    assert payload == b"wood-footstep-take-01-48khz-mono-clean-wav"
    assert pz.read_member("sfx/stored_meta.json") == b'{"pack":"sonniss"}'

    # Crucially, we read < 5% of the 250 KB archive (completely skipped the large WAV!)
    assert reader.bytes_read < total_size * 0.05


def test_partial_zip_over_loopback_http_range_and_p0_remote_block(tmp_path: Path):
    # Non-loopback URL blocked by default per Charter P0
    with pytest.raises(ValueError, match="loopback only"):
        HttpRangeReader("https://cdn.example.com/sonniss.zip")

    zpath = tmp_path / "http_pack.zip"
    _make_sample_zip(zpath)
    blob = zpath.read_bytes()

    class RangeHandler(http.server.BaseHTTPRequestHandler):
        def do_HEAD(self):  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Length", str(len(blob)))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()

        def do_GET(self):  # noqa: N802
            m = re.match(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
            if not m:
                self.send_response(400)
                self.end_headers()
                return
            s, e = int(m.group(1)), int(m.group(2))
            chunk = blob[s : e + 1]
            self.send_response(206)
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            self.wfile.write(chunk)

        def log_message(self, format, *args):  # noqa: A002
            return

    srv = http.server.HTTPServer(("127.0.0.1", 0), RangeHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        hr = HttpRangeReader(f"http://127.0.0.1:{port}/pack.zip")
        pz = PartialZipReader(hr)
        assert pz.read_member("sfx/footstep_wood.txt") == b"wood-footstep-take-01-48khz-mono-clean-wav"
        assert hr.range_calls >= 3
        assert hr.bytes_read < len(blob) * 0.6
    finally:
        srv.shutdown()
        srv.server_close()
