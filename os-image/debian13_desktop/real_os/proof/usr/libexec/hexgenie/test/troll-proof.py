#!/usr/bin/python3 -IB
"""Virtual-machine test only. Never in a real image. Reports facts on the serial line; build.py decides."""
import base64, http.client, http.server, json, os, pwd, re, signal, socket, ssl, subprocess, sys, threading, time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


def sh(c, t=60):
    try:
        p = subprocess.run(["/bin/sh", "-c", c], capture_output=True, text=True, timeout=t)
        return [p.returncode, (p.stdout + p.stderr).strip()[-700:]]
    except subprocess.TimeoutExpired:
        return ["timeout", ""]


def tried(argv, who=None, ns=(), t=60, most=700):
    """One attempt: did it really start, how did it end, what did it say. A missing tool, a namespace that cannot be
    entered or a time limit is then never mistaken for a refusal."""
    try:
        p = subprocess.run([*ns, *(["runuser", "-u", who, "--"] if who else []), "sh", "-c", 'echo HX_RAN; exec "$@"', "sh", *argv],
                           capture_output=True, text=True, timeout=t)
    except subprocess.TimeoutExpired:
        return {"ran": True, "code": "timeout", "says": ""}
    return {"ran": p.stdout.startswith("HX_RAN\n"), "code": p.returncode, "says": (p.stdout.removeprefix("HX_RAN\n") + p.stderr).strip()[-most:]}


PATHS = """
import errno, json, os, sys
def one(p):
    try:
        if sys.argv[1] == "write":
            f = p + "/.hx-probe"; os.close(os.open(f, os.O_CREAT | os.O_WRONLY | os.O_EXCL)); os.unlink(f)
        elif os.path.isdir(p): os.listdir(p)
        else: open(p, "rb").read(1)
        return "ok"
    except OSError as e: return errno.errorcode[e.errno]
print(json.dumps({p: one(p) for p in sys.argv[2:]}))
"""
KNOCK = """
import errno, json, socket, sys
def one(a):
    host, port = a.rsplit(":", 1)
    try: socket.create_connection((host, int(port)), 9).close(); return "ok"
    except TimeoutError: return "timeout"
    except socket.gaierror: return "no such name"
    except OSError as e: return errno.errorcode[e.errno]
print(json.dumps({a: one(a) for a in sys.argv[1:]}))
"""


def each(code, *args, before=(), **how):
    """What happened at each path or address: "ok" or the system's own name for the error."""
    p = tried([*before, "python3", "-Ic", code, *args], **how)
    return json.loads(p["says"].splitlines()[-1]) if p["ran"] and p["code"] == 0 else {"error": p}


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


def kiosk(**ask):
    """The kiosk's own test socket (it exists only with the test folder)."""
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(40)
        s.connect(HOME + "/kiosk-gate.sock")
        s.sendall(json.dumps(ask).encode())
        return json.loads(s.makefile("rb").readline())


def gate(source):
    """Ask the page."""
    return kiosk(op="eval", source=source)["value"]


def page_of_trollie():
    """The page that Trollie's own window shows now, or None when it is closed. The camera shares its page with the desk."""
    row = kiosk(op="ping")["intent"]
    return row and ("camera" if row["page"] == "desk" and row["camera"] else row["page"])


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


def watchers(rows, name):
    """(how many cameras with this name there are, the process of each program that takes its picture), from pw-dump."""
    info = {r["id"]: r.get("info") or {} for r in rows}
    props = lambda i: info.get(i, {}).get("props") or {}
    cameras = {i for i in info if props(i).get("node.name") == name}
    ends = [i["input-node-id"] for r in rows if r.get("type", "").endswith(":Link") and (i := info[r["id"]]).get("output-node-id") in cameras]
    return len(cameras), [props(props(n).get("client.id")).get("application.process.id") for n in ends]


def inside(pid, group):
    """The process belongs to this service, or to something the service started."""
    try:
        return (Path(f"/proc/{int(pid)}/cgroup").read_text().strip().rpartition(":")[2] + "/").startswith(group + "/")
    except (OSError, TypeError, ValueError):
        return False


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
    inside = ["nsenter", "-t", str(top), "-m", "-n", "--"]
    person_ = ["setpriv", "--reuid", str(UID), "--regid", str(UID), "--clear-groups"]
    return {"procs": procs, "web": tried(["curl", "-sS", "-m", "9", "-o", "/dev/null", "https://deb.debian.org/"], ns=inside),
            # Hidden means a placeholder nobody can use sits on it: connecting fails, and it works outside.
            "bus_inside": tried(["test", "-w", RUN + "/bus"], ns=[*inside, *person_]), "bus_outside": tried(["test", "-w", RUN + "/bus"], ns=person_)}


def token():
    """Exit codes and the ACL only. The token itself never reaches the log."""
    f = "/run/hexgenie/coordinator.json"
    return {**{who: ways_in(name) for who, name in (("person", PERSON), ("other", OTHER))},
            "named": re.findall(r"(?m)^user:\d+:.*$", sh(f"getfacl -cpn {f}")[1])}


OTHER = "trollother"   # a second account of this PC, made by this test after the first one became the owner


