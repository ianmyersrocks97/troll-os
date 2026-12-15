"""Pinned Windows launcher. Headless Pilot only. See reports/W16_CONTAINED.md."""
import asyncio
import contextlib
import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import time
import traceback
import zipfile
from pathlib import Path

START = time.monotonic()
BASE = Path("D:/hive-work/hx-resume-20261213/integration")
WORK = BASE / "scaffold/workspace"
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W16-CONTAINED/a1"
READER = WORK / "contained_preview.py"
LAUNCHER = WORK / "test_contained_preview.py"
PINS = {
    WORK / "pantheon_desk.py": "34c33821b42f6d60d3de9805f7c8a29a34d9b99efbd066fbfad64210dbab9b10",
    WORK / "test_pantheon_desk.py": "ebdbe40c241d9297e973177a3db4ca6f141ea7318a8169b5686bda4692104f83",
    READER: "c5314c4633a0d8779243c42a06d55cb32b1df71c820cc9db3aab772a6c83f797",
}
GROUPS = {"test": "prints", "contract": "glass", "security": "prints"}
FAULTS = {"stall": "worker deadline", "revoke": "cancelled before transfer",
          "bad_ready": "cancelled before transfer", "substitute": "display mismatch", "malformed": "display mismatch"}


def reviewed():
    pins = {}
    for path, expected in PINS.items():
        info = path.lstat()
        assert path.resolve(strict=True) == path and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
        assert info.st_size < 64000 and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        raw = path.read_bytes()
        lf = raw.replace(b"\r\n", b"\n")
        assert raw in (lf, lf.replace(b"\n", b"\r\n")) and hashlib.sha256(lf).hexdigest() == expected
        pins[path] = hashlib.sha256(raw).hexdigest()
    return pins


def preflight():
    assert not os.path.lexists(LEDGER / "STOP") and not os.path.lexists(PACKET / "STOP")
    assert PACKET.resolve(strict=True) == PACKET
    pins = reviewed()
    assert pins == original
    w15.blob(LEDGER / "packets/W15-WORKSPACE/a1/integration.json",
             "0d8a1e2c79455a67222d2bd2c5ae3f25d345b647cab6ddc710c23f878c2335ca")
    w15.blob(LEDGER / "packets/W11/a1/s9-recipe-baseline.json",
             "7512cd8f5d02cf9d7b7748cbcdf4d8b6fc5fbe397d2a613e1d6ba92e2aa279dd")
    w15.blob(LEDGER / "packets/W16/a1/s9-contained-stdio.json",
             "7edb6e9b98ab7202afd67f97f2ff8f8709ef5b5f4785faf6c4c60008622420e2")
    return w15.preflight() | pins


def environment(here):
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "OS"}}
    env.update(dict.fromkeys(w15.HOME, str(here)))
    env.update(PATH=str(w15.PYTHON.parent) + ";" + os.path.join(os.environ["SystemRoot"], "System32"),
               DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true",
               HIVE_RESOURCE_FIXTURE="1", PYTHONDONTWRITEBYTECODE="1")
    return env


