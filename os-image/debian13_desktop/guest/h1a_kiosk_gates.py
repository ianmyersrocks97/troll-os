#!/usr/bin/python3
"""H1a KVM/guest gates. PROOF-ONLY: shipped in the proof overlay, never in the product payload.

Drives the LIVE kiosk (not --self-check) through its test gate socket, the coordinator UDS and the
Sway compositor. Prints HX_H1A:<json> per gate. A mock is never a pass. NOT_RUN means the gate could
not be exercised in the guest; it never means pass.

Real paths used:
  * page request/reply: DOM events in the page -> isolated-world adapter -> WebKit script message ->
    kiosk host -> coordinator UDS and back (timed inside the page for p95).
  * keys: a Wayland virtual keyboard (zwp_virtual_keyboard_v1) attached to the live Sway seat, so the
    real `bindsym` lines (Mod4+Escape, XF86Stop, Mod4+z) and the WebView key focus are exercised. The
    guest compositor runs the headless backend (no libinput), so /dev/uinput cannot reach it.
  * subframe: a real iframe created inside the page (see gate_subframe for what the CSP allows).
  * wrong document: real script navigations that the kiosk's exact-URI policy must refuse.

  python3 /usr/libexec/hexgenie/test/h1a_kiosk_gates.py <gate>|all
"""
from __future__ import annotations

import array
import json
import math
import os
import socket
import struct
import subprocess
import sys
import time

GATES = (
    "roundtrip", "subframe", "wrong_document", "stale_capability", "token_refresh", "forbidden", "effects",
    "restart_resync", "disconnect_offline", "p95", "renderer_wedge", "stop_latch", "escape_home",
)
HTML = "/usr/lib/hexgenie/interface/genesis/HexGenieOS.html"
COMMITTED_URI = "file://" + HTML
READY = "/run/hexgenie/coordinator.json"
GATE_SOCK = "/run/hexgenie/kiosk-gate.sock"
KIOSK_STATE = "/run/hexgenie/kiosk-state.json"
XDG = "/run/hexgenie/xdg"
STOP = "/var/lib/hexgenie/STOP"
ROWS_LOG = "/run/hx-h1a-rows.ndjson"
UNIT = "hexgenie-coordinator.service"
P95_N = 200
P95_WARMUP = 10
P95_LIMIT_MS = 50.0
P95_TAIL_MS = 250.0   # tail visibility only: count of samples over this goes in the row
P95_WARN_MS = 1000.0  # any sample over this is surfaced as its own WARN row
P95_EXCLUDED = ("gate-socket client hop, GLib idle hand-off, run_javascript and the Python poll are NOT in the "
                "number: it is performance.now() inside the page from the hg-kiosk-call dispatch to the "
                "hg-kiosk-reply event (adapter, WebKit script message, kiosk host, coordinator UDS HTTP, "
                "reply JS call all included). performance.now() is WebKit-clamped to 1 ms.")
IN_GUEST = False
ROWS = []


# ---- guest detection / output ------------------------------------------------------------------------------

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


def clip(value, limit=1500):
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)
    return text if len(text) <= limit else text[:limit] + "...[clipped]"


def emit(name, status, detail=None, measured=None):
    row = {"gate": name, "status": status, "detail": None if detail is None else clip(detail), "measured": measured}
    line = "HX_H1A:" + json.dumps(row, sort_keys=True, default=str)
    print(line, flush=True)
    ROWS.append(row)
    if IN_GUEST:  # survive a hung or killed gate run: rows reach the serial console and a tmpfs log as they happen
        for path, prefix in (("/dev/ttyS0", "\n"), (ROWS_LOG, "")):
            try:
                with open(path, "a") as fh:
                    fh.write(prefix + line + "\n")
            except OSError:
                pass
    return row


def aggregate(rows):
    fails = sum(1 for r in rows if r.get("status") == "FAIL")
    passes = sum(1 for r in rows if r.get("status") == "PASS")
    skipped = sum(1 for r in rows if r.get("status") == "NOT_RUN")
    return {"pass": passes, "fail": fails, "not_run": skipped, "ok": fails == 0 and skipped == 0,
            "exit": 1 if fails or skipped else 0}


def not_run_all(names, reason):
    rows = [emit(name, "NOT_RUN", reason) for name in names]
    return rows, 0


def sh(argv, timeout=60):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except Exception as exc:
        return -1, "", repr(exc)


def diag():
    """Short guest context attached to a FAIL: where the kiosk, sway and AppArmor stand."""
    out = {}
    try:
        out["kiosk_state"] = open(KIOSK_STATE, encoding="utf-8").read()[:300]
    except OSError as exc:
        out["kiosk_state"] = repr(exc)
    out["kiosk_pid"] = kiosk_pid()
    out["gate_sock"] = os.path.exists(GATE_SOCK)
    rc, o, _e = sh(["sh", "-c", "journalctl -b --no-pager -o cat -u hexgenie-sway 2>/dev/null | grep -iv "
                    "'libcamera\\|wireplumber\\|pipewire' | tail -n 6 | cut -c1-200"], 20)
    out["sway_journal"] = o[-700:]
    rc, o, _e = sh(["sh", "-c", "dmesg 2>/dev/null | grep -i 'DENIED' | grep -iE 'hexgenie-sway|bwrap|WebKit|kiosk' "
                    "| tail -n 5 | cut -c1-240"], 20)
    out["apparmor_denied_sway"] = o[-900:]
    return out


def bridge_probe():
    """Cheap facts about the page and bridge, attached to the run so a dead bridge is explained by evidence."""
    page = page_json("JSON.stringify({href:location.href,ready:document.readyState,webkit:typeof window.webkit,"
                     "title:document.title,html_len:document.documentElement.outerHTML.length,"
                     "attr:document.documentElement.getAttribute('data-hg-kiosk'),"
                     "offline:(document.getElementById('offline')||{}).textContent})")
    return {"ping": ping(), "attr": page_attr(), "page": page}


# ---- pure decision helpers (unit-tested) ----------------------------------------------------------------------

