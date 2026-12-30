#!/usr/bin/python3 -IB
"""Virtual-machine test only. Never in a real image. The inside half of proof/safety_proof.py: it does one named part,
reports facts on the serial line, and the outside half decides. A step that breaks is reported as broken, never as passed."""
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import select
import shutil
import signal
import sqlite3
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import troll_safe as safe


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tp = load(HERE / "troll-proof.py")
sh, serial, UID = tp.sh, tp.serial, tp.UID
OTHER = tp.OTHER
R = {}
SAY = "import socket,sys;s=socket.socket(socket.AF_UNIX);s.settimeout(1500);s.connect(sys.argv[1]);s.sendall(sys.argv[2].encode()+b'\\n');print(s.makefile().readline())"


def step(name, fn):
    try:
        R[name] = fn()
    except Exception as exc:
        R[name] = {"broken": repr(exc)[:300]}
    return R[name]


def until(check, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if check():
                return True
        except Exception:
            pass
        time.sleep(1)
    return False


def tell(path, word, who=None):
    return tp.tried(["python3", "-Ic", SAY, path, word], who or tp.PERSON, t=1500, most=1 << 16)


def door(**row):
    if str(row.get("do")).startswith("clear-stop"):   # the page asks from a window of this login, and only there it may ask for the password
        p = subprocess.run([*tp.AS, "systemd-run", "--user", "--pipe", "--wait", "--collect", "-q", "python3", "-Ic", SAY, "/run/troll-safety/sock", json.dumps(row)],
                           capture_output=True, text=True, timeout=1500)
        return json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {"broken": p.stderr[-300:]}
    got = tell("/run/troll-safety/sock", json.dumps(row))
    return json.loads(got["says"].splitlines()[-1]) if got["ran"] and got["code"] == 0 else {"broken": got}


def active(unit):
    return safe.run("systemctl", "is-active", unit)[1] == "active"


def pid_of(unit):
    for _ in range(12):   # a busy PC answers late, and "took too long" is not a number
        said = safe.run("systemctl", "show", "-P", "MainPID", unit)[1].strip()
        if said.isdigit(): return int(said)
    raise TimeoutError(f"systemd did not say the PID of {unit}")


def shell_pid():
    return int((sh(f"pgrep -u {UID} -x gnome-shell")[1].split() or ["0"])[0])


def own(name, tool="/usr/bin/sleep"):
    """A program of the person, outside everything STOP may end."""
    path = f"/home/trolltest/{name}"
    shutil.copy(tool, path); os.chmod(path, 0o755)
    tp.person("systemd-run", "--user", "--unit", "hx-own-" + name, path, "9000")
    return until(lambda: owns(name), 20)


def owns(name):
    return sh(f"pgrep -u {UID} -x {name}")[0] == 0


def ready():
    R["core_up"] = until(lambda: safe.core("GET", "/api/health")[1].get("ok") is True, 600)
    R["owner"] = until(lambda: safe.owner_uid() == UID, 120)
    R["trollie_up"] = until(lambda: tp.main_pid() and time.time() - os.lstat(f"/run/user/{UID}/troll-home/alive").st_mtime < 30, 600)
    # "dark" is null while Trollie fills the screen, because there is no clock to look at. No word at all is the failure.
    R["desktop_heartbeat"] = until(lambda: safe.desktop(UID).get("dark", True) is not True, 180)
    R["door"] = until(lambda: door(do="state").get("ok") is True, 60)


def when_pressed(code=1):
    """Watches every keyboard. The list gets the kernel's own time of the key (1 is Esc), on the clock of time.monotonic()."""
    keyboards, at = [os.open(p, os.O_RDONLY) for p in Path("/dev/input").glob("event*")], []
    for fd in keyboards:
        fcntl.ioctl(fd, 0x400445A0, struct.pack("i", time.CLOCK_MONOTONIC))   # EVIOCSCLOCKID
    def watch():
        while not at:
            for fd in select.select(keyboards, [], [])[0]:
                at.extend(row[0] + row[1] / 1e6 for row in struct.iter_unpack("qqHHi", os.read(fd, 24 * 64)) if row[2:] == (1, code, 1))
    threading.Thread(target=watch, daemon=True).start()
    return at


TRACE = Path("/sys/kernel/tracing")


def traced(rows, pid):
    """When the kernel sent SIGKILL to this process, and when it really ended. Lines of its trace, on the clock of time.monotonic()."""
    out = {}
    for row in rows:
        for name, what in (("kill_sent", f": signal_generate: sig=9 .* pid={pid} "), ("process_gone", f": sched_process_exit: .* pid={pid} ")):
            if name not in out and re.search(what, row + " "):
                out[name] = float(re.search(r" (\d+\.\d+): ", row)[1])
    return out


def copying():
    """The copy to the spare slot is a job that runs once, so systemd says "activating" for as long as it writes."""
    return safe.run("systemctl", "is-active", "troll-spare.service")[1] == "activating"


def timed_stop():
    """Presses the STOP keys and says how many seconds after the key each thing was so. Each is watched by a thread of its own, so a slow
    question hides nothing. The kill and the exit come from the kernel's own trace."""
    pid, at, end = pid_of("hx-ai-job.service"), {}, time.monotonic() + 90
    (TRACE / "trace_clock").write_text("mono"); (TRACE / "events/signal/signal_generate/filter").write_text("sig==9")
    for event in ("signal/signal_generate", "sched/sched_process_exit"):
        (TRACE / "events" / event / "enable").write_text("1")
    said = lambda: safe.ask_stop("state")
    steps = {"own_mark": lambda: os.path.lexists(safe.LATCH), "core_mark": lambda: os.path.lexists(safe.CORE_LATCH), "systemd_says_so": lambda: not active("hx-ai-job"),
             "saved": lambda: said().get("durable") is True, "core_settled": lambda: said().get("ended") is True and said().get("stopped") is True,
             "page_updated": lambda: door(do="state").get("stop_complete") is True and safe.stopped()}
    def watch(name, so):
        while time.monotonic() < end:
            try:
                if so():
                    at[name] = time.monotonic()
                    return
            except Exception:
                pass
            time.sleep(0.02)
    pressed, watchers = when_pressed(), [threading.Thread(target=watch, args=row, daemon=True) for row in steps.items()]
    before = {"spare_copy_writes": copying(), "stopped": safe.stopped()}
    serial("HX_TROLL_KEY:meta_l+esc")
    while not pressed and time.monotonic() < end - 30:   # what was so before the key is not timed
        time.sleep(0.01)
    for w in watchers:
        w.start()
    for w in watchers:
        w.join(max(0, end - time.monotonic()))
    at.update(traced((TRACE / "trace").read_text().splitlines(), pid))
    for event in ("signal/signal_generate", "sched/sched_process_exit"):
        (TRACE / "events" / event / "enable").write_text("0")
    (TRACE / "trace").write_text("")
    return {**before, "each": {n: round(t - pressed[0], 3) for n, t in at.items()} if pressed else {},
            "log": sh("journalctl -b --no-pager -o short-precise -u 'troll-stop*' | cut -c1-160 | tail -8")[1]}


def marks():
    return [os.path.lexists(safe.LATCH), os.path.lexists(safe.CORE_LATCH)]


def kinds():
    return [r["kind"] + ":" + str(r["about"]) for r in safe.notes()]


def job(name="hx-ai-job"):
    return safe.run("systemd-run", "--unit", name, "--slice", "troll-ai.slice", "--collect", "sleep", "9000")[0]


# ---- STOP ----------------------------------------------------------------------------------------------------------
def stop_a():
    ready()
    step("own_app", lambda: own("hxapp")); step("own_obs", lambda: own("obs"))
    R["job_started"] = job() == 0 and until(lambda: active("hx-ai-job"), 20)
    def helper():
        t3 = Path("/home/trolltest/.local/bin/t3")
        t3.parent.mkdir(parents=True, exist_ok=True)
        t3.write_text("#!/bin/sh\nexec sleep 9000\n"); t3.chmod(0o755); sh("chown -R trolltest: /home/trolltest/.local/bin")
        before = sh("ss -lntuH | sort")[1]
        help_ = safe.part("troll-help"); help_.on(UID, 1)
        return {"on": until(lambda: active(help_.UNIT), 20), "no_new_port": sh("ss -lntuH | sort")[1] == before,
                "user": sh(f"systemctl show -P UID {help_.UNIT}")[1] == str(UID), "visible": (safe.NOTICES / "help.json").exists() and help_.ISSUE.exists()}
    step("help", helper)
    shell, home, core = shell_pid(), tp.main_pid(), pid_of("hexgenie-coordinator.service")
    R["frozen"] = []
    for p in (shell, home, core):
        os.kill(p, signal.SIGSTOP)
        R["frozen"].append(until(lambda: Path(f"/proc/{p}/stat").read_text().rsplit(")", 1)[1].split()[0] in "Tt", 10))
    R["no_stop_before"] = marks() == [False, False] and active("hx-ai-job")
    step("timed", timed_stop)
    R["ended"] = not active("hx-ai-job") and marks() == [True, True]
    R["help_ended"] = until(lambda: not active("troll-help.service"), 20)
    R["own_kept"] = owns("hxapp") and owns("obs") and os.path.exists(f"/proc/{shell}")
    R["core_new"] = until(lambda: pid_of("hexgenie-coordinator.service") not in (0, core), 120)
    R["refused_while_stopped"] = job("hx-ai-again") != 0 and not active("hx-ai-again")
    for p in (shell, home):
        os.kill(p, signal.SIGCONT)
    R["help_sign_gone"] = until(lambda: not (safe.NOTICES / "help.json").exists(), 60)


def stop_time():
    """STOP timed twice in one start: while the copy of the system to the spare slot is writing, and after it."""
    ready()
    R["job_started"] = job() == 0 and until(lambda: active("hx-ai-job"), 20)
    step("while_copying", timed_stop)
    with_password()
    R["copy_finished"] = until(lambda: not copying(), 1800)
    R["job_again"] = job() == 0 and until(lambda: active("hx-ai-job"), 20)
    step("after_copying", timed_stop)


def stop_answers():
    """troll-stop-proof.py judges itself. It leaves STOP on."""
    ready()
    got = subprocess.run([str(HERE / "troll-stop-proof.py")], capture_output=True, text=True, timeout=900)
    R["judged"] = [got.returncode, (got.stdout + got.stderr)[-3000:]]


def with_password():
    """Trollie's own way to clear STOP: first the window is closed with Esc, then the password is typed."""
    core_back = lambda: until(lambda: safe.core("GET", "/api/health")[1].get("ok") is True, 300)
    core_back()
    step("no_password", lambda: tp.ask_trollie("clear stop", how="esc"))
    time.sleep(5)
    R["stays_without_password"] = marks() == [True, True] and job("hx-ai-early") != 0
    core_back()
    step("password", lambda: tp.ask_trollie("clear stop"))
    R["cleared"] = until(lambda: marks() == [False, False], 20)


def stop_c():
    """The STOP service is gone while a job runs. The core must say that its STOP is not complete, the job ends all the same, and
    nothing new may start. Nobody here ends the job: that is the thing to prove."""
    ready()
    R["job_started"] = job() == 0 and until(lambda: active("hx-ai-job"), 20)
    for unit in ("troll-stop.socket", "troll-stop.service"):
        at = Path(f"/run/systemd/system/{unit}.d"); at.mkdir(parents=True)
        (at / "gone.conf").write_text("[Unit]\nConditionPathExists=/nonexistent\n")
    sh("systemctl daemon-reload; systemctl stop troll-stop.socket troll-stop.service", 120)
    pid = pid_of("hx-ai-job")
    R["service_gone"] = not active("troll-stop.service") and not active("troll-stop.socket") and safe.ask_stop("state") == {}
    time.sleep(5)
    R["no_stop_before"] = not safe.stopped()
    R["job_still_there"] = pid > 0 and os.path.exists(f"/proc/{pid}") and active("hx-ai-job")
    step("core_said", lambda: safe.core("POST", "/api/stop", b"{}", timeout=120))
    R["kept_by_the_core"] = os.path.lexists(safe.CORE_LATCH) or os.path.lexists(safe.CORE_PENDING)
    R["job_ended_all_the_same"] = until(lambda: not os.path.exists(f"/proc/{pid}") and not active("hx-ai-job"), 20)
    R["written_down"] = until(lambda: os.path.lexists(safe.LATCH), 20)
    R["refused_while_unfinished"] = job("hx-ai-again") != 0 and not active("hx-ai-again")
    row = step("page_row", lambda: {k: v for k, v in door(do="state").items() if k in ("stopped", "stop_complete")})
    R["page_says_unfinished"] = row == {"stopped": True, "stop_complete": False}
    R["cannot_be_cleared_yet"] = step("clear_now", lambda: door(do="clear-stop")).get("ok") is False


def stop_d():
    """The next start, with the service back: the unfinished STOP is a whole one before anything may work."""
    ready()
    # The core settles it beside its own start, so it may take a moment. That nothing works before is the next line.
    look = lambda: [*marks(), not os.path.lexists(safe.CORE_PENDING), safe.ask_stop("state").get("complete") is True]
    R["first_look"], since = look(), time.monotonic()
    R["made_whole"] = until(lambda: all(look()), 60)
    R["made_whole_after"] = round(time.monotonic() - since, 1)
    R["refused_after_restart"] = job() != 0 and not active("hx-ai-job")
    R["page_says_complete"] = step("page_row", lambda: door(do="state")).get("stop_complete") is True
    with_password()
    R["works_again"] = job() == 0 and until(lambda: active("hx-ai-job"), 20)


def stop_e():
    """The STOP service is there and hangs. First the keys, then a STOP that the core only began."""
    ready()
    def hang():
        p = pid_of("troll-stop.service"); os.kill(p, signal.SIGSTOP)
        return p if until(lambda: Path(f"/proc/{p}/stat").read_text().rsplit(")", 1)[1].split()[0] in "Tt", 10) else 0
    gone = lambda p: not os.path.exists(f"/proc/{p}")
    R["job_started"] = job() == 0 and until(lambda: active("hx-ai-job"), 20)
    pid, hung = pid_of("hx-ai-job"), hang()
    R["no_stop_before"] = not safe.stopped() and hung > 0 and pid > 0 and not gone(pid)
    serial("HX_TROLL_KEY:meta_l+esc")
    R["keys_end_the_job"] = until(lambda: gone(pid) and all(marks()), 40)
    R["it_still_hung"] = pid_of("troll-stop.service") == hung and Path(f"/proc/{hung}/stat").read_text().rsplit(")", 1)[1].split()[0] in "Tt"
    R["refused_while_it_hangs"] = job("hx-ai-again") != 0 and not active("hx-ai-again")
    os.kill(hung, signal.SIGCONT)
    R["then_it_is_whole"] = until(lambda: safe.ask_stop("state").get("complete") is True, 60)
    with_password()
    R["works_again"] = job("hx-ai-job2") == 0 and until(lambda: active("hx-ai-job2"), 20)
    # The same with two folders that take no new file and an AI core that hangs as well, with a program of its own: everything that
    # runs ends all the same, and the mark in memory stays until it is written down.
    pid, hung, core = pid_of("hx-ai-job2"), hang(), pid_of("hexgenie-coordinator.service")
    works = subprocess.Popen(["sleep", "9000"])
    Path("/sys/fs/cgroup/system.slice/hexgenie-coordinator.service/cgroup.procs").write_text(str(works.pid))
    os.kill(core, signal.SIGSTOP)
    sh(f"chattr +i {safe.STATE} {safe.CORE_LATCH.parent}")
    R["folder_takes_nothing"] = pid > 0 and hung > 0 and all(sh(f"touch {d}/try")[0] != 0 for d in (safe.STATE, safe.CORE_LATCH.parent)) and not safe.stopped()
    time.sleep(8)
    R["core_works_before"] = core > 0 and not gone(core) and works.poll() is None
    serial("HX_TROLL_KEY:meta_l+esc")
    R["unwritten_one_ends_the_job"] = until(lambda: gone(pid), 40)
    R["and_what_the_core_does"] = until(lambda: gone(core) and works.poll() is not None, 40)
    time.sleep(5)
    R["unwritten_one_is_kept_in_memory"] = os.path.lexists(safe.KEYS_NOW) and not os.path.lexists(safe.LATCH) and job("hx-ai-again") != 0
    sh(f"chattr -i {safe.STATE} {safe.CORE_LATCH.parent}")
    R["then_it_is_written_down"] = until(lambda: all(marks()) and not os.path.lexists(safe.KEYS_NOW), 40)
    os.kill(hung, signal.SIGCONT)
    until(lambda: safe.ask_stop("state").get("complete") is True, 60)
    with_password()
    R["works_a_third_time"] = job("hx-ai-job3") == 0 and until(lambda: active("hx-ai-job3"), 20)
    sh("systemctl stop troll-stop-fallback.path troll-stop-fallback.service hexgenie-coordinator.service", 120)
    pid, hung = pid_of("hx-ai-job3"), hang()
    looks = "import sys; sys.path.insert(0, '/usr/libexec/hexgenie'); import troll_apps; print(troll_apps.marked())"
    person_sees = lambda: tp.tried(["python3", "-Ic", looks], tp.PERSON)["says"]
    before = person_sees()
    sh(f"runuser -u hexgenie -- sh -c 'umask 077; echo {{}} > {safe.CORE_PENDING}'")
    R["unfinished_one_blocks_the_person"] = marks() == [False, False] and [before, person_sees()] == ["False", "True"]
    R["job2_still_there"] = pid > 0 and hung > 0 and not gone(pid)
    sh("systemctl start troll-stop-fallback.path", 60)
    R["unfinished_one_ends_the_job"] = until(lambda: gone(pid) and os.path.lexists(safe.LATCH), 40)
    os.kill(hung, signal.SIGCONT); sh("systemctl start hexgenie-coordinator.service", 120)
    R["and_is_whole_at_the_end"] = until(lambda: safe.ask_stop("state").get("complete") is True and marks() == [True, True], 120)


# ---- STOP on a PC that is busy --------------------------------------------------------------------------------------
SIGNS = {"own": safe.LATCH, "core": safe.CORE_LATCH, "pending": safe.CORE_PENDING, "core_now": getattr(safe, "CORE_NOW", None), "keys_now": getattr(safe, "KEYS_NOW", None)}
PROBES = {"hx_open": ("do_sys_openat2 name=+0($arg2):ustring flags=+0($arg3):x64", '(name ~ "*STOP*" || name ~ "*stop_pending*") && flags & 0x40'),
          "hx_move": ("do_renameat2 from=+0(+0($arg2)):string name=+0(+0($arg4)):string", 'name ~ "*STOP*" || name ~ "*stop_pending*" || from ~ "*STOP*"'),
          "hx_gone": ("do_unlinkat name=+0(+0($arg2)):string", 'name ~ "*STOP*" || name ~ "*stop_pending*"')}


class Watched:
    """Which signs of STOP come and go, and which program made or took each one: from the kernel, in a trace buffer of its own."""

    def __init__(self):
        self.began, self.rows, self.over = time.monotonic(), [], threading.Event()
        self.at = TRACE / "instances/hx-stop"
        self.at.mkdir(exist_ok=True); (self.at / "trace_clock").write_text("mono")
        for name, (what, only) in PROBES.items():
            if not (TRACE / "events/kprobes" / name).exists():
                with open(os.open(TRACE / "kprobe_events", os.O_WRONLY | os.O_APPEND), "w") as f:   # not "a": that seeks, and the kernel refuses it
                    f.write(f"p:{name} {what}\n")
            (self.at / "events/kprobes" / name / "filter").write_text(only)
            (self.at / "events/kprobes" / name / "enable").write_text("1")
        threading.Thread(target=self.look, daemon=True).start()

    def look(self):
        was = None
        while not self.over.is_set():
            now = sorted(k for k, p in SIGNS.items() if p and os.path.lexists(p))
            if now != was:
                self.rows.append([round(time.monotonic() - self.began, 2), now]); was = now
            time.sleep(0.05)

    def writers(self):
        return writers((self.at / "trace").read_text().splitlines(), self.began)

    def since(self, moment):
        """Every sign that was there at any time after that moment."""
        rows = [[t, now] for t, now in self.rows if t >= moment - self.began]
        before = [now for t, now in self.rows if t < moment - self.began][-1:]
        return sorted({k for now in before + [now for _, now in rows] for k in now})


def writers(rows, began):
    """[seconds, what, the program, the file] from the kernel's lines. The services ask for some marks twice a second by trying to move or
    remove them, and the kernel shows a try too. The same try again within three seconds is left out."""
    out, last = [], {}
    for row in rows:
        m = re.match(r"\s*(.+)-(\d+)\s+\[\d+\]\s+\S+\s+(\d+\.\d+): hx_(\w+): ", row)
        if m:
            row = [round(float(m[3]) - began, 2), {"open": "made", "move": "renamed", "gone": "removed"}[m[4]], m[1].strip(), (re.findall(r' name="([^"]*)"', row) or ["?"])[0]]
            again, last[tuple(row[1:])] = row[0] - last.get(tuple(row[1:]), -9) < 3, row[0]
            if not again:
                out.append(row)
    return out


def awake():
    """A key now and then: the desktop locks itself after a quarter of an hour, and a locked one refuses the owner."""
    def tap():
        while True:
            serial("HX_TROLL_KEY:shift"); time.sleep(240)
    threading.Thread(target=tap, daemon=True).start()


def look(name):
    serial("HX_TROLL_SHOT:" + name)


def pressure():
    return {"io": Path("/proc/pressure/io").read_text().splitlines()[0], "load": Path("/proc/loadavg").read_text().split()[:3]}


def answers_in(work):
    """[what came back, after how many seconds]"""
    begin = time.monotonic()
    try:
        got = work()
    except Exception as exc:
        got = {"broken": repr(exc)[:300]}
    return [got, round(time.monotonic() - begin, 1)]


def healthy():
    return safe.core("GET", "/api/health")[1].get("ok") is True


def fresh_job(name):
    ok = job(name) == 0 and until(lambda: active(name), 30)
    return pid_of(name) if ok else 0


CORE_UNIT = "hexgenie-coordinator.service"
locked = lambda: safe.seat().get("LockedHint")
whole = lambda: safe.ask_stop("state").get("complete") is True
off = lambda: not any(p and os.path.lexists(p) for p in SIGNS.values())


def pressed(pid, how=lambda: serial("HX_TROLL_KEY:meta_l+esc"), core=True):
    """STOP, and after how many seconds each thing was so."""
    old, begin, out = pid_of(CORE_UNIT), time.monotonic(), {"load": pressure()}
    how()
    waits = {"job_gone": (lambda: not os.path.exists(f"/proc/{pid}"), 90), "complete": (whole, 300)}
    if core:
        waits["core_answers"] = lambda: pid_of(CORE_UNIT) not in (0, old) and healthy(), 600
    for name, (so, most) in waits.items():
        out[name] = round(time.monotonic() - begin, 1) if pid and until(so, most) else None
    return {**out, "marks": marks(), "lock": locked()}


def cleared(how=lambda: tp.ask_trollie("clear stop"), most=300):
    """[the answer, seconds], and whether every sign of STOP is gone."""
    row = {"lock": locked(), "load": pressure(), "answer": answers_in(how)}
    return {**row, "off": until(off, most), "signs": sorted(k for k, p in SIGNS.items() if p and os.path.lexists(p))}


def slow_core(percent):
    sh(f"systemctl set-property --runtime {CORE_UNIT} CPUQuota={percent}")


def load_on():
    writes = "for n in 1 2; do (while :; do dd if=/dev/urandom of=/var/tmp/hx-load.$n bs=1M count=200 conv=fsync 2>/dev/null; done) & done; wait"
    return safe.run("systemd-run", "--unit", "hx-load", "--collect", "sh", "-c", writes)[0] == 0


def load_off():
    sh("systemctl stop hx-load; rm -f /var/tmp/hx-load.*", 300)


def by_window(then=lambda: None):
    """Ask Trollie, as a person does it: the window, Review STOP, Clear STOP, the password. A picture every ten seconds.
    then(): right after the password was typed."""
    over = threading.Event()
    def film():
        for n in range(20):
            if over.wait(10): return
            look("clearing-" + "abcdefghijklmnopqrst"[n])
    serial("HX_TROLL_KEY:meta_l+spc"); tp.until(tp.front("troll-home.desktop", "Ask Trollie"), 60); time.sleep(4)
    look("stop-in-ask-trollie"); time.sleep(3)
    serial("HX_TROLL_KEY:tab ret"); time.sleep(20)              # from Close to Review STOP
    look("clear-asks"); time.sleep(3)
    serial("HX_TROLL_KEY:tab ret")                               # to Clear STOP
    threading.Thread(target=film, daemon=True).start()
    try:
        words = tp.password(asks="Clear STOP")
        at = then()
        return {"window": words, "then": at, "off": until(off, 240)}
    finally:
        over.set()


def stop_load():
    """The points 1 to 6 and 10 of the STOP list: a backup and four writers keep the drive busy, then a quiet PC."""
    ready(); awake()
    def heavy():
        key = backup_place()
        big = Path("/home/trolltest/heavy.bin"); sh(f"dd if=/dev/urandom of={big} bs=1M count=3000; chown trolltest: {big}", 900)
        return len(key or "") > 20
    R["backup_place"] = step("heavy", heavy)
    R["load_runs"], seen = load_on(), Watched()
    R["job_started"] = job() == 0 and until(lambda: active("hx-ai-job"), 30)
    sh("systemctl start --no-block troll-backup.service"); time.sleep(40)
    R["backup_was_running"] = sh("systemctl is-active troll-backup.service")[1] in ("active", "activating")
    R["lock_before"], R["pressure"] = locked(), pressure()
    # 1 and 2. The key during a backup, with a busy drive.
    begin, first = time.monotonic(), pid_of(CORE_UNIT)
    step("timed", timed_stop)
    look("stop-pressed")
    R["notice"], R["backup_ended"] = (safe.NOTICES / "stop.json").exists(), until(lambda: not active("troll-backup.service"), 20)
    R["clear_at_once"] = answers_in(lambda: door(do="clear-stop")) if not whole() else "it was complete already"
    R["busy_complete"] = until(whole, 300) and round(time.monotonic() - begin, 1)
    R["busy_core"] = until(lambda: pid_of(CORE_UNIT) not in (0, first) and healthy(), 600) and round(time.monotonic() - begin, 1)
    look("core-back"); time.sleep(3)
    # 3 and 4. Cleared by the window on a busy PC. After that nothing may bring STOP back for four minutes.
    R["clear_by_window"] = cleared(by_window)
    if not R["clear_by_window"]["off"]:
        R["clear_the_other_way"] = cleared()
    quiet, pid = time.monotonic() + 2, fresh_job("hx-ai-two")
    time.sleep(250)
    R["came_back"], R["job_two_lives"] = seen.since(quiet), pid > 0 and os.path.exists(f"/proc/{pid}")
    look("four-minutes-later")
    # 5. A new press during a slow clear.
    R["press_before_slow_clear"] = pressed(pid)
    slow_core("10%")
    def and_again():
        tp.until(lambda: ("Clear STOP" in (w := tp.dialog()), w), 120); tp.until(lambda: ("Clear STOP" not in tp.dialog(), 1), 60)
        R["pressed_during_the_clear"] = not off()
        serial("HX_TROLL_KEY:meta_l+esc")
    t = threading.Thread(target=and_again, daemon=True); t.start()
    R["clear_with_a_new_press"] = answers_in(lambda: tp.ask_trollie("clear stop")); t.join(200)
    slow_core("")
    R["new_press_is_whole"] = until(whole, 300); time.sleep(30)
    R["new_press_stays"] = marks()
    until(healthy, 600)
    R["clear_five"] = cleared()
    load_off(); time.sleep(30)
    # 2 again, on a quiet PC. Then 6: the screen is locked while the password is asked.
    R["quiet_press"] = pressed(fresh_job("hx-ai-three"))
    def lock():
        tp.until(lambda: ("Clear STOP" in (w := tp.dialog()), w), 120); time.sleep(2)
        sh(f"loginctl lock-session {safe.seat().get('Id')}"); R["locked"] = until(lambda: locked() == "yes", 30)
    t = threading.Thread(target=lock, daemon=True); t.start()
    R["clear_while_locked"] = answers_in(lambda: tp.ask_trollie("clear stop", how="none")); t.join(200)
    R["door_while_locked"], R["still_locked"], R["locked_marks"] = door(do="clear-stop"), locked(), marks()
    look("locked"); time.sleep(3)
    sh(f"loginctl unlock-session {safe.seat().get('Id')}")
    R["unlocked"] = until(lambda: locked() == "no", 30); time.sleep(8)
    look("unlocked"); time.sleep(3)
    R["clear_after_unlock"] = cleared()
    # 10. STOP from Trollie's side, through the core.
    R["press_in_trollie"] = pressed(fresh_job("hx-ai-four"), lambda: safe.core("POST", "/api/stop", b"{}", timeout=120))
    R["clear_ten"] = cleared()
    seen.over.set()
    R["signs"], R["writers"] = seen.rows[-120:], step("who", seen.writers)[-160:]


def stop_core():
    """The points 7 and 8: a core that does not come back, in three ways, and one that was repaired. It ends with STOP on, and the host pulls the plug."""
    ready(); awake()
    drop = Path(f"/run/systemd/system/{CORE_UNIT}.d/zz-hx-broken.conf"); drop.parent.mkdir(parents=True, exist_ok=True)
    data, full = safe.CORE_LATCH.parent / "coordinator/hive.sqlite3", Path("/var/lib/hexgenie/hx-full")
    reset = f"systemctl daemon-reload; systemctl reset-failed {CORE_UNIT}; systemctl restart --no-block {CORE_UNIT}"
    def dies(on):
        if on: drop.write_text("[Service]\nExecStart=\nExecStart=/bin/sh -c 'sleep 3; exit 1'\n")
        else: drop.unlink()
        sh(reset, 120)
    def database(on):
        sh(f"systemctl stop {CORE_UNIT}", 120)
        if on: os.replace(data, f"{data}.hx-good"); data.write_bytes(b"not a database, " * 4096); shutil.chown(data, "hexgenie", "hexgenie")
        else: os.replace(f"{data}.hx-good", data)
        for end in ("-wal", "-shm"):
            (at := Path(f"{data}{end}")).exists() and at.unlink()
        sh(reset, 120)
    def no_room(on):
        if on: sh(f"fallocate -l $(( $(stat -f -c '%a*%S' {full.parent}) - 4096 )) {full}; dd if=/dev/zero of={full.parent}/hx-rest bs=4k 2>/dev/null; dd if=/dev/zero of={full.parent}/hx-more bs=1k 2>/dev/null", 600)
        else: sh(f"rm -f {full} {full.parent}/hx-rest {full.parent}/hx-more", 120)
        sh(reset, 120)
    for name, broken in (("dies", dies), ("database", database), ("full", no_room)):
        row = R[name] = {}
        try:
            pid = fresh_job("hx-ai-" + name)
            row["core_before"] = pid > 0 and healthy()
            broken(True)
            if name == "full": row["free"] = shutil.disk_usage(full.parent).free
            time.sleep(20)
            row["press"] = pressed(pid, core=False)
            time.sleep(200)
            row["still_complete"], row["core_answers"] = whole(), step("core_now", healthy) is True
            row["door"] = {k: v for k, v in door(do="state").items() if k.startswith("stop")}
            serial("HX_TROLL_KEY:meta_l+spc"); tp.until(tp.front("troll-home.desktop", "Ask Trollie"), 60); time.sleep(4)
            serial("HX_TROLL_KEY:alt+s"); time.sleep(10); look("safety-" + name); time.sleep(4); serial("HX_TROLL_KEY:esc"); time.sleep(3)
            def alone():
                typed = {}
                t = threading.Thread(target=lambda: typed.update(window=tp.password(asks="Clear STOP")), daemon=True); t.start()
                got = door(do="clear-stop-alone"); t.join(120)
                return {**got, **typed}
            row["clear_alone"] = answers_in(alone)
            time.sleep(60)
            row["marks_a_minute_later"], row["left"] = marks(), os.path.lexists(f"{safe.CORE_LATCH}.left")
            row["job_works_without_a_core"] = fresh_job("hx-ai-alone-" + name) > 0
        except Exception as exc:
            row["broken"] = repr(exc)[:300]
        finally:
            broken(False)
        row["core_back"] = until(healthy, 600)
        time.sleep(5)
        row["repaired"] = {"stopped": step("door_now", lambda: door(do="state")).get("stopped"), "marks": marks(), "left": os.path.lexists(f"{safe.CORE_LATCH}.left")}
        row["clear"] = cleared()
        row["left_after_the_clear"] = os.path.lexists(f"{safe.CORE_LATCH}.left")
        row["works_again"] = fresh_job("hx-ai-again-" + name) > 0
        sh("systemctl stop 'hx-ai-*'")
    R["last_press"] = pressed(fresh_job("hx-ai-last"))


def stop_still():
    """9. After a plug that was pulled, and after a normal restart."""
    ready()
    R["whole"], R["marks"] = until(whole, 120), marks()
    R["nothing_begins"] = job() != 0 and not active("hx-ai-job")


# ---- HIVE looks at failures by itself -------------------------------------------------------------------------------
HIVE = """
import json, sys, time
sys.path.insert(0, "/usr/libexec/hexgenie")
from kiosk_intent import NativeIntent
n = NativeIntent(); n.status()
at = "/api/self-tune/hive"
def look(): return n._exchange(at)
def act(verb):
    epoch = n.status(live_epoch=True)
    return n._exchange(at + "/" + verb, {"profile_generation": n._generation, "stop_generation": epoch})
def broken():
    plan = n._exchange("/api/comp/intent/compose", {"text": "Resize this photo to 40 by 32", "input_files": [{"name": "broken.png", "b64": "bm90IGFuIGltYWdl"}]})
    got = n._exchange("/api/comp/intent/confirm", {"proposal_id": plan["t2_proposal"]["id"], "plan_sha256": plan["plan_sha256"], "input_modality": "keyboard"})
    begin = time.monotonic()
    while (task := n._exchange("/api/comp/intent/jobs/" + got["task_id"])["task"])["state"] in ("queued", "running") and time.monotonic() - begin < 120:
        time.sleep(0.5)
    return {"model_calls": plan["model_calls"], "state": task["state"], "seconds": round(time.monotonic() - begin, 1)}
def reviewing():
    end = time.monotonic() + 200
    while time.monotonic() < end:
        row = look()
        if row["running"] or not row["pending"] and row["last_run"] != sys.argv[2]:
            return row
        time.sleep(0.02)
    return row
word = sys.argv[1]
print(json.dumps({"look": look, "broken": broken, "reviewing": reviewing}.get(word, lambda: act(word))()))
"""


def hive(word="look", *more, t=300):
    p = subprocess.run([*tp.AS, "python3", "-Bc", HIVE, word, *more], capture_output=True, text=True, timeout=t)
    return json.loads(p.stdout) if p.returncode == 0 else {"error": p.stderr[-500:]}


def core_tree():
    """Every program inside the core's service and in the AI slice, by its command line."""
    out = []
    for group in ("/sys/fs/cgroup/system.slice/hexgenie-coordinator.service", "/sys/fs/cgroup/troll.slice/troll-ai.slice"):
        for f in Path(group).rglob("cgroup.procs"):
            out += [Path(f"/proc/{p}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf8", "replace")[:160].strip() for p in f.read_text().split() if os.path.exists(f"/proc/{p}")]
    return sorted(set(out))


def hive_reviews():
    ready(); awake()
    unit, scratch = "hexgenie-coordinator.service", Path("/run/hexgenie/hive-review")
    st = scratch.stat()
    R["scratch"] = {"mode": oct(st.st_mode & 0o7777), "owner": st.st_uid == os.stat("/var/lib/hexgenie").st_uid, "empty": not list(scratch.iterdir())}
    R["group"] = Path(f"/proc/{pid_of(unit)}/cgroup").read_text().strip()
    R["at_first"], R["before"] = step("first_look", hive), core_tree()
    R["on"] = hive("enable")
    R["failed"] = [hive("broken"), hive("broken")]
    R["waiting"] = hive()
    programs = set()
    def note():
        while "reviewed" not in R:
            programs.update(core_tree()); time.sleep(0.2)
    threading.Thread(target=note, daemon=True).start()
    until(lambda: hive().get("processed") == 2, 400)
    R["reviewed"] = hive()
    time.sleep(150)                                                # two more quiet beats
    R["same_later"] = hive()
    R["new_programs"] = sorted(programs - set(R["before"]))
    # Her page, by keyboard.
    serial("HX_TROLL_KEY:meta_l+spc"); tp.until(tp.front("troll-home.desktop", "Ask Trollie"), 40); time.sleep(3)
    serial("HX_TROLL_KEY:h i v e ret"); time.sleep(8); look("hive-page"); time.sleep(4)
    serial("HX_TROLL_KEY:esc"); time.sleep(3)
    # STOP in the middle of one. The core gets little time, so there is a middle.
    sh(f"systemctl set-property --runtime {unit} CPUQuota=15%")
    R["asked_for_another"] = hive("run")
    caught = hive("reviewing", R["same_later"].get("last_run", ""))
    R["caught_in_the_middle"], pid = caught.get("running") is True, pid_of(unit)
    R["stop"] = safe.ask_stop("stop")
    R["down"] = until(lambda: marks() == [True, True] and not os.path.exists(f"/proc/{pid}"), 60)
    sh(f"systemctl set-property --runtime {unit} CPUQuota=")
    until(healthy, 600); time.sleep(130)
    R["under_stop"] = {"scratch": [p.name for p in scratch.iterdir()], "row": stored()}
    until(lambda: safe.ask_stop("state").get("complete") is True, 60)
    R["clear"] = tp.ask_trollie("clear stop")
    was = R["same_later"].get("last_run")
    until(lambda: (r := hive()).get("last_run") not in (None, was) and not r.get("pending"), 400)
    R["after_stop"] = hive()
    # The same with a core that just dies.
    hive("run"); sh(f"systemctl set-property --runtime {unit} CPUQuota=15%")
    caught = hive("reviewing", R["after_stop"].get("last_run", ""))
    R["caught_before_the_crash"] = caught.get("running") is True
    os.kill(pid_of(unit), signal.SIGKILL)
    sh(f"systemctl set-property --runtime {unit} CPUQuota=")
    time.sleep(5); until(healthy, 600)
    until(lambda: (r := hive()).get("last_run") not in (None, R["after_stop"].get("last_run")) and "Queued" not in r.get("message", "Queued"), 400)
    R["after_crash"], R["scratch_at_end"] = hive(), [p.name for p in scratch.iterdir()]
    # Another adult has nothing on, and a child sees nothing.
    def others():
        first, out = tp.core("GET", "/api/profiles")["active_profile"]["id"], {}
        for kind in ("adult", "child"):
            pid = tp.core("POST", "/api/profiles", {"kind": kind, "name": "HX " + kind})["profile"]["id"]
            tp.core("POST", "/api/profiles/switch", {"profile_id": pid})
            out[kind] = hive()
            out[kind + "_core"] = answers_in(lambda: tp.core("GET", "/api/self-tune/hive"))[0]
            tp.core("POST", "/api/profiles/switch", {"profile_id": first})
        return out
    step("others", others)
    R["forgotten"], R["off"] = hive("clear"), hive("disable")
    sh(f"systemctl restart {unit}", 180); until(healthy, 600)
    R["after_restart"] = hive()


def stored():
    """The rows about HIVE in the core's own database: under STOP nobody may ask the core for them. Read from a copy."""
    out = []
    for p in Path("/var/lib/hexgenie").rglob("*.sqlite*"):
        if p.name.endswith((".sqlite", ".sqlite3")):
            try:
                with sqlite3.connect(f"file:{p}?mode=ro", uri=True) as db:
                    out += [json.loads(v) for v, in db.execute("select value from kv where key glob 'idle-review/*'")]
            except sqlite3.Error:
                pass
    return [{k: r.get(k) for k in ("enabled", "last", "requested", "processed")} | {"facts": len(r.get("facts", []))} for r in out]


# ---- copying from Windows ------------------------------------------------------------------------------------------
INBOX = Path("/home/trolltest/From Windows")


def inbox():
    """Everything in the folder: what it is, and what is in it."""
    return {p.name: "link to " + os.readlink(p) if p.is_symlink() else [p.stat().st_size, p.read_bytes()[:40].decode("latin-1")] for p in sorted(INBOX.iterdir())}


def copy_a():
    ready()
    src = Path("/home/trolltest/windows-side"); src.mkdir(); INBOX.mkdir(exist_ok=True)
    (src / "photo.jpg").write_text("new"); (src / "notes.txt").write_text("new"); (src / "both.bin").write_bytes(b"B" * 30_000_000)
    (INBOX / "photo.jpg").write_text("mine"); (INBOX / "photo.jpg.part").write_text("mine too"); (INBOX / ".photo.jpg.part").write_text("mine too")
    precious = Path("/home/trolltest/precious.txt"); precious.write_text("precious"); (INBOX / "notes.txt").symlink_to(precious)
    (src / "large.iso").touch(); os.truncate(src / "large.iso", 6 << 30)
    sh(f"chown -hR trolltest: '{INBOX}' {src} {precious}")
    tool = ["env", "HOME=/home/trolltest", "/usr/libexec/hexgenie/troll-copy.py"]
    def timed(name):
        """Each waits until the drive has it, and the drive may be busy with the spare copy. Every half second: what does it wait for?"""
        waits, over = {}, threading.Event()
        def look():
            while not over.wait(0.5):
                for pid in sh("pgrep -f '[t]roll-copy.py'")[1].split():
                    try:                                           # the program itself, or the one it started (a message on the desktop)
                        kids = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
                        at = [Path(f"/proc/{p}/comm").read_text().strip() + ":" + Path(f"/proc/{p}/wchan").read_text() for p in (kids or [pid])]
                    except OSError:
                        continue
                    waits[" ".join(at)] = waits.get(" ".join(at), 0) + 0.5
        watch = threading.Thread(target=look); watch.start()
        disk = lambda: [int(r.split()[9]) >> 11 for r in Path("/proc/diskstats").read_text().splitlines() if re.fullmatch(r"nvme\d+n\d+|[sv]d[a-z]", r.split()[2])]
        begin = disk(), sh("systemctl is-active troll-spare.service")[1].strip()
        got, seconds = answers_in(lambda: tp.tried([*tool, str(src / name)], tp.PERSON, t=600))
        over.set(); watch.join()
        return {**got, "seconds": seconds, "waited_for": waits, "all_drives_wrote_mib": [b - a for a, b in zip(begin[0], disk())], "spare_copy": [begin[1], sh("systemctl is-active troll-spare.service")[1].strip()]}
    R["copied"] = [timed(n) for n in ("photo.jpg", "notes.txt")]
    two = [threading.Thread(target=lambda: R.setdefault("at_once", []).append(tp.tried([*tool, str(src / "both.bin")], tp.PERSON, t=300))) for _ in range(2)]
    [t.start() for t in two]; [t.join() for t in two]
    R["precious_kept"] = precious.read_text() == "precious"
    sh("sync"); R["inbox"] = inbox()
    free = lambda: shutil.disk_usage(INBOX).free
    before = free()
    threading.Thread(target=lambda: tp.tried([*tool, str(src / "large.iso")], tp.PERSON, t=900), daemon=True).start()
    R["large_copy_under_way"] = until(lambda: before - free() > 300 << 20, 120) and sh("pgrep -f troll-copy.py")[0] == 0


def copy_b():
    ready()
    R["inbox"] = inbox()
    R["precious_kept"] = Path("/home/trolltest/precious.txt").read_text() == "precious"


def neither():
    """Neither copy counts as good any more, as after two broken updates."""
    ready()
    tp.until(lambda: (sh("systemctl is-active troll-spare.service")[1] not in ("active", "activating"), 1), 1800)
    safe.part("troll-spare").set_env("A_OK=0", "B_OK=0")
    R["env"] = safe.grub_env()


def stop_b():
    ready()
    R["still_stopped"] = marks() == [True, True]
    R["refused_after_restart"] = job() != 0 and not active("hx-ai-job")
    R["download_door_shut"] = not active("troll-scout.socket")
    R["power_loss_noticed"] = "power-lost:power" in kinds()
    sh(f"id {OTHER} || useradd -p '*' -M -d /nonexistent -s /bin/sh {OTHER}")
    permit = f"permit {safe.ask_stop('state').get('id')} {safe.seat().get('Id')}"     # what only the helper may say, after the password
    R["other_account"] = tell("/run/troll-stop/sock", permit, OTHER)
    R["owner_without_password"] = tell("/run/troll-stop/sock", permit)
    R["old_word"] = tell("/run/troll-stop/sock", "clear")
    R["owner_is_heard"] = tell("/run/troll-stop/sock", "state")
    os.unlink(safe.CORE_LATCH)                                     # as a core that wants to free itself would
    time.sleep(5)
    R["core_cannot_free_itself"] = until(lambda: marks() == [True, True], 20)
    with_password()
    R["works_again"] = job() == 0 and until(lambda: active("hx-ai-job"), 20)
    R["download_door_open"] = until(lambda: active("troll-scout.socket"), 30)


# ---- one part at a time --------------------------------------------------------------------------------------------
def kill():
    ready()
    units = {"core": lambda: pid_of("hexgenie-coordinator.service"), "trollie": tp.main_pid, "network": lambda: pid_of("NetworkManager.service"), "desktop": shell_pid}
    time.sleep(200)                                                # the watchdog gives every part a quiet first time
    def freeze(name, seconds, others=tuple(units)):
        before = {k: f() for k, f in units.items()}
        os.kill(before[name], signal.SIGSTOP)
        t = time.monotonic()
        back = until(lambda: units[name]() not in (0, before[name]), seconds)
        took = round(time.monotonic() - t)
        time.sleep(30)
        after = {k: f() for k, f in units.items()}
        return {"back": back, "seconds": took, "others_untouched": all(after[k] == before[k] for k in others if k != name), "written_down": f"restarted:{name}" in kinds()}
    dev = sh("ip -o route get 1.1.1.1 | sed 's/.* dev \\([^ ]*\\).*/\\1/'")[1]
    def cable():
        nm = units["network"]()
        sh(f"ip link set {dev} down"); time.sleep(150)
        same = units["network"]() == nm and "restarted:network" not in kinds()
        sh(f"ip link set {dev} up")
        return {"dev": dev, "left_alone": same}
    step("cable", cable)
    for name in ("core", "trollie", "network"):
        step(name, lambda: freeze(name, 400))
    def killed():
        p = units["core"](); os.kill(p, signal.SIGKILL)
        return until(lambda: units["core"]() not in (0, p) and safe.core("GET", "/api/health")[0] == 200, 300)
    step("core_killed", killed)
    def recording():
        own("obs"); p = shell_pid(); os.kill(p, signal.SIGSTOP)
        left = until(lambda: "left-alone-obs:desktop" in kinds(), 700)
        time.sleep(60)
        row = {"left_alone": left and shell_pid() == p and owns("obs")}
        os.kill(p, signal.SIGCONT); sh(f"pkill -u {UID} -x obs"); time.sleep(60)
        return row
    step("desktop_with_obs", recording)
    step("desktop", lambda: freeze("desktop", 700, ("core", "network")))              # Trollie lives in the desktop and starts again with it
    R["desktop_draws"] = until(safe.part("troll-health").shell_drawing, 200)
    def gives_up():
        for _ in range(6):
            p = units["network"]()
            if p:
                os.kill(p, signal.SIGSTOP)
            if until(lambda: "gave-up:network" in kinds(), 5):
                break
            until(lambda: units["network"]() not in (0, p) or "gave-up:network" in kinds(), 400)
        return {"gave_up": "gave-up:network" in kinds(), "offers_safe_screen": "safe screen" in safe.load(safe.NOTICES / "watch-network.json").get("text", "")}
    step("limit", gives_up)


# ---- the screen ----------------------------------------------------------------------------------------------------
def basic():
    ready()
    R["cmdline"] = "troll.graphics=basic" in Path("/proc/cmdline").read_text().split()
    R["draws"] = safe.part("troll-health").shell_shown()
    R["said"] = until(lambda: (safe.NOTICES / "graphics.json").exists(), 60)
    R["shown"] = "asic screen" in tp.messages()
    R["page"] = step("state", lambda: door(do="state")).get("graphics")
    R["try_again"] = step("reply", lambda: door(do="graphics-card"))


# ---- updates -------------------------------------------------------------------------------------------------------
def fetch(to, flip=False):
    """The update file from the plain drive the host made: 1 MiB with its size and the public certificate, then the file."""
    dev = Path("/dev/disk/by-id").glob("*TROLLUPDATE*")
    dev = sorted(p for p in dev if "part" not in p.name)[0]
    with open(dev, "rb") as f:
        head = json.loads(f.read(1 << 20).rstrip(b"\0"))
        left = head["size"]
        with open(to, "wb") as g:
            while left:
                part = f.read(min(left, 4 << 20)); g.write(part); left -= len(part)
    if flip:
        with open(to, "r+b") as g:
            g.seek(-100, 2); b = g.read(1); g.seek(-100, 2); g.write(bytes([b[0] ^ 1]))
    sh(f"chown trolltest: {to}")
    return head


def update_in():
    ready()
    tp.until(lambda: (sh("systemctl is-active troll-spare.service")[1] not in ("active", "activating"), 1), 1800)
    down = Path("/home/trolltest/Downloads"); down.mkdir(exist_ok=True); sh(f"chown trolltest: {down}")
    Path("/home/trolltest/kept-over-update.txt").write_text("same")
    file = str(down / "new.raucb")
    head = fetch(file, flip=True)
    R["off"] = door(do="update-check")
    Path("/etc/rauc/proof-keyring.pem").write_text(head["cert"])
    with open("/etc/rauc/system.conf", "a") as f:
        f.write("\n[keyring]\npath=proof-keyring.pem\ncheck-purpose=codesign\n")
    sh("systemctl restart rauc.service")
    R["damaged"] = door(do="update-check")
    fetch(file)
    R["genuine"] = door(do="update-check")
    R["version_before"] = safe.part("troll-update").version_of()
    R["without_a_yes"] = sh("systemctl start troll-update.service", 7000)[0] != 0 and safe.load(safe.STATE / "update.json").get("state") == "failed"
    safe.save(safe.part("troll-update").APPROVED, {"version": R["genuine"].get("version")})      # what the password window leaves behind
    R["install"] = sh("systemctl start troll-update.service", 7000)[0]
    R["state"] = safe.load(safe.STATE / "update.json")
    R["grub"] = safe.grub_env()
    R["again"] = safe.slot()


def update_after():
    ready()
    R["slot"] = safe.slot()
    R["version"] = safe.part("troll-update").version_of()
    until(lambda: safe.load(safe.STATE / "update.json").get("state") in ("done", "undone"), 900)
    R["state"] = safe.load(safe.STATE / "update.json").get("state")
    R["said"] = safe.load(safe.NOTICES / "update.json")
    R["file_kept"] = Path("/home/trolltest/kept-over-update.txt").read_text() == "same"


# ---- backup and restore --------------------------------------------------------------------------------------------
DATA = Path("/home/trolltest/proof-data")


def picture_of(root):
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        st = p.lstat()
        h.update(f"{p.relative_to(root)}\0{st.st_mode}\0{st.st_uid}\0".encode())
        h.update(os.readlink(p).encode() if p.is_symlink() else p.read_bytes() if p.is_file() else b"")
    return h.hexdigest()


def accounts():
    """Who this PC belongs to and how they log in: every line of the person, one more account, and the owner's note."""
    lines = [r for f in ("/etc/passwd", "/etc/shadow", "/etc/group") for r in Path(f).read_text().splitlines() if r.startswith(("trolltest:", "hxwho:"))]
    return hashlib.sha256(json.dumps([lines, safe.load(safe.STATE / "owner.json")]).encode()).hexdigest()


NEWER = {"home": Path("/home/trolltest/newer-than-the-backup.txt"), "hexgenie": Path("/var/lib/hexgenie/hx-newer"), "var": Path("/var/lib/hx-newer")}


def newer():
    """Which of the four parts hold what was made after the backup."""
    return sorted([k for k, p in NEWER.items() if p.exists()] + ["etc"] * ("\nhxnewer:" in Path("/etc/passwd").read_text()))


def backed(start):
    """One backup by the unit itself, not by the tool called from here: started, seen in its slice, stored anew."""
    status, unit = lambda: safe.load(safe.STATE / "backup-status.json"), "troll-backup.service"
    before, groups = status().get("last_try") or 0, set()
    time.sleep(1.5)                                                # the times are whole seconds
    row = {"said": start()}
    def over():
        shown = dict(r.split("=", 1) for r in safe.run("systemctl", "show", "-p", "ActiveState,ControlGroup", unit)[1].splitlines() if "=" in r)
        if shown.get("ControlGroup"):
            groups.add(shown["ControlGroup"])
        return (status().get("last_try") or 0) > before and shown.get("ActiveState") in ("inactive", "failed")
    row["over"], row["groups"], row["status"] = until(over, 3000), sorted(groups), status()
    row["stored"] = (row["status"].get("last_stored") or 0) > before and row["status"].get("result") in ("ok", "partial")
    row["wish_over"] = not any((safe.STATE / "backup" / n).exists() for n in ("now", "now.begun"))
    row["log"] = sh(f"journalctl -b -o cat --no-pager -u {unit} | tail -12")[1]
    return row


def backup_place():
    """Backups go to the drive the host attached. Returns the key."""
    tool = str(safe.HERE / "troll-backup.py")
    drives = json.loads(safe.run(tool, "drives", timeout=300)[1].splitlines()[-1])["drives"]
    R["drives"] = drives
    mine = [d for d in drives if "PROOFBACKUP" in d["name"] and not d["problem"]]
    R["one_place"] = len(mine) == 1
    got = json.loads(safe.run(tool, "setup", mine[0]["uuid"], "", timeout=900)[1].splitlines()[-1])
    R["key"] = got.get("recovery_key")                             # a throwaway key of a virtual PC
    paper = lambda key: json.loads(safe.run(tool, "confirm", "--new", timeout=900, input=key + "\n")[1].splitlines()[-1])
    R["waits_for_the_paper"] = safe.run(tool, "now", timeout=900)
    R["not_the_paper"] = paper(R["key"][:-1] + ("2" if R["key"][-1] != "2" else "3"))
    R["paper"] = paper(R["key"])
    return R["key"]


def backup_make():
    ready()
    R["who_made"] = sh("useradd -M -d /nonexistent -s /usr/sbin/nologin -p '$6$hx$' hxwho", 600)[0] == 0
    (DATA / "deep/Grüße").mkdir(parents=True)
    for n in range(40):
        (DATA / f"deep/file {n}").write_bytes(os.urandom(300_000))
    (DATA / "deep/Grüße/empty").touch(); (DATA / "link").symlink_to("deep"); (DATA / "deep/file 1").chmod(0o600)
    sh(f"chown -R trolltest: {DATA}")
    live, done = "/home/trolltest/live.sqlite", threading.Event()
    def writer():
        db = sqlite3.connect(live); db.execute("pragma journal_mode=wal"); db.execute("create table t(a, b)")
        while not done.is_set():
            with db:
                db.execute("insert into t values (1, randomblob(4000))"); db.execute("insert into t values (2, randomblob(4000))")
            time.sleep(0.4)                                        # a moment without a change, or no copy can be known to be good
    threading.Thread(target=writer, daemon=True).start()
    tool = str(safe.HERE / "troll-backup.py")
    backup_place()
    R["by_service"] = backed(lambda: safe.run("systemctl", "start", "--no-block", "troll-backup.service"))      # as the timer does
    R["by_page"] = backed(lambda: door(do="backup-now"))                                                      # "Back up now"
    R["run"] = safe.run(tool, "now", timeout=3000)
    done.set()
    R["status"] = safe.load(safe.STATE / "backup-status.json")
    R["hash"], R["machine"], R["accounts"], R["newer"] = picture_of(DATA), Path("/etc/machine-id").read_text().strip(), accounts(), newer()
    # A second key that nobody confirms, and then the plug is pulled: from now on both of them have to work.
    R["key2"] = json.loads(safe.run(tool, "newkey", timeout=900)[1].splitlines()[-1]).get("recovery_key")


def backup_check():
    R["core_up"] = until(lambda: safe.core("GET", "/api/health")[1].get("ok") is True, 600)
    R["owner"] = until(lambda: safe.owner_uid() == UID, 120)
    R["hash"], R["machine"] = step("tree", lambda: picture_of(DATA)), Path("/etc/machine-id").read_text().strip()
    def database():
        db = sqlite3.connect("/home/trolltest/live.sqlite")
        one, two = (db.execute("select count(*) from t where a=?", (n,)).fetchone()[0] for n in (1, 2))
        return {"check": db.execute("pragma integrity_check").fetchone()[0], "rows": one, "whole": one == two}
    step("database", database)
    def off_drive():
        at = Path("/run/hx-look"); at.mkdir(exist_ok=True)
        sh(f"mount -o ro LABEL=PROOFBACKUP {at}")
        copies = list(at.glob("Troll OS files */trolltest/proof-data/deep/file 7"))
        return {"copied_off": bool(copies) and copies[0].read_bytes() == (DATA / "deep/file 7").read_bytes(), "report": len(list(at.glob("Troll OS report *.txt")))}
    step("off_drive", off_drive)
    step("accounts", accounts); step("newer", newer)
    for p in NEWER.values():
        p.write_text("only here")
    if "etc" not in newer():
        sh("useradd -M -d /nonexistent -s /usr/sbin/nologin hxnewer")
    R["marked"] = newer() == ["etc", "hexgenie", "home", "var"]
    sh("sync")


# ---- crash, sleep --------------------------------------------------------------------------------------------------
def crash():
    R["pstore"] = sh("cat /sys/module/pstore/parameters/backend")[1]
    time.sleep(20)
    serial("HX_SAFETY:" + json.dumps(R)); sh("sync")
    Path("/proc/sysrq-trigger").write_text("c")
    time.sleep(120)


def crash_after():
    ready()
    R["events"] = kinds()
    files = sorted((safe.STATE / "crashes").glob("*.txt"))
    R["report"] = files[-1].read_text()[:400] if files else None
    R["page"] = [e["what"] for e in door(do="state").get("events", [])]


def sleep():
    ready()
    boot, core = Path("/proc/sys/kernel/random/boot_id").read_text(), pid_of("hexgenie-coordinator.service")
    R["job"] = job() == 0 and until(lambda: active("hx-ai-job"), 20)
    gap = lambda: time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()
    before = gap()
    serial("HX_SAFETY_SLEEP:")
    R["suspend"] = sh("systemctl suspend", 200)
    R["slept"] = until(lambda: gap() - before > 5, 300)
    R["job_gone"] = not active("hx-ai-job")
    R["not_stopped"] = marks() == [False, False]                   # nothing was running for Trollie, so nobody has to clear anything
    R["same_start"] = Path("/proc/sys/kernel/random/boot_id").read_text() == boot
    R["core_answers"] = until(lambda: safe.core("GET", "/api/health")[1].get("ok") is True, 200)
    R["download_door_open"] = until(lambda: active("troll-scout.socket"), 60)
    R["new_work"] = job() == 0 and until(lambda: active("hx-ai-job"), 20)
    serial("HX_TROLL_KEY:meta_l+esc")
    R["stop_works"] = until(lambda: all(marks()) and not active("hx-ai-job"), 60)


# ---- STOP and its clear on a busy PC --------------------------------------------------------------------------------
RAN, CLEARING_AT = Path("/run/hx-ran"), Path("/run/hexgenie/STOP.clearing")


def ai_pids():
    out = set()
    for unit in ("troll.slice/troll-ai.slice", "system.slice/" + CORE_UNIT):
        for f in Path("/sys/fs/cgroup", unit).rglob("cgroup.procs"):
            try: out |= {int(x) for x in f.read_text().split()}
            except OSError: pass
    return out


def name_of(pid):
    try: return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf8", "replace")[:70]
    except OSError: return "gone"


def by_trollie():
    try: return safe.core("POST", "/api/stop", b"{}", timeout=120)[0]
    except Exception as exc: return repr(exc)


def press_again():
    """STOP by the keys, until the new core answers."""
    old, begin = pid_of(CORE_UNIT), time.monotonic()
    serial("HX_TROLL_KEY:meta_l+esc")
    row = {"whole": until(whole, 200), "new_core": until(lambda: pid_of(CORE_UNIT) not in (0, old) and healthy(), 400)}
    return {**row, "seconds": round(time.monotonic() - begin, 1)}


CLEARS = [0]
def watched_clear(seconds=60, then=lambda: None):
    """One clear by the window, with every change of every sign from before it until `seconds` after it. then(): right after the password.
    On a busy PC a key can get lost before the password is asked: then nothing was cleared and it is pressed once more, which is written down."""
    until(healthy, 300)
    if off(): press_again()
    tries, when = [], []
    def yes(): when.append(int(time.time()) - 2); return then()
    for _ in range(2):
        seen = Watched(); row = by_window(yes); at = time.monotonic(); tries.append("Clear STOP" in str(row["window"]))
        if tries[-1] or row["off"]: break
        seen.over.set(); serial("HX_TROLL_KEY:esc"); time.sleep(3)
    time.sleep(5); look("after-clear-" + "abcdefghijklmnopqrst"[CLEARS[0]]); CLEARS[0] += 1
    until(lambda: time.monotonic() - at > seconds, seconds + 10); seen.over.set()
    row.update(asked=tries, signs=seen.rows, still_off=off(), late=seen.since(at), clearing_left=os.path.lexists(CLEARING_AT), writers=seen.writers()[-60:])
    if not row["still_off"]:                                      # the core's own words from the password on, and what its mark says
        row["journal"] = sh(f"journalctl --no-pager -o short-precise -u {CORE_UNIT} -u troll-stop -u troll-stop-fallback -u troll-stop-keys --since @{when[-1] if when else int(time.time()) - 120}")[1][-6000:]
        row["mark_says"] = step_quiet(lambda: safe.CORE_LATCH.read_text().splitlines()[:1])
    serial("HX_TROLL_KEY:esc"); time.sleep(3)
    return row


def step_quiet(fn):
    try: return fn()
    except Exception as exc: return repr(exc)


def heavy_file(name, count):
    big = Path("/home/trolltest", name); return sh(f"dd if=/dev/urandom of={big} bs=1M count={count} && chown trolltest: {big}", 900)[0] == 0


def stop_clear():
    """Eight clears on a busy PC, one where the core is killed in the middle, and one after that."""
    ready(); awake()
    step("quiet_clear", lambda: watched_clear(240))
    R["backup_place"] = step("place", lambda: len(backup_place() or "") > 20) is True and heavy_file("heavy.bin", 3000)
    R["load_runs"] = load_on(); sh("systemctl start --no-block troll-backup.service"); time.sleep(40)
    R["pressure"] = pressure()
    for n in "abcdefgh": step("clear_" + n, watched_clear)
    def dies():
        time.sleep(1); p = pid_of(CORE_UNIT); row = {"marks": marks(), "clearing": os.path.lexists(CLEARING_AT)}; os.kill(p, signal.SIGKILL); return row
    step("clear_core_killed", lambda: watched_clear(200, dies)); R["after_the_kill"] = [marks(), whole(), os.path.lexists(CLEARING_AT)]
    step("clear_after_the_kill", watched_clear)


def real_jobs(how, seconds=25):
    """STOP on a busy PC. What begins after it: jobs with the conditions every unit of the product has, jobs without them (which are only
    ended), the real services, and a real action of the Safety page."""
    pid = fresh_job("hx-gap"); heavy_file("heavy2.bin", 1500); sh("systemctl start --no-block troll-backup.service")
    busy = until(lambda: sh("systemctl is-active troll-backup.service")[1].strip() in ("active", "activating"), 30); time.sleep(6)
    RAN.unlink(missing_ok=True); seen, before, lives, end = Watched(), ai_pids(), {}, threading.Event(); asks, nows, asked, said, workers = [], [], [], [], []
    conditions = [x for p in map(str, safe.MARKS) for x in ("-p", f"ConditionPathExists=!{p}")]
    wish = Path("/var/lib/troll-os/backup/now"); wished = lambda: wish.stat().st_mtime_ns if wish.exists() else None; was = wished()
    keys = when_pressed() if how == "keys" else []
    def look_pids():
        while not end.is_set():
            at, here = time.monotonic(), ai_pids()
            for p in here - before - set(lives): lives[p] = [at, None, name_of(p)]
            for p in lives:
                if lives[p][1] is None and p not in here: lives[p][1] = at
            if wished() != was and not nows: nows.append(at)
            time.sleep(0.02)
    def one(kind, n):
        safe.run("systemd-run", "--unit", f"hx-{kind}-{n}", "--slice", "troll-ai.slice", "--collect", *(conditions if kind == "cond" else []),
                 "sh", "-c", f"read u r </proc/uptime; echo {kind} {n} $u >> {RAN}; exec sleep 9000")
    def service(unit):
        sh("systemctl reset-failed " + unit); asked.append(unit); sh("systemctl start --no-block " + unit)
    def act(wait):
        time.sleep(wait); at = time.monotonic(); asks.append([at, *answers_in(lambda: door(do="backup-now"))])
    def go(fn, *args):
        workers.append(threading.Thread(target=fn, args=args, daemon=True)); workers[-1].start()
    row = {"pressure": pressure(), "backup_runs": busy}
    threading.Thread(target=look_pids, daemon=True).start(); began = time.monotonic()
    if how == "keys": serial("HX_TROLL_KEY:meta_l+esc"); until(lambda: keys, 60)
    else: go(lambda: said.append(by_trollie()))
    zero = keys[0] if keys else began; n = 0
    go(act, 0.05); go(act, 0.5)
    while time.monotonic() - zero < seconds:
        go(one, "cond", n); go(one, "bare", n); go(service, "troll-backup.service"); go(service, "troll-models.service"); n += 1; time.sleep(0.5)
    for w in workers: w.join(120)
    row["whole"] = until(whole, 120); time.sleep(2); end.set(); seen.over.set(); r = lambda t: t and round(t - zero, 2)
    ran = [l.split() for l in RAN.read_text().splitlines()] if RAN.exists() else []
    text = subprocess.run(["journalctl", "-b", "-o", "json", "--no-pager", "-u", "troll-backup.service", "-u", "troll-models.service", "-n", "900"], capture_output=True, text=True).stdout      # sh() would cut it
    lines = [json.loads(l) for l in text.splitlines() if l.startswith("{")]
    lines = [[r(int(l["__MONOTONIC_TIMESTAMP"]) / 1e6), l.get("UNIT"), str(l["MESSAGE"])[:110]] for l in lines if int(l["__MONOTONIC_TIMESTAMP"]) / 1e6 > zero]
    row.update(pressed=bool(keys) or how != "keys", tries=n, signs=[[round(t + seen.began - zero, 2), k] for t, k in seen.rows][:12], ran={k: [round(float(u) - zero, 2) for a, _, u in ran if a == k] for k in ("cond", "bare")},
               asked=len(asked), journal=len(lines), begun=[l for l in lines if l[2].startswith(("Starting", "Started"))], action=[[r(a), g, t] for a, g, t in sorted(asks, key=lambda x: x[0])],
               wish_written=[r(t) for t in nows], trollie=said, job_gone=not os.path.exists(f"/proc/{pid}"), lived=[[r(a), b and round(b - a, 2), w] for a, b, w in sorted(lives.values()) if a > zero],
               left=sh("systemctl list-units --plain --no-legend 'hx-cond*' 'hx-bare*' 'hx-gap*'")[1].splitlines())
    return row


def stop_gap():
    """What still begins after STOP: by the keys, and by Trollie's own button."""
    ready(); awake(); R["backup_place"] = step("place", lambda: len(backup_place() or "") > 20) is True and heavy_file("heavy.bin", 3000)
    R["load_runs"] = load_on(); time.sleep(20)
    step("by_keys", lambda: real_jobs("keys")); until(healthy, 300)
    step("clear_keys", lambda: watched_clear(20)); until(healthy, 300)
    step("by_trollie", lambda: real_jobs("trollie")); until(healthy, 300)
    step("clear_trollie", lambda: watched_clear(20))


def stop_gap_safe():
    """The same in the safe screen."""
    R["core_up"], R["was_off"] = until(healthy, 600), off(); time.sleep(30)
    R["load_runs"] = load_on(); time.sleep(20)
    step("in_safe", lambda: real_jobs("keys")); look("safe-real"); time.sleep(5)


PARTS = {"stop-load": stop_load, "stop-clear": stop_clear, "stop-gap": stop_gap, "stop-gap-safe": stop_gap_safe, "stop-core": stop_core, "stop-still": stop_still, "hive": hive_reviews, "stop-time": stop_time, "stop-answers": stop_answers, "stop-a": stop_a, "stop-b": stop_b, "stop-c": stop_c, "stop-d": stop_d, "stop-e": stop_e, "copy-a": copy_a, "copy-b": copy_b, "neither": neither, "kill": kill, "no-picture": basic, "update-in": update_in, "update-after": update_after,
         "backup-make": backup_make, "backup-check": backup_check, "crash": crash, "crash-after": crash_after, "sleep": sleep}


def main():
    found = re.search(rb"troll-safety=([a-z-]+)", tp.wanted())
    word = found[1].decode() if found else ""
    if sys.argv[1:] == ["picture"]:
        basic_now = "troll.graphics=basic" in Path("/proc/cmdline").read_text().split()
        return int(word == "never-picture" or word == "no-picture" and not basic_now)
    if sys.argv[1:] == ["safe-screen"] and word not in PARTS:
        return 0                                                   # the usual proof needs the desktop
    if not word:
        os.execv(HERE / "troll-proof.py", ["troll-proof.py"])
    if word not in PARTS:
        return 0                                                   # the host only watches this start
    sh("dmesg -n 1")
    try:
        PARTS[word]()
    except Exception as exc:
        R["broken"] = repr(exc)[:300]
    serial("HX_SAFETY:" + json.dumps(R))
    if word not in ("stop-a", "stop-c", "stop-core", "copy-a", "backup-make"):  # there the host pulls the plug
        time.sleep(5); sh("systemctl poweroff")
    return 0


if __name__ == "__main__":
    sys.exit(main())
