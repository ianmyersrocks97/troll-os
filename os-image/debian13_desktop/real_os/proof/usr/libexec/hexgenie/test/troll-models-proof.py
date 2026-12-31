#!/usr/bin/python3 -IB
"""Virtual-machine test only: the model service and the keeper with the real accounts, walls and AI core.

  /usr/libexec/hexgenie/test/troll-models-proof.py        as root, after the owner has logged in. It takes about five minutes.

It judges itself: one line HX_TROLL_MODELS_PROOF:{"pass", "failed", "facts"} on the serial port, and exit code 0 only when every check
passed. A missing tool, a time limit or an error is a failed check. Every refusal is paired with the same try by the one who may.
The models are made here and say nonsense. A graphics card is NOT_RUN: a virtual PC has none.
"""
import http.client
import json
import os
import pwd
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_tiny_gguf  # noqa: E402
sys.path.insert(0, str(HERE.parent))
import troll_safe as safe  # noqa: E402

try:
    OWNER = json.loads(Path("/var/lib/troll-os/owner.json").read_text())["name"]
except (OSError, ValueError, KeyError):
    OWNER = ""   # a failed check, below
ASK, KEEP, FOLDER = "/run/troll-models/ask.sock", "/run/troll-models/keep.sock", Path("/var/lib/troll-models")
SERVICE, KEEPER, CORE = "troll-models.service", "troll-models-keep.service", "hexgenie-coordinator.service"
checks, facts = {}, {}


def run(*argv, t=60):
    p = subprocess.run(argv, capture_output=True, text=True, timeout=t)
    return p.returncode, (p.stdout + p.stderr).strip()[-600:]


def python(who, code, *args, before=(), inside=(), t=200):
    """The last line this account's Python printed, as JSON. Anything else raises: it is never taken for a refusal."""
    p = subprocess.run([*before, "runuser", "-u", who, "--", *inside, "/usr/bin/python3", "-IBc", code, *args], capture_output=True, text=True, timeout=t, cwd="/")
    if p.returncode:
        raise RuntimeError(p.stderr[-500:])
    return json.loads(p.stdout.splitlines()[-1])


KNOCK = """
import errno, json, socket, sys
out = {}
for path, words in ((sys.argv[1], b"GET /status HTTP/1.1\\r\\nHost: x\\r\\n\\r\\n"), (sys.argv[2], b'{"list": true}\\n')):
    s = socket.socket(socket.AF_UNIX); s.settimeout(20)
    try:
        s.connect(path); s.sendall(words)
        got = s.recv(9999)
        out[path] = "answer" if b"200 OK" in got or b'"ok": true' in got else "refused" if b"Only the owner" in got else "closed" if not got else got.decode()[:80]
    except (ConnectionResetError, BrokenPipeError): out[path] = "closed"
    except OSError as e: out[path] = errno.errorcode.get(e.errno, repr(e))
print(json.dumps(out))
"""
WINDOW = """
import json, sys
sys.path.insert(0, "/usr/libexec/hexgenie")
import troll_models_ui as ui
asked, path, yes = json.loads(sys.argv[1]), sys.argv[2], sys.argv[3] == "yes"
offers = []
got = ui.keeper(asked, open(path, "rb") if path else None, lambda row: offers.append(row) or yes)
print(json.dumps({"got": got, "offer": offers[0] if offers else None}))
"""
CLEAR = """
import contextlib, json, sys
sys.path.insert(0, "/usr/libexec/hexgenie")
from kiosk_intent import NativeIntent
NativeIntent._owners_yes = staticmethod(contextlib.nullcontext)   # this proof holds the yes itself
n = NativeIntent(); n.status()
print(json.dumps(n.confirm(n.review_stop().review, "keyboard").message))
"""
INSIDE = """
import errno, json, os, socket
def one(do):
    try: do(); return "ok"
    except OSError as e: return errno.errorcode.get(e.errno, repr(e))
def net():
    s = socket.socket(); s.settimeout(5); s.connect(("1.1.1.1", 443))
print(json.dumps({"links": sorted(os.listdir("/sys/class/net")), "net": one(net),
    "read_models": one(lambda: os.listdir("/var/lib/troll-models")),
    "write_models": one(lambda: open("/var/lib/troll-models/x", "x")),
    "core": one(lambda: os.listdir("/var/lib/hexgenie")), "home": one(lambda: os.listdir("/home/%s")),
    "usr": one(lambda: open("/usr/x", "x")), "bus": one(lambda: os.listdir("/run/dbus")), "own": one(lambda: os.listdir("/run/troll-models-engine"))}))
""" % OWNER


