#!/usr/bin/python3 -IB
"""Virtual-machine test only. Never in a real image. Reports facts on the serial line; build.py decides."""
import base64, http.client, http.server, json, os, pwd, re, signal, socket, ssl, subprocess, threading, time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


def sh(c, t=60):
    try:
        p = subprocess.run(["/bin/sh", "-c", c], capture_output=True, text=True, timeout=t)
        return [p.returncode, (p.stdout + p.stderr).strip()[-700:]]
    except subprocess.TimeoutExpired:
        return ["timeout", ""]


def serial(line):
    with open("/dev/ttyS0", "w") as t:
        t.write("\n" + line + "\n")


# ---- Trollie as the home screen ---------------------------------------------------------------------------------
PERSON = "trolltest"
UID = pwd.getpwnam(PERSON).pw_uid
RUN = f"/run/user/{UID}"
HOME = RUN + "/troll-home"
AS = ["runuser", "-u", PERSON, "--", "env", "XDG_RUNTIME_DIR=" + RUN, f"DBUS_SESSION_BUS_ADDRESS=unix:path={RUN}/bus"]


def person(*argv, t=30):
    return subprocess.run([*AS, *argv], capture_output=True, text=True, timeout=t).stdout.strip()


def show(unit, prop):
    return person("systemctl", "--user", "show", "-p", prop, "--value", unit)


def shell(method, *args):
    from gi.repository import GLib
    out = person("gdbus", "call", "--session", "--dest", "org.gnome.Shell.Introspect", "--object-path",
                 "/org/gnome/Shell/Introspect", "--method", method, *args)
    return GLib.Variant.parse(None, out, None, None).unpack()[0]


def windows():
    keep = ("app-id", "title", "width", "height", "has-focus", "is-hidden")
    return [{k: w.get(k) for k in keep} for w in shell("org.gnome.Shell.Introspect.GetWindows").values()]


def until(check, seconds):
    """The last answer, as soon as it is a good one. check returns (good, answer)."""
    end, answer = time.monotonic() + seconds, None
    while True:
        try:
            good, answer = check()
            if good:
                return answer
        except Exception as exc:
            answer = answer or [{"error": repr(exc)[:200]}]
        if time.monotonic() > end:
            return answer
        time.sleep(1)


def front(app, title=None):
    """All windows, once this app's window has the keyboard."""
    def check():
        rows = windows()
        return any(w["has-focus"] and w["app-id"] == app and title in (None, w["title"]) for w in rows), rows
    return check


def gate(source):
    """Ask the page, through the kiosk's own test socket (it exists only with the test folder)."""
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(40)
        s.connect(HOME + "/kiosk-gate.sock")
        s.sendall(json.dumps({"op": "eval", "source": source}).encode())
        return json.loads(s.makefile("rb").readline())["value"]


def live():
    row = json.loads(Path(HOME, "kiosk-state.json").read_text())
    return row.get("phase") == "live" and row.get("live") is True, row


def page():
    """The room has drawn, and a request from the page itself came back from the real core."""
    row = live()[1]
    gate("(function(){if(!window.__troll){window.__troll={};document.addEventListener('hg-kiosk-reply',function(e){"
         "var m=JSON.parse(e.detail);if(m.id==='troll-proof')window.__troll.m=m})}"
         "document.dispatchEvent(new CustomEvent('hg-kiosk-call',{detail:JSON.stringify({handler:'hg',id:'troll-proof',"
         "method:'GET',path:'/api/health',body:null})}));return 1})()")
    time.sleep(2)
    got = json.loads(gate("JSON.stringify({room:document.body.dataset.ready||null,"
                          "frames:(window.genieRoom||{}).frames||0,"
                          "ok:((window.__troll.m||{}).result||{}).ok===true})"))
    got.update(live=row.get("live"), uri=row.get("uri"), fallback=row.get("fallback_reason"))
    return got["room"] == "true" and got["frames"] > 0 and got["ok"], got


def main_pid():
    return int(show("troll-home.service", "MainPID") or 0)


