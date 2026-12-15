"""Offline Pantheon v1 endpoint. Run with /usr/bin/python3 -IB."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import stat
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
STATE = Path("/var/lib/hexgenie/work")
MOUNT = STATE.parent
RUNTIME = Path("/run/user/1000")
LOCK = ROOT / "os-image/hive/payload.json"
VERSION = 1
QUESTIONS = {"compare": "Using only these local notes, what changed between the two versions? Cite each change and save an editable summary.",
             "checklist": "Using only these local notes, make a booking deadline checklist."}
FIELDS = {"health": set(), "start": {"recipe", "sources", "scope"},
          "save": {"job", "revision", "markdown"},
          **{k: {"job"} for k in ("review", "pause", "resume", "cancel", "reopen")}}
BASE = dict(v=VERSION, model="unavailable", mode="deterministic", model_calls=0, fallback="source_backed_recipe",
            offline=True, dbos="not_run", accounting="isolated_fixture")


def approved_question(recipe, question):
    return (type(recipe) is str and recipe in QUESTIONS
            and (question == QUESTIONS[recipe] or (recipe == "compare" and question == "Using only these local notes, what changed in the booking deadline?")))


def check(ok, message):
    if not ok:
        raise ValueError(message)


def private(path):
    s = path.lstat()
    check(path.resolve(strict=True) == path and stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid()
          and stat.S_IMODE(s.st_mode) == 0o700, "private folder required")


def validate(home, lab):
    if not lab:
        check(home == STATE and MOUNT.is_mount() and MOUNT.resolve(strict=True) == MOUNT,
              "state volume missing")
    private(home)
    root = home.stat()
    check(not any(os.path.lexists(p) for p in (home / "STOP", home / "state/STOP", ROOT / "STOP",
                                               ROOT / "ledger/overseer/STOP")), "STOP")
    for folder, dirs, files in os.walk(home, onerror=raise_error):
        for name in dirs + files:
            s = (Path(folder) / name).lstat()
            check(s.st_uid == os.getuid() and s.st_dev == root.st_dev and not s.st_mode & 0o077
                  and (stat.S_ISDIR(s.st_mode) or (stat.S_ISREG(s.st_mode) and s.st_nlink == 1)),
                  "unsafe state entry")
    if (home / "state").exists() or any(home.glob("wo-*")):
        check((home / "state/hive.sqlite3").is_file(), "HIVE Store missing")
    return root.st_dev, root.st_ino


def raise_error(error):
    raise error


def release():
    """The image pins the manifest. Refuse extra code, sourceless bytecode or drift before imports."""
    raw = LOCK.read_bytes()
    manifest = json.loads(raw)
    expected = manifest["cmp"] | {p: h for p, h in manifest["project"].items()
                                  if not p.endswith((".service", ".desktop"))}
    actual = set()
    for folder, dirs, files in os.walk(ROOT, onerror=raise_error):
        directory = Path(folder)
        check(not os.access(directory, os.W_OK), "payload directory writable")
        check(not any((directory / n).is_symlink() for n in dirs), "linked payload")
        for name in files:
            path = directory / name
            info = path.lstat()
            check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not os.access(path, os.W_OK),
                  "unsafe payload")
            if path == LOCK:
                continue
            key = path.relative_to(ROOT).as_posix()
            check(key in expected and hashlib.sha256(path.read_bytes()).hexdigest() == expected[key],
                  "payload changed")
            actual.add(key)
    check(actual == set(expected), "incomplete payload")
    return hashlib.sha256(raw).hexdigest()


def parse(raw):
    def unique(items):
        result = dict(items)
        check(len(result) == len(items), "duplicate request field")
        return result

    check(0 < len(raw) <= 65536, "request too large")
    req = json.loads(raw.decode(), object_pairs_hook=unique)
    check(type(req) is dict and type(req.get("v")) is int and req["v"] == VERSION, "use protocol v1")
    op = req.get("op")
    if op == "start" and "question" in req:
        recipe = req.get("recipe")
        check(approved_question(recipe, req.pop("question")), "unsupported question")
    check(type(op) is str and op in FIELDS and set(req) == {"v", "op"} | FIELDS[op],
          "unsupported request fields")
    if "job" in req:
        check(type(req["job"]) is str and re.fullmatch("wo-[a-f0-9]{16}", req["job"]), "invalid task ID")
    return req


def peer(conn):
    pid, uid, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    check(uid == os.getuid() and pid > 0, "unapproved local peer")


def endpoint(runtime):
    return runtime / "hexgenie.sock"


def call(request, runtime=RUNTIME):
    private(runtime)
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(100)
        conn.connect(str(endpoint(runtime)))
        peer(conn)
        raw = request if type(request) is bytes else json.dumps(request).encode()
        conn.sendall(raw + b"\n")
        conn.shutdown(socket.SHUT_WR)
        with conn.makefile("rb") as stream:
            return json.loads(stream.readline(262144))


def confine(home, worker):
    def inside(p):
        if type(p) is not int and p != os.devnull:
            check(Path(p).resolve().is_relative_to(home), "write outside state")

    source = ROOT / "src/hive"
    allowed = [[str(Path(sys.executable).resolve()), "-I", str(source / "pantheon_operator_adapter.py"),
                verb, "pantheon.lexrank", str(source / "pantheon_operators.py")] for verb in ("run", "verify")]

    def audit(event, args):
        if event.startswith(("socket.connect", "socket.getaddr", "socket.sendto", "socket.bind",
                             "os.system", "os.spawn", "os.exec", "os.symlink")):
            raise PermissionError("offline only")
        if event == "subprocess.Popen":
            check(args[1] in allowed and args[0] == args[1][0] and worker.book.ticket is not None,
                  "unapproved operator")
            t = worker.book.ticket
            worker.book.permit(t, "lexrank", home / t["job"])
        if event == "open" and args[2] & (os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_RDWR | os.O_TRUNC):
            inside(args[0])
        if event in ("os.remove", "os.chmod", "os.rmdir", "os.mkdir", "os.rename", "os.link"):
            inside(args[0])
            if event in ("os.rename", "os.link"):
                inside(args[1])
        if event == "sqlite3.connect":
            path = str(args[0])
            if path.startswith("file:"):
                check(path.startswith(home.as_uri() + "/hive-readonly-") and path.endswith("?mode=ro"),
                      "unexpected snapshot")
                inside(path[7:-8])
            elif path != ":memory:":
                inside(path)
    sys.addaudithook(audit)


def lock_dir(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        raise ValueError("worker already running") from None
    return fd


def error(code, reason):
    return dict(BASE, ok=False, code=code, reason=reason)


class Worker:
    book = None
    state_fd = None
    identity = None

    def __init__(self, home, lab):
        self.home = home
        self.lab = lab
        self.setup_failed = False

    def initialize(self, current, fingerprint):
        fd = lock_dir(self.home)
        try:
            os.chdir(self.home)
            os.environ.clear()
            os.environ.update(PATH="/usr/bin", HOME=str(self.home), TMPDIR=str(self.home),
                              HIVE_RESOURCE_FIXTURE="1", HIVE_STATE_DIR=str(self.home / "state"))
            tempfile.tempdir = str(self.home)
            confine(self.home, self)
            sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
            from scaffold.durable.linux_journey import connect
            self.book = connect(self.home, fingerprint)
        except BaseException:
            # Process-wide audit hooks and environment changes cannot be rolled back.
            self.setup_failed = True
            os.close(fd)
            raise
        self.identity, self.fingerprint, self.state_fd = current, fingerprint, fd

    def request(self, raw):
        if self.setup_failed:
            return error("restart_required", "Setup failed. Restart HIVE before retrying.")
        try:
            req = parse(raw)
        except (ValueError, TypeError, RecursionError) as exc:
            if str(exc) == "unsupported question":
                return error("unsupported_question", "Select the recipe again to restore its offline question.")
            return error("invalid_request", "Use v1 and the documented fields.")
        try:
            current = validate(self.home, self.lab)
            if self.identity is not None:
                check(current == self.identity, "state volume changed")
        except (ValueError, OSError):
            return error("state_unavailable", "Check the state volume, permissions and STOP. Retry health.")
        try:
            fingerprint = release()
            if self.state_fd is None:
                self.initialize(current, fingerprint)
            check(fingerprint == self.fingerprint, "restart after image change")
        except Exception as exc:
            if str(exc) == "worker already running":
                return error("busy", "Use the active worker.")
            return error("dependency", "Check pinned image, Python packages and policy. Restart HIVE.")
        try:
            with self.book.store():
                result = self.book.request(req)
            return dict(BASE, ok=True, release=fingerprint, **result)
        except Exception as exc:
            reason = {"start": "Check consent, recipe and note hashes. Check health before retrying.",
                      "save": "Reopen and check your revision and document size.",
                      "resume": "Review the checkpoint and its evidence. Check health before retrying."}
            return error("refused", reason.get(req["op"], "Check the task state, receipts and files."))


def serve(home, runtime, lab):
    private(runtime)
    lock = lock_dir(runtime)
    worker = Worker(home, lab)
    path = endpoint(runtime)
    if os.path.lexists(path):
        s = path.lstat()
        check(stat.S_ISSOCK(s.st_mode) and s.st_uid == os.getuid(), "unexpected socket entry")
        path.unlink()
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        listener.listen(8)
        while True:
            conn, _ = listener.accept()
            with conn:
                try:
                    conn.settimeout(3)
                    peer(conn)
                    with conn.makefile("rb") as stream:
                        raw = stream.readline(65537)
                        check(raw.endswith(b"\n") and not stream.read(1), "one request per connection")
                    answer = worker.request(raw)
                    conn.sendall(json.dumps(answer).encode() + b"\n")
                except (ValueError, OSError):
                    continue


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["serve", "call"])
    parser.add_argument("--state", type=Path, default=STATE)
    parser.add_argument("--lab", action="store_true", help="isolated staged test tree only")
    args = parser.parse_args()
    os.umask(0o077)
    check(sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize
          and sys.executable == "/usr/bin/python3" and os.getuid() == os.geteuid() == 1000,
          "run /usr/bin/python3 -IB as hexgenie")
    runtime = RUNTIME
    if args.lab:
        base = ROOT.parents[2]
        check(base.parent in [Path("/dev/shm"), Path("/tmp")] and re.fullmatch(r"hxw14-[a-z0-9_]{8}", base.name)
              and ROOT == base / "usr/lib/hexgenie" and args.state == base / "work", "lab root denied")
        private(base)
        runtime = base / "run"
    else:
        check(ROOT == Path("/usr/lib/hexgenie") and args.state == STATE, "production paths required")
    if args.action == "serve":
        serve(args.state, runtime, args.lab)
    else:
        try:
            answer = call(sys.stdin.buffer.read(65537).strip(), runtime)
        except (OSError, ValueError):
            answer = error("offline", "Check the local HIVE user service and retry.")
        print(json.dumps(answer))
        return 0 if answer.get("ok") else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