def child(group, phase):
    here = Path.cwd()
    assert sys.flags.no_site and Path(sys.executable) == w15.PYTHON and here == here.resolve()
    assert here.parent == w15.PACKET and re.fullmatch("desk-[a-z0-9_]{8}", here.name)
    assert os.environ["HIVE_RESOURCE_FIXTURE"] == "1" and all(Path(os.environ[k]) == here for k in w15.HOME)
    cp.running(here)
    checkpoint = cp.receive(sys.stdin.buffer)
    assert checkpoint["tree"] == w15.tree(here)
    assert bool(checkpoint.get("ticket")) == any(here.iterdir()) == (phase == "reopen")
    sys.pycache_prefix = str(here / "pycache")
    loop = asyncio.new_event_loop()
    denied = w15.isolate(here, pins, set())
    try:
        sys.modules["attr"] = None
        sys.path[:] = [str(Path(sys.base_prefix) / d) for d in ("DLLs", "Lib")] + [str(w15.SITE), str(BASE)]
        from scaffold.runner import stage_receipt as stage, test_site_recipe
        module = stage._gateway_module()
        from scaffold.workspace import pantheon_desk as desk
        import textual
        assert Path(textual.__file__).resolve() == w15.SITE / "textual/__init__.py"
        assert textual.__version__ == "6.2.1" and Path(desk.__file__).resolve() == w15.SOURCE
        if phase == "active":
            (here / "policy.yaml").write_bytes(desk.POLICY)
            for name in desk.GOALS:
                (here / name).mkdir()
                for label, data in test_site_recipe.site(name).items():
                    (here / name / label).write_bytes(data)
        host = desk.Desk(checkpoint.get("ticket"))
        app = cp.view_class(desk)(host, module, pins[READER], phase == "reopen")
        start = time.monotonic()
        run = pilot_test(app, desk, group, phase)
        loop.run_until_complete(asyncio.wait_for(run, timeout=55))
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
    finally:
        loop.close()
    cp.running(here)
    assert not denied
    assert not app.is_running
    cp.send(sys.stdout.buffer, dict(closed=phase, ticket=host.ticket, tree=w15.tree(here),
                                    prep_s=round(start - START, 3), ui_s=round(time.monotonic() - start, 3)))


async def pilot_test(app, desk, group, phase):
    here = app.host.root
    size = (80, 24) if phase == "active" else (62, 20)
    name = GROUPS[group]
    async with app.run_test(size=size) as pilot:
        async def see(keys, *expected):
            if keys:
                await pilot.press(*keys.split())
            await pilot.pause()
            rows = [s.text.rstrip() for s in app.screen._compositor.render_strips()]
            assert len(rows) == size[1] and all(len(s) <= size[0] and re.fullmatch(r"[ -~\u2580-\u259f]*", s) for s in rows)
            frame = "\n".join(rows)
            assert app.is_headless and app.size == size and app.focused
            assert "> " + desk.LABELS[app.focused.id[-1]] in frame
            assert all(label in frame for label in desk.LABELS.values())
            assert all(s in frame for s in expected) and "Traceback" not in frame and str(BASE) not in frame
            return frame

        if phase == "active":
            await see("", "Choose a sample", "> 1 Prints")
            await see("1" if name == "prints" else "tab enter", desk.GOALS[name])
            await see("p", "20 active seconds")
            await see("d", "Queued")
            await see("a", "Links checked")
            await see("z", "Verified", "preview.zip", "V Read site text")
        else:
            await see("", "Verified", "2 of 2 attempts", "V Read site text")
        before = w15.tree(here)
        await see("o", "Result receipt", "5 files")
        if group == "security" and phase == "reopen":
            frame = await see("v", "No trusted result", "No preview approved")
            assert "Hill print" not in frame
        if group == "security" and phase == "active":
            request = cp.evidence_for(app.host, pins[READER])
            w15.refuses(lambda: cp.permission(app.module, app.gateway, request, "site.publish"),
                        phrase="gateway denied")
            for _ in FAULTS:
                frame = await see("v", "No trusted result", "No preview approved")
                assert "Hill print" not in frame and "Mill print" not in frame and "Verified" not in frame
        lines = cp.EXPECTED[name].decode().splitlines()
        frame = await see("v", "Saved site" if phase == "reopen" else "Site text", "Verified", *lines)
        assert [row.strip() for row in frame.splitlines() if row.strip() in lines] == lines
        await see("g", "Greek", "Verified")
        await see("b", "High")
        await see("t", "2 of 2 attempts", "0 model calls")
        assert w15.tree(here) == before
        await pilot.press("q")