def net():
    top = main_pid()
    group = Path("/sys/fs/cgroup" + show("troll-home.service", "ControlGroup"))
    procs = []
    for f in [group / "cgroup.procs", *group.rglob("*/cgroup.procs")]:
        for pid in f.read_text().split():
            p = Path("/proc", pid)
            procs.append({"comm": (p / "comm").read_text().strip(), "uid": p.stat().st_uid,
                          "net": [r.split(":")[0].strip() for r in (p / "net/dev").read_text().splitlines()[2:]]})
    inside = f"nsenter -t {top} -m -n --"
    return {"procs": procs, "web": sh(f"{inside} curl -sS -m 5 -o /dev/null https://deb.debian.org/")[0],
            # Hidden means a placeholder nobody can use sits on it: connecting fails, and it works outside.
            "bus_hidden": sh(f"{inside} setpriv --reuid {UID} --regid {UID} --clear-groups test -w {RUN}/bus")[0] == 1
            and sh(f"setpriv --reuid {UID} --regid {UID} --clear-groups test -w {RUN}/bus")[0] == 0}


def token():
    """Exit codes and the ACL only. The token itself never reaches the log."""
    f = "/run/hexgenie/coordinator.json"
    return {"person": sh(f"runuser -u {PERSON} -- cat {f} >/dev/null 2>&1")[0],
            "other": sh(f"runuser -u trollother -- cat {f} >/dev/null 2>&1")[0],
            "other_socket": sh("runuser -u trollother -- curl -sS -m 5 -o /dev/null --unix-socket "
                               "/run/hexgenie/coordinator.sock http://localhost/ 2>/dev/null")[0],
            "named": re.findall(r"(?m)^user:\d+:.*$", sh(f"getfacl -cpn {f}")[1])}


def opener(line):
    code = ("import socket,sys;s=socket.socket(socket.AF_UNIX);s.settimeout(50);s.connect(sys.argv[1]);"
            "s.sendall(sys.argv[2].encode()+b'\\n');print(s.makefile().readline())")
    return json.loads(person("python3", "-Ic", code, RUN + "/troll-open.sock", line, t=60))


def messages():
    """The titles of the messages GNOME is holding right now. Works only because this test starts GNOME in its test mode."""
    out = person("gdbus", "call", "--session", "--dest", "org.gnome.Shell", "--object-path", "/org/gnome/Shell", "--method",
                 "org.gnome.Shell.Eval", "Main.messageTray.getSources().flatMap(s => s.notifications.map(n => n.title))")
    return out[:400]


def kill_home():
    os.kill(main_pid(), signal.SIGKILL)


def home():
    trollie, settings = "troll-home.desktop", "org.gnome.Settings.desktop"
    h = {"uid": UID, "shell": sh(f"pgrep -u {UID} -x gnome-shell")[1]}

    def step(name, fn):
        try:
            h[name] = fn()
        except Exception as exc:
            h[name + "_error"] = repr(exc)[:300]

    def screen():
        out = person("gdbus", "call", "--session", "--dest", "org.gnome.Shell.Introspect", "--object-path",
                     "/org/gnome/Shell/Introspect", "--method", "org.freedesktop.DBus.Properties.Get",
                     "org.gnome.Shell.Introspect", "ScreenSize")
        return [int(n) for n in re.findall(r"\d+", out)]

    def full():
        rows = windows()
        return any(w["has-focus"] and w["app-id"] == trollie and [w["width"], w["height"]] == h.get("screen")
                   for w in rows), rows

    def apps():
        ids = [a["id"] for a in opener("list")["apps"]]
        want = ("firefox-esr.desktop", "org.gnome.Nautilus.desktop", "org.gnome.Terminal.desktop", settings)
        return {"listed": [a for a in want if a not in ids], "count": len(ids),
                "refused": [opener(x) for x in ("open /usr/bin/id", "open missing.desktop", "run id",
                                                f"open {settings} --help")],
                "reply": opener("open " + settings)}

    def menu():
        """By keyboard only: Super+Space, Alt+A for Apps, type a name, Enter."""
        person("pkill", "-u", str(UID), "-f", "gnome-control-center")
        until(lambda: (all(w["app-id"] != settings for w in windows()), 1), 20)
        serial("HX_TROLL_KEY:meta_l+spc")
        h["windows_ask"] = until(front(trollie, "Ask Trollie"), 40)
        time.sleep(3)
        serial("HX_TROLL_KEY:alt+a")
        time.sleep(12)
        serial("HX_TROLL_KEY:s e t t i n g s ret")
        return until(front(settings), 60)

    def after_kill():
        old = main_pid()
        kill_home()
        new = until(lambda: ((n := main_pid()) not in (0, old), n), 60)
        return {"old": old, "new": new, "live": until(live, 120)["live"]}

    def crash_loop():
        end = time.monotonic() + 170
        while show("troll-home.service", "ActiveState") != "failed" and time.monotonic() < end:
            if main_pid():
                kill_home()
            time.sleep(1)
        time.sleep(5)
        return {"state": show("troll-home.service", "ActiveState"),
                "notice": show("troll-home-stopped.service", "Result")
                if show("troll-home-stopped.service", "ExecMainStartTimestampMonotonic") not in ("", "0") else "not run",
                "shell": sh(f"pgrep -u {UID} -x gnome-shell")[1], "messages": messages(),
                "windows": [w for w in windows() if w["app-id"] == trollie]}

    def notice_gone():
        """Trollie is back, so the message about him ends by itself. Nobody clicks it."""
        state = lambda: show("troll-home-stopped.service", "ActiveState")
        until(lambda: (state() == "inactive", 1), 30)
        return {"state": state(), "result": show("troll-home-stopped.service", "Result"), "messages": messages()}

    def key():
        serial("HX_TROLL_KEY:meta_l+home")
        return until(full, 60)

    def look():
        rel = dict(r.split("=", 1) for r in Path("/etc/os-release").read_text().splitlines() if "=" in r)
        get = lambda *k: person("gsettings", "get", *k)
        return {"name": rel["PRETTY_NAME"].strip('"'), "id": rel["ID"],
                "wallpaper": get("org.gnome.desktop.background", "picture-uri"),
                "idle": get("org.gnome.desktop.session", "idle-delay"),
                "lock": get("org.gnome.desktop.screensaver", "lock-enabled")}

    step("state", lambda: until(live, 240))
    step("page", lambda: until(page, 180))
    step("screen", screen)
    step("windows", lambda: until(full, 60))
    step("net", net)
    step("token", token)
    step("look", look)
    step("open", apps)
    step("windows_app", lambda: until(front(settings), 60))
    step("windows_key", key)
    step("windows_menu", menu)
    step("windows_key2", key)
    step("after_kill", after_kill)
    step("windows_back", lambda: until(full, 60))
    step("crash_loop", crash_loop)
    step("windows_again", key)
    step("page_again", lambda: until(page, 180))
    step("notice_gone", notice_gone)
    h["journal"] = sh(f"journalctl -b --no-pager -o cat _UID={UID} | grep -iE 'troll|kiosk' | tail -12")[1]
    return h