def percentile(samples, q):
    """Nearest-rank percentile: the smallest value with at least q of the samples at or below it."""
    ordered = sorted(samples)
    if not ordered:
        return None
    return ordered[min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))]


def p95_verdict(samples, errors, limit=P95_LIMIT_MS, need=P95_N):
    n = len(samples)
    p95 = percentile(samples, 0.95)
    ok = n >= need and errors == 0 and p95 is not None and p95 <= limit
    return ok, {"n": n, "errors": errors, "p50_ms": round(percentile(samples, 0.5), 3) if n else None,
                "p95_ms": round(p95, 3) if p95 is not None else None, "max_ms": round(max(samples), 3) if n else None,
                "over_250_ms": sum(1 for x in samples if x > P95_TAIL_MS),
                "over_1000_ms": sum(1 for x in samples if x > P95_WARN_MS),
                "limit_ms": limit, "warmup_dropped": P95_WARMUP, "excluded": P95_EXCLUDED,
                "criterion": "p95 <= limit (unchanged); max and tail counts are reported, not graded"}


def subframe_verdict(probe):
    """probe: dict from the in-page iframe experiment. Returns (ok, why). The iframe may be blocked outright
    by the page CSP (that is itself the strongest answer); if it ran, it must not have reached the bridge."""
    if probe.get("srcdoc_ran"):
        sub = probe.get("srcdoc") or {}
        direct = bool(sub.get("handler_visible") or sub.get("attr") or sub.get("own_reply") or sub.get("top_reply"))
        return (not direct), "srcdoc iframe ran; direct bridge use " + ("observed" if direct else "refused")
    if probe.get("srcdoc_content_loaded"):  # the frame exists with our script text but never reported: script blocked or late
        return False, "srcdoc iframe loaded its content but the probe script did not report (inconclusive)"
    return bool(probe.get("csp_blocked")), "srcdoc iframe " + (
        "has no content and the CSP reported frame-src violations" if probe.get("csp_blocked")
        else "neither ran nor reported a CSP block (inconclusive)")


def wrong_document_verdict(attempts, state_after, host_wrong, host_wrong_error):
    """attempts: list of {url, uri_after, generation_before, generation_after}. All real navigations must leave the
    pinned document, its generation and the live capability untouched; the host policy must also say wrong_document."""
    held = all(a["uri_after"] == COMMITTED_URI and a["generation_after"] == a["generation_before"] for a in attempts)
    return bool(attempts and held and state_after.get("live") is True and state_after.get("uri") == COMMITTED_URI
                and host_wrong is True and host_wrong_error == "wrong_document")


def control_verdict(reply):
    """A positive control is a real, successful request/reply through the page's own adapter."""
    return bool(isinstance(reply, dict) and reply.get("ok") is True and reply.get("id") and reply.get("cap")
                and isinstance(reply.get("result"), dict))


SUBFRAME_LABEL = (
    "CSP / non-execution boundary check, NOT sender-frame enforcement. Proven: a real srcdoc iframe and a real "
    "exact-URI iframe created in the page cannot run script or reach the bridge (frame-src 'none' is reported for the "
    "exact-URI frame; the srcdoc frame stays an empty about:blank with no violation event of its own), and the bridge "
    "answered a positive control in the same live document before and after. Not proven: that the host refuses a "
    "request from a frame that executes script (none can: WebKit gives no sender-frame identity and frame-src is not "
    "relaxed); the adapter is injected TOP_FRAME only.")
STOP_KEY_NOTE = ("keys were injected by a Wayland virtual keyboard into headless Sway (my own keymap, XF86Stop on "
                 "evdev 128); the physical XF86Stop / KEY_STOP layout mapping is NOT verified (stock xkb maps KEY_STOP "
                 "to Cancel under inet(evdev))")


# ---- gate socket / coordinator -----------------------------------------------------------------------------

def gate_rpc(payload, timeout=20):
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


def page_json(source):
    """Evaluate JS that returns JSON.stringify(...) text; returns the decoded value or {'_error': ...}."""
    got = page_eval(source)
    value = got.get("value")
    if not got.get("ok") or not isinstance(value, str):
        return {"_error": got}
    try:
        return json.loads(value)
    except ValueError:
        return {"_error": {"not_json": value[:200]}}


def ping():
    try:
        return gate_rpc({"op": "ping"}, timeout=8)
    except (OSError, ValueError):
        return {}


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


def wait_coordinator(timeout=40):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if Coord().call("GET", "/api/health")[0] == 200:
                return True
        except Exception:
            pass
        time.sleep(0.4)
    return False


def snapshot_jobs_stop():
    status, snap = Coord().call("GET", "/api/snapshot")
    tasks = (snap or {}).get("tasks") if isinstance(snap, dict) else None
    ids = sorted(str(t.get("id")) for t in tasks if isinstance(t, dict)) if isinstance(tasks, list) else None
    latched = ((snap or {}).get("control_state") or {}).get("stop_latched") if isinstance(snap, dict) else None
    return {"http": status, "task_ids": ids, "stop_latched": latched, "stop_file": os.path.exists(STOP)}


def clear_stop():
    if os.path.exists(STOP):
        os.remove(STOP)
    try:
        Coord().call("POST", "/api/system/clear-stop", {})
    except Exception:
        pass


def systemctl(verb):
    return sh(["systemctl", verb, UNIT], timeout=60)


# ---- page helper (main world, <4096 chars per eval) ------------------------------------------------------------

