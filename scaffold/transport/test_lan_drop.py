"""Tests for Local LAN AirDrop-Style File Receiver (#24 Owly pattern)."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from scaffold.transport.lan_drop import LanDropReceiver


def test_lan_drop_receiver_checksum_sanitization_exec_block_and_secret_flag(tmp_path: Path):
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

    # Executable refused (415)
    ex = rx.receive_file(
        peer_ip="192.168.1.22",
        token="lan-drop-secret-token-77",
        filename="../../payload.exe",
        payload=b"MZ",
        expected_sha256=hashlib.sha256(b"MZ").hexdigest(),
    )
    assert ex["status"] == 415

    # Bad checksum refused (400)
    bad_sha = rx.receive_file(
        peer_ip="192.168.1.22",
        token="lan-drop-secret-token-77",
        filename="photo.png",
        payload=b"\x89PNG\r\n\x1a\n1234",
        expected_sha256="0" * 64,
    )
    assert bad_sha["status"] == 400

    # Valid transfer with path traversal gets sanitized inside inbox & flags embedded secret!
    body = b'OPENAI_API_KEY="k9#Vm2!qL8xP4$nR7zW1@cT5yB3&jH6"\n'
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