def ways_in(name):
    """The owner's things, as one account: the core's token and socket, and the download service's socket and files."""
    code = ("import socket,sys; s=socket.socket(socket.AF_UNIX); s.settimeout(9); s.connect(sys.argv[1]); print('connected')")
    return {"token": tried(["dd", "if=/run/hexgenie/coordinator.json", "of=/dev/null", "status=none"], name),
            **{k: tried(["python3", "-Ic", code, p], name) for k, p in (("core", "/run/hexgenie/coordinator.sock"), ("scout", DOOR))}}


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

    def menu(ask="windows_ask"):
        """By keyboard only: Super+Space, Alt+A for Apps, type a name, Enter."""
        person("pkill", "-u", str(UID), "-f", "gnome-control-center")
        until(lambda: (all(w["app-id"] != settings for w in windows()), 1), 20)
        serial("HX_TROLL_KEY:meta_l+spc")
        h[ask] = until(front(trollie, "Ask Trollie"), 40)
        time.sleep(3)
        serial("HX_TROLL_KEY:alt+a")
        time.sleep(12)
        serial("HX_TROLL_KEY:s e t t i n g s ret")
        return until(front(settings), 60)

    def ask_from_app():
        # Exercise the real picker a second time. The direct socket leaves Home unminimized.
        h["windows_menu_again"] = menu("windows_ask_again")
        serial("HX_TROLL_KEY:meta_l+spc")
        h["windows_ask_from_app"] = until(front(trollie, "Ask Trollie"), 40)
        serial("HX_TROLL_KEY:esc")
        return until(full, 60)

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
    step("windows_after_ask", ask_from_app)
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
    if 656 <= n <= 660:
        continue  # requires the live service confinement, tested separately below
    k = f"HIVE-{n}"
    try:
        if k not in OPERATIONS or unavailable(get_tool(k)):
            bad[k] = "needs a model"; continue
        with tempfile.TemporaryDirectory() as d:
            execute(get_tool(k), get_tool(k).example(Path(d)), Path(d))
    except Exception as e:
        bad[k] = repr(e)[:160]
print(json.dumps(bad))
"""


SPEECH = """
import json, sys, tempfile
from pathlib import Path
from scaffold import hive_root
sys.path.insert(0, str(hive_root.HIVE_SRC))
from scaffold.coordinator import operation_intent
from scaffold.voice import local_speech as voice
report = {"pack": voice.readiness()}
# each step of that answer by itself, so a no names the step
seen = {}
def ask(name, work):
    try:
        seen[name] = work()
    except Exception as exc:
        seen[name] = repr(exc)[:200]
ask("files", lambda: bool(voice._inventory()))
ask("package", lambda: voice._package_identity())
ask("asr", lambda: any(row.split()[1:2] == [b"asr"] for row in voice._run(["/usr/bin/ffmpeg", "-hide_banner", "-filters"]).splitlines()))
ask("whole", lambda: voice._linux_installed())
report["steps"] = seen
for key in ("HIVE-334", "HIVE-408"):
    try:
        job = operation_intent.resolve_request("Run an example of " + key, {})["params"]
        with tempfile.TemporaryDirectory() as tmp:
            if job.get("key") == key and job.get("example") is True:
                result = operation_intent.run(job, Path(tmp), lambda: False)
                report[key] = result.is_file() and result.stat().st_size > 0
    except Exception as exc:
        report[key] = str(exc)[:160]
print(json.dumps(report))
"""


HEARS = {"Zira-2.wav": "create a game with a violet rose with eight petals",
         "Zira-20.wav": "show an example of tool number one hundred and twenty nine", "Zira-25.wav": None}


def hears():
    """The running AI core turns made-up recordings into text. The last one is a near miss that it must refuse."""
    said = {"ready": core("GET", "/api/health")["speech_input"]}
    for name, text in HEARS.items():
        data = base64.b64encode((Path(__file__).resolve().parent / name).read_bytes()).decode()
        try:
            got = core("POST", "/api/voice/utterance", {"mode": "draft", "guide": "creator", "generation": said["ready"]["generation"],
                                                       "audio_b64": data, "sample_rate": 16000})
            said[name] = got.get("text")
        except Exception as exc:
            said[name] = f"refused: {exc}"[:200]
        said[name + "_right"] = said[name] == text if text else "guided request" in said[name]
    return said


def libs():
    code = ("import importlib, json; print(json.dumps({n: [str(getattr(m, '__version__', '')), m.__file__] for n in %r "
            "for m in [importlib.import_module(n)]}))" % (LIBS,))
    return as_core(code, 300)


def replay_examples():
    """Run only the fixed sample jobs through the fully confined coordinator on this proof disk."""
    bad = as_core(ROWS, 900)
    for number in range(656, 661):
        key = f"HIVE-{number}"
        try:
            plan = core("POST", "/api/comp/intent/plan", {"text": "Run an example of " + key})
            if plan.get("status") != "planned" or not plan.get("why_line", "").startswith("Isolated example · " + key + " ·"):
                bad[key] = "Wrong sample plan"
                continue
            job = core("POST", "/api/comp/intent/confirm", {
                "proposal_id": plan["t2_proposal"]["id"], "plan_sha256": plan["plan_sha256"],
                "input_modality": "keyboard"})["task_id"]
            task = until(lambda: ((s := core("GET", f"/api/comp/intent/jobs/{job}")["task"])["state"]
                                  not in ("queued", "running"), s), 200)
            if task["state"] != "done":
                bad[key] = str(task.get("message", "Replay failed"))[:160]
        except Exception as exc:
            bad[key] = repr(exc)[:160]
    return bad


def ask_code(text, expected, files=None):
    body = {"text": text}
    if files:
        body["input_files"] = [{"name": name, "b64": base64.b64encode(data).decode()} for name, data in files.items()]
    plan = core("POST", "/api/comp/intent/" + ("compose" if files else "plan"), body)
    if (plan.get("status") != "planned" or plan.get("requires_approval") is not True
            or not plan.get("why_line", "").startswith(expected)):
        raise RuntimeError("Wrong code plan")
    job = core("POST", "/api/comp/intent/confirm", {
        "proposal_id": plan["t2_proposal"]["id"], "plan_sha256": plan["plan_sha256"],
        "input_modality": "keyboard"})["task_id"]
    path = f"/api/comp/intent/jobs/{job}"
    task = until(lambda: ((row := core("GET", path)["task"])["state"] not in ("queued", "running"), row), 300)
    if task["state"] != "done" or task["summary"]["engine"] != "code_memory":
        raise RuntimeError("Code query failed")
    return core("GET", path + "/output")


def code_memory(first):
    """Disposable test profile. Read the first boot's map again after reboot."""
    if first:
        report = ask_code("Hey Trollie, map this codebase real quick", "Show the code map", {
            "pay.py": b"def charge():\n    return 2\n\ndef checkout():\n    return charge()\n",
            "main.py": b"from pay import checkout\n\ndef buy():\n    return checkout()\n"})
        if "checkout → charge" not in report:
            return False
    result = ask_code("What breaks if I change charge?", "Trace direct and indirect callers")
    return "Called by   checkout" in result and "2 hops   buy" in result


