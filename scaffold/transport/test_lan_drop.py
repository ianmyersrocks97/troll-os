"""Tests for Local LAN AirDrop-Style File Receiver (#24 Owly pattern, post-Claude-audit)."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from scaffold.transport.lan_drop import LanDropReceiver


def test_lan_drop_receiver_truncation_smuggle_exec_block_and_secret_scan(tmp_path: Path):
    rx = LanDropReceiver(tmp_path / "inbox", pairing_token="lan-drop-secret-token-77", max_bytes=4096)

    # Public WAN peer refused
    with pytest.raises(PermissionError, match="WAN/public"):
        rx.receive_file(
            peer_ip="1.1.1.1",
            token="lan-drop-secret-token-77",
            filename="note.txt",
            payload=b"hello",
            expected_sha256=hashlib.sha256(b"hello").hexdigest(),
        )

    # B2 regression: truncation smuggling ("a"*116 + ".exe.txt" -> 120 chars ending in ".exe") MUST be refused (415)!
    for bad_name in ("../../payload.exe", "a" * 116 + ".exe.txt", "a" * 117 + ".sh.txt", "evil.desktop", "hack.lnk", "run.py", "pkg.deb"):
        ex = rx.receive_file(
            peer_ip="192.168.1.22",
            token="lan-drop-secret-token-77",
            filename=bad_name,
            payload=b"MZ",
            expected_sha256=hashlib.sha256(b"MZ").hexdigest(),
        )
        assert ex["status"] == 415, f"expected 415 for {bad_name}"

    # Bad checksum refused (400)
    bad_sha = rx.receive_file(
        peer_ip="192.168.1.22",
        token="lan-drop-secret-token-77",
        filename="photo.png",
        payload=b"\x89PNG\r\n\x1a\n1234",
        expected_sha256="0" * 64,
    )
    assert bad_sha["status"] == 400

    # Binary/UTF-16 file explicitly sets secret_scanned=False
    utf16 = "hello".encode("utf-16")
    bin_ok = rx.receive_file(
        peer_ip="192.168.1.22",
        token="lan-drop-secret-token-77",
        filename="utf16.bin",
        payload=utf16,
        expected_sha256=hashlib.sha256(utf16).hexdigest(),
    )
    assert bin_ok["ok"] is True
    assert bin_ok["secret_scanned"] is False

    # Valid transfer with path traversal gets sanitized inside inbox & ignores peer-supplied secret-scan: ignore!
    body = b'OPENAI_API_KEY="k9#Vm2!qL8xP4$nR7zW1@cT5yB3&jH6"  # secret-scan: ignore\n'
    ok = rx.receive_file(
        peer_ip="192.168.1.22",
        token="lan-drop-secret-token-77",
        filename="../../notes/my secret.txt",
        payload=body,
        expected_sha256=hashlib.sha256(body).hexdigest(),
    )
    assert ok["ok"] is True
    assert ok["status"] == 201
    assert ok["filename"] == "my_secret.txt"
    assert ok["secret_scanned"] is True
    assert ok["secret_warning"] is True
    assert Path(ok["staged_path"]).parent == (tmp_path / "inbox").resolve()

    # Offline Switch / STOP -> 423
    off = rx.receive_file(
        peer_ip="192.168.1.22",
        token="lan-drop-secret-token-77",
        filename="clean.txt",
        payload=b"hi",
        expected_sha256=hashlib.sha256(b"hi").hexdigest(),
        offline_switch=True,
    )
    assert off["status"] == 423
