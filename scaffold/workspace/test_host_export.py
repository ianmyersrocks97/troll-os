"""W17 trusted keyboard driver. Run only at the assigned root under Windows Python -IB."""
import asyncio
import base64
import dataclasses
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import time
import traceback
import zipfile
from contextlib import contextmanager
from pathlib import Path

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W17/a1"
SOURCE = BASE / "scaffold/workspace/host_export.py"
DRIVER = BASE / "scaffold/workspace/test_host_export.py"
START = time.monotonic()
CANARY = "sk-test-" + "A7eN" * 10
PINS = {
    BASE / "scaffold/workspace/test_pantheon_desk.py": "4f5dca8c2327f529fe925bff5fbc070f536e3dcb10dc7f657e73418c718cbad5",
    BASE / "scaffold/workspace/pantheon_desk.py": "8d4a0a9c1b5219cdac42dac66cdc1c64bf70927261337c42fd5a6e0184c5467e",
    BASE / "scaffold/runner/file_primitives.py": "ee9b79105e7daa3847e41b335aa213274d4a7099aae9ffd239cd72e9cc4df2c1",
}


def pinned():
    for file, pin in PINS.items():
        assert file.lstat().st_nlink == 1 and str(file.resolve(strict=True)) == str(file)
        raw = file.read_bytes()
        lf = raw.replace(b"\r\n", b"\n")
        assert raw in (lf, lf.replace(b"\n", b"\r\n")) and hashlib.sha256(lf).hexdigest() == pin
    sys.path.append(str(BASE))
    from scaffold.workspace import test_pantheon_desk as w15
    assert Path(w15.__file__) == next(iter(PINS))
    return w15


def preflight():
    assert str(PACKET.resolve(strict=True)) == str(PACKET)
    assert not any((p / "STOP").exists() for p in (BASE, LEDGER, PACKET))
    w15.blob(PACKET / "s9-dotnet-zip.json", "9bcc3d0674d31f3ba3c25ab4f857777c3e0dd3689dcd11dd2935a8339df73688")
    w15.blob(w15.PACKET / "integration.json", "0d8a1e2c79455a67222d2bd2c5ae3f25d345b647cab6ddc710c23f878c2335ca")
    w15.blob(LEDGER / "packets/W11/a1/s9-recipe-baseline.json",
             "7512cd8f5d02cf9d7b7748cbcdf4d8b6fc5fbe397d2a613e1d6ba92e2aa279dd")
    return w15.preflight() | {p: w15.sha(w15.blob(p)) for p in (*PINS, SOURCE, DRIVER)}


def read(stream):
    line = stream.readline(16384)
    assert line.endswith(b"\n") and CANARY.encode() not in line
    return json.loads(line)


def send(data):
    print(json.dumps(data), flush=True, file=sys.__stdout__)


def child():
    here = Path.cwd()
    assert sys.flags.no_site and Path(sys.executable) == w15.PYTHON and here == here.resolve()
    assert here.parent == w15.PACKET and re.fullmatch("desk-[a-z0-9_]{8}", here.name)
    assert all(Path(os.environ[key]) == here for key in w15.HOME) and os.environ["HIVE_RESOURCE_FIXTURE"] == "1"
    initial = read(sys.stdin.buffer)
    assert initial["tree"] == w15.tree(here)
    pins = preflight()
    sys.pycache_prefix = str(here / "pycache")
    loop = asyncio.new_event_loop()
    denied = w15.isolate(here, pins, set())
    try:
        sys.modules["attr"] = None
        sys.path[:] = [str(Path(sys.base_prefix) / d) for d in ("DLLs", "Lib")] + [str(w15.SITE), str(BASE)]
        from scaffold.runner import file_primitives as files, test_site_recipe
        from scaffold.workspace import host_export as hx
        if not initial["ticket"]:
            assert not any(here.iterdir())
            (here / "policy.yaml").write_bytes(b"policy_version: 1\n")
            for name in hx.SCOPES:
                (here / name).mkdir()
                for file, raw in test_site_recipe.site(name).items():
                    (here / name / file).write_bytes(raw)
        owner = files.FileHost(here)
        from scaffold.workspace import pantheon_desk as desk
        import textual
        assert Path(textual.__file__).resolve() == w15.SITE / "textual/__init__.py" and textual.__version__ == "6.2.1"
        assert Path(desk.__file__).resolve() == w15.SOURCE
        host = desk.Desk(initial["ticket"])
        if initial["fallback"]:
            facts = loop.run_until_complete(w15.exercise("fallback", desk, host, set(), denied))
            assert facts["direct"] and facts["attempts"] == [1, 1] and facts["state"] == "VERIFIED"
            assert not facts["replay_receipts"] and not facts["replay_steps"]
            host.ticket = host._read()[2]
        else:
            loop.run_until_complete(drive(hx, desk, owner, host, initial))
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
    finally:
        loop.close()
    assert not denied and not (LEDGER / "STOP").exists()
    send(dict(ticket=host.ticket, tree=w15.tree(here), denied=denied))


