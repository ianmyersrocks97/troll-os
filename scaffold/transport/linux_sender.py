"""Offline Linux sender for the exact public W28 checkpoint. Pipe transport only."""
from pathlib import Path
import socket
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from w28_relay import fixture
from virtual_relay import Client


def main():
    if (sys.platform != "linux" or not sys.flags.isolated or not sys.dont_write_bytecode
            or socket.if_nameindex() != [(1, "lo")] or len(Path("/proc/net/route").read_text().splitlines()) > 1):
        raise PermissionError("network namespace required")
    source = Client("host")
    target = "phone-fixture"
    checkpoint, _ = fixture()
    # Each enrollment receives fresh material from the pairing controller.
    for count in (1, 3):
        raw = sys.stdin.buffer.read(48)
        if len(raw) != 48:
            raise ValueError("invalid session")
        source.pair(target, raw[:16].hex(), raw[16:])
        for _ in range(count):
            packet = source.seal(target, checkpoint)
            wire = struct.pack(">Q12sH", packet.sequence, packet.nonce, len(packet.sealed)) + packet.sealed
            sys.stdout.buffer.write(struct.pack(">H", len(wire)) + wire)
        source.revoke(target)


if __name__ == "__main__":
    main()
