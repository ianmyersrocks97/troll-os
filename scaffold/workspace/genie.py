"""Manual local Pantheon entry point. Run from integration with the pinned interpreter and -IB."""
from contextlib import contextmanager
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import secrets
import stat
import sys

REVIEWED = Path("D:/hive-work/hx-resume-20261213/integration")
A2 = Path("D:/hive-work/hexgenie-tasks/a2/integration")
ROOT = A2 if Path(__file__).resolve().parents[2] == A2 else REVIEWED
BASE = ROOT / "runtime/w28-genie"
PACKETS = ROOT / "ledger/overseer/packets"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
HERE = ROOT / "scaffold/workspace/genie.py"
_HIVE = Path(__file__).resolve().parents[2]
if str(_HIVE) not in sys.path:
    sys.path.insert(0, str(_HIVE))
from scaffold.hive_root import HIVE_ROOT  # noqa: E402
OWNER = HIVE_ROOT
RUNNER = ROOT / "scaffold/runner"
HIVE = OWNER / "src/hive"


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def pin(path, digest):
    need(path.resolve(strict=True) == path and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
         "unavailable or changed dependency " + path.name)


def stopped(home):
    return any(os.path.lexists(p) for p in (ROOT / "STOP", PACKETS.parent / "STOP", home / "STOP", home / "state/STOP"))


def safe_tree(home):
    for top, dirs, names in os.walk(home):
        need(len({n.casefold() for n in dirs + names}) == len(dirs + names), "case collision")
        for n in dirs + names:
            p = Path(top) / n
            s = p.lstat()
            need(not s.st_file_attributes & 1024 and (stat.S_ISDIR(s.st_mode) or
                 stat.S_ISREG(s.st_mode) and s.st_nlink == 1), "indirect profile entry")


PROFILES = r"desk|local|notes|(?:trial|check)-[a-z0-9_]{8}"


def boot(home, *, viewer=False, notes=False):
    need(Path(__file__).resolve() == HERE and Path.cwd() == ROOT and sys.flags.isolated and not sys.flags.optimize
         and Path(sys.executable) == PYTHON and sys.dont_write_bytecode and home.parent == BASE
         and re.fullmatch(PROFILES, home.name), "run pinned Python -IB from integration")
    need(not stopped(home), "STOP")
    # Keep the original preflight and all its pinned dependencies at their reviewed location.
    from importlib.util import module_from_spec, spec_from_file_location
    script = REVIEWED / "scaffold/runner/test_paired_trial.py"
    pin(script, "66b0e4405f80d97b705ab780c0082cbf250fdead4d999dae08dbcdf9f9fc70b6")
    spec = spec_from_file_location("trusted_trial", script)
    trusted = module_from_spec(spec)
    spec.loader.exec_module(trusted)
    trusted.preflight()
    if ROOT == A2:
        for name, expected in trusted.PINS.items():
            original = trusted.checked(REVIEWED / "scaffold" / name, expected)
            candidate = ROOT / "scaffold" / name
            trusted.plain(candidate)
            need(candidate.read_bytes().replace(b"\r\n", b"\n") == original.replace(b"\r\n", b"\n"),
                 "changed dependency " + name)
    sys.path[:0] = [str(ROOT), str(RUNNER)]
    pins = PACKETS / "W15/a1/s9-pantheon.json"
    pin(pins, "b69231ce7a4957f9825e1a6bcbfcc6b117346c4c02cb92750dc6e641183bed99")
    sources = json.loads((ROOT / "scaffold/durable/executor_dependencies_20261222.json").read_bytes())["files"]
    sources.update(json.loads(pins.read_bytes())["source_pins"])
    for rel, want in sources.items():
        pin(OWNER / rel, want)
    if ROOT == A2 and not BASE.parent.exists() and not viewer:
        trusted.plain(ROOT)
        trusted.create_home(BASE.parent)
    trusted.plain(BASE.parent)
    for path in (BASE, home):
        if not path.exists():
            need(not viewer, "profile unavailable")
            need(not stopped(home), "STOP")
            try:
                trusted.create_home(path)
            except AssertionError:
                if not path.exists():
                    raise
        trusted.plain(path)
    safe_tree(home)
    env = trusted.environment(home)
    os.environ.clear()
    os.environ.update(env)
    os.chdir(home)
    sys.pycache_prefix = str(home / "pycache")

    def confined(path):
        if type(path) is not int and path != os.devnull:
            need(Path(path).resolve().is_relative_to(home), "write outside profile")

    def audit(event, args):
        if event in ("socket.bind", "socket.connect"):
            import socket
            # Windows asyncio implements its private self-pipe with socketpair on loopback.
            frame = sys._getframe(1)
            need(frame.f_code is socket.socketpair.__code__ and args[1][0] == "127.0.0.1", "offline only")
        if event.startswith(("socket.getaddr", "socket.sendto", "os.system", "os.spawn", "os.exec")):
            raise PermissionError("offline only")
        if event == "subprocess.Popen":
            from subprocess import list2cmdline
            need(not viewer and not stopped(home) and args[0] in (None, str(PYTHON)), "spawn denied")
            worker = [str(PYTHON), "-IB", str(HERE), "_worker", home.name]
            if args[1] != list2cmdline(worker):
                allowed = [list2cmdline([str(PYTHON), "-I", str(HIVE / "pantheon_operator_adapter.py"),
                           verb, "pantheon.lexrank", str(HIVE / "pantheon_operators.py")]) for verb in ("run", "verify")]
                need(args[1] in allowed and active[0] is not None, "unapproved operator")
                active[0]()
        if event == "open" and args[2] & (os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_RDWR | os.O_TRUNC):
            confined(args[0])
        if event in ("os.remove", "os.mkdir", "os.rmdir", "os.chmod", "os.link", "os.rename", "os.symlink"):
            confined(args[0])
            if event in ("os.link", "os.rename", "os.symlink"):
                confined(args[1])
        if event == "sqlite3.connect":
            p = str(args[0])
            if p.startswith("file:"):
                need(p.startswith(home.as_uri() + "/hive-readonly-") and p.endswith("?mode=ro"), "invalid snapshot")
            elif p != ":memory:":
                confined(p)

    active = [None]
    sys.addaudithook(audit)
    policy = home / "policy.yaml"
    if not policy.exists():
        need(not viewer, "policy unavailable")
        need(not stopped(home), "STOP")
        with policy.open("xb") as out:
            out.write(b"policy_version: 1\n")
    from scaffold.runner.file_primitives import FileHost
    host = FileHost(home)
    from scaffold.durable.genie_notes import connect
    journey = connect(home, host, notes)
    return journey, active