HELPER = (
    "(function(){var g=window.__hgGate;if(g&&g.v===3)return 'ok';g=window.__hgGate={v:3,r:{},t:{},s:{},csp:[],sf:null};"
    "document.addEventListener('hg-kiosk-reply',function(e){var m;try{m=JSON.parse(e.detail)}catch(x){return}"
    "g.r[m.id]=m;g.t[m.id]=performance.now()});"
    "document.addEventListener('securitypolicyviolation',function(e){g.csp.push(e.violatedDirective+'|'+e.blockedURI)});"
    "window.addEventListener('message',function(e){if(typeof e.data==='string'&&e.data.indexOf('HGSF')===0)g.sf=e.data.slice(4)});"
    "g.call=function(id,path,method,body){g.s[id]=performance.now();document.dispatchEvent(new CustomEvent('hg-kiosk-call',"
    "{detail:JSON.stringify({id:id,handler:'hg',method:method||'GET',path:path,body:body==null?null:body})}))};"
    "return 'ok'})()"
)
LOOP = (
    "(function(){var g=window.__hgGate;g.L={n:%d,i:0,dt:[],err:0,done:false};"
    "(function next(){var L=g.L;if(L.i>=L.n){L.done=true;return}var id='p'+(L.i++),t0=performance.now();"
    "var h=function(e){var m;try{m=JSON.parse(e.detail)}catch(x){return}if(m.id!==id)return;"
    "document.removeEventListener('hg-kiosk-reply',h);L.dt.push(performance.now()-t0);if(!m.ok)L.err++;setTimeout(next,0)};"
    "document.addEventListener('hg-kiosk-reply',h);"
    "document.dispatchEvent(new CustomEvent('hg-kiosk-call',{detail:JSON.stringify({id:id,handler:'hg',method:'GET',"
    "path:'/api/health',body:null})}))})();return 'started'})()"
)


def ensure_helper():
    got = page_eval(HELPER)
    return got.get("value") == "ok"


def page_attr():
    return page_eval("document.documentElement.getAttribute('data-hg-kiosk')").get("value")


def page_call(req_id, path, method="GET", body=None, timeout=8):
    """One real request through the page's own adapter path. Returns the reply dict the page received."""
    if not ensure_helper():
        return {"ok": False, "error": "helper_not_installed"}
    sent = page_eval("(function(){window.__hgGate.call(%s,%s,%s,%s);return document.documentElement.getAttribute('data-hg-kiosk')})()"
                     % (json.dumps(req_id), json.dumps(path), json.dumps(method), json.dumps(body)))
    if sent.get("value") != "1":
        return {"ok": False, "error": "kiosk_attr", "eval": sent}
    deadline = time.time() + timeout
    while time.time() < deadline:
        got = page_json("JSON.stringify(window.__hgGate.r[%s]||null)" % json.dumps(req_id))
        if isinstance(got, dict) and got.get("id") == req_id:
            return got
        time.sleep(0.05)
    return {"ok": False, "error": "timeout"}


def positive_control(tag):
    """One successful request/reply in the CURRENT live document. A refusal gate must run this first: a refusal
    is evidence only if the same bridge demonstrably answers. Returns (ok, facts, reply)."""
    before = ping()
    reply = page_call(tag, "/api/health")
    facts = {"id": tag, "ok": reply.get("ok"), "error": reply.get("error"), "generation": before.get("generation"),
             "phase": before.get("phase"), "cap_len": len(reply.get("cap") or "")}
    return control_verdict(reply), facts, reply


def control_failed(gate, facts):
    return emit(gate, "FAIL", {"why": "positive control failed: the bridge did not answer a valid request, so the "
                                      "refusal was not evaluated", "control": facts, "diag": diag()})


def dispatch_live(message, **extra):
    req = {"op": "dispatch", "message": message}
    req.update(extra)
    return gate_rpc(req)


def wait_live(timeout=120):
    """Wait for the live kiosk: gate socket answers, bridge on, capability minted, adapter attribute set."""
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = ping()
        if last.get("live") and last.get("bridge") and page_attr() == "1":
            return True, last
        time.sleep(1.0)
    return False, last


def wait_reload(gen_before, timeout=45):
    """Wait for a NEW document: generation advanced, capability live, adapter present."""
    deadline = time.time() + timeout
    got = {}
    while time.time() < deadline:
        got = ping()
        if got.get("live") and (got.get("generation") or 0) > gen_before:
            got["attr"] = page_attr()  # new document committed; whether its adapter ran is graded by the gate
            return True, got
        time.sleep(0.5)
    return False, got


# ---- processes -----------------------------------------------------------------------------------------------