def display(session, group, phase, previous=None):
    here = session.here
    cp.running(here)
    assert pins == preflight()
    saved = session.saved
    if saved:
        session.unchanged()
    checkpoint = {"tree": w15.tree(here)}
    if saved:
        checkpoint["ticket"] = saved["request"]["ticket"]
    command = [str(w15.PYTHON), "-IB", "-S", str(LAUNCHER), group, phase]
    start = time.monotonic()
    with cp.pipes(command, here, environment(here), 70) as proc:
        cp.send(proc.stdin, checkpoint)
        if previous:
            stale = cp.receive(proc.stdout)
            stale.pop("challenge")
            session.accept(stale)
            cp.send(proc.stdin, previous)
        for fault in (*FAULTS, None) if group == "security" and phase == "active" else (None,):
            message = cp.receive(proc.stdout)
            assert "failed" not in message, message.get("failed")
            challenge = message.pop("challenge")
            try:
                answer = session.read(message, challenge, fault)
            except Exception as exc:
                cp.send(proc.stdin, {"refused": True})
                if not fault:
                    cp.receive(proc.stdout)  # Allow Pilot to observe the refusal before closing.
                    raise
                assert isinstance(exc, ValueError) and str(exc) == FAULTS[fault] and not session.grant.active()
                print("refused", fault, flush=True)
            else:
                assert fault is None and session.grant.active()
                cp.send(proc.stdin, answer)
        end = cp.receive(proc.stdout)
        assert "failed" not in end, end.get("failed")
        assert not proc.stdout.read(1) and proc.wait(timeout=3) == 0
    session.grant.revoke()
    session.unchanged()
    req = session.saved["request"]
    assert end["closed"] == phase and end["ticket"] == req["ticket"] and end["tree"] == req["tree"]
    print("PASS", phase, "Pilot", proc.pid, session.name, req["ticket"]["job"], "zip", req["archive"],
          end["tree"], "prep_s", end["prep_s"], "ui_s", end["ui_s"],
          "wall_s", round(time.monotonic() - start, 3), flush=True)
    if previous:
        print("PASS fresh read challenge refused prior reply on same job")
    return answer


def negative(session):
    saved = session.saved
    request = saved["request"]
    for edit in (dict(consent="q"), dict(path=request["path"] + ".old"), dict(operation="read"),
                 dict(source="0" * 64), dict(display="1" * 64), dict(extra=True),
                 dict(ticket=dict(request["ticket"], proof="2" * 64)),
                 dict(job=dict(request["job"], result={})), dict(job=dict(request["job"], policy=[]))):
        w15.refuses(lambda: session.accept(dict(saved, request=dict(request, **edit))))
    w15.refuses(lambda: session.accept(dict(saved, permission="3" * 64)))
    assert not session.grant.active()
    actual = cp.EXPECTED["prints"]
    rows = actual.splitlines()
    for output in (cp.EXPECTED["glass"], b"\n".join(reversed(rows)), actual + b"\n",
                   actual[:-1], actual + b"\x1b[2J", actual + b"\xe2\x80\xae", b"a" * 257):
        w15.refuses(lambda: cp.verify("prints", output))
    print("PASS wrong consent, path, operation, source, job, grant evidence, order, control bytes, stale text")
    files = session.files

    def bundle(members):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for key, value in sorted(members.items()):
                z.writestr(key, value)
        return out.getvalue()

    original_zip = bundle(files)
    cp.site.archive(original_zip, files)
    changed = dict(files, **{"grain.svg": files["grain.svg"].replace(b"tan", b"red")})
    assert changed != files and len(changed["grain.svg"]) == len(files["grain.svg"])
    for edited in (changed, dict(files, extra=b"extra"), dict(files, **{"../tile": b""}),
                   dict(files, **{"studio.html": files["studio.html"] + b'<img src="unlisted.svg">'})):
        w15.refuses(lambda: cp.site.archive(bundle(edited), files))
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="control-") as tmp:
        root = Path(tmp)
        directory = cp.site.authority._directory(root)
        path = root / "preview.zip"
        path.write_bytes(original_zip)
        tree = w15.tree(root)
        cp.closed(root, directory, tree)
        extra = root / "extra"
        extra.write_bytes(b"")
        w15.refuses(lambda: cp.closed(root, directory, tree))
        extra.unlink()
        path.write_bytes(bundle(changed))
        w15.refuses(lambda: cp.closed(root, directory, tree))
        path.write_bytes(original_zip)
        tree = w15.tree(root)
        prior = path.stat()
        extra.write_bytes(original_zip)
        os.utime(extra, ns=(prior.st_atime_ns, prior.st_mtime_ns))
        extra.replace(path)
        assert path.read_bytes() == original_zip and path.stat().st_mtime_ns == prior.st_mtime_ns
        assert not os.path.samestat(prior, path.stat())
        w15.refuses(lambda: cp.closed(root, directory, tree))
    assert not root.exists()
    print("PASS W11 ZIP substitutions, extra file, escape, hidden link, changed state, same-byte path swap")
    session.unchanged()
    stop = session.here / "state/STOP"
    with stop.open("xb") as f:
        f.write(b"stop")
    w15.refuses(lambda: display(session, "security", "reopen"), phrase="STOP")
    assert stop.is_file()
    print("PASS workspace STOP refused reopen before launch, preserved until cleanup")