@contextmanager
def exclusive(home, worker=False):
    """One foreground drain. A second lock fences any surviving child before recovery."""
    with (home / "owner.lock").open("a+b", buffering=0) as f:
        f.seek(int(worker))
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise ValueError("controller busy") from None
        yield


def drain(journey, fault=None):
    need(fault is None or journey.home.name.startswith("trial-"), "fault denied")
    import processes
    from scaffold.durable import genie_workflow as wf
    home = journey.home
    reports = []
    with exclusive(home):
        for jid in journey.ids():
            rec = journey.get(jid)
            if rec["state"] in wf.FINAL | {"HELD"}:
                reports.append(dict(job=jid, state=rec["state"], attempts=rec["attempt"], action=rec["next_action"]))
                continue
            try:
                journey.allow("dispatch", home / jid, rec["spec"]["intent"])
                with exclusive(home, True):
                    ticket = journey.claim(rec)
                stem = home / jid / ("run-" + secrets.token_hex(8))
                packet = json.dumps([jid, ticket["lease"]["owner"], fault])
                journey.fence(ticket)
                run = processes.owned_run([str(PYTHON), "-IB", str(HERE), "_worker", home.name], ROOT,
                                          dict(os.environ), packet, stem.with_suffix(".out"), stem.with_suffix(".err"),
                                          wf.WORKER_SECONDS, lambda: "STOP" if stopped(home) else None)
                rec = journey.get(jid)
                if rec["state"] in wf.BUSY and rec["lease"] == ticket["lease"]:
                    why = run["stop_reason"] or f"interrupted ({run['exit_code']})"
                    err = Path(run["stderr"]["path"]).read_text(errors="replace")
                    if "GENIE FAILURE " in err:
                        why = err.split("GENIE FAILURE ")[-1].splitlines()[0][:140]
                    failures = rec.get("failures", 0)+1 if rec.get("error") == why else 1
                    park = failures >= 2 or rec["attempt"] >= 3
                    rec = journey.update(rec, "PARKED" if park else rec["state"],
                                         "inspect dependency" if park else "restart", error=why, failures=failures,
                                         lease=None)
                reports.append(dict(job=jid, state=rec["state"], attempts=rec["attempt"], exit=run["exit_code"],
                                    seconds=run["elapsed_seconds"], action=rec["next_action"],
                                    problem=rec.get("error") if rec["state"] != "ACCEPTED" else None))
            except (ValueError, OSError, PermissionError) as e:
                reports.append(dict(job=jid, state="unavailable", problem=str(e)))
    return reports