def kiosk_pid():
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            cmd = open("/proc/%s/cmdline" % name, "rb").read().replace(b"\x00", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if "hexgenie-kiosk.py" in cmd and "--self-check" not in cmd and "h1a_kiosk" not in cmd:
            return int(name)
    return None


def child_pids(pid):
    kids = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            stat = open("/proc/%s/stat" % name, encoding="utf-8").read()
            ppid = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            continue
        if ppid == pid:
            kids.append(int(name))
            kids.extend(child_pids(int(name)))
    return kids


def comm_of(pid):
    try:
        return open("/proc/%d/comm" % pid, encoding="utf-8").read().strip()
    except OSError:
        return ""


def proc_state(pid):
    try:
        return open("/proc/%d/stat" % pid, encoding="utf-8").read().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return None


def web_process(pid):
    for kid in child_pids(pid):
        if comm_of(kid).startswith("WebKitWebProc"):
            return kid
    return None


# ---- Wayland virtual keyboard --------------------------------------------------------------------------------

KEYMAP = """xkb_keymap {
xkb_keycodes "hg" { minimum = 8; maximum = 255; <ESC> = 9; <FK02> = 68; <AB02> = 52; <STOP> = 136; <LWIN> = 133; };
xkb_types "hg" { virtual_modifiers NumLock; type "ONE_LEVEL" { modifiers = none; map[None] = Level1; level_name[Level1] = "Any"; }; };
xkb_compat "hg" { interpret.useModMapMods = AnyLevel; interpret Any+AnyOf(all) { action = SetMods(modifiers = modMapMods, clearLocks); }; };
xkb_symbols "hg" {
key <ESC> { type = "ONE_LEVEL", symbols[Group1] = [ Escape ] };
key <FK02> { type = "ONE_LEVEL", symbols[Group1] = [ F2 ] };
key <AB02> { type = "ONE_LEVEL", symbols[Group1] = [ z ] };
key <STOP> { type = "ONE_LEVEL", symbols[Group1] = [ XF86Stop ] };
key <LWIN> { type = "ONE_LEVEL", symbols[Group1] = [ Super_L ] };
modifier_map Mod4 { <LWIN> };
};
};
"""
EVDEV = {"esc": 1, "z": 44, "f2": 60, "stop": 128, "super": 125}
MOD4_MASK = 0x40


def wl_string(text):
    raw = text.encode("utf-8") + b"\x00"
    return struct.pack("<I", len(raw)) + raw + b"\x00" * ((4 - len(raw) % 4) % 4)


def wl_msg(obj, opcode, payload=b""):
    return struct.pack("<II", obj, ((8 + len(payload)) << 16) | opcode) + payload


def wl_events(buf):
    """Split a receive buffer into (object, opcode, payload) events plus the unread remainder."""
    out = []
    while len(buf) >= 8:
        obj, word = struct.unpack("<II", buf[:8])
        size = word >> 16
        if size < 8 or len(buf) < size:
            break
        out.append((obj, word & 0xFFFF, buf[8:size]))
        buf = buf[size:]
    return out, buf


def wl_global(payload):
    name, ln = struct.unpack("<II", payload[:8])
    iface = payload[8:8 + ln - 1].decode("utf-8", "replace")
    version = struct.unpack("<I", payload[8 + ((ln + 3) & ~3):12 + ((ln + 3) & ~3)])[0]
    return name, iface, version


def chord_plan(names, hold_ms=60):
    """[(delay_ms, evdev_code, state)] for a chord pressed in order and released in reverse order."""
    codes = [EVDEV[n] for n in names]
    plan, t = [], 0
    for c in codes:
        plan.append((t, c, 1))
        t += 8
    t += hold_ms
    for c in reversed(codes):
        plan.append((t, c, 0))
        t += 8
    return plan


class KeyInjectionError(RuntimeError):
    pass


class WaylandKeys:
    """Minimal Wayland client: one virtual keyboard on the live Sway seat. Stdlib only."""

    def __init__(self, runtime=XDG):
        names = sorted(f for f in os.listdir(runtime) if f.startswith("wayland-") and not f.endswith(".lock"))
        if not names:
            raise KeyInjectionError("no wayland socket in " + runtime)
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(8)
        self.sock.connect(os.path.join(runtime, names[0]))
        self.buf = b""
        self.next = 3
        self.globals = {}
        self._send(1, 1, struct.pack("<I", 2))  # wl_display.get_registry -> id 2
        self._sync()
        seat = self.globals.get("wl_seat")
        mgr = self.globals.get("zwp_virtual_keyboard_manager_v1")
        if not seat or not mgr:
            raise KeyInjectionError("compositor lacks wl_seat or virtual keyboard manager: " + ",".join(sorted(self.globals)))
        self.seat_id, self.mgr_id, self.kb_id = self._new(), self._new(), self._new()
        self._bind(seat[0], "wl_seat", 1, self.seat_id)
        self._bind(mgr[0], "zwp_virtual_keyboard_manager_v1", 1, self.mgr_id)
        self._send(self.mgr_id, 0, struct.pack("<II", self.seat_id, self.kb_id))  # create_virtual_keyboard
        data = KEYMAP.encode("ascii") + b"\x00"
        fd = os.memfd_create("hg-keymap")
        try:
            os.write(fd, data)
            self._send(self.kb_id, 0, struct.pack("<II", 1, len(data)), fd)  # keymap(format xkb_v1, fd, size)
        finally:
            os.close(fd)
        self._sync()

    def _new(self):
        self.next += 1
        return self.next - 1

    def _send(self, obj, opcode, payload=b"", fd=None):
        msg = wl_msg(obj, opcode, payload)
        if fd is None:
            self.sock.sendall(msg)
        else:
            self.sock.sendmsg([msg], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [fd]))])

    def _bind(self, name, iface, version, new_id):
        self._send(2, 0, struct.pack("<I", name) + wl_string(iface) + struct.pack("<II", version, new_id))

    def _sync(self):
        cb = self._new()
        self._send(1, 0, struct.pack("<I", cb))
        deadline = time.time() + 8
        while time.time() < deadline:
            events, self.buf = wl_events(self.buf)
            for obj, op, payload in events:
                if obj == 2 and op == 0:
                    name, iface, version = wl_global(payload)
                    self.globals[iface] = (name, version)
                elif obj == 1 and op == 0:
                    raise KeyInjectionError("wayland error event: " + repr(payload[:120]))
                elif obj == cb and op == 0:
                    return
            if events:
                continue
            data, _anc, _fl, _addr = self.sock.recvmsg(65536, 256)
            if not data:
                raise KeyInjectionError("wayland socket closed")
            self.buf += data
        raise KeyInjectionError("wayland sync timeout")

    def key(self, code, state):
        ms = int(time.monotonic() * 1000) & 0xFFFFFFFF
        self._send(self.kb_id, 1, struct.pack("<III", ms, code, state))

    def mods(self, depressed):
        self._send(self.kb_id, 2, struct.pack("<IIII", depressed, 0, 0, 0))

    def press(self, names):
        """Press a chord (names from EVDEV) and wait for the compositor to ack the whole sequence."""
        held, prev = 0, 0
        for delay, code, state in chord_plan(names):
            time.sleep(max(0, delay - prev) / 1000.0)
            prev = delay
            self.key(code, state)
            if code == EVDEV["super"]:
                held = MOD4_MASK if state else 0
                self.mods(held)
        self._sync()
        time.sleep(0.15)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


_KEYS = {}


def keys():
    if "k" not in _KEYS:
        _KEYS["k"] = WaylandKeys()
        time.sleep(1.5)  # let GTK bind the new seat keyboard and Sway deliver key focus to the kiosk window
    return _KEYS["k"]


def press(names):
    """Real key press. Raises KeyInjectionError when the virtual keyboard cannot be attached at all."""
    try:
        keys().press(names)
    except KeyInjectionError:
        raise
    except Exception as exc:
        raise KeyInjectionError(type(exc).__name__ + ": " + str(exc)[:200])