# ---- the update of 28 December: libraries, one new ability, Self-Tuning, Model Scout, what is kept ------------------------
CORE = "/var/lib/hexgenie"
LIBS = ("fontTools", "ml_dtypes", "networkx", "onnx", "cv2", "shapely", "google.protobuf", "typing_extensions", "numpy")
ROOM = {"outline": [[0, 0], [10, 0], [10, 10], [7, 10], [7, 3], [3, 3], [3, 10], [0, 10]], "text": {"width": 2, "height": 1}}


def core(method, path, body=None):
    """What Trollie's own window does: the core's socket and the owner's token. The token never reaches the log."""
    c = http.client.HTTPConnection("localhost", timeout=180)
    c.sock = socket.socket(socket.AF_UNIX); c.sock.settimeout(180); c.sock.connect("/run/hexgenie/coordinator.sock")
    head = {"X-HG-Token": json.loads(Path("/run/hexgenie/coordinator.json").read_text())["token"]}
    if body is not None:
        head["Content-Type"] = "application/json"
    c.request(method, path, None if body is None else json.dumps(body), head)
    r = c.getresponse()
    text = r.read().decode("utf8", "replace")
    if r.status != 200:
        raise RuntimeError(f"{method} {path}: {r.status} {text[:200]}")
    return text if path.endswith("/output") else json.loads(text)


def as_core(code, t):
    """With the core's own user, settings, AppArmor profile and Python switches. Only the flight recorder is off."""
    mine = subprocess.run(["systemctl", "show", "-P", "Environment", "hexgenie-coordinator"], capture_output=True, text=True).stdout.split()
    p = subprocess.run(["runuser", "-u", "hexgenie", "--", "env", *mine, "HIVE_FLIGHT_ROOT=off",
                        "aa-exec", "-p", "hexgenie-coordinator", "--", "/usr/bin/python3", "-IBc", code],
                       capture_output=True, text=True, timeout=t, cwd="/")
    return json.loads(p.stdout.splitlines()[-1]) if p.returncode == 0 else {"error": p.stderr[-600:]}


ROWS = """
import json, sys, tempfile
from pathlib import Path
from scaffold import hive_root
sys.path.insert(0, str(hive_root.HIVE_SRC))  # as the core itself does when it starts
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import OPERATIONS, get_tool, unavailable
bad = {}
for n in range(621, 721):
    k = f"HIVE-{n}"
    try:
        if k not in OPERATIONS or unavailable(get_tool(k)):
            bad[k] = "needs a model"; continue
        with tempfile.TemporaryDirectory() as d:
            execute(get_tool(k), get_tool(k).example(Path(d)), Path(d))
    except Exception as e:
        bad[k] = "needs the Windows browser pack" if "approved Windows Chrome" in str(e) else repr(e)[:160]
print(json.dumps(bad))
"""