def worker(journey, active):
    from scaffold.durable import genie_workflow as wf
    jid, owner, fault = json.loads(sys.stdin.read(256))
    with exclusive(journey.home, True):
        ticket = journey.get(jid)
        need(ticket["lease"]["owner"] == owner and (fault is None or journey.home.name.startswith("trial-")),
             "unapproved worker")
        journey.fence(ticket)
        active[0] = lambda: journey.permit(ticket, "lexrank", journey.home / jid)
        wf.execute(journey, ticket, fault)


def command(journey, args):
    from scaffold.durable.genie_notes import Notes
    action, *rest = args
    if isinstance(journey, Notes):
        if action == "slides" and len(rest) == 1:
            return journey.slides(rest[0])
        if action in ("ask", "checklist", "sample", "correct"):
            with exclusive(journey.home):
                if action == "correct":
                    with exclusive(journey.home, True):
                        return journey.request(action, rest)
                return journey.request(action, rest)
        need((action in ("drain", "restart", "status") and not rest)
             or (action in ("open", "cancel", "withdraw", "hold", "resume") and len(rest) == 1),
             "use notes help for synthetic commands")
    else:
        need(action not in ("ask", "checklist"), "use notes for synthetic comparisons")
    if action == "submit":
        name, = rest
        with exclusive(journey.home):
            return journey.submit(name)
    if action in ("drain", "restart"):
        return drain(journey)
    if action == "status":
        return [journey.summary(jid) for jid in journey.ids()]
    if action == "desk":
        return desk(journey)
    jid, = rest
    if action == "open":
        return journey.reopen(jid)
    if action in ("cancel", "withdraw", "hold", "resume"):
        return journey.control(jid, action)
    raise ValueError("use desk, submit brief|compare, drain, restart, status, open, hold, resume, cancel, withdraw")


def desk(journey):
    import textwrap
    import shutil
    from scaffold.runner import genie_documents as docs
    from scaffold.durable.genie_workflow import plan, create
    layout = journey.home / "layout.json"
    default = dict(schema="genie-layout-v1", panels=["sources", "progress", "actions", "preview"])
    create(layout, docs.encode(default), journey.guard)
    need(json.loads(docs.read(layout)) == default, "layout unavailable")
    name = "brief"
    def paragraph(line):
        width = min(80, max(28, shutil.get_terminal_size((80, 24)).columns - 2))
        print(textwrap.fill(line, width), flush=True)

    def select():
        ids = [jid for jid in journey.ids() if journey.get(jid)["spec"]["recipe"] == name]
        return ids[0] if ids else None

    scope = "D1 / Owner-approved local documents" if journey.local else "Project fixtures only"
    print("\nPANTHEON   /   Ask Genie")
    paragraph(scope + ". Offline CPU. No model or network.")
    paragraph("For synthetic note comparisons and checklists run genie.py notes help.")
    paragraph("1  Research recovery and cancellation     2  Compare CSV and PDF contracts")
    paragraph("R Sources   P Plan   M Make request   D Do queued work   O Open   T Status")
    paragraph("H Hold   U Resume   C Cancel   W Withdraw   Q Close and keep work")
    paragraph("Use a key followed by Enter. Start with 1 or 2.")
    jid = select()
    while True:
        journey.guard()
        label = journey.get(jid)["state"] if jid else "choose R for sources"
        print(f"\n> {name} / {label}", flush=True)
        key = sys.stdin.readline()
        if not key or key.strip().lower() == "q":
            return
        key = key.strip().lower()
        try:
            if key in ("1", "2"):
                name = "brief" if key == "1" else "compare"
                jid = select()
                paragraph(docs.TITLES[name])
            elif key == "r":
                paragraph("Research / queries and sources")
                for spec in docs.SOURCES[name]:
                    docs.source(spec)
                    paragraph(f"{spec[2]}  /  {spec[0]}  /  SHA-256 {spec[1]}")
            elif key == "p":
                spec = plan(name, journey.scope)
                docs.prepare(name, journey.home / ("inputs-" + name))
                paragraph("Plan / BM25 per source, two S05 verdicts, Markdown and printable HTML. "
                          "Review both cited passages with O. D runs every queued request.")
                paragraph(scope + ". Two files. No internet or embeddings.")
                paragraph(" / ".join(c["id"] for c in spec["capabilities"]))
            elif key == "m":
                result = command(journey, ["submit", name])
                jid = result["job"]
                paragraph(("Already submitted " if result["duplicate"] else "Queued ") + jid)
            elif key == "d":
                for report in drain(journey):
                    paragraph(" ".join(str(report[k]) for k in ("job", "state", "action", "problem")
                                       if report.get(k)))
            elif key == "t":
                for row in command(journey, ["status"]):
                    paragraph(f"{row['job']}  {row['recipe']}  {row['state']}  {row['step']}/2 "
                              f"  attempt {row['attempts']}  {row['action']}  {row.get('reason') or ''}")
            elif key == "o" and jid:
                result = journey.reopen(jid)
                for r in result["passages"]:
                    paragraph(r["section"])
                    paragraph(r["text"])
                    paragraph(docs.location(r))
                paragraph("Verified report.md and report.html in " + result["path"])
                paragraph("Edit a copy to preserve the verified original.")
            elif key in ("h", "u", "c", "w") and jid:
                action = {"h":"hold", "u":"resume", "c":"cancel", "w":"withdraw"}[key]
                if key in ("c", "w"):
                    paragraph(f"{action.upper()} {name} / {jid} is permanent. "
                              "Matching generated files will be removed. Type " + action + " to confirm.")
                    if sys.stdin.readline().strip() != action:
                        paragraph("No change.")
                        continue
                paragraph(journey.control(jid, action)["state"])
            else:
                paragraph("Unavailable. Choose a recipe and make a request first.")
        except (ValueError, OSError, KeyError) as exc:
            paragraph("Unavailable / " + str(exc)[:160])