def window(asked, path="", yes="yes"):
    return python(OWNER, WINDOW, json.dumps(asked), path, yes)


def core(method, path, body=None, t=600):
    """What Trollie's own window does. The token never reaches the log."""
    line = http.client.HTTPConnection("localhost", timeout=t)
    line.sock = socket.socket(socket.AF_UNIX)
    line.sock.settimeout(t)
    line.sock.connect("/run/hexgenie/coordinator.sock")
    head = {"X-HG-Token": json.loads(Path("/run/hexgenie/coordinator.json").read_text())["token"], "Content-Type": "application/json"}
    line.request(method, path, None if body is None else json.dumps(body), head)
    reply = line.getresponse()
    return reply.status, json.loads(reply.read() or b"{}")


def say(text):
    return core("POST", "/api/comp/intent/plan", {"text": text, "data_class": "P0"})


def pid(unit):
    return int(run("systemctl", "show", "-P", "MainPID", unit)[1] or 0)


def engine():
    """The model program's own process, a child of the service."""
    got = subprocess.run(["pgrep", "-u", "hxmodels", "-x", "llama-server"], capture_output=True, text=True, timeout=20)
    if got.returncode not in (0, 1):
        raise RuntimeError(got.stderr)
    return [int(p) for p in got.stdout.split()]