async def drive(hx, desk, owner, host, initial):
    app = hx.preview(desk)(host)
    size = tuple(initial["size"])
    assert size in w15.FOCUS.values()
    snapshot = requested = None
    async with app.run_test(size=size) as pilot:
        while True:
            msg = read(sys.stdin.buffer)
            if "gate" in msg:
                op, path, expected, expiry = msg["gate"]
                try:
                    assert requested == op and str(Path(path)) == path and path == initial["target"]
                    requested = None
                    grant = hx.stage.Grant("HX-W17", op, Path(path), expected, expiry)
                    assert snapshot and hx.digest(snapshot) == msg["binding"]
                    hx.permit(owner, host, snapshot, grant)
                except Exception:
                    send(False)
                else:
                    send(expected)
                continue
            requested = None
            if msg.get("fault") == "stale":
                job, _ = host.inspect()
                Path(job["steps"][0]["accepted"]).write_bytes(CANARY.encode() + b"<title>forged</title>")
                send("changed")
                continue
            if "outcome" in msg:
                app.outcome(msg["outcome"])
            else:
                key = msg["key"]
                assert key in (*desk.LABELS, "x", "w", "v", "escape", "tab", "shift+tab", "enter", "g", "b", "")
                app.event_key = None
                if key:
                    await pilot.press(key)
                if key == "q":
                    break
            await pilot.pause()
            frame = "\n".join(s.text.rstrip() for s in app.screen._compositor.render_strips())
            assert app.is_headless and app.size == size and len(frame.splitlines()) == size[1]
            assert all(label in frame for label in desk.LABELS.values())
            assert "> " + desk.LABELS[app.focused.id[-1]] in frame
            assert all(s not in frame for s in (CANARY, "Traceback", ":\\", "file:", "<html", "<svg", "<title>"))
            reply = dict(screen=frame, event=app.event_key)
            requested = {"w": hx.SAVE, "v": hx.VERIFY}.get(app.event_key)
            if app.event_key == "x":
                snapshot, raw = app.selection
                app.selection = None
                reply.update(snapshot=snapshot, package=base64.b64encode(raw).decode())
            app.event_key = None
            send(reply)
    assert not app.is_running


class Pilot:
    def __init__(self, port, proc):
        self.port, self.proc = port, proc
        self.error = None

    def ask(self, **message):
        self.proc.stdin.write(json.dumps(message).encode() + b"\n")
        self.proc.stdin.flush()
        return read(self.proc.stdout)

    def press(self, key, *visible, cut=None):
        port = self.port
        self.error = None
        reply = self.ask(key=key)
        if key in ("x", "w", "v"):
            if reply["event"] != key:
                port.cancel()
            else:
                try:
                    if key == "x":
                        raw = base64.b64decode(reply["package"], validate=True)
                        result = port.switch(key, reply["snapshot"], raw)
                    else:
                        result = port.perform(port.confirm(key), cut=cut)
                except (ValueError, OSError) as exc:
                    port.cancel()
                    result = "denied"
                    self.error = exc
                reply = self.ask(outcome=result)
        else:
            assert reply["event"] is None
            if key not in ("", "tab", "shift+tab"):
                port.cancel()
        screen = reply["screen"]
        if not all(s in screen for s in visible):
            if self.error:
                raise self.error
            raise AssertionError
        return screen


