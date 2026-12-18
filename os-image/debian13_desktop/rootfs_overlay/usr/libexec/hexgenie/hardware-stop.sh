#!/bin/sh
# Hardware Stop (Sway Mod4+Escape / XF86Stop). Latch on disk first, then tell the Coordinator over
# its Unix socket only (no TCP). The bearer token is read from the 0600 ready file.
set -u
STATE=/var/lib/hexgenie
umask 077
date -u +%Y-%m-%dT%H:%M:%SZ > "$STATE/STOP.tmp" && mv -f "$STATE/STOP.tmp" "$STATE/STOP"
exec /usr/bin/python3 -IB - <<'PY'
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
    print(json.dumps({"hardware_stop": "latched", "coordinator_status": r.status, "body": body}))
    sys.exit(0 if r.status == 200 else 2)
except Exception as exc:
    print(json.dumps({"hardware_stop": "latched", "coordinator_error": repr(exc)}))
    sys.exit(3)
PY