def libs():
    code = ("import importlib, json; print(json.dumps({n: [str(getattr(m, '__version__', '')), m.__file__] for n in %r "
            "for m in [importlib.import_module(n)]}))" % (LIBS,))
    return as_core(code, 300)


def ability():
    t = time.monotonic()
    plan = core("POST", "/api/comp/intent/compose", {"text": "Place the room label inside this outline", "input_files": [
        {"name": "room.json", "b64": base64.b64encode(json.dumps(ROOM).encode()).decode()}]})
    job = core("POST", "/api/comp/intent/confirm", {"proposal_id": plan["t2_proposal"]["id"], "plan_sha256": plan["plan_sha256"],
                                                    "input_modality": "keyboard"})["task_id"]
    task = until(lambda: ((s := core("GET", f"/api/comp/intent/jobs/{job}")["task"])["state"] not in ("queued", "running"), s), 300)
    out = core("GET", f"/api/comp/intent/jobs/{job}/output") if task["state"] == "done" else str(task.get("message"))[:300]
    return {"state": task["state"], "output": out[:900], "seconds": round(time.monotonic() - t, 1)}


def scout():
    t = time.monotonic()
    plan = core("POST", "/api/comp/intent/plan", {"text": "look for new models"})
    return {"status": plan["status"], "says": plan["why_line"], "seconds": round(time.monotonic() - t, 1)}


def tuning():
    was = core("GET", "/api/self-tune/status")
    done = None if was["paused"] else core("POST", "/api/self-tune/pause", {})
    now = core("GET", "/api/self-tune/status")
    return {"paused_at_start": was["paused"], "saved": done and done["saved"], "paused": now["paused"], "message": now["message"]}


TERMINAL = "org.gnome.Terminal.desktop"


def watching():
    """Self-tuning's own words: nothing full screen, then a full-screen app as a person would open one, then nothing again."""
    says = lambda word: until(lambda: (word in (m := core("GET", "/api/self-tune/status")["message"]), m), 200)
    got = {"nothing_full_screen": says("watching")}
    opener("open " + TERMINAL)
    until(front(TERMINAL), 60)
    time.sleep(2)
    serial("HX_TROLL_KEY:f11")
    time.sleep(4)
    got["windows"] = windows()
    got["app_full_screen"] = says("waiting")
    serial("HX_TROLL_SHOT:full-screen-app")
    time.sleep(5)
    person("pkill", "-u", str(UID), "-f", "gnome-terminal-server")
    serial("HX_TROLL_KEY:meta_l+home")
    got["closed_again"] = says("watching")
    return got


# ---- the Model Scout's download service, against a pretend model site inside this PC. The real site is asked once, one search.
DOOR, SITE, REPO = "/run/troll-scout/door.sock", "203.0.113.5", "maker/tiny-punctuation"
LOOK = "Look for new models on huggingface.co. Only words from the ability list are sent. No model is downloaded."
TEST = Path("/run/troll-test")

# As the person, with the same modules Trollie's window uses. argv: the request, and whether the download service is told.
ASK = """
import importlib.util, json, sys
sys.path.insert(0, "/usr/libexec/hexgenie")
from kiosk_intent import NativeIntent
s = importlib.util.spec_from_file_location("troll_home", "/usr/libexec/hexgenie/troll-home.py")
m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
if sys.argv[2] == "yes":
    NativeIntent.confirm = m.tell_scout(NativeIntent.confirm)
n = NativeIntent(); n.status()
plan = n.review_stop() if sys.argv[1] == "clear stop" else n.plan(sys.argv[1])
row = {"asked": plan.message}
if plan.review is not None:
    row["then"] = n.confirm(plan.review, "keyboard").message
    row["job"] = n._pending and n._pending[0]
print(json.dumps(row))
"""


def ask_trollie(text, told="yes"):
    p = subprocess.run([*AS, "python3", "-Bc", ASK, text, told], capture_output=True, text=True, timeout=90)
    return json.loads(p.stdout) if p.returncode == 0 else {"error": p.stderr[-400:]}


