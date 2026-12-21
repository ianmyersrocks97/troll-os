#!/usr/bin/python3
"""H1a KVM/guest gates. Drive the live WebView, coordinator and Sway.

Prints HX_H1A:<json> per gate. A mock is never a pass. NOT_RUN is printed only
when this process is not inside the HexGenie guest.

  python3 /usr/libexec/hexgenie/test/h1a_kiosk_gates.py <gate>|all
"""
from __future__ import annotations

import json
import os
import socket
import struct
import subprocess
import sys
import time

GATES = (
    "roundtrip", "stale_capability", "token_refresh", "forbidden", "effects",
    "restart_resync", "disconnect_offline", "p95", "renderer_wedge",
    "stop_latch", "escape_home",
)
HTML = "/usr/lib/hexgenie/interface/genesis/HexGenieOS.html"
READY = "/run/hexgenie/coordinator.json"
GATE_SOCK = "/run/hexgenie/kiosk-gate.sock"
STOP = "/var/lib/hexgenie/STOP"
P95_N = 200
P95_LIMIT_MS = 50.0


def live_facts():
    host = ""
    try:
        host = open("/etc/hostname", encoding="utf-8").read().strip()
    except OSError:
        host = socket.gethostname()
    return {
        "os": sys.platform,
        "hostname": host,
        "html": os.path.isfile(HTML),
        "run_hexgenie": os.path.isdir("/run/hexgenie"),
        "guest_marker": os.path.isfile("/etc/hexgenie/sway/config") or os.path.isdir("/usr/lib/hexgenie"),
    }


def in_guest(facts=None):
    facts = live_facts() if facts is None else facts
    os_name = str(facts.get("os") or "")
    linux = os_name == "linux" or os_name.startswith("linux")
    return bool(
        linux
        and facts.get("hostname") == "hexgenie"
        and facts.get("html") is True
        and facts.get("guest_marker") is True
    )


def emit(name, status, detail=None, measured=None):
    row = {"gate": name, "status": status, "detail": detail, "measured": measured}
    print("HX_H1A:" + json.dumps(row, sort_keys=True), flush=True)
    return row


def aggregate(rows):
    fails = sum(1 for r in rows if r.get("status") == "FAIL")
    passes = sum(1 for r in rows if r.get("status") == "PASS")
    skipped = sum(1 for r in rows if r.get("status") == "NOT_RUN")
    return {"pass": passes, "fail": fails, "not_run": skipped, "ok": fails == 0 and skipped == 0,
            "exit": 1 if fails else 0}


def not_run_all(names, reason):
    rows = [emit(name, "NOT_RUN", reason) for name in names]
    return rows, 0


def sh(argv, timeout=60):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except Exception as exc:
        return -1, "", repr(exc)


def gate_rpc(payload, timeout=12):
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(GATE_SOCK)
        sock.sendall(json.dumps(payload).encode("utf-8"))
        buf = b""
        while b"\n" not in buf:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
        return json.loads(buf.decode("utf-8") or "{}")
    finally:
        sock.close()


def page_eval(source):
    return gate_rpc({"op": "eval", "source": source})


def ping():
    return gate_rpc({"op": "ping"})


def coord_info():
    return json.load(open(READY, encoding="utf-8"))