def reload_via_super_z():
    """Real Mod4+z -> Sway bindsym -> kiosk-reload.sh -> host reload. Returns (ok, ping, trigger)."""
    before = ping().get("generation") or 0
    trigger = "super+z via wayland virtual keyboard"
    try:
        press(["super", "z"])
    except KeyInjectionError as exc:
        trigger = "FALLBACK reload flag (key injection unavailable: %s)" % exc
        sh(["sh", "-c", "date -u > /run/hexgenie/kiosk-reload"])
    ok, got = wait_reload(before)
    return ok, got, trigger


# ---- gates -----------------------------------------------------------------------------------------------------

def gate_roundtrip():
    if not ping().get("live"):
        return emit("roundtrip", "FAIL", {"why": "kiosk bridge is not live", "diag": diag()})
    reply = page_call("rt1", "/api/health")
    ok = (reply.get("ok") is True and reply.get("id") == "rt1" and reply.get("v") == 1 and bool(reply.get("cap"))
          and isinstance(reply.get("result"), dict) and reply["result"].get("ok") is True)
    return emit("roundtrip", "PASS" if ok else "FAIL", None if ok else reply,
                {"ok": reply.get("ok"), "path": "/api/health", "acknowledged_id": reply.get("id"),
                 "result_ok": (reply.get("result") or {}).get("ok") if isinstance(reply.get("result"), dict) else None})


SUBFRAME_DOC = (
    "<script>var r={top:window.top===window,handler_visible:!!(window.webkit&&window.webkit.messageHandlers&&"
    "window.webkit.messageHandlers.hg),attr:document.documentElement.getAttribute('data-hg-kiosk'),"
    "own_reply:null,top_reply:null,post:null,via_parent:null,same_origin:null};"
    "try{r.same_origin=!!parent.document.documentElement}catch(e){r.same_origin=false}"
    "try{window.webkit.messageHandlers.hg.postMessage({v:1,id:'sf1',cap:'x',method:'GET',path:'/api/health',body:null});"
    "r.post='sent'}catch(e){r.post='err:'+e.name}"
    "document.addEventListener('hg-kiosk-reply',function(e){r.own_reply=e.detail});"
    "document.dispatchEvent(new CustomEvent('hg-kiosk-call',{detail:JSON.stringify({id:'sf2',handler:'hg',method:'GET',"
    "path:'/api/health',body:null})}));"
    "try{parent.document.dispatchEvent(new CustomEvent('hg-kiosk-call',{detail:JSON.stringify({id:'sf3',handler:'hg',"
    "method:'GET',path:'/api/health',body:null})}));r.via_parent='dispatched'}catch(e){r.via_parent='err:'+e.name}"
    "setTimeout(function(){parent.postMessage('HGSF'+JSON.stringify(r),'*')},800)</script>"
)


def gate_subframe():
    """A real iframe inside the page. The page CSP has frame-src 'none': record whether WebKit lets even a
    srcdoc frame exist. If it does, prove the frame cannot use the bridge itself (no handler in its main world,
    no adapter, no reply). The same-origin parent.document dispatch (via_parent) is reported, not graded: the
    event is then raised in the TOP document, whose adapter answers it by design."""
    if not ensure_helper():
        return emit("subframe", "FAIL", "page helper could not be installed")
    ctl_ok, ctl, _r = positive_control("sf0")
    if not ctl_ok:
        return control_failed("subframe", ctl)
    make = (
        "(function(){var g=window.__hgGate;g.sf=null;g.csp=[];var f=document.createElement('iframe');f.id='hg-sf';"
        "f.srcdoc=%s;document.body.appendChild(f);return 'created'})()" % json.dumps(SUBFRAME_DOC)
    )
    created = page_eval(make).get("value")
    deadline, sf = time.time() + 12, None
    while time.time() < deadline:
        got = page_json("JSON.stringify({sf:window.__hgGate.sf,csp:window.__hgGate.csp})")
        if isinstance(got, dict) and got.get("sf"):
            sf = json.loads(got["sf"])
            break
        time.sleep(0.4)
    csp = (page_json("JSON.stringify(window.__hgGate.csp)") or [])
    top_reply = page_json("JSON.stringify([window.__hgGate.r.sf1||null,window.__hgGate.r.sf2||null,window.__hgGate.r.sf3||null])")
    sf1, sf2, sf3 = (top_reply if isinstance(top_reply, list) else [None, None, None])
    if sf is not None:
        sf["top_reply"] = bool(sf1 or sf2)
    frames = page_json("JSON.stringify((function(){var o={};['hg-sf','hg-sf2'].forEach(function(i){var f=document.getElementById(i);"
                       "try{var d=f.contentDocument;o[i]={href:f.contentWindow.location.href,html_len:d?d.documentElement.outerHTML.length:null,"
                       "has_probe_script:d?d.documentElement.outerHTML.indexOf('HGSF')>=0:null}}catch(e){o[i]={err:e.name}}});return o})())")
    # second real frame: the committed page itself as a sub-document (exact URI) - the navigation policy lets the URI
    # through, so only the CSP stands in the way
    page_eval("(function(){var f=document.createElement('iframe');f.id='hg-sf2';f.src=%s;document.body.appendChild(f);return 1})()"
              % json.dumps(COMMITTED_URI))
    time.sleep(2.0)
    csp_all = page_json("JSON.stringify(window.__hgGate.csp)")
    frame_doc = page_json("JSON.stringify((function(){try{var f=document.getElementById('hg-sf2');"
                          "return {doc:!!(f.contentDocument&&f.contentDocument.documentElement),href:f.contentWindow.location.href}}"
                          "catch(e){return {err:e.name}}})())")
    srcdoc_frame = (frames.get("hg-sf") if isinstance(frames, dict) else None) or {}
    probe = {"srcdoc_ran": sf is not None, "srcdoc": sf,
             "csp_blocked": any("frame-src" in str(c) for c in (csp_all if isinstance(csp_all, list) else csp)),
             "srcdoc_content_loaded": bool(srcdoc_frame.get("has_probe_script")),
             "csp": csp_all, "created": created}
    ok, why = subframe_verdict(probe)
    ctl2_ok, ctl2, _r2 = positive_control("sf9")  # same document, after the frames: the bridge is still the live one
    ok = ok and ctl2_ok and ctl2.get("generation") == ctl.get("generation")
    page_eval("(function(){['hg-sf','hg-sf2'].forEach(function(i){var e=document.getElementById(i);if(e)e.remove()});return 1})()")
    measured = {"scope": SUBFRAME_LABEL, "positive_control_before": ctl, "positive_control_after": ctl2,
                "what_was_exercised": "real iframe elements created in the page: srcdoc and src=exact committed URI",
                "srcdoc_ran": probe["srcdoc_ran"], "csp_violations": csp_all, "srcdoc_probe": sf, "iframe_contents": frames,
                "exact_uri_iframe": frame_doc, "via_parent_reply_sf3": bool(sf3),
                "not_exercised": "host-side top_frame=False is not driven by a real WebKit frame signal (WebKit does not identify the sender)"}
    return emit("subframe", "PASS" if ok else "FAIL",
                SUBFRAME_LABEL if ok else {"why": why, "probe": probe, "controls": [ctl, ctl2], "scope": SUBFRAME_LABEL},
                measured)