class Pretend(http.server.BaseHTTPRequestHandler):
    """huggingface.co and one of its storage hosts. mode: fine, wrong (one byte changed), elsewhere (a host off the list), slow."""
    mode, seen, ended, made = "fine", [], [], json.loads(Path(__file__).with_name("tiny-model.json").read_text())

    def log_message(self, *_):
        pass

    def do_GET(self):
        host, url = self.headers["Host"], urlsplit(self.path)
        self.seen.append([host, url.path[:60], sorted(k.lower() for k in self.headers), self.headers.get("User-Agent")])
        if host == "us.aws.cdn.hf.co":
            blob = base64.b64decode(self.made["files"][parse_qs(url.query)["f"][0]])
            if self.mode == "wrong":
                blob = blob[:-1] + bytes([blob[-1] ^ 1])
            self.reply(200, blob)
        elif host != "huggingface.co":
            self.reply(200, b"this host must never be asked")
        elif url.path == "/api/models":
            self.reply(200, json.dumps([self.made["entry"]] if "punctuat" in url.query else []).encode())
        elif url.path.startswith("/api/models/"):
            self.reply(200, json.dumps(self.made["entry"]).encode())
        else:
            there = "evil.example" if self.mode == "elsewhere" else "us.aws.cdn.hf.co"
            self.send_response(302)
            self.send_header("Location", f"https://{there}/x?f=" + url.path.split("/resolve/")[1].split("/", 1)[1])
            self.send_header("Content-Length", "0")
            self.end_headers()

    def reply(self, code, blob):
        self.send_response(code)
        self.send_header("Content-Length", str(len(blob)))
        self.end_headers()
        if self.mode != "slow":
            return self.wfile.write(blob)
        try:
            for i in range(len(blob)):
                self.wfile.write(blob[i:i + 1])
                time.sleep(1)
        except OSError:
            self.ended.append(round(time.monotonic(), 1))


def unit(verb, *names):
    return sh("systemctl " + verb + " " + " ".join(names))


def pretend_site():
    TEST.mkdir(exist_ok=True)
    made = sh(f"openssl req -x509 -newkey rsa:2048 -nodes -days 3 -keyout {TEST}/key.pem -out {TEST}/site.pem -subj '/CN=Troll OS test' "
              "-addext 'subjectAltName=DNS:huggingface.co,DNS:us.aws.cdn.hf.co,DNS:evil.example' "
              f"-addext 'keyUsage=critical,digitalSignature,keyCertSign' && chmod 644 {TEST}/site.pem && ip addr add {SITE}/32 dev lo")
    hosts = Path("/etc/hosts").read_text()
    Path("/etc/hosts").write_text(hosts + f"\n{SITE} huggingface.co us.aws.cdn.hf.co evil.example\n")
    tls = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    tls.load_cert_chain(TEST / "site.pem", TEST / "key.pem")
    server = http.server.ThreadingHTTPServer((SITE, 443), Pretend)
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    drop = Path("/run/systemd/system/troll-scout.service.d")
    drop.mkdir(parents=True, exist_ok=True)
    (drop / "test.conf").write_text(f"[Service]\nEnvironment=SSL_CERT_FILE={TEST}/site.pem\n")
    unit("stop", "troll-scout.service")
    sh("rm -rf /var/lib/troll-scout/door/replies"); unit("daemon-reload")

    def away():
        server.shutdown(); server.server_close()
        Path("/etc/hosts").write_text(hosts)
        (drop / "test.conf").unlink()
        unit("stop", "troll-scout.service")
        sh(f"ip addr del {SITE}/32 dev lo; rm -rf /var/lib/troll-scout/door/replies {TEST}"); unit("daemon-reload")
    return made, away