@contextmanager
def session(port, pins, checkpoint, size="wide", fallback=False):
    here = port.here
    assert pins == preflight() and checkpoint["tree"] == w15.tree(here)
    env = hx.environment(here)
    env.update(dict.fromkeys(w15.HOME, str(here)))
    env.update(PATH=str(w15.PYTHON.parent) + ";C:\\Windows\\System32", DBOS_DISABLE_TELEMETRY="true",
               OTEL_SDK_DISABLED="true", HIVE_RESOURCE_FIXTURE="1", PYTHONDONTWRITEBYTECODE="1")
    argv = (str(w15.PYTHON), "-IB", "-S", str(DRIVER), "pilot")
    with hx.owned(argv, here, env, pipe=True) as proc:
        try:
            assert argv == hx.PILOT
            port.pilot = proc
            setup = dict(checkpoint, size=w15.FOCUS[size], target=str(port.target), fallback=fallback)
            proc.stdin.write(json.dumps(setup).encode() + b"\n")
            proc.stdin.flush()
            ui = Pilot(port, proc)
            yield ui
            closed = read(proc.stdout) if fallback else ui.ask(key="q")
            assert not closed.pop("denied") and closed["tree"] == w15.tree(here)
            checkpoint.update(closed)
            assert proc.wait(timeout=5) == 0 and not proc.stderr.read(1) and not proc.stdout.read(1)
        except Exception:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            positions = re.findall(rb'(\w+\.py)", line (\d+)', proc.stderr.read(8192))
            print("child", positions[-10:])
            raise
        finally:
            port.pilot = None
            port.cancel()
    assert proc.poll() is not None


def complete(ui, name):
    ui.press("", "Choose a sample", "> 1 Prints")
    if name == "glass":
        ui.press("tab", "> 2 Glass")
        ui.press("enter", "glass gallery")
    else:
        ui.press("1", "woodcut portfolio")
    ui.press("p", "20 active seconds")
    ui.press("d", "Queued")
    ui.press("a", "Links checked")
    ui.press("z", "Verified", "5 files", "Local only")
    assert not ui.port.creates and ui.port.pending is None and not ui.port.intent


def round_trip(port, pins, checkpoint):
    with session(port, pins, checkpoint, "wide" if port.name == "prints" else "narrow") as ui:
        complete(ui, port.name)
        ui.press("x", "Windows Preview", "W   Save", "Esc", "PowerShell")
        ui.press("w", "Saved", "V   Allow", "read-only")
        assert port.creates == 1 and port.launches == 0 and not port.verified
        ui.press("v", "Verified export", "5 of 5")
        assert port.launches == port.reaped == 1 and port.verified and port.decisions == 2
        assert port.target.read_bytes() == port.raw
        ui.press("o", "Verified", "5 files", "Local only")
        send(dict(name=port.name, size="80x24" if port.name == "prints" else "62x20",
                  zip_sha256=hx.sha(port.raw), bytes=len(port.raw),
                  proof_sha256=port.verified[0], checker_s=port.seconds, decisions=port.decisions))


def fallback(port, pins, checkpoint):
    with session(port, pins, checkpoint, fallback=True):
        assert not port.intent and port.pilot is not None
    assert not port.creates and not port.launches and not port.decisions and not any(port.folder.iterdir())
    send(dict(fallback="W15 direct Pantheon", attempts=[1, 1], replay_steps=0, replay_receipts=0))


