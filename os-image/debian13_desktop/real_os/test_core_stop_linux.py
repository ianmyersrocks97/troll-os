"""STOP with the real AI core at a real job, beside a program in the slice. Real control groups, from this account's systemd.

  HX_CORE_PYTHON=/path/python3 HIVE_REPO_ROOT=/path/hive-ai python3 -B -m unittest test_core_stop_linux

HX_CORE_BIG=500 fills the core's databases with that many MB before the next core begins, half of it still in their logs, as a kill leaves it.

HX_CORE_PYTHON has the core's Debian packages (fastapi, uvicorn, pydantic...). The core is scaffold.coordinator.server itself: a person's
request is planned, approved and run by its own job runner, and only the engine at the very end is a program that never finishes.
The guard is troll-stop-fallback.py with a folder in place of /. There is no STOP service, as if it were frozen.
"""
import base64
import contextlib
import importlib.util
import io
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
PYTHON = os.environ.get("HX_CORE_PYTHON", "")
if sys.platform != "linux" or not os.access(PYTHON, os.X_OK):
    raise unittest.SkipTest("needs Linux and HX_CORE_PYTHON")

CORE = r'''
import os, sys, time
from pathlib import Path
root, breaks = Path(sys.argv[1]), sys.argv[2]
from scaffold.coordinator import code_memory, native_stop, server
from scaffold.capabilities.process_lease import captured
state = root / "var/lib/hexgenie/coordinator"
native_stop.marker_for = lambda at: state.parent / "STOP"
native_stop.NOW_STOP, native_stop.KEYS_STOP = root / "run/hexgenie/STOP", root / "run/troll-stop-keys/STOP"
native_stop.CLEARING = root / "run/hexgenie/STOP.clearing"
os.environ["HEXGENIE_STOP_SERVICE"] = str(root / "run/no-service")
code_memory.available = lambda: True
code_memory.run = lambda params, out, stop, state: captured(["sleep", "7531"], str(root), dict(os.environ), 9000, check=stop)
on = lambda: (root / "broken").exists()
if breaks == "look":
    real = native_stop.stamp
    native_stop.stamp = lambda path: time.sleep(9000) if on() else real(path)
if breaks == "sync":
    fsync = os.fsync
    os.fsync = lambda fd: time.sleep(9000) if on() else fsync(fd)
if breaks == "takes over":                                   # it stands still right after its first note of a STOP, whatever that is called
    replace = os.replace
    def held(a, b):
        replace(a, b)
        if Path(b).name in ("stop_pending.json", "stop_left.json"):
            (root / "noted").touch(); time.sleep(9000)
    os.replace = held
sys.argv = ["server", "--uds", str(root / "run/hexgenie/coordinator.sock"), "--state-dir", str(state), "--ready-file", str(root / "run/hexgenie/coordinator.json"), "--no-dbos"]
sys.exit(server.main())
'''
GUARD = r'''
import os, sys, time, importlib.util
from pathlib import Path
spec = importlib.util.spec_from_file_location("fallback", sys.argv[1]); it = importlib.util.module_from_spec(spec); spec.loader.exec_module(it)
root, breaks, it.SLICE, it.CORE_GROUP, main = sys.argv[2], *sys.argv[3:6], os.getpid()
which, fsync = it.safe.which, os.fsync
if breaks == "look":
    it.safe.which = lambda p: time.sleep(9000) if "/var/" in p and os.getpid() != main else which(p)
if breaks == "sync":
    os.fsync = lambda fd: time.sleep(9000)
sys.path.insert(0, sys.argv[6])
import test_core_stop_linux as t
if hasattr(it.Guard, "ask"):                                 # the guard before round 7
    it.Guard.ask = lambda self: t.core(root, "POST", "/api/stop", {}, it.CORE_SECONDS - 1)[0] == 200
it.alive = lambda *_: Path(root, "alive").touch()            # with every turn of its loop
it.stay_in_memory(); it.Guard(root).run()
'''