def door():
    d = {}

    def step(name, fn):
        try:
            d[name] = fn()
        except Exception as exc:
            d[name + "_error"] = repr(exc)[:300]

    # The core's own account and profile, asking the service directly: one harmless search on the real site.
    real = ("import json; from scaffold.scout import door, needs; w = sorted(needs.allowed_searches())[0]; "
            "r = door.call('%s', {'asked': True, 'do': 'search', 'budget': 1, 'items': [dict(words=w[0], task=w[1], onnx=w[2])]}, "
            "lambda: False, 90); x = (r.get('results') or [{}])[0]; print(json.dumps({'words': w, 'ok': bool(x.get('ok')), "
            "'models': len(x.get('value') or []), 'error': r.get('error') or x.get('error')}))" % DOOR)
    say = lambda who, text: sh(f"runuser -u {who} -- python3 -Ic 'import json,socket,sys; s=socket.socket(socket.AF_UNIX); s.settimeout(20); "
                               f"s.connect(\"{DOOR}\"); s.sendall(json.dumps(dict(yes=sys.argv[1])).encode()+b\"\\n\"); print(s.recv(99).decode())' '{text}'")
    step("search_without_yes", lambda: as_core(real, 120))
    step("other_person", lambda: say("trollother", LOOK))
    step("core_says_yes", lambda: say("hexgenie", LOOK))
    step("still_no_yes", lambda: as_core(real, 120))
    step("person_says_yes", lambda: say(PERSON, LOOK))
    step("real_search", lambda: as_core(real, 120))

    def sealed():
        pid = unit("show", "-P", "MainPID", "troll-scout.service")[1]
        inside = f"nsenter -t {pid} -m -- setpriv --reuid hxscout --regid hxscout --clear-groups"
        web = lambda url: sh(f"runuser -u hxscout -- curl -skS -m 6 -o /dev/null {url} 2>&1")[0]
        return {"as": sh(f"stat -c %U /proc/{pid}")[1], "caps": sh(f"grep CapEff /proc/{pid}/status")[1].split()[-1],
                "reads": [p for p in ("/home/trolltest", "/run/hexgenie/coordinator.json", "/var/lib/hexgenie", RUN, "/run/dbus/system_bus_socket")
                          if sh(f"{inside} test -r {p}")[0] != 1],
                "writes": [p for p in ("/usr", "/etc", "/home", "/var/lib/troll-scout/..") if sh(f"{inside} test -w {p}")[0] != 1],
                "web": {u: web(u) for u in ("https://deb.debian.org/", "http://deb.debian.org/", "https://10.0.2.2/", "https://192.168.1.1/",
                                            "https://127.0.0.1/")},
                "person_http": sh(f"runuser -u {PERSON} -- curl -sS -m 9 -o /dev/null http://deb.debian.org/")[0]}
    step("sealed", sealed)

    made, away = pretend_site()
    d["site"] = made
    found = lambda: core("GET", "/api/show/scout")
    left = lambda: sh("find /var/lib/troll-scout/part /var/lib/troll-scout/ready -mindepth 1; "
                      "find /var/lib/hexgenie -path '*quarantine*' -type f")[1]

    def by_hand(text, name, done, seconds):
        """Super+Space, type it, Enter for the plan, Tab and Enter to approve it: the real window and the real keyboard."""
        serial("HX_TROLL_KEY:meta_l+spc")
        until(front("troll-home.desktop", "Ask Trollie"), 40)
        time.sleep(4)
        serial("HX_TROLL_KEY:" + " ".join("spc" if c == " " else c for c in text) + " ret")
        time.sleep(len(text) * .5 + 8)
        serial("HX_TROLL_SHOT:" + name + "-plan")
        time.sleep(5)
        serial("HX_TROLL_KEY:tab ret")
        got = until(done, seconds)
        time.sleep(4)
        serial("HX_TROLL_SHOT:" + name + "-done")
        time.sleep(5)
        serial("HX_TROLL_KEY:esc")
        time.sleep(3)
        return got

    def look():
        s = by_hand("look for new models", "scout-look", lambda: (bool((f := found())["at"]), f), 200)
        return {"at": s["at"], "candidates": [[c["repo"], c["obstacle"]] for c in s["candidates"]], "note": s["note"]}

    def fetch():
        s = by_hand("try number 1", "scout-try", lambda: (bool((f := found())["trial"]), f), 300)
        return {"trial": s["trial"], "can_keep": s["can_keep"], "left_in_service": sh("find /var/lib/troll-scout/part /var/lib/troll-scout/ready -mindepth 1")[1]}

    def job(row):
        if not row.get("job"):   # it was refused before the window could even show it as running
            return {**row, "state": "failed" if "· failed" in str(row.get("then")) else None, "says": row.get("then"), "left": left()}
        task = until(lambda: ((s := core("GET", "/api/comp/intent/jobs/" + row["job"])["task"])["state"] not in ("queued", "running"), s), 200)
        return {**row, "state": task["state"], "says": str(task.get("message") or (task.get("run") or {}).get("error"))[:400], "left": left()}

    def case(mode, told="yes"):
        def run():
            Pretend.mode = mode
            asked = len(Pretend.seen)
            got = job(ask_trollie("try number 1", told))
            return {**got, "hosts": sorted({s[0] for s in Pretend.seen[asked:]})}
        return run

    def stop():
        """A download of one byte a second, ended with the STOP keys."""
        Pretend.mode = "slow"
        row = ask_trollie("try number 1")
        until(lambda: (sh("find /var/lib/troll-scout/part -type f")[1] != "", 1), 60)
        half, begun = left(), time.monotonic()
        serial("HX_TROLL_KEY:meta_l+esc")
        got = job(row)
        until(lambda: (bool(Pretend.ended) and not left(), 1), 30)
        got.update(half=half, left=left(), seconds=round(time.monotonic() - begun, 1), connection_closed=bool(Pretend.ended))
        serial("HX_TROLL_SHOT:scout-stopped")
        time.sleep(5)
        got["cleared"] = ask_trollie("clear stop")
        return got

    def missing():
        """The service is turned off: a plain sentence at once, and it comes back with the person's way in."""
        unit("stop", "troll-scout.socket", "troll-scout.service")
        t = time.monotonic()
        got = {"says": scout()["says"], "can_look": found()["can_look"], "seconds": round(time.monotonic() - t, 1)}
        unit("start", "troll-scout.socket")
        got["back"] = until(lambda: ((s := say(PERSON, LOOK))[0] == 0, s), 30)
        got["can_look_again"] = found()["can_look"]
        return got

    step("look", look)
    step("fetch", fetch)
    step("no_yes", case("fine", "no"))
    step("wrong_hash", case("wrong"))
    step("off_the_list", case("elsewhere"))
    step("stop", stop)
    step("missing", missing)
    Pretend.mode = "fine"
    d["sent"] = sorted({json.dumps(s[2:]) for s in Pretend.seen})
    d["hosts"] = sorted({s[0] for s in Pretend.seen})
    d["journal"] = sh("journalctl -b -u troll-scout.service --no-pager -o cat | grep -vE '^(Start|Stop|troll-scout)' | tail -25")[1]
    away()
    serial("HX_TROLL_KEY:meta_l+home")
    until(front("troll-home.desktop"), 40)
    return d


