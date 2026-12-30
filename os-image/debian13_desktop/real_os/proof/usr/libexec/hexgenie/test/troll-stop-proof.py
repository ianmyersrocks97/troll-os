#!/usr/bin/python3 -IB
"""Virtual-machine test only: who gets an answer from the STOP service, what the Safety page starts, and a guard that froze.

  /usr/libexec/hexgenie/test/troll-stop-proof.py        as root, with STOP off and the owner at the screen (troll-door.py). It takes about two minutes and LEAVES STOP ON.

It judges itself: one line HX_TROLL_STOP_PROOF:{"pass", "failed", "facts"} on the serial port, and exit code 0 only when every check
passed. A missing tool, a time limit or an error is a failed check.
"""
import json
import os
import pwd
import select
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import troll_safe as safe  # noqa: E402

GUARD, SLICE = "troll-stop-fallback.service", Path("/sys/fs/cgroup/troll.slice/troll-ai.slice")
SAY = """import socket, sys
s = socket.socket(socket.AF_UNIX); s.settimeout(20); s.connect("/run/troll-stop/sock"); s.sendall(sys.argv[1].encode() + b"\\n")
print(s.recv(4096).decode().strip() or '"no answer"')"""
checks, facts = {}, {}


def show(unit, what):
    return subprocess.run(["systemctl", "show", "-P", what, unit], capture_output=True, text=True, timeout=30, check=True).stdout.strip()


def until(what, seconds):
    end = time.monotonic() + seconds
    while not (got := what()) and time.monotonic() < end:
        time.sleep(0.1)
    return got


def pinned(pid, still):
    """A handle of exactly this process. A number alone can be 0, which means everybody around the caller, or belong to somebody else
    by now. still(): it is asked after the handle is there, so the answer is about the same process."""
    if type(pid) is not int or pid <= 1 or pid == os.getpid():
        raise RuntimeError(f"no process to look at: {pid!r}")
    fd = os.pidfd_open(pid)
    if not still():
        os.close(fd)
        raise RuntimeError(f"process {pid} changed in the meantime")
    return fd


def answers():
    """The STOP service has no right to signal the owner's programs. It must answer them all the same."""
    owner = json.loads(Path("/var/lib/troll-os/owner.json").read_text())["name"]
    for who in ("root", owner, "hexgenie"):
        groups = ["--groups", "trollstop"] if who == "hexgenie" else ["--init-groups"]      # as its own unit gives it
        say = lambda word: json.loads(subprocess.run(["setpriv", "--reuid", who, "--regid", str(pwd.getpwnam(who).pw_gid), *groups, "--", "/usr/bin/python3", "-IBc", SAY, word], capture_output=True, text=True, timeout=60, check=True).stdout)
        kind = "owner" if who == owner else who
        facts[kind] = say("state")
        checks[kind + "_hears_the_state"] = facts[kind].get("ok") is True and facts[kind].get("stopped") is False
        checks[kind + "_hears_a_no"] = say("clear") == {"ok": False}
    checks["still_no_stop"] = not safe.stopped()


def frozen_guard():
    pid, life = lambda: int(show(GUARD, "MainPID")), lambda: int(show(GUARD, "WatchdogTimestampMonotonic"))      # its last sign of life
    first = pid()
    guard = pinned(first, lambda: pid() == first)
    try:
        time.sleep(40)
        checks["a_guard_that_lives_is_left_alone"] = pid() == first
        if not checks["a_guard_that_lives_is_left_alone"]:
            return                        # another one runs now, and nothing is known about it
        signal.pidfd_send_signal(guard, signal.SIGSTOP)
    finally:
        os.close(guard)
    begun = time.monotonic()
    checks["a_frozen_guard_is_begun_anew"] = bool(until(lambda: pid() not in (0, first), 60))
    facts["guard_seconds"] = round(time.monotonic() - begun, 1)
    second, seen = pid(), life()
    checks["the_new_one_works"] = second not in (0, first) and all(until(lambda: life() > was, 10) for was in (seen, seen + 1_000_000)) and pid() == second


def page_work():
    """What the page starts is in the slice, and STOP ends it even when it is frozen. It is judged by the process, not by its name."""
    door, out = safe.part("troll-safety"), {}
    door.ASKED[:] = [safe.ask_stop("state").get("id")]
    checks["page_work_runs"] = door.inside("/usr/bin/echo", "works", timeout=30) == (0, "works")
    def wait():
        try:
            out["got"] = door.inside("/usr/bin/sleep", "600", timeout=700)
        except door.No as exc:
            out["no"] = str(exc)
    waiting = threading.Thread(target=wait, daemon=True); waiting.start()
    found = lambda: [int(pid) for group in SLICE.glob("troll-safety-work-*") for pid in (group / "cgroup.procs").read_text().split()
                     if Path(f"/proc/{pid}/comm").read_text().strip() == "sleep"]
    pids = until(found, 30)
    checks["it_is_in_the_slice"] = len(pids or []) == 1
    work = pinned((pids or [0])[0], lambda: found() == pids)
    signal.pidfd_send_signal(work, signal.SIGSTOP)
    time.sleep(3)
    checks["it_was_there_before_stop"] = not select.select([work], [], [], 0)[0] and waiting.is_alive()
    begun = time.monotonic()
    facts["press"] = safe.ask_stop("stop")
    checks["stop_ended_it"] = bool(select.select([work], [], [], 20)[0])
    facts["stop_seconds"] = round(time.monotonic() - begun, 1)
    waiting.join(20)
    checks["the_page_says_so"] = "STOP ended that" in out.get("no", "")
    checks["stop_is_whole_and_written_down"] = bool(until(lambda: (s := safe.ask_stop("state")).get("complete") is True and s.get("durable") is True, 60))
    try:
        door.inside("/usr/bin/true", timeout=30)
        checks["nothing_begins_under_stop"] = False
    except door.No as exc:
        checks["nothing_begins_under_stop"] = "STOP is on" in str(exc)


def main():
    checks["root_and_no_stop"] = os.geteuid() == 0 and not safe.stopped()
    for work in (answers, frozen_guard, page_work):
        try:
            work()
        except Exception as exc:  # noqa: BLE001 - a step that broke is a failed check
            checks[work.__name__ + "_finished"] = False; facts[work.__name__] = repr(exc)[:300]
    failed = sorted(name for name, good in checks.items() if good is not True)
    ok = not failed and len(checks) == 18
    line = "HX_TROLL_STOP_PROOF:" + json.dumps({"pass": ok, "checks": len(checks), "failed": failed, "facts": facts})
    print(line)
    try:
        Path("/dev/ttyS0").write_text("\n" + line + "\n")
    except OSError as exc:
        print("no serial port:", exc)
        ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
