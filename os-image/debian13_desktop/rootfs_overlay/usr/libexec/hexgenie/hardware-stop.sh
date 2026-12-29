#!/bin/sh
# Hardware Stop (Sway Mod4+Escape / XF86Stop). Latch on disk first, then tell the Coordinator over
# its Unix socket only (no TCP). The bearer token is read from the 0600 ready file.
set -u
umask 077
exec /usr/bin/python3 -IB - <<'PY'
import fcntl, os, time
# Use a private file per press. Only the rename shares the recovery lock.
marker = "/var/lib/hexgenie/STOP"
latched = False
try:
    tmp = marker + "." + os.urandom(10).hex()
    stream = open(tmp, "x", encoding="ascii")
    stream.write(time.strftime("%Y-%m-%dT%H:%M:%SZ\n", time.gmtime())); stream.flush()
    guard = os.open(marker + ".guard", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        deadline = time.monotonic() + 0.05
        while True:
            try:
                fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.001)
        os.replace(tmp, marker)
        latched = True
    finally:
        os.close(guard)
except OSError:
    # A filesystem fault cannot prevent the second, independent Stop signal.
    pass

def saved():
    """Only after the Coordinator was told: a drive can take its time. Without this a power cut could lose the marker.
    About the marker that is there now. Whoever answered this STOP may have put another one in its place."""
    try:
        now = os.open(marker, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        os.fsync(now)
        folder = os.open(os.path.dirname(marker), os.O_RDONLY)
        os.fsync(folder); os.close(folder)
        return latched and os.path.samestat(os.fstat(now), os.lstat(marker))
    except OSError:
        return False

import http.client, json, socket, sys
READY, SOCK = "/run/hexgenie/coordinator.json", "/run/hexgenie/coordinator.sock"
class U(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(5)
        self.sock.connect(SOCK)
try:
    token = json.load(open(READY))["token"]
    c = U("localhost", timeout=5)
    c.request("POST", "/api/stop", body=b"{}", headers={"Authorization": "Bearer " + token,
                                                        "Content-Type": "application/json"})
    r = c.getresponse()
    body = r.read()[:400].decode("utf-8", "replace")
    print(json.dumps({"hardware_stop": "latched" if latched else "marker_error", "coordinator_status": r.status, "body": body, "saved": (on_drive := saved())}))
    sys.exit(0 if on_drive and r.status == 200 else 2)
except Exception as exc:
    print(json.dumps({"hardware_stop": "latched" if latched else "marker_error", "coordinator_error": repr(exc), "saved": saved()}))
    sys.exit(3)
PY