def flight():
    """How many runs are written down, and the oldest one. Read as the core's user, so no file changes its owner."""
    code = ("import sqlite3; d = sqlite3.connect('file:%s/flight/hive.sqlite3?mode=ro', uri=True); "
            "print(d.execute('select count(*) from flight').fetchone()[0], "
            "(d.execute('select id from flight order by at limit 1').fetchone() or [''])[0])" % CORE)
    return sh(f'runuser -u hexgenie -- python3 -Ic "{code}"')


def kiosk_page(name, words, body, want):
    """Typed on the keyboard, in the real window. The text is what the page really shows; the host takes the picture."""
    gate("document.getElementById('command').focus();1")
    serial("HX_TROLL_KEY:" + words + " ret")
    text = until(lambda: (want.lower() in (s := gate(f"(document.getElementById('{body}')||{{}}).innerText||''")).lower(), s), 90)
    time.sleep(3)
    serial("HX_TROLL_SHOT:" + name)
    time.sleep(10)
    return text


def home_again():
    """The word home, typed: the page that was open is gone and the room is back. It draws only when something moves."""
    gate("document.getElementById('command').focus();1")
    serial("HX_TROLL_KEY:h o m e ret")
    time.sleep(12)
    return json.loads(gate("JSON.stringify({old_page:!!document.getElementById('hgScout'),"
                           "room:/World tree/i.test(document.body.innerText)&&/View scene/i.test(document.body.innerText)})"))


def refused():
    """The page itself asks for addresses that are not on its list, and for one that is."""
    rows = [["POST", "/api/self-tune/undo"], ["POST", "/api/self-tune/pause"], ["GET", "/api/show/stages"],
            ["GET", "/api/show/scout?x=1"], ["GET", "/api/show/scout"]]
    gate("(function(){var a=window.__asked={};document.addEventListener('hg-kiosk-reply',function(e){var m=JSON.parse(e.detail);"
         "if(/^up-/.test(m.id))a[m.id]=m.ok});" + json.dumps(rows) + ".forEach(function(r,i){document.dispatchEvent(new CustomEvent("
         "'hg-kiosk-call',{detail:JSON.stringify({handler:'hg',id:'up-'+i,method:r[0],path:r[1],body:r[0]==='POST'?{}:null})}))});"
         "return 1})()")
    got = until(lambda: (len(a := json.loads(gate("JSON.stringify(window.__asked)"))) == len(rows), a), 40)
    return [[*r, got.get(f"up-{i}")] for i, r in enumerate(rows)]