def interrupted(port, pins, checkpoint):
    with session(port, pins, checkpoint, "narrow") as ui:
        complete(ui, port.name)
        ui.press("x", "Review only")
        ui.press("w", "Export not approved", "unverified", cut="after")
        assert type(ui.error) is InterruptedError and port.creates == 1 and not port.verified
        assert not port.launches and port.target.read_bytes() == port.raw
        identity = hx.files._regular(port.target, 4096)
    # A fresh interpreter reopens the unchanged W15 Store. Only a surviving
    # trusted parent can attest to the uncertain file's original identity.
    old = checkpoint.copy()
    with session(port, pins, checkpoint) as ui:
        ui.press("", "Verified", "2 of 2")
        ui.press("v", "Export not approved")
        ui.press("x", "Check pending")
        ui.press("v", "Verified export")
        proof = port.verified
        ui.press("x", "Check pending")
        ui.press("v", "Prior readback still matches")
        assert port.verified == proof and port.launches == 1 and port.decisions == 3
    assert checkpoint == old and identity == hx.files._regular(port.target, 4096) == port.saved
    send(dict(after_create="unverified until new approval", replay="same bytes and identity, fresh permission",
              decisions=port.decisions, unchanged_store=True))


def unpublished(port, pins, checkpoint):
    with session(port, pins, checkpoint) as ui:
        complete(ui, port.name)
        ui.press("x", "Review only")
        ui.press("w", "Export not approved", cut="before")
        assert type(ui.error) is InterruptedError
        assert (port.root / "pending.zip").read_bytes() == port.raw
        assert not any(port.folder.iterdir()) and not port.creates and not port.launches
        ui.press("w", "Export not approved")
        ui.press("o", "Local only", "Verified")
        assert port.decisions == 1 and not port.target.exists()
    send(dict(before_create="staging retained, no target or implicit retry", fallback="local verified"))


def refusal(call):
    try:
        call()
    except (ValueError, OSError):
        return
    raise AssertionError("expected refusal")


def cancel_local(port, pins, checkpoint):
    with session(port, pins, checkpoint) as ui:
        ui.press("1", "woodcut portfolio")
        ui.press("p", "20 active seconds")
        ui.press("d", "Queued")
        ui.press("a", "Links checked")
        ui.press("c", "BLOCKED / operator cancel", "1 of 2")
        ui.press("z", "BLOCKED / operator cancel")
        ui.press("x", "Export not approved")
        assert not port.decisions and not port.creates and not port.launches
    send(dict(local_cancel="W15 cancelled after one step, Pack blocked"))


def consent(port, pins, checkpoint):
    with session(port, pins, checkpoint, "narrow") as ui:
        ui.press("x", "Export not approved")
        ui.press("m", "Choose a sample")
        complete(ui, port.name)
        ui.press("w", "Export not approved")
        ui.press("x", "Review only")
        ui.press("escape", "Export closed")
        ui.press("w", "Export not approved")
        ui.press("x", "Review only")
        ui.press("c", "Export closed")
        ui.press("x", "Review only")
        ui.press("g", "Display only", "Greek")
        ui.press("b", "High")
        ui.press("w", "Export not approved")
        ui.press("x", "Review only")
        ui.press("tab", "> 2 Glass")
        ui.press("enter", "Sample locked")
        ui.press("w", "Export not approved")
        ui.press("x", "Review only")
        for _ in range(7):
            ui.press("shift+tab")
        ui.press("", "> C Cancel", "Review only")
        assert port.intent == hx.SAVE
        ui.press("enter", "Export closed")
        assert not port.intent
        ui.press("w", "Export not approved")
        assert not port.decisions and not port.creates and not port.launches
    with session(port, pins, checkpoint, "narrow") as ui:
        ui.press("x", "Review only")
        port.deadline = time.monotonic() - 1
        ui.press("w", "Export not approved")
        ui.press("x", "Review only")
        stop = port.root / "STOP"
        stop.touch()
        ui.press("w", "Export not approved")
        assert stop.is_file()
        stop.unlink()
        assert not port.decisions and not port.creates and not port.launches and not any(port.folder.iterdir())
        ui.press("x", "Review only")
        assert ui.ask(fault="stale") == "changed"
        ui.press("w", "Export not approved")
        ui.press("o", "No trusted result")
        assert not port.decisions and not port.creates and not port.launches
    send(dict(refused=["unfinished", "no X", "Escape", "C", "Enter on Cancel", "theme", "sample change", "idle", "STOP",
                       "stale audit including synthetic canary"], host_effects=0))