def main():
    args = sys.argv[1:] or ["desk"]
    internal = args[0] in ("_worker", "_trial")
    if internal:
        pattern = PROFILES if args[0] == "_worker" else "trial-[a-z0-9_]{8}"
        need(len(args) >= 2 and re.fullmatch(pattern, args[1]), "private profile only")
    home = BASE / (args[1] if internal else "desk")
    if args[0] == "local":
        home = BASE / "local"
        args = args[1:] or ["desk"]
        count = 1 if args[0] in ("desk", "status", "drain", "restart") else 2
        need(len(args) == count and args[0] in ("desk", "status", "drain", "restart", "submit", "open",
                                             "hold", "resume", "withdraw", "cancel"), "invalid local command")
    if args[0] == "notes":
        home = BASE / "notes"
        args = args[1:] or ["help"]
        if args == ["help"]:
            need(not stopped(home), "STOP")
            print('Synthetic fixtures only. No model summary. Use genie.py notes before each command.\n'
                  'ask harbor "Using only these local notes, what changed between the two versions? '
                  'Cite each change and save an editable summary."\n'
                  'sample to start a fresh comparison, then before export run\n'
                  'correct <job> "Only include changed deadlines and cite both documents."\n'
                  'Use the replacement job for hold, resume and slides <job>.\n'
                  'Pairs include harbor, orchard and atlas. Run drain, status, then open <job>.\n'
                  'checklist <job> C1 C3 "Make those my checklist."\n'
                  'Use drain or restart, then open the checklist job. Other commands include '
                  'hold, resume, cancel and withdraw followed by the job ID.')
            return
        need(not args[0].startswith("_"), "invalid notes command")
    requested = args[0] == "_trial" and args[2:3] in (["ask"], ["checklist"], ["sample"], ["correct"])
    journey, active = boot(home, notes=requested)
    if args[0] == "_worker":
        worker(journey, active)
        return
    if args[0] == "_trial":
        need(home.name.startswith("trial-"), "private fixture required")
        args = args[2:]
        if args[0] == "fault":
            need(args[1] in ("before", "after", "pressure", "disk", "stale", "invalid", "verifier"), "test case")
            print(json.dumps(drain(journey, args[1])))
            return
    result = command(journey, args)
    if result is not None:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("GENIE FAILURE", type(exc).__name__, str(exc)[:180], file=sys.stderr)
        if "_trial" in sys.argv or "_worker" in sys.argv:
            raise
        sys.exit(2)