def technology():
    """The Technology Scout: what is on this PC, a word in a project, and the same project against the whole list. Nothing goes online."""
    project = {"app.py": b"import sqlite3\nimport networkx as nx\nprint(nx.find_cycle(g))\n", "notes.py": b"# plain\n"}
    short = lambda t: {"rows": len(set(re.findall(r"(?m)^\| (HIVE-\d+) ", t))), "says": t[:1500]}
    return {"installed": short(ask_code("Audit the tools on Troll OS", "Technology Scout: compare 100")),
            "word": short(ask_code("Scout this project for SQLite", "Technology Scout: search for", project)),
            "project": short(ask_code("Run a technology audit", "Technology Scout: check 100", project))}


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
# Address numbers set aside for examples: 1 is this PC, 2 is the pretend site in a network of its own, as if it were outside.
DOOR, HERE, SITE, REPO = "/run/troll-scout/door.sock", "203.0.113.1", "203.0.113.2", "maker/tiny-punctuation"
SECRET = "trollproof42"   # builder.sh gives the test account this password
LOOK = "Look for new models on huggingface.co. Only words from the ability list are sent. No model is downloaded."
TEST = Path("/run/troll-test")

# As the person, with the same modules Trollie's window uses. argv: the request, and yes (tell the download service and
# start), no (start only) or hold (tell only).
ASK = """
import importlib.util, json, sys
sys.path.insert(0, "/usr/libexec/hexgenie")
from kiosk_intent import NativeIntent
s = importlib.util.spec_from_file_location("troll_home", "/usr/libexec/hexgenie/troll-home.py")
m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
class Told: message = "told"
if sys.argv[2] != "no":
    NativeIntent.confirm = m.tell_scout(NativeIntent.confirm if sys.argv[2] == "yes" else lambda *_: Told)
n = NativeIntent(); n.status()
plan = n.review_stop() if sys.argv[1] == "clear stop" else n.plan(sys.argv[1])
row = {"asked": plan.message}
if plan.review is not None:
    row["then"] = n.confirm(plan.review, "keyboard").message
    row["job"] = n._pending and n._pending[0]
print(json.dumps(row))
"""


def dialog():
    """Every word in GNOME's own window that is in front of everything, such as the one that asks for a password."""
    return person("gdbus", "call", "--session", "--dest", "org.gnome.Shell", "--object-path", "/org/gnome/Shell", "--method",
                  "org.gnome.Shell.Eval", "(function t(a) { return (a.visible ? (a.text || '') + ' ' + a.get_children().map(t).join(' ') : ''); })"
                  "(Main.layoutManager.modalDialogGroup)")


def password(how="type", shot=None, asks="wants to download"):
    """Read the password window, then type the password or press Esc, on the real keyboard. how: "none" leaves it to somebody else."""
    words = until(lambda: (asks in (w := dialog()), w), 60)
    time.sleep(2)
    if shot:
        serial("HX_TROLL_SHOT:" + shot)
        time.sleep(5)
    if how != "none":
        serial("HX_TROLL_KEY:" + (" ".join(SECRET) + " ret" if how == "type" else "esc"))
    until(lambda: (asks not in dialog(), 1), 40)
    return re.sub(r"\s+", " ", words)[:500]