class Coord:
    def __init__(self):
        info = coord_info()
        self.token = info["token"]
        self.uds = info.get("uds") or "/run/hexgenie/coordinator.sock"

    def call(self, method, path, body=None):
        import http.client

        class U(http.client.HTTPConnection):
            def __init__(self, path):
                super().__init__("localhost", timeout=10)
                self._p = path

            def connect(self):
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.settimeout(10)
                s.connect(self._p)
                self.sock = s

        conn = U(self.uds)
        headers = {"X-HG-Token": self.token, "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        conn.close()
        try:
            parsed = json.loads(raw.decode("utf-8") or "null")
        except ValueError:
            parsed = None
        return resp.status, parsed


def snapshot_jobs_stop():
    c = Coord()
    status, snap = c.call("GET", "/api/snapshot")
    tasks = (snap or {}).get("tasks") if isinstance(snap, dict) else None
    latched = ((snap or {}).get("control_state") or {}).get("stop_latched") if isinstance(snap, dict) else None
    return {"http": status, "tasks": tasks, "stop_latched": latched, "stop_file": os.path.exists(STOP)}


def page_roundtrip(path="/api/health", method="GET", body=None, req_id="g1"):
    detail = json.dumps({"id": req_id, "handler": "hg", "method": method, "path": path, "body": body})
    src = (
        "(function(){window.__hgGate=window.__hgGate||{last:null};"
        "if(!window.__hgGate.bound){document.addEventListener('hg-kiosk-reply',function(ev){window.__hgGate.last=ev.detail;});"
        "window.__hgGate.bound=1;}"
        "window.__hgGate.last=null;"
        "document.dispatchEvent(new CustomEvent('hg-kiosk-call',{detail:" + json.dumps(detail) + "}));"
        "return document.documentElement.getAttribute('data-hg-kiosk');})()"
    )
    sent = page_eval(src)
    if sent.get("value") != "1":
        return {"ok": False, "error": "kiosk_attr", "eval": sent}
    deadline = time.time() + 8
    last = None
    while time.time() < deadline:
        got = page_eval("window.__hgGate && window.__hgGate.last")
        last = got.get("value")
        if last and last != "null":
            try:
                return json.loads(last) if isinstance(last, str) else last
            except ValueError:
                return {"ok": False, "error": "bad_reply"}
        time.sleep(0.05)
    return {"ok": False, "error": "timeout", "last": last}


def dispatch_live(message, **extra):
    req = {"op": "dispatch", "message": message}
    req.update(extra)
    return gate_rpc(req)


def kiosk_pid():
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            cmd = open("/proc/%s/cmdline" % name, "rb").read().replace(b"\x00", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if "hexgenie-kiosk.py" in cmd and "--self-check" not in cmd:
            return int(name)
    return None


def child_pids(pid):
    kids = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            stat = open("/proc/%s/stat" % name, encoding="utf-8").read()
            ppid = int(stat.split()[3])
        except (OSError, IndexError, ValueError):
            continue
        if ppid == pid:
            kids.append(int(name))
            kids.extend(child_pids(int(name)))
    return kids


def uinput_combo(keys):
    """Inject a key chord through /dev/uinput. keys are Linux KEY_* codes."""
    ui_set_evbit, ui_set_keybit, ui_dev_create, ui_dev_destroy = 0x40045564, 0x40045565, 0x5501, 0x5502
    fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    try:
        import fcntl
        fcntl.ioctl(fd, ui_set_evbit, 1)
        for code in keys:
            fcntl.ioctl(fd, ui_set_keybit, code)
        os.write(fd, struct.pack("80sHHHHi" + "i" * 256, b"hg-h1a-gate", 0x03, 0x1, 0x1, 1, 0, *([0] * 256)))
        fcntl.ioctl(fd, ui_dev_create)
        time.sleep(0.2)

        def ev(typ, code, value):
            now = time.time()
            os.write(fd, struct.pack("llHHi", int(now), int((now % 1) * 1e6), typ, code, value))

        for code in keys:
            ev(1, code, 1)
        ev(0, 0, 0)
        time.sleep(0.05)
        for code in reversed(keys):
            ev(1, code, 0)
        ev(0, 0, 0)
        time.sleep(0.2)
        fcntl.ioctl(fd, ui_dev_destroy)
    finally:
        os.close(fd)


KEY_ESC, KEY_LEFTMETA, KEY_Z = 1, 125, 44


def gate_roundtrip():
    if not ping().get("live"):
        return emit("roundtrip", "FAIL", "kiosk bridge is not live")
    reply = page_roundtrip("/api/health", req_id="rt1")
    ok = reply.get("ok") is True and isinstance(reply.get("result"), dict) and reply["result"].get("ok") is True
    return emit("roundtrip", "PASS" if ok else "FAIL", None if ok else reply, {"ok": reply.get("ok"), "path": "/api/health"})


def gate_stale_capability():
    before = ping()
    cap_probe = dispatch_live({"v": 1, "id": "sub1", "cap": "nope", "method": "GET", "path": "/api/health", "body": None},
                              top_frame=False)
    sub = (cap_probe.get("reply") or {})
    wrong = dispatch_live({"v": 1, "id": "wd1", "cap": "nope", "method": "GET", "path": "/api/health", "body": None},
                          uri="file:///tmp/other.html")
    wrong_r = wrong.get("reply") or {}
    old_msg = {"v": 1, "id": "st1", "cap": "pre-reload-capability-value-not-live", "method": "GET",
               "path": "/api/health", "body": None}
    page_eval("(function(){window.__hgGate=window.__hgGate||{};window.__hgGate.last=null;return 1;})()")
    uinput_combo([KEY_LEFTMETA, KEY_Z])
    time.sleep(1.0)
    after = ping()
    stale = dispatch_live(old_msg)
    stale_r = stale.get("reply") or {}
    page_after = page_eval("document.documentElement.getAttribute('data-hg-kiosk')")
    ok = (
        sub.get("error") == "subframe"
        and wrong_r.get("error") == "wrong_document"
        and stale_r.get("error") == "stale_capability"
        and stale_r.get("cap") == old_msg["cap"]
        and after.get("generation", 0) > before.get("generation", 0)
        and page_after.get("value") == "1"
    )
    measured = {"sub": sub.get("error"), "wrong": wrong_r.get("error"), "stale": stale_r.get("error"),
                "stale_cap_echo": stale_r.get("cap"), "gen_before": before.get("generation"),
                "gen_after": after.get("generation")}
    return emit("stale_capability", "PASS" if ok else "FAIL", None if ok else measured, measured)


def gate_token_refresh():
    before = coord_info().get("token")
    rc, _o, err = sh(["systemctl", "restart", "hexgenie-coordinator.service"], timeout=60)
    deadline = time.time() + 30
    after = None
    while time.time() < deadline:
        try:
            after = coord_info().get("token")
            if after and after != before:
                break
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.3)
    reply = page_roundtrip("/api/health", req_id="tok1")
    ok = rc == 0 and after and reply.get("ok") is True
    measured = {"restart_rc": rc, "token_changed": bool(after and after != before), "bridge_ok": reply.get("ok")}
    return emit("token_refresh", "PASS" if ok else "FAIL", None if ok else {"err": err, "reply": reply}, measured)


def gate_forbidden():
    reply = page_roundtrip("/api/secret", req_id="fb1")
    ok = reply.get("ok") is False and reply.get("error") == "forbidden_method"
    return emit("forbidden", "PASS" if ok else "FAIL", None if ok else reply, {"error": reply.get("error")})


def gate_effects():
    stop = page_roundtrip("/api/stop", method="POST", body={}, req_id="ef1")
    tasks = page_roundtrip("/api/tasks", method="POST", body={"goal": "x"}, req_id="ef2")
    ok = stop.get("error") == "effects_refused" and tasks.get("error") == "effects_refused"
    measured = {"stop": stop.get("error"), "tasks": tasks.get("error")}
    return emit("effects", "PASS" if ok else "FAIL", None if ok else measured, measured)


def gate_restart_resync():
    c = Coord()
    status, created = c.call("POST", "/api/tasks", {"goal": "h1a-pre-restart", "mode": "do"})
    task_id = ((created or {}).get("task") or created or {}).get("id") if isinstance(created, dict) else None
    if status != 200:
        task_id = None
    rc, _o, err = sh(["systemctl", "restart", "hexgenie-coordinator.service"], timeout=60)
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            Coord().call("GET", "/api/health")
            break
        except Exception:
            time.sleep(0.3)
    reply = page_roundtrip("/api/kiosk/resync", req_id="rs1")
    tasks = (((reply.get("result") or {}).get("authenticated_task_state") or {}).get("tasks") or [])
    ids = [t.get("id") for t in tasks if isinstance(t, dict)]
    ok = rc == 0 and reply.get("ok") is True and task_id in ids
    measured = {"task_id": task_id, "ids": ids[:12], "restart_rc": rc, "resync_ok": reply.get("ok")}
    return emit("restart_resync", "PASS" if ok else "FAIL", None if ok else {"err": err, "reply": reply}, measured)


def gate_disconnect_offline():
    rc, _o, err = sh(["systemctl", "stop", "hexgenie-coordinator.service"], timeout=30)
    reply = page_roundtrip("/api/health", req_id="off1")
    sh(["systemctl", "start", "hexgenie-coordinator.service"], timeout=30)
    deadline = time.time() + 30
    recovered = False
    while time.time() < deadline:
        try:
            if Coord().call("GET", "/api/health")[0] == 200:
                recovered = True
                break
        except Exception:
            time.sleep(0.3)
    ok = rc == 0 and reply.get("ok") is False and reply.get("error") == "disconnect" and recovered
    measured = {"stop_rc": rc, "error": reply.get("error"), "recovered": recovered}
    return emit("disconnect_offline", "PASS" if ok else "FAIL", None if ok else {"err": err, "reply": reply}, measured)


def gate_p95():
    samples = []
    for i in range(P95_N):
        t0 = time.perf_counter()
        reply = page_roundtrip("/api/health", req_id="p%d" % i)
        samples.append((time.perf_counter() - t0) * 1000)
        if reply.get("ok") is not True:
            return emit("p95", "FAIL", reply, {"n": i + 1, "failed_at": i})
    ordered = sorted(samples)
    idx = min(len(ordered) - 1, max(0, int(round(0.95 * (len(ordered) - 1)))))
    p95 = ordered[idx]
    ok = len(samples) >= 200 and p95 <= P95_LIMIT_MS
    measured = {"n": len(samples), "p95_ms": round(p95, 3), "limit_ms": P95_LIMIT_MS, "max_ms": round(max(samples), 3)}
    return emit("p95", "PASS" if ok else "FAIL", None if ok else measured, measured)


def gate_renderer_wedge():
    before = snapshot_jobs_stop()
    pid = kiosk_pid()
    if not pid:
        return emit("renderer_wedge", "FAIL", "kiosk pid not found")
    web = None
    for kid in child_pids(pid):
        try:
            comm = open("/proc/%d/comm" % kid, encoding="utf-8").read().strip()
        except OSError:
            continue
        if "Web" in comm or "WebKit" in comm:
            web = kid
            break
    if web is None:
        return emit("renderer_wedge", "FAIL", "no kiosk web child to wedge")
    os.kill(web, 19)  # SIGSTOP the identified child pid, never by image name
    time.sleep(0.3)
    gen_before = ping().get("generation")
    uinput_combo([KEY_LEFTMETA, KEY_Z])
    time.sleep(1.5)
    gen_after = ping().get("generation")
    after = snapshot_jobs_stop()
    try:
        os.kill(web, 18)  # SIGCONT if the old process is still around
    except OSError:
        pass
    ok = (
        gen_after is not None and gen_before is not None and gen_after > gen_before
        and before.get("tasks") == after.get("tasks")
        and before.get("stop_latched") == after.get("stop_latched")
        and before.get("stop_file") == after.get("stop_file")
    )
    measured = {"web_pid": web, "gen_before": gen_before, "gen_after": gen_after,
                "jobs_same": before.get("tasks") == after.get("tasks"),
                "stop_same": before.get("stop_latched") == after.get("stop_latched")}
    return emit("renderer_wedge", "PASS" if ok else "FAIL", None if ok else measured, measured)


def gate_stop_latch():
    if os.path.exists(STOP):
        os.remove(STOP)
    uinput_combo([KEY_LEFTMETA, KEY_ESC])
    deadline = time.time() + 8
    latched = False
    while time.time() < deadline:
        if os.path.exists(STOP):
            latched = True
            break
        time.sleep(0.2)
    snap = snapshot_jobs_stop()
    if os.path.exists(STOP):
        os.remove(STOP)
    try:
        Coord().call("POST", "/api/system/clear-stop", {})
    except Exception:
        pass
    ok = latched and snap.get("stop_latched") is True
    return emit("stop_latch", "PASS" if ok else "FAIL", None if ok else snap, {"stop_file": latched, "stop_latched": snap.get("stop_latched")})


def gate_escape_home():
    page_eval("(function(){document.dispatchEvent(new KeyboardEvent('keydown',{key:'F2'}));return document.getElementById('place')&&document.getElementById('place').textContent;})()")
    time.sleep(0.2)
    uinput_combo([KEY_ESC])
    time.sleep(0.4)
    place = page_eval("document.getElementById('place') && document.getElementById('place').textContent")
    value = (place.get("value") or "")
    ok = "HOME" in value.upper()
    return emit("escape_home", "PASS" if ok else "FAIL", None if ok else place, {"place": value})


HANDLERS = {
    "roundtrip": gate_roundtrip,
    "stale_capability": gate_stale_capability,
    "token_refresh": gate_token_refresh,
    "forbidden": gate_forbidden,
    "effects": gate_effects,
    "restart_resync": gate_restart_resync,
    "disconnect_offline": gate_disconnect_offline,
    "p95": gate_p95,
    "renderer_wedge": gate_renderer_wedge,
    "stop_latch": gate_stop_latch,
    "escape_home": gate_escape_home,
}


def run_gate(name):
    try:
        return HANDLERS[name]()
    except Exception as exc:
        return emit(name, "FAIL", type(exc).__name__ + ": " + str(exc)[:240])


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print("gates: " + " ".join(GATES))
        return 2
    name = argv[0]
    names = list(GATES) if name == "all" else [name]
    if name != "all" and name not in HANDLERS:
        print("unknown gate", name)
        return 2
    if not in_guest():
        not_run_all(names, "not running inside the HexGenie guest")
        return 0
    rows = [run_gate(g) for g in names]
    summary = aggregate(rows)
    print("HX_H1A_SUMMARY:" + json.dumps(summary, sort_keys=True), flush=True)
    return summary["exit"]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