def attacks(port, pins, checkpoint):
    with session(port, pins, checkpoint) as ui:
        complete(ui, port.name)
        reply = ui.ask(key="x")
        assert reply["event"] == "x"
        raw = base64.b64decode(reply["package"], validate=True)
        description = reply["snapshot"]
        port.switch("x", description, raw)
        grant = port.confirm("w")
        for path in (Path("preview.zip"), port.root / "decoy", port.folder / "PREVIEW.ZIP",
                     port.folder / "preview.zip:other", port.folder / "preview.zip.",
                     port.folder / ".." / port.folder.name / "preview.zip"):
            refusal(lambda: port._check(dataclasses.replace(grant, destination=path)))
        for fields in (dict(work_id="HX-W15"), dict(operation=hx.VERIFY), dict(operation="other_app"),
                       dict(input_digest="0" * 64), dict(vault_ref=CANARY), dict(expires_ns=0)):
            refusal(lambda: port._check(dataclasses.replace(grant, **fields)))
        for invalid in (None, {"key": "w", "grant": CANARY}, True, object()):
            refusal(lambda: port._check(invalid))
        refusal(lambda: port._permission(grant))  # No independent W key reached Pilot.
        grant.revoke()
        refusal(lambda: port.perform(grant))
        # A correctly formed but expired approval must fail before a permission request.
        expiry = time.time_ns() - 1
        port.switch("x", description, raw)
        port.pending = dataclasses.replace(grant, expires_ns=expiry, input_digest=port._digest(hx.SAVE, expiry))
        refusal(lambda: port.perform(port.pending))
        assert port.pending is None
        for field in ("task", "tools", "binding", "result"):
            refusal(lambda: port.switch("x", dict(description, **{field: "0" * 64}), raw))
        refusal(lambda: port.switch("x", dict(description, name="glass"), raw))
        refusal(lambda: port.switch("x", description, raw[:-1] + b"X"))
        ui.press("x", "Review only")
        parent = port.folder
        parent.rename(port.root / "moved")
        parent.mkdir()
        ui.press("w", "Export not approved")
        assert not port.decisions and not any(parent.iterdir())
        parent.rmdir()
        (port.root / "moved").rename(parent)
        # Exact same valid archive is still foreign without a creation witness.
        port.target.write_bytes(raw)
        stamp = hx.files._regular(port.target, 4096)
        ui.press("x", "Review only")
        ui.press("w", "Export not approved")
        assert port.target.read_bytes() == raw and stamp == hx.files._regular(port.target, 4096)
        assert not port.creates and not port.launches and not port.verified
    send(dict(conflict="foreign exact ZIP preserved", scope_swap="refused", revoked=True, stale=True,
              malformed_and_rebound_grants="refused", menu_only="refused"))


def physical(port, pins, checkpoint):
    with session(port, pins, checkpoint) as ui:
        complete(ui, port.name)
        ui.press("x", "Review only")
        ui.press("w", "Saved")
        # Equal count, same approved names, credible digests, wrong final body.
        names = sorted(port.manifest)
        fake = [hx.sha(n.encode()) + port.manifest[n] for n in names]
        fake[-1] = hx.sha(names[-1].encode()) + port.manifest[names[0]]
        refusal(lambda: hx.proof(("\r\n".join(fake) + "\r\n").encode(), port.manifest))
        # Faults affect this single newly created output only.
        extra = port.folder / "extra"
        extra.touch()
        ui.press("v", "Export not approved")
        assert extra.exists()
        extra.unlink()
        link = port.root / "hardlink"
        os.link(port.target, link)
        ui.press("x", "Check pending")
        ui.press("v", "Export not approved")
        assert link.read_bytes() == port.raw
        link.unlink()
        ads = Path(str(port.target) + ":test")
        ads.write_bytes(b"alternate")
        refusal(lambda: hx._plain_stream(port.target))
        ui.press("x", "Check pending")
        ui.press("v", "Export not approved")
        assert ads.read_bytes() == b"alternate"
        ads.unlink()
        alt = io.BytesIO()
        with zipfile.ZipFile(alt, "w", zipfile.ZIP_DEFLATED) as z:
            for n in names:
                data = port.sample[n]
                z.writestr(n, data if n != names[0] else data[:-1] + b"!")
        with zipfile.ZipFile(alt) as z:
            assert z.namelist() == names and z.testzip() is None
        port.target.write_bytes(alt.getvalue())
        ui.press("x", "Check pending")
        ui.press("v", "Export not approved")
        assert port.target.read_bytes() == alt.getvalue() and not port.verified and not port.launches
    send(dict(refused=["substitute proof", "extra child", "Windows hardlink", "alternate stream",
                       "valid substitute ZIP"], launches=0))