def launch(group):
    assert not sys.flags.no_site and Path.cwd() == BASE.resolve() == BASE
    if group == "contract":
        with contextlib.redirect_stdout(io.StringIO()):
            w15.launch("contract")
        print("PASS W15 original contract, direct replay and Pilot cancel", flush=True)
    with tempfile.TemporaryDirectory(dir=w15.PACKET, prefix="desk-") as tmp:
        here = Path(tmp)
        session = cp.Session(here, GROUPS[group], pins[READER])
        prior = display(session, group, "active")
        display(session, group, "reopen", prior if group == "security" else None)
        job = session.saved["request"]["job"]
        print("same evidence", cp.site.digest(session.saved), "attempts", job["attempts"],
              "one result", job["result"]["sha256"], "HIVE calls and tokens 0", flush=True)
        if group == "security":
            negative(session)
    assert not here.exists() and pins == preflight()
    print("PASS", group, "pins", len(pins), "cleanup", True, "wall_s", round(time.monotonic() - START, 3))


if __name__ == "__main__":
    try:
        if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 11):
            raise SystemExit(1)
        assert Path(__file__).resolve() == LAUNCHER and sys.argv[1] in GROUPS
        assert len(sys.argv) == 2 or len(sys.argv) == 3 and sys.argv[2] in ("active", "reopen")
        if not sys.flags.no_site:
            def offline(event, _):
                if event.startswith("socket."):
                    raise PermissionError
            sys.addaudithook(offline)
        original = reviewed()
        sys.pycache_prefix = str(PACKET / "no-bytecode")
        sys.path[:] = [str(Path(sys.base_prefix) / d) for d in ("DLLs", "Lib")] + [str(BASE)]
        from scaffold.workspace import test_pantheon_desk as w15
        assert Path(w15.__file__) == WORK / "test_pantheon_desk.py"
        pins = preflight()
        from scaffold.workspace import contained_preview as cp
        assert Path(cp.__file__) == READER
        if len(sys.argv) == 2:
            launch(sys.argv[1])
        else:
            child(*sys.argv[1:])
    except (Exception, KeyboardInterrupt) as exc:
        frames = [(Path(f.f_code.co_filename).name, n) for f, n in traceback.walk_tb(exc.__traceback__)]
        if sys.flags.no_site:
            sys.__stdout__.buffer.write(json.dumps(dict(failed=frames[-8:]), separators=(",", ":")).encode() + b"\n")
            sys.__stdout__.buffer.flush()
        else:
            print("FAIL", type(exc).__name__, frames[-6:])
            if isinstance(exc, AssertionError) and exc.args and type(exc.args[0]) is list:
                for item in exc.args[0][:8]:
                    if (type(item) is list and len(item) == 2 and type(item[0]) is str
                            and re.fullmatch(r"\w{1,48}\.py", item[0]) and type(item[1]) is int):
                        print(*item)
        raise SystemExit(1) from None