def until(good, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := good():
            return value
        time.sleep(0.1)
    return None


def step(work):
    """Each step's own checks. An error inside is a failed check with its reason."""
    try:
        work()
    except Exception as exc:   # noqa: BLE001
        checks[work.__name__ + "_ran"] = False
        facts[work.__name__] = f"{type(exc).__name__}: {exc}"[:600]


def sockets():
    facts["modes"] = {p: run("stat", "-c", "%a %U:%G", p)[1] for p in ("/run/troll-models", ASK, KEEP)}
    checks["ask_is_for_the_core_group"] = facts["modes"][ASK] == "660 root:hexgenie"
    who = {}
    for name, inside in (("hexgenie", ("aa-exec", "-p", "hexgenie-coordinator", "--")), (OWNER, ()), ("nobody", ()), ("root", ()), ("hxscout", ())):
        who[name] = python(name, KNOCK, ASK, KEEP, inside=inside)   # the wall last: behind it nobody changes account
    facts["knock"] = who
    checks["the_core_is_answered"] = who["hexgenie"] == {ASK: "answer", KEEP: "answer"}
    checks["the_owner_reaches_only_the_keeper"] = who[OWNER] == {ASK: "EACCES", KEEP: "answer"}
    checks["others_cannot_connect"] = all(who[n] == {ASK: "EACCES", KEEP: "EACCES"} for n in ("nobody", "hxscout"))
    checks["root_is_not_the_core"] = who["root"][ASK] == "closed" and who["root"][KEEP] == "refused"


def add():
    made = Path(pwd.getpwnam(OWNER).pw_dir) / "hx-models"
    made.mkdir(exist_ok=True)
    for name, more in (("small", {}), ("slow", dict(width=1024, layers=8, name="Slow test model"))):
        make_tiny_gguf.make(made / f"{name}.gguf", **more)
    (made / "broken.gguf").write_bytes((made / "small.gguf").read_bytes()[:200_000])
    run("chown", "-R", OWNER, str(made))
    checks["no_yes_no_copy"] = window({"add": "small.gguf"}, str(made / "small.gguf"), "no")["got"]["ok"] is False and not list(FOLDER.glob("*.gguf"))
    broken = window({"add": "broken.gguf"}, str(made / "broken.gguf"))
    checks["a_broken_file_is_refused"] = broken["offer"] is None and "damaged" in broken["got"].get("error", "")
    small = window({"add": "small.gguf"}, str(made / "small.gguf"))
    facts["added"] = small
    checks["the_owner_adds_a_model"] = small["got"]["ok"] is True and small["offer"]["sha256"] == run("sha256sum", str(made / "small.gguf"))[1].split()[0]
    facts["folder"] = run("stat", "-c", "%a %U:%G", str(FOLDER), *map(str, sorted(FOLDER.iterdir())))[1].splitlines()
    checks["only_the_keeper_can_change_it"] = facts["folder"] == ["750 hxkeep:hxmodels", *["640 hxkeep:hxmodels"] * 2]


def noise(text):
    """The made-up model picks random bytes, so its answer is long and mostly not letters. No sentence of Troll OS is."""
    return isinstance(text, str) and len(text) >= 40 and sum(c.isascii() and (c.isalpha() or c == " ") for c in text) < len(text) / 2


def answers():
    before = engine()
    code, said = say("What is the capital of France?")
    text, after = said.get("why_line"), engine()
    facts["answer"] = [code, said.get("model_calls"), len(text or ""), ascii(text)[:200], before, after, run("grep", "MemAvailable", "/proc/meminfo")[1]]
    checks["trollie_answers_with_the_local_model"] = not before and bool(after) and code == 200 and said.get("model_calls") == 1 and noise(text)
    code, said = say("Which model are you using?")
    facts["which"] = said.get("why_line")
    checks["she_says_which_and_where"] = "I am using small on the processor" in facts["which"] and "slower" in facts["which"]
    mine = pid(SERVICE)
    got = python("hxmodels", INSIDE, before=("nsenter", "-t", str(mine), "-m", "-n", "--"))
    facts["inside"] = got
    checks["the_service_is_walled_in"] = got["links"] == ["lo"] and got["net"] == "ENETUNREACH" and got["usr"] == "EROFS" and \
        got["write_models"] in ("EROFS", "EACCES") and all(got[k] in ("EACCES", "EPERM", "ENOENT") for k in ("core", "home", "bus"))
    checks["it_can_still_do_its_work"] = got["read_models"] == got["own"] == "ok"
    facts["devices"] = run("systemctl", "show", "-P", "DevicePolicy", SERVICE)[1]
    checks["only_the_graphics_card_devices"] = facts["devices"] == "closed"
    inside_core = python("hexgenie", INSIDE, before=("nsenter", "-t", str(pid(CORE)), "-m", "-n", "--"))
    facts["core_net"] = inside_core["net"]
    checks["the_core_is_still_sealed"] = inside_core["net"] == "ENETUNREACH" and inside_core["read_models"] != "ok"


def stop():
    home = Path(pwd.getpwnam(OWNER).pw_dir) / "hx-models"
    small = next(m["id"] for m in window({"list": True})["got"]["models"] if m["name"] == "small")
    checks["removed"] = window({"remove": small})["got"]["ok"] is True and not (FOLDER / f"{small}.gguf").exists()
    checks["added_slow"] = window({"add": "slow.gguf"}, str(home / "slow.gguf"))["got"]["ok"] is True
    out = {}
    job = threading.Thread(target=lambda: out.update(zip(("code", "said"), say("What is the capital of France?"))), daemon=True)
    job.start()
    checks["an_answer_is_under_way"] = bool(until(engine, 60))
    time.sleep(8)   # loaded, and in the middle of the text
    checks["still_under_way"] = job.is_alive() and bool(engine())
    began = time.monotonic()
    pressed = threading.Thread(target=lambda: out.update(stop=core("POST", "/api/stop", {})[0]), daemon=True)
    pressed.start()
    gone = until(lambda: not engine(), 15)
    facts["stop_seconds"] = round(time.monotonic() - began, 2)
    checks["stop_ends_it_at_once"] = bool(gone) and facts["stop_seconds"] < 3
    pressed.join(60)
    job.join(30)
    checks["stop_is_confirmed"] = out.get("stop") == 200 and not job.is_alive()
    say("What is the capital of France?")
    checks["nothing_starts_while_stopped"] = engine() == []
    run("systemctl", "kill", "-s", "KILL", SERVICE)   # as good as a power cut for the service: only the disk remembers
    time.sleep(2)
    say("What is the capital of France?")
    checks["nor_after_the_service_was_killed"] = engine() == []
    def clear():
        """As the Safety page's helper does it after the password (that window itself is proved in safety_proof.py). The core alone cannot."""
        got, line = safe.ask_stop(f"permit {safe.ask_stop('state').get('id')} {safe.seat().get('Id')}", keep=True)
        with line:
            facts["yes"] = got
            facts["clear"] = python(OWNER, CLEAR) if got.get("ok") is True else None   # the core takes only what Trollie's window reviewed
            line.settimeout(30)
            return str(facts["clear"]).startswith("STOP cleared") and line.recv(16) == b"cleared\n"
    core("POST", "/api/system/clear-stop", {})
    checks["the_core_alone_cannot_clear_it"] = bool(until(lambda: safe.ask_stop("state").get("complete"), 30))
    until(lambda: core("GET", "/api/health")[0] == 200, 120)
    checks["stop_is_cleared_with_a_yes"] = clear()
    again = threading.Thread(target=lambda: out.update(again=say("What is the capital of France?")), daemon=True)
    again.start()
    checks["clearing_stop_lets_it_work_again"] = bool(until(engine, 60))
    say("Stop the answer")
    checks["stop_the_answer_ends_only_that"] = bool(until(lambda: not engine(), 15))
    again.join(30)
    facts["ended"] = (out.get("again") or [0, {}])[1].get("why_line")
    checks["and_says_so"] = facts["ended"] == "You stopped the answer."


def restart():
    run("systemctl", "stop", SERVICE, KEEPER)
    (FOLDER / ("f" * 24 + ".part")).write_bytes(b"half")   # what a power cut in the middle of a copy leaves
    left = window({"list": True})["got"]
    checks["a_half_copy_is_cleaned_up"] = [m["name"] for m in left["models"]] == ["slow"] and not list(FOLDER.glob("*.part"))
    window({"remove": left["models"][0]["id"]})
    code, said = say("What is the capital of France?")
    facts["none"] = said.get("why_line")
    checks["without_a_model_she_says_so"] = "no local model for answers" in (facts["none"] or "")
    run("rm", "-rf", str(Path(pwd.getpwnam(OWNER).pw_dir) / "hx-models"))
    facts["denied"] = run("sh", "-c", "journalctl -b -k -o cat --grep 'apparmor=.DENIED.*troll-models' --no-pager | tail -5")[1]


def main():
    checks["there_is_an_owner_and_this_is_root"] = bool(OWNER) and os.geteuid() == 0
    for work in (sockets, add, answers, stop, restart):
        step(work)
    failed = sorted(name for name, good in checks.items() if good is not True)
    ok = not failed and len(checks) >= 31
    line = "HX_TROLL_MODELS_PROOF:" + json.dumps({"pass": ok, "checks": len(checks), "failed": failed, "facts": facts, "graphics_card": "NOT_RUN"})
    print(line)
    if os.path.exists("/dev/ttyS0"):
        try:
            Path("/dev/ttyS0").write_text("\n" + line + "\n")
        except OSError as exc:
            print("no serial port:", exc)
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