def cancel_checker(port, pins, checkpoint):
    with session(port, pins, checkpoint, "narrow") as ui:
        complete(ui, port.name)
        ui.press("x", "Review only")
        ui.press("w", "Saved")
        original = port.apps
        port.apps = [(str(hx.PS), "0" * 64, original[0][2]), original[1]]
        ui.press("v", "Export not approved")
        assert not port.launches
        port.apps = original
        ui.press("x", "Check pending")
        ui.press("v", "Export not approved", cut="cancel")
        assert port.reaped == port.launches == 1 and not port.verified
        assert port.target.read_bytes() == port.raw
        ui.press("x", "Check pending")
        ui.press("v", "Export not approved")
        assert port.reaped == port.launches == 1 and not port.verified
    send(dict(app_pin_drift="refused before launch", live_cancellation="reaped", unverified_bytes="preserved"))


def launch(group):
    global hx
    assert not sys.flags.no_site and str(Path.cwd()) == str(BASE)
    pins = preflight()
    from scaffold.workspace import host_export as hx
    from scaffold.runner import test_site_recipe
    hx._apps()
    cases = {"test": [("prints", round_trip), ("glass", round_trip)],
             "contract": [("prints", interrupted), ("glass", unpublished), ("prints", fallback), ("prints", cancel_local)],
             "security": [("prints", consent), ("prints", attacks), ("glass", physical), ("glass", cancel_checker)]}
    for name, case in cases[group]:
        with tempfile.TemporaryDirectory(prefix="export-", dir=PACKET) as temp, \
                tempfile.TemporaryDirectory(prefix="desk-", dir=w15.PACKET) as tmp:
            root, here = Path(temp), Path(tmp)
            checkpoint = dict(tree=w15.tree(here), ticket=None)
            port = hx.Desktop(root, here, name, test_site_recipe.site(name))
            sentinel = root / "decoy"
            sentinel.write_bytes(b"leave me here")
            before = hx.files._regular(sentinel, 20)
            started = time.monotonic()
            case(port, pins, checkpoint)
            elapsed = round(time.monotonic() - started, 3)
            assert hx.files._regular(sentinel, 20) == before and sentinel.read_bytes() == b"leave me here"
            assert port.pending is None and not port.intent and port.launches == port.reaped
        assert not root.exists() and not here.exists()
        send(dict(case=case.__name__, seconds=elapsed, job=checkpoint["ticket"]["job"],
                  creates=port.creates, launches=port.launches,
                  reaped=port.reaped, scratch_removed=True, sentinel="unchanged"))
    assert pins == preflight()
    send(dict(group=group, wall_s=round(time.monotonic() - START, 3), pins=len(pins), activation="NOT_RUN"))


if __name__ == "__main__":
    if (not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or os.name != "nt"
            or sys.version_info[:2] != (3, 11) or len(sys.argv) != 2 or Path(__file__).resolve() != DRIVER):
        raise SystemExit(1)
    w15 = pinned()
    if sys.argv[1] == "pilot":
        child()
    else:
        try:
            launch(sys.argv[1])
        except Exception as exc:
            print("FAIL", type(exc).__name__, [(f.name, f.lineno) for f in traceback.extract_tb(exc.__traceback__)])
            raise SystemExit(1) from None