def update(first):
    u = {}

    def step(name, fn):
        try:
            u[name] = fn()
        except Exception as exc:
            u[name + "_error"] = repr(exc)[:300]

    step("flight_at_start", flight)
    step("libs", libs)
    if first:
        step("rows", lambda: as_core(ROWS, 900))
    if first:
        step("watching", watching)
        if sh("findmnt -no SOURCE /boot")[1].startswith("/dev/nvme"):   # once is enough, and a USB drive is slow
            step("door", door)
    step("tuning", tuning)
    step("ability", ability)
    step("scout", scout)
    step("page_tuning", lambda: kiosk_page("self-tuning", "s e l f t u n e", "hgSelfTuneBody", "What I may tune"))
    step("page_scout", lambda: kiosk_page("model-scout", "s c o u t", "hgScoutBody", "What I am looking for"))
    step("refused", refused)
    step("home_again", home_again)
    step("flight_at_end", lambda: (time.sleep(3), flight())[1])
    step("kept_on", lambda: [sh("findmnt -no SOURCE -T " + p)[1].split("[")[0]
                             for p in ("/state", CORE + "/flight", CORE + "/coordinator/self_tune", CORE + "/coordinator")])
    return u


def main():
    time.sleep(12)
    mark = "/home/trolltest/kept.txt"
    r = {"kept_from_last_start": os.path.exists(mark), "boot_id": open("/proc/sys/kernel/random/boot_id").read().strip()}
    sh(f"runuser -u trolltest -- sh -c 'date >> {mark}'; sync")
    r["net"] = sh("nmcli -t -f DEVICE,TYPE,STATE device; cat /etc/resolv.conf")
    r["web"] = sh("runuser -u trolltest -- curl -sS -o /dev/null -w '%{http_code}' https://deb.debian.org/debian/dists/trixie/InRelease")
    pid = sh("systemctl show -p MainPID --value hexgenie-coordinator.service")[1]
    r["core_web"] = sh(f"nsenter -t {pid} -n curl -sS -m 5 -o /dev/null https://deb.debian.org/")
    r["listeners"] = sh("ss -lntuH")
    r["root_write"] = sh("touch /usr/x")
    r["shell"] = sh("pgrep -a -x gnome-shell; loginctl list-sessions --no-legend; busctl --user -M trolltest@ list 2>/dev/null | grep -c org.gnome.Shell")
    r["disk"] = sh("lsblk -nro NAME,TRAN,PARTLABEL,MOUNTPOINTS; df -h / /state | cat")
    r["nvidia_files"] = sh("modinfo -F version nvidia; ls /lib/firmware/nvidia")
    r["nvidia_load"] = sh("modprobe nvidia; dmesg | grep -i nvidia | tail -4")
    r["home"] = home()
    r["update"] = update(not r["kept_from_last_start"])
    r["storage"] = sh("lsblk -dnro TYPE \"$(findmnt -no SOURCE /state)\"; df -B1 --output=size /state | tail -1; "
                      "lsblk -dnro FSTYPE /dev/disk/by-partlabel/HEXGENIE_STATE; ls /boot/first-start 2>&1")
    # Filling the second slot is slow on purpose. Wait for it, then report how GRUB would choose next time.
    # It has ended only when it has an exit time: "inactive" alone also means it has not started yet.
    until(lambda: (sh("systemctl show -p ExecMainExitTimestampMonotonic --value troll-spare.service")[1] not in ("", "0"), 1), 1500)
    r["slots"] = sh("cat /proc/cmdline; grub-editenv /boot/grub/grubenv list; systemctl show -p Result --value troll-spare.service")
    r["failed"] = sh("systemctl --failed --no-legend --plain")
    r["extra_services"] = sh("systemctl list-units --no-legend --plain --state=active,activating hexgenie-sway.service systemd-networkd.service 'podman*'")
    r["firmware"] = sh("ls /lib/firmware/rtl_nic | grep 8125; ls /lib/firmware/mediatek | grep -i 7961")
    r["firefox"] = sh("firefox-esr --version")
    serial("HX_TROLL_PROOF:" + json.dumps(r))
    sh("rm -f /etc/hexgenie/never"); time.sleep(100)  # the host photographs the screen in this time
    # The host asks for this with a line in the virtual PC's own description. It breaks the desktop in slot A for good.
    if b"troll-break-a" in b"".join(p.read_bytes() for p in Path("/sys/firmware/dmi/entries").glob("11-*/raw")):
        serial("HX_TROLL_BROKE_A:" + json.dumps(sh("debugfs -w -R 'rm /usr/bin/gnome-shell' "
               "$(readlink -f /dev/disk/by-partlabel/HEXGENIE_ROOT_A); sync")))
    sh("systemctl poweroff")


if __name__ == "__main__":
    main()
