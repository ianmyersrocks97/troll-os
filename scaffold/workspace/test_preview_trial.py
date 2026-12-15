"""Private-pipe development checks. Keep transcripts and Store receipts in memory."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import zipfile

START = time.monotonic()
ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.no_site
        and sys.version_info[:2] == (3, 11) and Path.cwd() == ROOT.resolve() == ROOT
        and len(sys.argv) == 2 and sys.argv[1] in ("test", "contract", "security")):
    raise SystemExit(1)
sys.pycache_prefix = str(ROOT / "ledger/overseer/packets/W16/a1/no-bytecode")
sys.path[:] = [str(Path(sys.base_prefix) / d) for d in ("DLLs", "Lib")] + [str(ROOT)]
from scaffold.workspace import preview_trial as trial

trial.setup()
cp, w15 = trial.cp, trial.w15


@contextlib.contextmanager
def pipe(keys):
    r, w = os.pipe()
    with os.fdopen(r, "rb", buffering=0) as source:
        with os.fdopen(w, "wb") as sink:
            sink.write(keys)
        yield source


def transcript(text, name):
    assert len(text) < 2048 and all(re.fullmatch("[ -~]{0,62}", s) for s in text.splitlines())
    site = cp.EXPECTED[name].decode()
    assert text.count(site) == 2 and text.count("Allow one text read") == 2
    assert "No work repeated." in text and text.endswith("Trial complete. Temporary files removed.\n")
    assert "sha256" not in text and "wo-" not in text and str(ROOT) not in text


def command(keys, *extra):
    with tempfile.TemporaryDirectory(dir=trial.PACKET, prefix="test-") as tmp:
        p = subprocess.run([sys.executable, "-IB", "scaffold/workspace/preview_trial.py", *extra], cwd=ROOT,
                           env=trial.launcher.environment(Path(tmp)), input=keys, capture_output=True,
                           close_fds=True, timeout=155)
    assert not os.path.lexists(tmp) and not p.stderr and len(p.stdout) < 2048
    text = p.stdout.decode("ascii").replace("\r\n", "\n")
    if extra or not keys:
        assert p.returncode == 1 and ("Unexpected answer" if extra else "Input ended") in text
        assert "Trial complete" not in text
    else:
        assert p.returncode == 0
        transcript(text, "prints")
    print("PASS direct command", "unexpected argument" if extra else "EOF" if not keys else "Prints")


def inventory(session):
    # Count every file at the *actual* save boundary, including the unused fixture.
    root = session.here
    req = session.saved["request"]
    job = req["job"]["job"]
    expected = {"policy.yaml", "state/hive.sqlite3"}
    for label in ("workorder-usage", "run_ledger"):
        expected.update("state/" + label + suffix for suffix in (".jsonl", ".jsonl.lock"))
    for sample, scope in cp.site.SCOPES.items():
        expected.update(sample + "/" + n for n in ("index.html", *scope[1:]))
    expected.update(f"state/output/workorders/{job}/step-{i}/attempt-1/{n}"
                    for i, n in ((1, "audit.json"), (1, "audit.md"), (2, "preview.zip")))
    paths = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    assert expected <= paths
    assert all(re.fullmatch(r"state/artifacts/[a-f0-9]{64}\.json", path) for path in paths - expected)
    package = cp.site.read(cp.path_for(root, job), 2048)
    assert cp.sha(package) == req["archive"] and cp.extract(package) == cp.EXPECTED[session.name]
    with zipfile.ZipFile(io.BytesIO(package)) as bundle:
        names = sorted(bundle.namelist())
        identity = cp.site.digest({n: cp.sha(bundle.read(n)) for n in names})
        assert identity == req["manifest"] == cp.site.SCOPES[session.name][0]
        assert all(bundle.read(n) == (root / session.name / n).read_bytes() for n in names)
    return len(paths), len(paths - expected), len(package)


class Observed(trial.Trial):
    def visit(self, reopened):
        start = time.monotonic()
        previous = self.pid, self.challenge, self.session.grant
        super().visit(reopened)
        duration = round(time.monotonic() - start, 3)
        assert previous[0] != self.pid and previous[1] != self.challenge and previous[2] is not self.session.grant
        assert not self.session.grant.active()
        req = self.session.saved["request"]
        if not reopened:
            self.proof = cp.site.digest(self.session.saved)
        assert self.proof == cp.site.digest(self.session.saved)
        files, artifacts, size = inventory(self.session)
        assert re.fullmatch(r"Linux \d+ reaped 0 ok EACCES read x2 write x1 sent " + str(size)
                            + r" bytes seconds [0-9.]+\n", self.readers[-1])
        print("PASS", self.session.name, "reopened" if reopened else "active", self.pid, "wall_s", duration,
              "entries", req["tree"]["entries"], "bytes", req["tree"]["bytes"], "files", files,
              "artifacts", artifacts, self.readers[-1].strip(), file=sys.__stdout__, flush=True)


def positive(name):
    keys = b"1\nb\nv\ns\nr\nv\n" if name == "prints" else b"2\r\nB\r\nV\r\nS\r\nR\r\nV\r\n"
    with pipe(keys) as source, contextlib.redirect_stdout(io.StringIO()) as screen:
        app = Observed(source)
        app.run()
    transcript(screen.getvalue(), name)
    assert len(app.readers) == 2 and not os.path.lexists(app.here)
    job = app.session.saved["request"]["job"]
    assert job["attempts"] == [1, 1] and len(job["receipts"]) == 2 and len(job["policy"]) == 2
    print("PASS fresh grants, unchanged evidence, two attempts, one result, zero new steps, no HIVE calls")
    return job


def fallback(glass):
    with contextlib.redirect_stdout(io.StringIO()) as evidence:
        w15.launch("contract")
    lines = evidence.getvalue().splitlines()
    prints, = [json.loads(s.removeprefix("PASS fallback "))["facts"] for s in lines if s.startswith("PASS fallback ")]
    assert prints["direct"] and prints["replay_steps"] == prints["replay_receipts"] == 0
    assert any(s.startswith("PASS cancel ") for s in lines)
    assert all(prints[k] != glass[k] for k in ("job", "binding", "definition", "verdict", "result"))
    assert all(a != b for a, b in zip(prints["outputs"], glass["outputs"], strict=True))
    print("PASS unchanged W15 direct replay with zero steps/receipts, cancel and distinct Glass results at both stages")


def negative(app):
    session = app.session
    saved = session.saved
    req = saved["request"]
    w15.refuses(lambda: session.accept({"request": req}), KeyError)
    w15.refuses(lambda: session.accept(dict(saved, permission="0" * 64)))
    stale = dict(req, ticket=dict(req["ticket"], proof="0" * 64))
    w15.refuses(lambda: session.accept(dict(saved, request=stale)))
    assert not session.grant.active()

    # Real closed ZIP, different plausible text, valid compression, CRC, members, length and file time.
    target = cp.path_for(app.here, req["ticket"]["job"])
    info, original = target.stat(), target.read_bytes()
    changed = dict(session.files)
    changed["index.html"] = changed["index.html"].replace(b"Hill print", b"Hill proof")
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(original)) as old, zipfile.ZipFile(out, "w") as new:
        for entry in old.infolist():
            new.writestr(entry, changed[entry.filename])
    forged = out.getvalue()
    assert len(forged) == len(original) and b"Hill proof" in cp.extract(forged)
    cp.site.archive(forged, changed)
    w15.refuses(lambda: cp.site.archive(forged, session.files))
    try:
        target.write_bytes(forged)
        os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns))
        assert os.path.samestat(target.stat(), info) and target.stat().st_mtime_ns == info.st_mtime_ns
        w15.refuses(lambda: trial.Trial.visit(app, True))
    finally:
        target.write_bytes(original)
        os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns))
    session.unchanged()
    receipt = app.here / "state/run_ledger.jsonl"
    hidden = receipt.with_suffix(".absent")
    receipt.rename(hidden)
    try:
        w15.refuses(lambda: trial.Trial.visit(app, True))
    finally:
        hidden.rename(receipt)
    session.unchanged()
    print("PASS withheld missing permission, altered binding, stale ticket, same-size ZIP and missing ledger",
          file=sys.__stdout__, flush=True)


class Stale(Observed):
    def confirm(self, proc, answer):
        if self.pid is None:
            self.old = answer
            return super().confirm(proc, answer)
        assert self.old["binding"] != answer["binding"] and self.old["text"] == answer["text"]
        self.substituted = True
        return super().confirm(proc, self.old)

    def visit(self, reopened):
        if not reopened:
            super().visit(False)
            negative(self)
            return
        w15.refuses(lambda: super(Stale, self).visit(True), phrase="preview refused")
        assert self.substituted and not self.session.grant.active()
        self.session.unchanged()
        stop = self.here / "state/STOP"
        with stop.open("xb") as f:
            f.write(b"test")
        w15.refuses(lambda: trial.Trial.visit(self, True), phrase="STOP")
        assert stop.is_file()
        raise trial.Quit


def security():
    command(b"", "prints")
    command(b"")
    for raw in (b"V\n", b"1x\n", b" 1\n", b"1\r\r\n", b"\x1b[2J\n", b"\x00", b"1", b"\xff\n", b"1" * 100):
        with pipe(raw) as source:
            w15.refuses(lambda: trial.Keys(source).key("12", time.monotonic() + 1, None), trial.Invalid)
    with pipe(b"v\n") as source:
        w15.refuses(lambda: trial.Keys(source).key("v", time.monotonic() - 1, None), TimeoutError)
    w15.refuses(lambda: cp.send(io.BytesIO(), "x" * 8192))
    w15.refuses(lambda: cp.receive(io.BytesIO(b"x" * 8193)))
    w15.refuses(lambda: cp.verify("prints", b"x" * 257))
    with tempfile.TemporaryDirectory(dir=trial.PACKET, prefix="limit-") as tmp:
        package = Path(tmp) / "preview.zip"
        package.write_bytes(b"x" * 2049)
        w15.refuses(lambda: cp.site.read(package, 2048))
    assert not os.path.lexists(tmp)
    print("PASS premature, malformed, incomplete and timed out input. Refused oversized keys, messages, view and ZIP")
    with pipe(b"2\nb\nq\n") as source, contextlib.redirect_stdout(io.StringIO()) as screen:
        cancel = trial.Trial(source)
        w15.refuses(cancel.run, trial.Quit)
    assert not os.path.lexists(cancel.here) and cancel.session.saved is None and not cancel.readers
    assert "Allow one text read" in screen.getvalue() and "Cobalt bowl" not in screen.getvalue()
    print("PASS quit before read, no permission, no worker, no leftover desk", flush=True)
    with pipe(b"1\nb\nv\ns\nr\nv\n") as source, contextlib.redirect_stdout(io.StringIO()) as screen:
        app = Stale(source)
        w15.refuses(app.run, trial.Quit)
    assert not os.path.lexists(app.here) and len(app.readers) == 2
    assert screen.getvalue().count("Hill print") == 1 and "Saved site text" not in screen.getvalue()
    assert "Trial complete" not in screen.getvalue()
    print("PASS prior reply rejected by fresh desk, STOP preserved until cleanup", app.readers[1].strip())


group = sys.argv[1]
if group == "test":
    command(b"1\r\nB\r\nV\r\nS\r\nR\r\nV\r\n")
    positive("prints")
elif group == "contract":
    fallback(positive("glass"))
else:
    security()
assert trial.pins == trial.preflight()
print("PASS", group, "pins", len(trial.pins), "cleanup true", "wall_s", round(time.monotonic() - START, 3))