def ask_trollie(text, told="yes", how="type"):
    """A program in the person's own session, as Trollie's window is one."""
    p = subprocess.Popen([*AS, "systemd-run", "--user", "--pipe", "--wait", "--collect", "-q", "python3", "-Bc", ASK, text, told],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    asks = "Clear STOP, so that Trollie" if text == "clear stop" else "wants to download" if told != "no" and text.startswith("try") else None
    seen = password(how, asks=asks) if asks else None
    out, err = p.communicate(timeout=240)
    return {**(json.loads(out) if p.returncode == 0 else {"error": err[-400:]}), "window": seen}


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


def outside(make):
    """Run make() in the pretend outside network. A socket made there stays there."""
    got = []

    def run():
        fd = os.open("/run/netns/site", os.O_RDONLY)
        os.setns(fd, os.CLONE_NEWNET); os.close(fd)
        got.append(make())
    t = threading.Thread(target=run); t.start(); t.join()
    return got[0]


def pretend_site():
    TEST.mkdir(exist_ok=True)
    made = sh(f"openssl req -x509 -newkey rsa:2048 -nodes -days 3 -keyout {TEST}/key.pem -out {TEST}/site.pem -subj '/CN=Troll OS test' "
              "-addext 'subjectAltName=DNS:huggingface.co,DNS:us.aws.cdn.hf.co,DNS:evil.example' "
              f"-addext 'keyUsage=critical,digitalSignature,keyCertSign' && chmod 644 {TEST}/site.pem")
    hosts = Path("/etc/hosts").read_text()
    Path("/etc/hosts").write_text(hosts + f"\n{SITE} huggingface.co us.aws.cdn.hf.co evil.example\n")
    tls = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    tls.load_cert_chain(TEST / "site.pem", TEST / "key.pem")
    server = outside(lambda: http.server.ThreadingHTTPServer((SITE, 443), Pretend))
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
        sh(f"rm -rf /var/lib/troll-scout/door/replies {TEST}"); unit("daemon-reload")
    return made, away


def front_session():
    """(id, who, locked) of the session at the screen."""
    sid = sh("loginctl show-seat seat0 -P ActiveSession")[1]
    return sid, sh(f"loginctl show-session {sid} -P Name")[1], sh(f"loginctl show-session {sid} -P LockedHint")[1]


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
    say = lambda who, text: tried(["python3", "-Ic", "import json,socket,sys; s=socket.socket(socket.AF_UNIX); s.settimeout(20); "
                                   "s.connect(sys.argv[1]); s.sendall(json.dumps(dict(yes=sys.argv[2])).encode()+b'\\n'); print(s.recv(99).decode())",
                                   DOOR, text], who)
    step("owner", lambda: {"is": json.loads(Path("/var/lib/troll-os/owner.json").read_text()), "setup_open": os.path.exists("/var/lib/troll-os/setup-open")})
    step("search_without_yes", lambda: as_core(real, 120))
    step("other_person", lambda: say(OTHER, LOOK))
    step("core_says_yes", lambda: say("hexgenie", LOOK))
    step("still_no_yes", lambda: as_core(real, 120))
    step("person_says_yes", lambda: say(PERSON, LOOK))
    step("real_search", lambda: as_core(real, 120))

    def sealed():
        """Each try is made twice: as the service, and as somebody it must work for."""
        pid = unit("show", "-P", "MainPID", "troll-scout.service")[1]
        inside = ["nsenter", "-t", pid, "-m", "--", "setpriv", "--reuid", "hxscout", "--regid", "hxhandoff", "--clear-groups"]
        reads = ("/home/trolltest", "/state/home/trolltest", "/state/hexgenie", "/run/hexgenie/coordinator.json", "/var/lib/hexgenie", RUN)
        writes = ("/etc", "/home", "/var/lib")
        bus = ["busctl", "--system", "--timeout=9", "call", "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "ListUsers"]
        return {"as": sh(f"stat -c %U:%G /proc/{pid}")[1], "caps": sh(f"grep CapEff /proc/{pid}/status")[1].split()[-1],
                "reads": each(PATHS, "read", *reads, ns=inside), "reads_control": each(PATHS, "read", *reads),
                "writes": each(PATHS, "write", *writes, ns=inside), "writes_control": each(PATHS, "write", *writes),
                "bus": tried(bus, "hxscout"), "bus_control": tried(bus, PERSON)}

    def firewall():
        """A plain listener answers on every address of this PC, so a try that is let through really gets somewhere."""
        with socket.create_server(("0.0.0.0", 443)):
            to = ("deb.debian.org:443", "deb.debian.org:80", "1.1.1.1:53", "10.0.2.2:22", "127.0.0.1:443", HERE + ":443", "10.0.2.15:443")
            return {"service": each(KNOCK, *to, who="hxscout", t=90), "person": each(KNOCK, *to, who=PERSON, t=90),
                    "resolvers": sh("nft list set inet troll_firewall dns4")[1], "resolv_conf": Path("/etc/resolv.conf").read_text()[-300:]}

    def handoff():
        """A finished file as the service leaves it: the core reads it, no other account does, not even the owner."""
        there = "/var/lib/troll-scout/ready/hx-probe"
        made = sh(f"runuser -u hxscout -g hxhandoff -- sh -c 'umask 027; mkdir {there} && echo x > {there}/model.onnx'")
        got = {who: each(PATHS, "read", there + "/model.onnx", who=who) for who in ("hexgenie", OTHER, PERSON)}
        got.update(made=made[0], modes=sh("stat -c '%a %U:%G' /var/lib/troll-scout /var/lib/troll-scout/ready")[1].split("\n"))
        sh("rm -r " + there)
        return got

    def core_sealed():
        """A note the person left open for everyone, by both of its paths. File rights alone would let the core read it."""
        sh("chmod 755 /home/trolltest; echo note > /home/trolltest/open-note.txt; chmod 644 /home/trolltest/open-note.txt")
        notes = ("/home/trolltest/open-note.txt", "/state/home/trolltest/open-note.txt")
        pid = sh("systemctl show -P MainPID hexgenie-coordinator.service")[1]
        got = {"rights_alone": each(PATHS, "read", *notes, who="hexgenie"),
               "apparmor": each(PATHS, "read", *notes, "/usr/lib/hexgenie", who="hexgenie", before=["aa-exec", "-p", "hexgenie-coordinator", "--"]),
               "service": each(PATHS, "read", *notes, "/usr/lib/hexgenie", ns=["nsenter", "-t", pid, "-m", "--", "setpriv", "--reuid", "hexgenie",
                                                                               "--regid", "hexgenie", "--clear-groups"])}
        sh("rm /home/trolltest/open-note.txt")
        return got

    def second_person():
        """The other account logs in (on tty7: logind keeps tty6 for its own text login) and comes to the front. The owner's unused yes and every way in must be gone."""
        mine, before = front_session(), say(PERSON, LOOK)
        login = subprocess.Popen(["systemd-run", "-q", "--unit=troll-second", "--uid=" + OTHER, "-p", "PAMName=login", "-p", "TTYPath=/dev/tty7",
                                  "-p", "StandardInput=tty", "-E", "XDG_SEAT=seat0", "-E", "XDG_VTNR=7", "-E", "XDG_SESSION_TYPE=wayland",
                                  "-E", "XDG_SESSION_CLASS=user", "sleep", "900"])
        login.wait(60)
        # systemd also counts the account's own manager as a session. Only this login, a user's on tty7, can come to the front.
        def at_seat():
            code, ids = sh(f"loginctl show-user {OTHER} -P Sessions")
            says = lambda s: (lambda code, text: code == 0 and set(text.split()))(*sh(f"loginctl show-session {s} -p Seat -p Class -p VTNr"))
            return [s for s in ids.split() if says(s) == {"Seat=seat0", "Class=user", "VTNr=7"}] if code == 0 else []
        theirs = until(lambda: (len(s := at_seat()) == 1, s), 30)
        got = {"yes_before": before, "sessions": sh("loginctl list-sessions --no-legend")[1], "theirs": theirs, "activate": sh("loginctl activate " + theirs[0]) if len(theirs) == 1 else "no single session on tty7", "login": sh("systemctl status --no-pager -n 6 troll-second")[1], "front": until(lambda: ((f := front_session())[1] == OTHER, f), 30)}
        time.sleep(6)
        got.update(ways=ways_in(OTHER), yes=say(OTHER, LOOK), token_is_open_for=re.findall(r"(?m)^user:\d+:.*$", sh("getfacl -cpn /run/hexgenie/coordinator.json")[1]),
                   owner_from_behind=say(PERSON, LOOK))
        sh("loginctl activate " + mine[0])
        got["back"] = until(lambda: ((f := front_session())[1] == PERSON, f), 30)
        unit("stop", "troll-second")
        until(lambda: (tried(["test", "-r", "/run/hexgenie/coordinator.json"], PERSON)["code"] == 0, 1), 40)
        got["old_yes"] = as_core(real, 120)
        return got

    sh(f"ip netns add site && ip link add hx0 type veth peer name hx1 netns site && ip addr add {HERE}/30 dev hx0 && ip link set hx0 up && "
       f"ip -n site addr add {SITE}/30 dev hx1 && ip -n site link set hx1 up && ip -n site link set lo up")
    step("sealed", sealed)
    step("firewall", firewall)
    step("handoff", handoff)
    step("core_sealed", core_sealed)
    step("second_person", second_person)

    made, away = pretend_site()
    d["site"] = made
    found = lambda: core("GET", "/api/show/scout")
    left = lambda: sh("find /var/lib/troll-scout -path '*/part/*' -o -path '*/ready/*'; "   # after STOP these folders are gone as well
                      "find /var/lib/hexgenie -path '*quarantine*' -type f")[1]

    def by_hand(text, name, done, seconds, between=lambda: None):
        """Super+Space, type it, Enter for the plan, Tab and Enter to approve it: the real window and the real keyboard."""
        serial("HX_TROLL_KEY:meta_l+spc")
        until(front("troll-home.desktop", "Ask Trollie"), 40)
        time.sleep(4)
        serial("HX_TROLL_KEY:" + " ".join("spc" if c == " " else c for c in text) + " ret")
        time.sleep(len(text) * .5 + 8)
        serial("HX_TROLL_SHOT:" + name + "-plan")
        time.sleep(5)
        serial("HX_TROLL_KEY:tab ret")
        d[name + "_window"] = between()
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
        s = by_hand("try number 1", "scout-try", lambda: (bool((f := found())["trial"]), f), 300,
                    lambda: password(shot="scout-password"))
        return {"trial": s["trial"], "can_keep": s["can_keep"], "left_in_service": sh("find /var/lib/troll-scout/part /var/lib/troll-scout/ready -mindepth 1")[1]}

    def job(row):
        if not row.get("job"):   # it was refused before the window could even show it as running
            return {**row, "state": "failed" if "· failed" in str(row.get("then")) else None, "says": row.get("then"), "left": left()}
        task = until(lambda: ((s := core("GET", "/api/comp/intent/jobs/" + row["job"])["task"])["state"] not in ("queued", "running"), s), 200)
        return {**row, "state": task["state"], "says": str(task.get("message") or (task.get("run") or {}).get("error"))[:400], "left": left()}

    def case(mode, told="yes", how="type", first=dict):
        def run():
            Pretend.mode = mode
            before = first()
            asked = len(Pretend.seen)
            got = job(ask_trollie("try number 1", told, how))
            return {**before, **got, "hosts": sorted({s[0] for s in Pretend.seen[asked:]})}
        return run

    def held():
        """The owner's yes with the password, not used yet."""
        return {"held": ask_trollie("try number 1", "hold")}

    def held_and_locked():
        got = held()
        sid = front_session()[0]
        sh("loginctl lock-session " + sid)
        got["locked"] = until(lambda: ((f := front_session())[2] == "yes", f), 40)
        got["yes_while_locked"] = say(PERSON, LOOK)
        serial("HX_TROLL_SHOT:locked")
        time.sleep(5)
        sh("loginctl unlock-session " + sid)
        got["unlocked"] = until(lambda: ((f := front_session())[2] == "no", f), 40)
        time.sleep(4)
        return got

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
        got["back"] = until(lambda: ((s := say(PERSON, LOOK))["code"] == 0, s), 30)
        got["can_look_again"] = found()["can_look"]
        return got

    step("look", look)
    step("fetch", fetch)
    step("technology_by_hand", lambda: by_hand("audit the tools on troll os", "technology", lambda: (False, None), 30))
    def pages():
        """A picture of each page behind Trollie's buttons. Alt+B goes back to the first one, Esc puts the window away."""
        for name, key in (("ask", None), ("apps", "alt+a"), ("models", "alt+m"), ("safety", "alt+s"), ("camera", "alt+c")):
            serial("HX_TROLL_KEY:meta_l+spc")
            until(front("troll-home.desktop", "Ask Trollie"), 40)
            time.sleep(3)
            if key:
                serial("HX_TROLL_KEY:" + key)
            time.sleep(12)
            serial("HX_TROLL_SHOT:trollie-" + name)
            time.sleep(6)
            if key:
                serial("HX_TROLL_KEY:alt+b")
                time.sleep(2)
            serial("HX_TROLL_KEY:esc")
            time.sleep(4)

    def camera():
        """The way a person turns the camera on and off again: Trollie's page and its button. The camera is made up, and its own program
        can crash when a page opens it a second time. Only when it did, it is started anew, at most three times. Every try is kept."""
        test, name, tries = str(Path(__file__).resolve().parent), "HX Proof Camera A", []
        group = show("troll-home.service", "ControlGroup")

        def seen():
            """[how many of it there are, who takes its picture: "trollie" for a program inside her own service]"""
            count, pids = watchers(json.loads(person("pw-dump") or "[]"), name)
            return [count, ["trollie" if group and inside(p, group) else str(p) for p in pids]]

        def page(*keys):
            serial("HX_TROLL_KEY:meta_l+spc")
            until(front("troll-home.desktop", "Ask Trollie"), 40)
            time.sleep(3)
            for press in ("alt+c", *keys, "ret"):
                serial("HX_TROLL_KEY:" + press)
                time.sleep(2)

        while True:
            person("systemd-run", "--user", "--collect", "--unit=hx-camera", "python3", "-B", test + "/troll-senses-proof.py", "--camera", name, test + "/palm.jpg")
            got = {"before": until(lambda: ((s := seen())[0] == 1, s), 60)}
            page("shift+tab", "shift+tab")
            got["used"] = until(lambda: (bool((s := seen())[1]), s), 90)
            time.sleep(20)
            got["still"], got["windows"] = seen(), windows()
            serial("HX_TROLL_SHOT:camera-on")     # after the look: taking a picture can hold up a PC without a graphics card
            time.sleep(12)
            died = got["still"][0] == 0 and person("systemctl", "--user", "is-active", "hx-camera").strip() != "active"
            if not died:
                page("shift+tab")
                got["after"] = until(lambda: (not (s := seen())[1], s), 30)
                time.sleep(4)
                serial("HX_TROLL_SHOT:camera-off")
                time.sleep(5)
            tries.append({k: got.get(k) for k in ("before", "used", "still", "after")})
            log = sh(f"journalctl -b --no-pager -o short _UID={UID} | grep -E 'hx-camera|pipewire[.]service' | cut -c1-180 | tail -8")[1]
            person("systemctl", "--user", "stop", "hx-camera")
            if not died or len(tries) == 3:
                break
            time.sleep(40)     # her page says that the camera is gone, and then that it is off
        return {**got, "tries": tries, "camera_log": log,
                "log": sh(f"journalctl -b --no-pager -o short _UID={UID} | grep -iE 'portal|camera|troll-home' | tail -15")[1][-2500:]}

    step("pages", pages)
    step("camera", camera)
    step("no_yes", case("fine", "no"))
    step("no_password", case("fine", "yes", "esc"))
    step("held_yes", case("fine", "no", first=held))
    step("locked", case("fine", "no", first=held_and_locked))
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
    if Path("/usr/share/hexgenie/local-tools.lock").is_file():
        step("speech", lambda: as_core(SPEECH, 180))
        step("hears", hears)
    if first:
        step("rows", replay_examples)
    if first:
        step("watching", watching)
        if sh("findmnt -no SOURCE /boot")[1].startswith("/dev/nvme"):   # once is enough, and a USB drive is slow
            step("door", door)
    step("tuning", tuning)
    step("ability", ability)
    step("code_memory", lambda: code_memory(first))
    if first:
        step("technology", technology)
    step("scout", scout)
    step("page_tuning", lambda: kiosk_page("self-tuning", "s e l f t u n e", "hgSelfTuneBody", "What I may tune"))
    step("page_scout", lambda: kiosk_page("model-scout", "s c o u t", "hgScoutBody", "What I am looking for"))
    step("refused", refused)
    step("home_again", home_again)
    step("flight_at_end", lambda: (time.sleep(3), flight())[1])
    step("kept_on", lambda: [sh("findmnt -no SOURCE -T " + p)[1].split("[")[0]
                             for p in ("/state", CORE + "/flight", CORE + "/coordinator/self_tune", CORE + "/coordinator")])
    step("printer_actions", lambda: sh("pkaction | grep -i -E 'cups|printer'; ls /usr/libexec/cups-pk-helper-mechanism /usr/lib/x86_64-linux-gnu/cups-pk-helper-mechanism")[1])
    if "speech" in u or "speech_error" in u:
        step("hears_later", hears)   # minutes after the first time
        if not first:
            sh("systemctl restart hexgenie-coordinator")
            step("hears_restarted", lambda: until(lambda: (False, "") if "speech_input" not in core("GET", "/api/health") else (True, hears()), 180))
    return u


def drives():
    """Which drive each part of the running system is on, by the drive's own serial number."""
    top = lambda source: sh(f"lsblk -snro TYPE,SERIAL {source} | grep ^disk")[1].split()[-1:]
    of = lambda place: top(sh(f"findmnt -no SOURCE {place} | cut -d[ -f1")[1])
    return {"root": of("/"), "boot": of("/boot"), "state": of("/state"), "home": of("/home"),
            "slot_a": top("$(readlink -f /run/troll-disk/HEXGENIE_ROOT_A)"), "slot_b": top("$(readlink -f /run/troll-disk/HEXGENIE_ROOT_B)"),
            "rauc": sh("rauc status --output-format=json")[1][-600:], "cmdline": Path("/proc/cmdline").read_text().strip(),
            "attached": sh("lsblk -dnro SERIAL,TRAN")[1].split("\n"), "copies": sh("blkid -o device -t PARTLABEL=HEXGENIE_STATE")[1].split()}


def wanted():
    """Words the host wrote into the virtual PC's own description."""
    return b"".join(p.read_bytes() for p in Path("/sys/firmware/dmi/entries").glob("11-*/raw"))


def spare_done():
    # It has ended only when it has an exit time: "inactive" alone also means it has not started yet.
    until(lambda: (sh("systemctl show -p ExecMainExitTimestampMonotonic --value troll-spare.service")[1] not in ("", "0"), 1), 1500)
    return sh("cat /proc/cmdline; grub-editenv /boot/grub/grubenv list; systemctl show -p Result --value troll-spare.service")


def end(r):
    r["loops"] = sh("journalctl -b _PID=1 --no-pager -o cat | grep -i 'ordering cycle'")[1]   # systemd leaves out a job to break one
    serial("HX_TROLL_PROOF:" + json.dumps(r))
    sh("rm -f /etc/hexgenie/never"); time.sleep(100)  # the host photographs the screen in this time
    # The host asks for this with a line in the virtual PC's own description. It breaks the desktop in slot A for good.
    if b"troll-break-a" in wanted():
        serial("HX_TROLL_BROKE_A:" + json.dumps(sh("debugfs -w -R 'rm /usr/bin/gnome-shell' "
               "$(readlink -f /run/troll-disk/HEXGENIE_ROOT_A); sync")))
    if b"troll-distrust-a" in wanted():   # as an update or a repair of slot A leaves it until it is finished
        sh("grub-editenv /boot/grub/grubenv set A_OK=0; sync; fsfreeze -f /boot && fsfreeze -u /boot")
    sh("systemctl poweroff")


# ---- services that start only when somebody needs them
ON_CALL = {"org.freedesktop.Accounts": "accounts-daemon", "org.freedesktop.UPower.PowerProfiles": "power-profiles-daemon",
           "org.freedesktop.UDisks2": "udisks2", "org.freedesktop.UPower": "upower", "fi.w1.wpa_supplicant1": "wpa_supplicant"}


def services():
    active = lambda name: sh("systemctl is-active " + name)[1]
    s = {"cups_before": [active("cups.socket"), active("cups.path"), active("cups.service")],
         "cups_enabled": sh("systemctl is-enabled cups.service")[1]}   # the desktop itself may have asked for it already
    s["lpstat"] = tried(["lpstat", "-r"], PERSON)
    s["cups_after"] = active("cups.service")
    s["cups_held_by"] = sh("cat /proc/$(systemctl show -P MainPID cups.service)/attr/current")[1]
    s["apparmor"] = [active("apparmor.service"), *sorted(set(re.findall(r"(?m)^(\S*(?:cupsd|hexgenie-\w+|unix-chkpwd)) \((\w+)\)$",
                                                                       Path("/sys/kernel/security/apparmor/profiles").read_text())))]
    # A queue with no printer behind it, so GNOME's own page has something to show. Nothing is printed.
    s["queue"] = sh("lpadmin -p Proof-Printer -E -v ipp://127.0.0.1:9/ipp/print -m raw; lpstat -p Proof-Printer")
    person("systemd-run", "--user", "--collect", "gnome-control-center", "printers")
    # Not started by a click, so GNOME only says that it is ready. Go to it as a person does.
    until(lambda: (any(w["app-id"] == "org.gnome.Settings.desktop" for w in windows()), None), 60)
    serial("HX_TROLL_KEY:alt+tab")
    s["printers_page"] = until(front("org.gnome.Settings.desktop"), 60)
    time.sleep(8)
    serial("HX_TROLL_SHOT:printers")
    time.sleep(5)
    person("pkill", "-u", str(UID), "-f", "gnome-control-center")
    serial("HX_TROLL_KEY:meta_l+home")
    s["queue_gone"] = sh("lpadmin -x Proof-Printer; lpstat -p")
    # A pretend Wi-Fi card: the network manager itself has to wake the Wi-Fi helper. Without it the card stays "unavailable".
    s["wifi_before"] = active("wpa_supplicant")
    s["wifi_card"] = sh("modprobe mac80211_hwsim radios=1")
    wifi = lambda: sh("nmcli -t -f TYPE,STATE device")[1]
    s["wifi"] = until(lambda: ("wifi:disconnected" in (w := wifi()), w), 60)
    s["wifi_after"] = active("wpa_supplicant")
    s["on_call"] = {u: [tried(["busctl", "call", name, "/", "org.freedesktop.DBus.Peer", "Ping"])["code"], active(u)] for name, u in ON_CALL.items()}
    sh("modprobe -r mac80211_hwsim")
    return s


def main():
    sh("dmesg -n 1")   # a kernel line in the middle of HX_TROLL_KEY would lose the key; the journal keeps them all
    time.sleep(12)
    mark = "/home/trolltest/kept.txt"
    r = {"kept_from_last_start": os.path.exists(mark), "boot_id": open("/proc/sys/kernel/random/boot_id").read().strip()}
    r["marks"] = sh(f"cat {mark} 2>/dev/null")[1].split()
    r["drives"] = drives()
    # The first login made the owner. Only then does a second account come to this PC.
    r["owner_known"] = until(lambda: (os.path.exists("/var/lib/troll-os/owner.json"), os.path.exists("/var/lib/troll-os/owner.json")), 60)
    sh(f"id {OTHER} || useradd -p '*' -M -d /nonexistent -s /bin/sh {OTHER}")
    sh(f"runuser -u trolltest -- sh -c 'echo {''.join(r['drives']['root'])} >> {mark}'; sync")
    if b"troll-short" in wanted():   # two drives, or a broken slot: only what these runs are about
        r["slots"] = spare_done()
        return end(r)
    if not until(lambda: (os.path.exists("/run/hexgenie/coordinator.json"),) * 2, 300):   # no AI core: say why, do not walk on for an hour
        r["core_fault"] = subprocess.run(["journalctl", "-b", "-o", "cat", "-n", "60", "-u", "hexgenie-coordinator"], capture_output=True, text=True).stdout[-5000:]
        r["core_files"] = subprocess.run("find /var/lib/hexgenie -type f -printf '%s %P\\n' | sort -n | head -60", shell=True, capture_output=True, text=True).stdout
        return end(r)
    if b"troll-lanes" in wanted():   # only the proofs of the added lanes (lanes.py)
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import lanes
        lanes.main(r)
        return end(r)
    r["net"] = sh("nmcli -t -f DEVICE,TYPE,STATE device; cat /etc/resolv.conf")
    r["web"] = sh("runuser -u trolltest -- curl -sS -o /dev/null -w '%{http_code}' https://deb.debian.org/debian/dists/trixie/InRelease")
    pid = sh("systemctl show -p MainPID --value hexgenie-coordinator.service")[1]
    r["core_web"] = tried(["curl", "-sS", "-m", "9", "-o", "/dev/null", "https://deb.debian.org/"], ns=["nsenter", "-t", pid, "-n", "--"])
    r["listeners"] = sh("ss -lntuH")
    r["root_write"] = sh("touch /usr/x")
    r["shell"] = sh("pgrep -a -x gnome-shell; loginctl list-sessions --no-legend; busctl --user -M trolltest@ list 2>/dev/null | grep -c org.gnome.Shell")
    r["disk"] = sh("lsblk -nro NAME,TRAN,PARTLABEL,MOUNTPOINTS; df -h / /state | cat")
    r["nvidia_files"] = sh("modinfo -F version nvidia; ls /lib/firmware/nvidia")
    r["nvidia_load"] = sh("modprobe nvidia; dmesg | grep -i nvidia | tail -4")
    r["home"] = home()
    r["update"] = update(not r["kept_from_last_start"])
    if not r["kept_from_last_start"]:
        r["services"] = services()
    r["storage"] = sh("lsblk -dnro TYPE \"$(findmnt -no SOURCE /state)\"; df -B1 --output=size /state | tail -1; "
                      "lsblk -dnro FSTYPE $(findmnt -no SOURCE /boot | sed 's/2$/5/'); ls /boot/first-start 2>&1")
    # Filling the second slot is slow on purpose. Wait for it, then report how GRUB would choose next time.
    r["slots"] = spare_done()
    r["failed"] = sh("systemctl --failed --no-legend --plain")
    r["extra_services"] = sh("systemctl list-units --no-legend --plain --state=active,activating hexgenie-sway.service systemd-networkd.service 'podman*'")
    r["firmware"] = sh("ls /lib/firmware/rtl_nic | grep 8125; ls /lib/firmware/mediatek | grep -i 7961")
    r["firefox"] = sh("firefox-esr --version")
    r["updates_off"] = sh("ls /etc/rauc; cat /etc/rauc/UPDATES-ARE-OFF.txt; grep -c keyring= /etc/rauc/system.conf")
    end(r)


if __name__ == "__main__":
    main()