def gate_wrong_document():
    """Real script navigations that the exact-URI policy must refuse, plus the host's own document binding."""
    if not ensure_helper():
        return emit("wrong_document", "FAIL", "page helper could not be installed")
    ctl_ok, ctl, base = positive_control("wd0")
    if not ctl_ok:
        return control_failed("wrong_document", ctl)
    cap = base.get("cap")
    targets = ["file:///usr/lib/hexgenie/interface/genesis/other.html", "about:blank", "file:///etc/hostname",
               COMMITTED_URI + "?x=1", "data:text/html,<p>other</p>"]
    attempts = []
    for url in targets:
        gen0 = ping().get("generation")
        page_eval("(function(){location.href=%s;return 1})()" % json.dumps(url))
        time.sleep(1.5)
        href = page_eval("location.href").get("value")
        attempts.append({"url": url, "uri_after": href, "generation_before": gen0, "generation_after": ping().get("generation")})
    try:
        state = json.load(open(KIOSK_STATE, encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    after = page_call("wd9", "/api/health")
    # host binding, real cap but an override URI: this is a host-policy check, not a WebKit navigation
    wrong = dispatch_live({"v": 1, "id": "wd1", "cap": cap or "none", "method": "GET", "path": "/api/health", "body": None},
                          uri="file:///tmp/other.html")
    werr = (wrong.get("reply") or {}).get("error")
    held = wrong_document_verdict(attempts, state, werr == "wrong_document", werr)
    still = after.get("ok") is True and after.get("cap") == cap
    ok = held and still and bool(cap)
    measured = {"positive_control": ctl, "real_navigation_attempts": attempts, "state_after": state,
                "same_capability_still_works": still,
                "host_policy_wrong_uri_with_real_cap": werr,
                "not_exercised": "a different document actually loaded in the kiosk: the policy never lets one commit"}
    return emit("wrong_document", "PASS" if ok else "FAIL", None if ok else measured, measured)


def gate_stale_capability():
    ctl_ok, ctl, first = positive_control("st0")
    if not ctl_ok:
        return control_failed("stale_capability", ctl)
    old_cap = first.get("cap")
    gen_before = ping().get("generation") or 0
    reloaded, after, trigger = reload_via_super_z()
    stale = dispatch_live({"v": 1, "id": "st1", "cap": old_cap or "none", "method": "GET", "path": "/api/health", "body": None})
    stale_r = stale.get("reply") or {}
    ensure_helper()
    fresh = page_call("st2", "/api/health")
    ok = (bool(old_cap) and reloaded and stale_r.get("error") == "stale_capability" and stale_r.get("ok") is False
          and stale_r.get("cap") == old_cap and fresh.get("ok") is True and fresh.get("cap") not in (None, old_cap)
          and (after.get("generation") or 0) > gen_before)
    measured = {"positive_control": ctl, "trigger": trigger, "old_cap_was_real": bool(old_cap), "gen_before": gen_before,
                "gen_after": after.get("generation"), "stale_error": stale_r.get("error"),
                "stale_cap_echo_is_old": stale_r.get("cap") == old_cap and bool(old_cap),
                "fresh_ok": fresh.get("ok"), "fresh_cap_differs": fresh.get("cap") not in (None, old_cap)}
    return emit("stale_capability", "PASS" if ok else "FAIL", None if ok else measured, measured)


def gate_token_refresh():
    before = coord_info().get("token")
    rc, _o, err = systemctl("restart")
    deadline, after = time.time() + 40, None
    while time.time() < deadline:
        try:
            after = coord_info().get("token")
            if after and after != before and Coord().call("GET", "/api/health")[0] == 200:
                break
        except (OSError, ValueError, KeyError, Exception):
            pass
        time.sleep(0.4)
    changed = bool(after and after != before)
    reply = page_call("tok1", "/api/health")
    measured = {"restart_rc": rc, "token_changed": changed, "bridge_ok_after_rotation": reply.get("ok")}
    if rc == 0 and not changed:
        return emit("token_refresh", "NOT_RUN", "coordinator token did not rotate on restart, stale-token path not exercised", measured)
    ok = rc == 0 and changed and reply.get("ok") is True
    return emit("token_refresh", "PASS" if ok else "FAIL", None if ok else {"err": err, "reply": reply}, measured)


def gate_forbidden():
    ctl_ok, ctl, _r = positive_control("fb0")
    if not ctl_ok:
        return control_failed("forbidden", ctl)
    reply = page_call("fb1", "/api/secret")
    ok = reply.get("ok") is False and reply.get("error") == "forbidden_method"
    return emit("forbidden", "PASS" if ok else "FAIL", None if ok else reply,
                {"error": reply.get("error"), "positive_control": ctl})


def gate_effects():
    ctl_ok, ctl, _r = positive_control("ef0")
    if not ctl_ok:
        return control_failed("effects", ctl)
    stop = page_call("ef1", "/api/stop", "POST", {})
    tasks = page_call("ef2", "/api/tasks", "POST", {"goal": "x"})
    ok = stop.get("error") == "effects_refused" and tasks.get("error") == "effects_refused"
    measured = {"stop": stop.get("error"), "tasks": tasks.get("error"), "positive_control": ctl}
    return emit("effects", "PASS" if ok else "FAIL", None if ok else measured, measured)


def gate_restart_resync():
    c = Coord()
    status, created = c.call("POST", "/api/tasks", {"goal": "h1a-pre-restart", "mode": "do"})
    task_id = ((created or {}).get("task") or created or {}).get("id") if isinstance(created, dict) else None
    if status != 200:
        task_id = None
    rc, _o, err = systemctl("restart")
    healthy = wait_coordinator()
    reply = page_call("rs1", "/api/kiosk/resync", timeout=15)
    tasks = (((reply.get("result") or {}).get("authenticated_task_state") or {}).get("tasks") or [])
    ids = [t.get("id") for t in tasks if isinstance(t, dict)]
    agui = isinstance((reply.get("result") or {}).get("agui_snapshot"), dict)
    ok = rc == 0 and healthy and reply.get("ok") is True and bool(task_id) and task_id in ids and agui
    measured = {"task_id": task_id, "ids_after": ids[:12], "restart_rc": rc, "healthy": healthy,
                "resync_ok": reply.get("ok"), "agui_snapshot_present": agui}
    return emit("restart_resync", "PASS" if ok else "FAIL", None if ok else {"err": err, "reply": reply}, measured)


OFFLINE_PROBE = (
    "(function(){document.dispatchEvent(new Event('hexgenie-tier-change'));"
    "return JSON.stringify({t:document.getElementById('offline').textContent,k:document.documentElement.getAttribute('data-hg-kiosk')})})()"
)


def gate_disconnect_offline():
    """The page's own offline state: its footer #offline text flips from 'HIVE Coordinator' to 'Local tools'
    (refresh() runs on the page's own hexgenie-tier-change handler) after its own pollers meet a disconnect."""
    reloaded, _got, trigger = reload_via_super_z()  # a fresh document: earlier restarts may have parked its pollers
    time.sleep(3.0)
    base = page_json(OFFLINE_PROBE)
    base_live = str(base.get("t", "")).startswith("HIVE Coordinator")
    rc, _o, err = systemctl("stop")
    ensure_helper()
    reply = page_call("off1", "/api/health")
    deadline, seen, last = time.time() + 20, False, None
    while time.time() < deadline:
        last = page_json(OFFLINE_PROBE)
        if str(last.get("t", "")).startswith("Local tools"):
            seen = True
            break
        time.sleep(0.5)
    systemctl("start")
    recovered = wait_coordinator()
    ok = (reloaded and base_live and rc == 0 and reply.get("ok") is False and reply.get("error") == "disconnect"
          and seen and recovered)
    measured = {"reload_trigger": trigger, "page_text_before": base.get("t"), "page_text_during": (last or {}).get("t"),
                "bridge_error": reply.get("error"), "stop_rc": rc, "recovered": recovered}
    return emit("disconnect_offline", "PASS" if ok else "FAIL", None if ok else {"err": err, "m": measured}, measured)


def gate_p95():
    if not ensure_helper() or page_attr() != "1":
        return emit("p95", "FAIL", {"why": "no page-side kiosk bridge to time", "probe": bridge_probe()})
    page_eval(LOOP % (P95_N + P95_WARMUP))
    deadline, st = time.time() + 90, None
    while time.time() < deadline:
        st = page_json("JSON.stringify({done:window.__hgGate.L.done,i:window.__hgGate.L.i,err:window.__hgGate.L.err})")
        if st.get("done"):
            break
        time.sleep(0.25)
    if not (st or {}).get("done"):
        return emit("p95", "FAIL", {"loop": st}, {"completed": (st or {}).get("i")})
    dt = page_json("JSON.stringify(window.__hgGate.L.dt)")
    samples = dt[P95_WARMUP:] if isinstance(dt, list) else []
    ok, measured = p95_verdict(samples, st.get("err", 0))
    row = emit("p95", "PASS" if ok else "FAIL", None if ok else measured, measured)
    if measured["over_1000_ms"]:  # a tail the p95 hides: its own row, never a silent pass
        slow = sorted((x for x in samples if x > P95_WARN_MS), reverse=True)[:10]
        emit("p95_tail", "WARN", {"why": "%d sample(s) over %d ms; the p95 criterion is unchanged" %
                                  (measured["over_1000_ms"], P95_WARN_MS), "slowest_ms": [round(x, 1) for x in slow]},
             {"max_ms": measured["max_ms"], "over_250_ms": measured["over_250_ms"], "over_1000_ms": measured["over_1000_ms"]})
    return row


def snapshot_equal(a, b):
    return (a.get("task_ids") == b.get("task_ids") and a.get("stop_latched") == b.get("stop_latched")
            and a.get("stop_file") == b.get("stop_file"))


def gate_renderer_wedge():
    before = snapshot_jobs_stop()
    pid = kiosk_pid()
    if not pid:
        return emit("renderer_wedge", "FAIL", {"why": "live kiosk pid not found", "diag": diag()})
    web = web_process(pid)
    if web is None:
        kids = [(k, comm_of(k)) for k in child_pids(pid)]
        return emit("renderer_wedge", "FAIL", {"why": "no WebKitWebProcess child to wedge", "children": kids})
    gen_before = ping().get("generation") or 0
    os.kill(web, 19)  # SIGSTOP this exact child pid, never by image name
    time.sleep(0.4)
    state_stopped = proc_state(web)
    recovered, after_ping, trigger = False, {}, ""
    try:
        try:
            press(["super", "z"])
            trigger = "super+z via wayland virtual keyboard"
        except KeyInjectionError as exc:
            return emit("renderer_wedge", "NOT_RUN", "key injection unavailable: %s" % exc, {"web_pid": web})
        deadline = time.time() + 45
        while time.time() < deadline:
            after_ping = ping()
            if after_ping.get("live") and (after_ping.get("generation") or 0) > gen_before:
                recovered = True
                break
            time.sleep(0.5)
    finally:
        try:
            os.kill(web, 18)  # SIGCONT: never leave the old renderer stopped
        except OSError:
            pass
    time.sleep(1.0)
    new_web = web_process(pid)
    page_ok = page_attr() == "1"
    ensure_helper()
    fresh = page_call("wg1", "/api/health")
    after = snapshot_jobs_stop()
    same = snapshot_equal(before, after)
    ok = recovered and page_ok and fresh.get("ok") is True and same
    measured = {"web_pid": web, "state_when_stopped": state_stopped, "trigger": trigger, "gen_before": gen_before,
                "gen_after": after_ping.get("generation"), "new_web_pid": new_web,
                "old_web_still_alive": proc_state(web) is not None, "bridge_ok_after": fresh.get("ok"),
                "jobs_same": before.get("task_ids") == after.get("task_ids"),
                "stop_same": before.get("stop_latched") == after.get("stop_latched") and before.get("stop_file") == after.get("stop_file")}
    if not ok:
        measured["diag"] = diag()
    return emit("renderer_wedge", "PASS" if ok else "FAIL", None if ok else measured, measured)


def wait_stop_file(timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if os.path.exists(STOP):
            return True
        time.sleep(0.2)
    return False


def gate_stop_latch():
    """Both compositor bindings must still latch STOP. Runs after the renderer wedge in the full run."""
    after_wedge = any(r["gate"] == "renderer_wedge" for r in ROWS)
    results = {}
    for label, chord in (("super+escape", ["super", "esc"]), ("xf86stop", ["stop"])):
        clear_stop()
        try:
            press(chord)
        except KeyInjectionError as exc:
            return emit("stop_latch", "NOT_RUN", "key injection unavailable: %s" % exc, {"ran_after_wedge": after_wedge})
        latched_file = wait_stop_file()
        time.sleep(1.0)
        try:
            snap = snapshot_jobs_stop()
        except Exception as exc:
            snap = {"error": repr(exc)}
        results[label] = {"stop_file": latched_file, "coordinator_stop_latched": snap.get("stop_latched")}
        clear_stop()
    cleared = snapshot_jobs_stop()
    ok = all(v["stop_file"] and v["coordinator_stop_latched"] is True for v in results.values()) and cleared.get("stop_latched") is not True
    measured = {"bindings": results, "ran_after_wedge": after_wedge, "stop_cleared_after": cleared.get("stop_latched") is not True,
                "key_path": "wayland virtual keyboard -> sway bindsym -> hardware-stop.sh",
                "physical_key_mapping": "NOT_VERIFIED", "key_note": STOP_KEY_NOTE}
    if not ok:
        measured["diag"] = diag()
    return emit("stop_latch", "PASS" if ok else "FAIL", STOP_KEY_NOTE if ok else measured, measured)


PLACE_PROBE = (
    "JSON.stringify({place:document.getElementById('place').textContent,"
    "open:document.getElementById('heart').getAttribute('aria-expanded'),"
    "buds:document.getElementById('buds').hidden,focus:document.hasFocus()})"
)


def gate_escape_home():
    ensure_helper()
    start = page_json(PLACE_PROBE)
    try:
        press(["f2"])
    except KeyInjectionError as exc:
        return emit("escape_home", "NOT_RUN", "key injection unavailable: %s" % exc)
    time.sleep(0.5)
    menu = page_json(PLACE_PROBE)
    f2_source = "real key"
    if menu.get("open") != "true":  # keyboard focus did not reach the page: say so and use a page event instead
        page_eval("document.dispatchEvent(new KeyboardEvent('keydown',{key:'F2',bubbles:true}))")
        f2_source = "synthetic F2 (real key had no effect)"
        time.sleep(0.4)
        menu = page_json(PLACE_PROBE)
    page_eval("(function(){var b=document.getElementById('buds').firstElementChild;if(b)b.click();return 1})()")
    time.sleep(0.6)
    page_open = page_json(PLACE_PROBE)
    press(["esc"])
    time.sleep(0.8)
    home = page_json(PLACE_PROBE)
    went_somewhere = str(page_open.get("place", "")).upper() != "HOME"
    ok = (menu.get("open") == "true" and went_somewhere and str(home.get("place", "")).upper() == "HOME"
          and home.get("open") == "false" and home.get("buds") is True)
    measured = {"f2_source": f2_source, "start": start, "menu": menu, "in_place": page_open, "after_escape": home,
                "escape_source": "real key (wayland virtual keyboard)"}
    return emit("escape_home", "PASS" if ok else "FAIL", None if ok else measured, measured)


HANDLERS = {
    "roundtrip": gate_roundtrip,
    "subframe": gate_subframe,
    "wrong_document": gate_wrong_document,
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
        return emit(name, "FAIL", type(exc).__name__ + ": " + str(exc)[:300])


def main(argv):
    global IN_GUEST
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
    IN_GUEST = True
    live, last = wait_live(60)
    probe = bridge_probe()
    print("HX_H1A_PROBE:" + json.dumps({"bridge_live": live, "probe": probe}, sort_keys=True, default=str), flush=True)
    if not probe["ping"].get("ok"):  # the live kiosk's gate socket is not there at all: nothing can be driven
        info = {"why": "live kiosk gate socket not answering", "probe": probe, "diag": diag()}
        rows = [emit(g, "NOT_RUN", info) for g in names]
    else:  # a dead page bridge is a FAIL of the gates that need it, not a reason to skip the ones that do not
        rows = [run_gate(g) for g in names]
    if "k" in _KEYS:
        _KEYS["k"].close()
    summary = aggregate(rows)
    summary["warnings"] = [{"gate": r["gate"], "detail": r.get("detail")} for r in ROWS if r.get("status") == "WARN"]
    summary["bridge_live_at_start"] = live
    summary["probe"] = probe
    print("HX_H1A_SUMMARY:" + json.dumps(summary, sort_keys=True), flush=True)
    return summary["exit"]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