def core(root, method, path, body=None, timeout=60):
    """troll_safe.core(), with the address in another folder."""
    import http.client
    line = http.client.HTTPConnection("localhost", timeout=timeout)
    with socket.socket(socket.AF_UNIX) as line.sock:
        line.sock.settimeout(timeout); line.sock.connect(str(Path(root, "run/hexgenie/coordinator.sock")))
        token = json.loads(Path(root, "run/hexgenie/coordinator.json").read_text())["token"]
        line.request(method, path, None if body is None else json.dumps(body), {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        got = line.getresponse()
        return got.status, json.loads(got.read())


BIG = """
import os, sqlite3, sys
for path in sys.argv[2:]:
    for n, left in enumerate((False, True)):
        db = sqlite3.connect(path); db.execute("PRAGMA journal_mode=WAL"); db.execute("PRAGMA wal_autocheckpoint=" + ("0" if left else "1000"))
        db.execute("CREATE TABLE IF NOT EXISTS hx_big (x BLOB)")
        for _ in range(int(sys.argv[1]) // 2 // len(sys.argv[2:])):
            db.executemany("INSERT INTO hx_big VALUES (?)", [(os.urandom(4000),)] * 250)
        db.commit()
        if not left:
            db.close()
os._exit(0)
"""


def until(what, seconds):
    end = time.monotonic() + seconds
    while not (got := what()) and time.monotonic() < end:
        time.sleep(0.05)
    return got


class RealCore(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="hx-core-")); self.addCleanup(shutil.rmtree, self.dir, True)
        for d in ("var/lib/troll-os", "var/lib/hexgenie/coordinator", "run/hexgenie", "run/troll-stop-keys"):
            (self.dir / d).mkdir(parents=True)
        self.keyed, self.now = self.dir / "run/troll-stop-keys/STOP", self.dir / "run/hexgenie/STOP"
        self.disk = [self.dir / "var/lib/troll-os/STOP", self.dir / "var/lib/hexgenie/STOP"]
        self.n, self.guard = 0, None

    def unit(self, *command, env=()):
        """Runs it in a control group of its own. Returns that group."""
        self.n += 1
        name = f"hx-core-{os.getpid()}-{self.id().rpartition('.')[2][-12:]}-{self.n}"
        done = subprocess.run(["systemd-run", "--user", "-q", "--unit", name, *(f"--setenv={k}={v}" for k, v in dict(env).items()),
                               "-p", f"StandardError=append:{self.dir}/log", "-p", f"StandardOutput=append:{self.dir}/log", *map(str, command)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.addCleanup(subprocess.run, ["systemctl", "--user", "reset-failed", name], capture_output=True)
        self.addCleanup(subprocess.run, ["systemctl", "--user", "stop", name], capture_output=True)
        return "/sys/fs/cgroup" + subprocess.run(["systemctl", "--user", "show", "-P", "ControlGroup", name], capture_output=True, text=True).stdout.strip()

    def runs(self, group):
        with contextlib.suppress(FileNotFoundError):
            return "populated 1" in Path(group, "cgroup.events").read_text()
        return False

    def job(self, group):
        """The engine of the approved job, below the core."""
        with contextlib.suppress(OSError):
            for pid in Path(group, "cgroup.procs").read_text().split():
                with contextlib.suppress(OSError):
                    if Path("/proc", pid, "cmdline").read_bytes() == b"sleep\0" b"7531\0":
                        return int(pid)
        return None

    def start_core(self, breaks=""):
        for f in ("coordinator.sock", "coordinator.json"):
            (self.dir / "run/hexgenie" / f).unlink(missing_ok=True)
        group = self.unit(PYTHON, "-B", "-c", CORE, self.dir, breaks, env={"PYTHONPATH": HERE.parents[2], "HIVE_REPO_ROOT": os.environ.get("HIVE_REPO_ROOT", ""),
                                                                         "HOME": self.dir, "HIVE_FLIGHT_ROOT": "off", "OTEL_SDK_DISABLED": "true", "OPENBLAS_NUM_THREADS": "1"})
        def up():
            with contextlib.suppress(OSError, ValueError, KeyError):
                return core(self.dir, "GET", "/api/health")[1].get("ok")
        self.assertTrue(until(lambda: up() or not self.runs(group), 240) and up(), (self.dir / "log").read_text()[-3000:])
        return group

    def ask_for_work(self):
        """(status of the plan or of the yes, the job)"""
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, "w") as z:
            z.writestr("pay.py", "def charge(): return 394")
        code, plan = core(self.dir, "POST", "/api/comp/intent/compose", {"text": "Map this codebase", "input_files": [{"name": "project.zip", "b64": base64.b64encode(raw.getvalue()).decode()}]})
        if code != 200 or "t2_proposal" not in plan:
            return code, plan
        return core(self.dir, "POST", "/api/comp/intent/confirm", {"proposal_id": plan["t2_proposal"]["id"], "input_modality": "keyboard", "plan_sha256": plan["plan_sha256"]})

    def begin(self, breaks=""):
        """The core at a job, a program in the slice, and the guard. (the slice's group, the core's, the id of the job)"""
        group = self.start_core(breaks)
        code, said = self.ask_for_work()
        self.assertIn("task_id", said)
        self.assertTrue(until(lambda: self.job(group), 60), "the job is not at work")
        slice_ = self.unit("sh", "-c", "sleep 9000 & setsid sleep 9000 & wait")
        for g in (group, slice_):                                          # the guard looks below its own root
            at = Path(str(self.dir) + g); at.parent.mkdir(parents=True, exist_ok=True); at.symlink_to(g)
        self.log = open(self.dir / "log", "a"); self.addCleanup(self.log.close)
        self.guard = subprocess.Popen([sys.executable, "-B", "-c", GUARD, HERE / "overlay/usr/libexec/hexgenie/troll-stop-fallback.py", self.dir, breaks, slice_, group, HERE],
                                      stdout=self.log, stderr=self.log, start_new_session=True)
        self.addCleanup(self.end_guard)
        self.assertTrue(until((self.dir / "alive").exists, 60), "the guard did not begin")      # on a busy PC that takes more than 8 seconds
        time.sleep(3)
        self.assertTrue(self.runs(slice_) and self.job(group), "without STOP everything goes on")
        return slice_, group, said["task_id"]

    def end_guard(self):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(self.guard.pid, signal.SIGKILL)
        self.guard.wait()

    def measured(self, slice_, group, press):
        begun = time.monotonic(); press()
        self.assertTrue(until(lambda: not self.runs(slice_), 15), "the slice was left running"); a = time.monotonic() - begun
        self.assertTrue(until(lambda: not self.job(group), 15), "the core's job was left running: " + (self.dir / "log").read_text()[-2000:]); b = time.monotonic() - begun
        print(f"{self.id().rpartition('.')[2]}: slice ended after {a:.1f} s, the core's job after {b:.1f} s, core {'lives' if self.runs(group) else 'ended'}", flush=True)
        self.assertLess(a, 3); self.assertLess(b, 11)

    def test_a_working_drive(self):
        """The core from before STOP ends with its job. The next one begins stopped, puts its job in order and is left alone. The STOP service
        is only an answer here, as if it had frozen right after it: both marks are on the drive, and nobody pressed for the guard to see."""
        stub = socket.socket(socket.AF_UNIX); self.addCleanup(stub.close)
        stub.bind(str(self.dir / "run/no-service")); stub.listen()
        def answers():
            with contextlib.suppress(OSError):
                while True:
                    line, _ = stub.accept()
                    with line:
                        line.recv(64); line.sendall(b'{"ok": true, "stopped": true, "ended": true, "durable": true}\n')
        threading.Thread(target=answers, daemon=True).start()
        slice_, group, job = self.begin()
        self.measured(slice_, group, lambda: [p.touch(0o600) for p in self.disk])
        self.assertTrue(until(lambda: not self.runs(group), 12))
        if os.environ.get("HX_CORE_BIG"):
            state = self.dir / "var/lib/hexgenie/coordinator"; all_ = [p for p in state.rglob("*") if p.is_file() and p.read_bytes()[:16] == b"SQLite format 3\0"]
            subprocess.run([sys.executable, "-c", BIG, os.environ["HX_CORE_BIG"], *all_], check=True)
            print(len(all_), "databases,", sum(p.stat().st_size for p in state.rglob("*") if p.is_file()) >> 20, "MB", flush=True)
        begun = time.monotonic(); again = self.start_core(); print(f"the next core answers after {time.monotonic() - begun:.1f} s", flush=True)
        at = Path(str(self.dir) + again); at.parent.mkdir(parents=True, exist_ok=True); at.symlink_to(again); Path(str(self.dir) + group).unlink(); Path(str(self.dir) + group).symlink_to(again)
        self.assertEqual(core(self.dir, "GET", "/api/comp/intent/jobs/" + job)[1]["task"]["state"], "cancelled")
        self.assertEqual(self.ask_for_work()[0], 423)
        time.sleep(9); self.assertTrue(self.runs(again), "it began after the marks, so it lives"); self.assertEqual([self.now.exists(), self.keyed.exists()], [False] * 2)

    def test_a_broken_database_locks_nobody_in_stop(self):
        """The core dies at its start, again and again. That is no new STOP, and once the owner cleared STOP without it, it does not bring
        STOP back. With a good database it begins stopped."""
        group = self.start_core(); subprocess.run(["systemctl", "--user", "kill", "-s", "KILL", group.rpartition("/")[2]], check=True); self.assertTrue(until(lambda: not self.runs(group), 12))
        db = self.dir / "var/lib/hexgenie/coordinator/harmonia.sqlite"; good = {p: p.read_bytes() for p in db.parent.glob(db.name + "*")}
        for p in good:
            p.unlink()
        db.write_bytes(b"not a database " * 9999)
        [p.touch(0o600) for p in self.disk]; core_mark = self.disk[1]; left = core_mark.with_name("STOP.left")
        for stopped in (True, True, False, False):
            if not stopped and core_mark.exists():
                self.disk[0].unlink(); core_mark.replace(left)             # what troll-stop.py does for the owner
            was = [p.stat().st_ino if p.exists() else 0 for p in self.disk]
            with self.assertRaises(AssertionError, msg="it begins with a broken database"):
                self.start_core()
            self.assertEqual([p.stat().st_ino if p.exists() else 0 for p in self.disk], was); self.assertFalse(self.now.exists() or self.keyed.exists())
        self.assertTrue(left.exists()); db.unlink()
        for p, was in good.items():
            p.write_bytes(was)
        self.start_core(); self.assertEqual(self.ask_for_work()[0], 423, "it begins stopped"); self.assertTrue(left.exists()); self.assertFalse(core_mark.exists())

    def test_a_core_that_takes_over_a_cleared_stop_does_not_bring_it_back(self):
        """STOP was cleared without the core. The repaired core notes that it is stopped, is held right there, and is killed. Both that look for
        a STOP are at work all the time: the real guard, and the logic of the STOP service beside it."""
        spec = importlib.util.spec_from_file_location("stop_service", HERE / "overlay/usr/libexec/hexgenie/troll-stop.py"); it = importlib.util.module_from_spec(spec); spec.loader.exec_module(it)
        own, mark = self.disk; left = mark.with_name("STOP.left"); left.touch(0o600)
        pc = mock.Mock(**{"ai_alive.return_value": False, "slice_alive.return_value": False, "core_older.return_value": False, "tell_systemd.return_value.poll.return_value": 0})
        pc.mark_core = lambda only_if_missing=False: mark.touch(0o600)
        service, over = it.Stop(pc, own, mark, self.dir / "var/lib/hexgenie/coordinator/stop_pending.json", keyed=self.keyed, core_now=self.now), threading.Event()
        def ticks():
            while not over.wait(0.1):
                service.tick()
        t = threading.Thread(target=ticks, daemon=True); t.start(); self.addCleanup(t.join); self.addCleanup(over.set)
        self.log = open(self.dir / "log", "a"); self.addCleanup(self.log.close)
        self.guard = subprocess.Popen([sys.executable, "-B", "-c", GUARD, HERE / "overlay/usr/libexec/hexgenie/troll-stop-fallback.py", self.dir, "", "/none", "/none", HERE],
                                      stdout=self.log, stderr=self.log, start_new_session=True); self.addCleanup(self.end_guard)
        self.assertTrue(until((self.dir / "alive").exists, 60))
        env = {"PYTHONPATH": HERE.parents[2], "HIVE_REPO_ROOT": os.environ.get("HIVE_REPO_ROOT", ""), "HOME": self.dir, "HIVE_FLIGHT_ROOT": "off", "OTEL_SDK_DISABLED": "true", "OPENBLAS_NUM_THREADS": "1"}
        for _ in range(2):
            (self.dir / "noted").unlink(missing_ok=True); group = self.unit(PYTHON, "-B", "-c", CORE, self.dir, "takes over", env=env)
            self.assertTrue(until((self.dir / "noted").exists, 240), (self.dir / "log").read_text()[-3000:]); time.sleep(3)
            self.assertEqual([p.exists() for p in self.disk], [False] * 2, "it is no new STOP"); self.assertFalse(service.state()["stopped"])
            subprocess.run(["systemctl", "--user", "kill", "-s", "KILL", group.rpartition("/")[2]], check=True); self.assertTrue(until(lambda: not self.runs(group), 12))
        self.start_core(); self.assertEqual(self.ask_for_work()[0], 423, "it begins stopped"); time.sleep(3)
        self.assertEqual([p.exists() for p in (*self.disk, left)], [False, False, True])
        self.assertEqual(core(self.dir, "POST", "/api/stop", {})[0], 503, "its word does not reach this service here")
        self.assertTrue(until(lambda: all(p.exists() for p in self.disk), 15), "a real new one still counts"); self.assertFalse(left.exists())

    def broken(self, breaks, freeze=False):
        slice_, group, _ = self.begin(breaks)
        def press():
            (self.dir / "broken").touch()
            if freeze:
                for pid in Path(group, "cgroup.procs").read_text().split():
                    os.kill(int(pid), signal.SIGSTOP)
            self.keyed.touch()
        self.measured(slice_, group, press)
        if breaks:
            time.sleep(3); self.assertTrue(self.keyed.exists(), "it is not on the drive, so memory keeps it")
        self.assertTrue(until(lambda: not self.runs(group), 12), "a core that cannot confirm is ended")
        self.end_guard(); (self.dir / "broken").unlink()                      # systemd starts it again, and the drive is back
        self.start_core()
        self.assertEqual(self.ask_for_work()[0], 423, "it starts stopped")

    def test_a_look_at_the_drive_hangs(self):
        self.broken("look")

    def test_a_sync_hangs(self):
        self.broken("sync")

    def test_the_core_is_frozen(self):
        self.broken("", freeze=True)


if __name__ == "__main__":
    unittest.main()
