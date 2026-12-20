"""Proof-only. Establish a positive control in this unit before execing its actual launcher."""
import os
import socket
import sys

# PrivateTmp remains on. The proof drop-in mirrors this one dummy socket into
# its private .X11-unix. No real X server, display cookie or coordinator token.
kind, = sys.argv[1:]
with socket.socket(socket.AF_UNIX) as control:
    control.settimeout(8)
    control.connect("/run/hx-proof-display/X98")
    control.sendall(kind.encode("ascii"))
    control.shutdown(socket.SHUT_WR)
    if control.recv(2, socket.MSG_WAITALL) != b"OK":
        raise SystemExit("Display positive control failed.")
os.environ["DISPLAY"] = ":98"
os.execv("/usr/bin/python3", ["/usr/bin/python3", "-IB", "/usr/libexec/hexgenie/host-launch.py", kind])
