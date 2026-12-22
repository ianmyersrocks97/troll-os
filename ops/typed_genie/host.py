"""Scratch-only Windows binding of the released W28 Notes controller.

The pinned launcher has a fixed home inside the sealed integration checkout.
This adapter changes the location and worker argv, never the Journey, DBOS
workflow, permission checks, ranking operator or acceptance mechanism.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys

ROOT = Path("D:/hive-work/genesis-1217")
RELEASE = Path("D:/hive-work/hx-resume-20261213/integration")
WORK = ROOT.parent / "genesis-checks-1217/typed-genie"
HERE = ROOT / "ops/typed_genie"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
TRIAL = r"trial-[a-f0-9]{8}"
JOB = r"wo-[a-f0-9]{16}"
RECIPE = r"(?:harbor|orchard)-(?:compare|checklist-c(?:1-c[23]|2-c3))"
PINS = {
    "g1_journey.py": "fe9b56afd04b16e4ac2876e2457ba700660a9d1865be93a3ba721778aed4ab00",
    "g1_journey_trial.py": "0e33f2be7f429038ef6845afeab05be79615a2f5edfa8e812bf6a632c816578d",
}
POLICY = b"policy_version: 1\n"


def require(ok, message="verification failed"):
    if not ok:
        raise ValueError(message)


def stopped(home):
    return any(os.path.lexists(folder / "STOP") for folder in (
        WORK, home, home / "state",
        *(base / rel for base in (ROOT, RELEASE) for rel in (
            ".", "ledger/overseer", "ledger/overseer/packets/W28-REC/a1",
            "ledger/overseer/packets/W28-NOTES/a1"))))


def dependencies():
    require(Path.cwd() == ROOT and Path(__file__).resolve(strict=True) == HERE / "host.py"
            and sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
            and sys.version_info[:3] == (3, 11, 9) and Path(sys.executable) == PYTHON, "launcher")
    for name, pin in PINS.items():
        path = ROOT / "ops" / name
        require(path.resolve(strict=True) == path and sha256(path.read_bytes()).hexdigest() == pin, "pins")
    from ops import g1_journey_trial as trial
    require(Path(trial.__file__) == ROOT / "ops/g1_journey_trial.py" and trial.RELEASE == RELEASE)
    trial.guard()
    sys.path[:0] = [str(RELEASE), str(RELEASE / "scaffold/runner")]
    from scaffold.workspace import genie as w28
    require(Path(w28.__file__) == trial.APP and w28.ROOT == RELEASE and w28.PYTHON == PYTHON)
    w28.pin(w28.RUNNER / "test_paired_trial.py",
            "66b0e4405f80d97b705ab780c0082cbf250fdead4d999dae08dbcdf9f9fc70b6")
    from scaffold.runner import test_paired_trial as trusted
    trusted.preflight()
    pins = w28.PACKETS / "W15/a1/s9-pantheon.json"
    w28.pin(pins, "b69231ce7a4957f9825e1a6bcbfcc6b117346c4c02cb92750dc6e641183bed99")
    sources = json.loads((RELEASE / "scaffold/durable/executor_dependencies_20261222.json").read_bytes())["files"]
    sources.update(json.loads(pins.read_bytes())["source_pins"])
    for rel, pin in sources.items():
        w28.pin(w28.OWNER / rel, pin)
    return w28, trusted


def worker_argv(home):
    return [str(PYTHON), "-IB", str(HERE / "worker.py"), home.name]


def restrict(home, w28, *, worker):
    """Use W28's write scope and separate worker/operator allow-lists.

    G1's independent observer also needs two literal read-only SQLite URIs.
    """
    active = [None]
    commands = {subprocess.list2cmdline(
        [str(PYTHON), "-I", str(w28.HIVE / "pantheon_operator_adapter.py"),
         verb, "pantheon.lexrank", str(w28.HIVE / "pantheon_operators.py")])
        for verb in ("run", "verify")}
    launch = subprocess.list2cmdline(worker_argv(home))

    def confined(path):
        if type(path) is not int and path != os.devnull:
            require(Path(path).resolve().is_relative_to(home), "write outside profile")

    def audit(event, args):
        if event in ("socket.bind", "socket.connect"):
            import socket
            # Windows asyncio uses a loopback socketpair for its private wake-up pipe.
            require(sys._getframe(1).f_code is socket.socketpair.__code__ and args[1][0] == "127.0.0.1",
                    "offline only")
        if event.startswith(("socket.getaddr", "socket.sendto", "os.system", "os.startfile", "os.spawn", "os.exec")):
            raise PermissionError("offline only")
        if event == "subprocess.Popen":
            require(args[0] in (None, str(PYTHON)) and not stopped(home), "spawn denied")
            if worker:
                require(args[1] in commands and active[0] is not None, "operator denied")
                active[0]()
            else:
                require(args[1] == launch and Path(args[2]) == ROOT, "worker denied")
        if event == "open" and args[2] & (os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_RDWR | os.O_TRUNC):
            confined(args[0])
        if event in ("os.remove", "os.mkdir", "os.rmdir", "os.chmod", "os.link", "os.rename", "os.symlink"):
            confined(args[0])
            if event in ("os.link", "os.rename", "os.symlink"):
                confined(args[1])
        if event == "sqlite3.connect":
            db = str(args[0])
            if db.startswith("file:"):
                pattern = r"(?:hive-readonly-[a-zA-Z0-9._/-]+|state/hive\.sqlite3|" + JOB + r"/dbos\.sqlite)"
                require(".." not in db and re.fullmatch(re.escape(home.as_uri()) + "/" + pattern + r"\?mode=ro", db),
                        "snapshot denied")
            elif db != ":memory:":
                confined(db)

    sys.addaudithook(audit)
    return active


def version():
    """Detect adapter drift between submit, worker and recovery before touching the Store."""
    files = ("host.py", "proof.py", "genie.py", "worker.py")
    hashes = {name: sha256((HERE / name).read_bytes()).hexdigest() for name in files}
    return json.dumps({"schema": "typed-genie-v1", "adapter": hashes, "g1": PINS},
                      sort_keys=True, separators=(",", ":")).encode("ascii")


def connect(profile="notes", *, create=False, worker=False):
    require(profile == "notes" or re.fullmatch(TRIAL, profile), "profile denied")
    home = WORK / profile
    require(not stopped(home), "STOP")
    w28, trusted = dependencies()
    trusted.plain(WORK.parent)
    for path in (WORK, home):
        fresh = not os.path.lexists(path)
        if fresh:
            require(create and not worker, "no profile")
            require(not stopped(home), "STOP")
            trusted.create_home(path)
        trusted.plain(path)
    w28.safe_tree(home)
    os.environ.clear()
    os.environ.update(trusted.environment(home))
    os.chdir(home)
    sys.pycache_prefix = str(home / "pycache")
    active = restrict(home, w28, worker=worker)
    for name, raw in (("policy.yaml", POLICY), ("scope.json", version())):
        path = home / name
        if fresh:
            require(not stopped(home), "STOP")
            with path.open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
        require(path.stat().st_size == len(raw) and path.read_bytes() == raw, "scope changed")
    from scaffold.runner.file_primitives import FileHost
    authority = FileHost(home)
    from scaffold.durable import genie_notes as controller
    journey = controller.connect(home, authority, True)
    require(type(journey) is controller.Notes and journey.scope == controller.SCOPE)
    from ops import g1_journey
    require(Path(g1_journey.__file__) == ROOT / "ops/g1_journey.py"
            and g1_journey.notes is controller.notes and controller.notes.ROOT == RELEASE, "pins")
    return Controller(journey, w28, active)


class Controller:
    def __init__(self, journey, w28, active):
        self.journey = journey
        self.w28 = w28
        self.active = active
        self.home = journey.home

    def command(self, *args):
        require(args[0] in ("ask", "checklist", "hold", "resume", "cancel", "withdraw", "open"))
        require(not stopped(self.home), "STOP")
        return self.w28.command(self.journey, list(args))

    def record(self, job):
        from scaffold.durable import genie_notes as controller
        require(not stopped(self.home), "STOP")
        require(re.fullmatch(JOB, job))
        rec = self.journey.get(job)
        name = rec["spec"]["recipe"]
        require(re.fullmatch(RECIPE, name) and controller.encode(rec["spec"]) ==
                controller.encode(controller.plan(name, self.journey.scope)), "scope changed")
        return rec

    def run(self, job, *, fault=None):
        """Drain exactly one requested job using the W28 two-lock fencing protocol."""
        import processes
        from scaffold.durable import genie_workflow as wf
        require(fault is None or re.fullmatch(TRIAL, self.home.name) and fault in ("before", "after", "pressure"))
        with self.w28.exclusive(self.home):
            rec = self.record(job)
            if rec["state"] in wf.FINAL | {"HELD"}:
                return None
            self.journey.allow("dispatch", self.home / job, rec["spec"]["intent"])
            with self.w28.exclusive(self.home, True):
                ticket = self.journey.claim(rec)
            stem = self.home / job / ("run-" + secrets.token_hex(8))
            packet = json.dumps([job, ticket["lease"]["owner"], fault])
            self.journey.fence(ticket)
            run = processes.owned_run(worker_argv(self.home), ROOT, dict(os.environ), packet,
                                      stem.with_suffix(".out"), stem.with_suffix(".err"), wf.WORKER_SECONDS,
                                      lambda: "STOP" if stopped(self.home) else None)
            rec = self.record(job)
            if rec["state"] in wf.BUSY and rec["lease"] == ticket["lease"]:
                # Keep a bounded diagnostic. Never relay subprocess output to the console or Store.
                why = run["stop_reason"] or f"interrupted ({run['exit_code']})"
                failures = rec.get("failures", 0) + 1 if rec.get("error") == why else 1
                park = failures >= 2 or rec["attempt"] >= 3
                self.journey.update(rec, "PARKED" if park else rec["state"],
                                    "inspect dependency" if park else "restart",
                                    error=why, failures=failures, lease=None)
            return run["exit_code"]
