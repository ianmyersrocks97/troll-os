"""Emulator-only test sender. Dedicated profile, separate pairing and encrypted data pipes."""
from contextlib import contextmanager
import json
import io
import secrets
import struct
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
import os
from pathlib import Path
import socket
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jvm_loopback import ROOT, trial_frames, encode

ADB = ["D:/Tools/Android/platform-tools/adb.exe", "-s", "emulator-5554"]


def guard():
    if Path.cwd() != ROOT or any(os.path.lexists(ROOT / p) for p in ("STOP","ledger/overseer/STOP")):
        raise PermissionError("outside trial")


@contextmanager
def forward(endpoint):
    guard()
    if endpoint not in ("pair", "data"):
        raise ValueError("unrecognized endpoint")
    port = int(subprocess.check_output(ADB + ["forward", "tcp:0", "localabstract:hive.w28.trial." + endpoint],
                                      timeout=10))
    try:
        yield port
    finally:
        subprocess.run(ADB + ["forward", "--remove", "tcp:" + str(port)], timeout=10, check=True)


def send(port, blob, expected):
    guard()
    with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
        conn.sendall(blob)
        if conn.recv(1) != bytes([expected]):
            raise ValueError("unexpected acknowledgement")


def linux_frames():
    guard()
    sessions = [secrets.token_bytes(48) for _ in range(2)]
    keys = b""
    for raw in sessions:
        keys += raw[:16].hex().encode() + HKDF(algorithm=hashes.SHA256(), length=32,
                salt=raw[:16], info=encode(["hive-handoff-v1","host","phone-fixture"])).derive(raw[16:])
    command = ["wsl.exe", "-d", "hexgenie", "-u", "hexgenie", "--exec", "/usr/bin/unshare",
               "--user", "--map-root-user", "--net", "/usr/bin/python3", "-IB",
               "scaffold/transport/linux_sender.py"]
    wire = io.BytesIO(subprocess.check_output(command, input=b"".join(sessions), timeout=20))
    packets = []
    for index in range(4):
        length, = struct.unpack(">H", wire.read(2))
        data = wire.read(length)
        if len(data) != length or not 22 < length <= 1046:
            raise ValueError("invalid packet")
        packets.append(data)
    if wire.read(1):
        raise ValueError("extra packets")
    old, first, second, third = packets
    damaged = first[:-1] + bytes([first[-1] ^ 1])
    return keys, (old, old, damaged, first, first, second, third)


def main():
    guard()
    if subprocess.check_output(ADB + ["emu","avd","name"],timeout=10).splitlines()[0] != b"HIVE_Offline_API35":
        raise PermissionError("dedicated emulator required")
    if sys.argv[1:] not in ([], ["--linux"]):
        raise ValueError("unsupported mode")
    linux = bool(sys.argv[1:])
    config, frames = linux_frames() if linux else trial_frames()
    with forward("pair") as port:
        send(port, config[:64], 1)
        send(port, config[64:], 1)
    with forward("data") as port:
        for frame, expected in zip(frames, (0,0,0,1,0,2,0), strict=True):
            send(port, frame, expected)
    print(json.dumps(dict(scope="synthetic historical W28 host to API35 via two local ADB forwards",
                          sessions=2, received=7, committed=1, duplicate=1, rejected=5,
                          internet_permission=False, sender="networkless WSL namespace" if linux else "Windows", fedora_transport=False, physical=False)))


if __name__ == "__main__":
    main()
