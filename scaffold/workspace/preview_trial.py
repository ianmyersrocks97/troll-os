"""One disposable local trial. Start from the admitted checkout with python -IB."""
import asyncio
import contextlib
import hashlib
import io
import os
from pathlib import Path
import re
import signal
import stat
import sys
import tempfile
import threading
import time

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W16/a1"
PROGRAM = BASE / "scaffold/workspace/preview_trial.py"
LAUNCHER = PROGRAM.with_name("test_contained_preview.py")
PIN = "5c73a11c545313c3a149a6a60214b0bbed419ba6a9deb89c422647db39d892a3"

INTERRUPTED = False


def interrupt(*_):
    # Let the relay cancel or finish and report reaping before we exit.
    global INTERRUPTED
    INTERRUPTED = True


def running(here=None):
    if INTERRUPTED:
        raise Quit
    if any(os.path.lexists(p / "STOP") for p in (LEDGER, PACKET, LEDGER / "packets/W16-CONTAINED/a1")):
        raise ValueError("STOP")
    if here:
        cp.running(here)


def reviewed():
    info = LAUNCHER.lstat()
    assert LAUNCHER.resolve(strict=True) == LAUNCHER and stat.S_ISREG(info.st_mode)
    assert info.st_nlink == 1 and info.st_size < 64000 and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    raw = LAUNCHER.read_bytes()
    lf = raw.replace(b"\r\n", b"\n")
    assert raw in (lf, lf.replace(b"\n", b"\r\n")) and hashlib.sha256(lf).hexdigest() == PIN
    return hashlib.sha256(raw).hexdigest()


def preflight():
    running()
    return launcher.preflight() | {LAUNCHER: reviewed(), PROGRAM: w15.sha(w15.blob(PROGRAM))}


def setup():
    global cp, w15, launcher, pins
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 11)):
        raise ValueError
    assert Path(__file__).resolve(strict=True) == PROGRAM and PACKET.resolve(strict=True) == PACKET
    running()
    if not sys.flags.no_site:
        assert Path.cwd() == BASE.resolve() == BASE

        def offline(event, _):
            if event.startswith("socket."):
                raise PermissionError
        sys.addaudithook(offline)
    reviewed()
    sys.pycache_prefix = str(PACKET / "no-bytecode")
    sys.path[:] = [str(Path(sys.base_prefix) / d) for d in ("DLLs", "Lib")] + [str(BASE)]
    from scaffold.workspace import test_contained_preview as launcher
    assert Path(launcher.__file__) == LAUNCHER
    # Initialize the reviewed launcher's data as in its own entry point.
    launcher.original = launcher.reviewed()
    from scaffold.workspace import test_pantheon_desk as w15
    assert Path(w15.__file__) == launcher.WORK / "test_pantheon_desk.py"
    launcher.w15 = w15
    pins = preflight()
    from scaffold.workspace import contained_preview as cp
    assert Path(cp.__file__) == launcher.READER


async def pilot_run(app, desk, name, reopened, denied):
    """Only these key paths exist. No terminal text is forwarded to the Desk."""
    source, sink = sys.__stdin__.buffer, sys.__stdout__.buffer
    here = app.host.root
    end = time.monotonic() + 55
    async with app.run_test(size=(62, 20)) as pilot:
        async def screen(keys, *expected):
            running(here)
            if keys:
                await pilot.press(*keys.split())
            await pilot.pause()
            rows = [s.text.strip() for s in app.screen._compositor.render_strips()]
            assert not denied and app.is_headless and app.focused and len(rows) == 20
            assert all(word in "\n".join(rows) for word in expected)
            assert app.page not in ("Check failed", "Stopped")
            running(here)
            return rows

        if reopened:
            await screen("", "Verified", "2 of 2 attempts", "V Read site text")
        else:
            await screen("", "Choose a sample", "> 1 Prints")
            await screen("1" if name == "prints" else "tab enter", desk.GOALS[name])
            await screen("p", "20 active seconds")
            await screen("d", "Queued")
            await screen("a", "Links checked")
            await screen("z", "Verified", "preview.zip", "V Read site text")
        await screen("o", "Result receipt", "5 files")
        assert app.host.name == name
        tree = w15.tree(here)
        cp.send(sink, dict(pid=os.getpid(), end=end, ticket=app.host.ticket, tree=tree))
        assert await asyncio.to_thread(cp.receive, source) == "v" and time.monotonic() < end
        assert tree == w15.tree(here)
        rows = await screen("v", "Saved site" if reopened else "Site text", "Verified", "Text only")
        lines = cp.EXPECTED[name].decode("ascii").splitlines()
        first = rows.index(lines[0])
        body = "\n".join(rows[first:first + len(lines)])
        cp.verify(name, body.encode("ascii"))
        assert tree == w15.tree(here) and time.monotonic() < end
        cp.send(sink, dict(view=body))
        if not reopened:
            assert await asyncio.to_thread(cp.receive, source) == "s"
        running(here)
        assert tree == w15.tree(here) and time.monotonic() < end
        await pilot.press("q")


def child():
    here = Path.cwd()
    assert sys.flags.no_site and Path(sys.executable) == w15.PYTHON and here == here.resolve()
    assert here.parent == w15.PACKET and re.fullmatch("desk-[a-z0-9_]{8}", here.name)
    assert os.environ["HIVE_RESOURCE_FIXTURE"] == "1" and all(Path(os.environ[k]) == here for k in w15.HOME)
    running(here)
    state = cp.receive(sys.stdin.buffer)
    name, ticket = state["name"], state["ticket"]
    assert name in cp.EXPECTED and state["code"] == pins[PROGRAM] and state["tree"] == w15.tree(here)
    assert (ticket is not None) == any(here.iterdir()) and (ticket is None or ticket["name"] == name)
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
        if ticket is None:
            (here / "policy.yaml").write_bytes(desk.POLICY)
            for sample in desk.GOALS:
                (here / sample).mkdir()
                for label, data in test_site_recipe.site(sample).items():
                    (here / sample / label).write_bytes(data)
        host = desk.Desk(ticket)
        app = cp.view_class(desk)(host, module, pins[launcher.READER], ticket is not None)
        loop.run_until_complete(asyncio.wait_for(pilot_run(app, desk, name, ticket is not None, denied), timeout=55))
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
    finally:
        loop.close()
    running(here)
    assert not denied and not app.is_running
    cp.send(sys.stdout.buffer, dict(closed=os.getpid(), ticket=host.ticket, tree=w15.tree(here)))


class Quit(Exception):
    pass


class Invalid(Exception):
    pass


class Keys:
    """Read at most one short line per choice, including native console CRLF."""
    def __init__(self, raw):
        self.raw, self.pending = raw, b""

    def key(self, options, deadline, here):
        # Use raw reads so a timed-out console read holds no buffered I/O lock.
        complete = threading.Event()

        def line():
            try:
                while b"\n" not in self.pending and len(self.pending) <= 2:
                    chunk = self.raw.read(64)
                    if not chunk:
                        break
                    self.pending += chunk
            except Exception:
                self.pending = b""
            finally:
                complete.set()

        threading.Thread(target=line, daemon=True).start()
        while not complete.wait(.15):
            running(here)
            if time.monotonic() >= deadline:
                raise TimeoutError
        running(here)
        if time.monotonic() >= deadline:
            raise TimeoutError
        if not self.pending:
            raise EOFError
        answer, sep, self.pending = self.pending.partition(b"\n")
        if not sep or not re.fullmatch(rb"[a-zA-Z12]\r?", answer):
            raise Invalid
        key = answer[:1].decode("ascii").lower()
        if key == "q":
            raise Quit
        if key not in options:
            raise Invalid
        return key


class Trial:
    def __init__(self, raw):
        self.keys = Keys(raw)
        self.here = self.pid = self.challenge = None
        self.readers = []

    def ask(self, text, options, end=None):
        running(self.here)
        deadline = end - 3 if end else time.monotonic() + 120
        if end:
            seconds = int(deadline - time.monotonic())
            if seconds <= 0:
                raise TimeoutError
            print(f"About {seconds} seconds left on this desk.")
        print(text, flush=True)
        return self.keys.key(options, deadline, self.here)

    def read(self, proc, ready):
        session = self.session
        running(self.here)
        cp.send(proc.stdin, "v")
        message = cp.receive(proc.stdout)
        challenge = message.pop("challenge")
        assert challenge != self.challenge
        self.challenge = challenge
        request = message["request"]
        assert request["ticket"] == ready["ticket"] and request["tree"] == ready["tree"]
        running(self.here)
        # Keep the reviewed worker's diagnostic line off the foreground screen.
        with contextlib.redirect_stdout(io.StringIO()) as log:
            answer = session.read(message, challenge)
        try:
            self.readers.append(log.getvalue())
            running(self.here)
            frame = self.confirm(proc, answer)
            assert frame == {"view": answer["text"]} and session.grant.active()
            session.unchanged()
            running(self.here)
            return cp.verify(session.name, frame["view"].encode("ascii"))
        finally:
            session.grant.revoke()

    def confirm(self, proc, answer):
        cp.send(proc.stdin, answer)
        return cp.receive(proc.stdout)

    def visit(self, reopened):
        session, here = self.session, self.here
        running(here)
        if reopened:
            session.unchanged()
        assert pins == preflight()
        saved = session.saved["request"] if reopened else None
        state = dict(name=session.name, tree=w15.tree(here), code=pins[PROGRAM],
                     ticket=saved["ticket"] if saved else None)
        if reopened:
            assert self.pid and state["tree"] == saved["tree"]
        else:
            assert not self.pid and not any(here.iterdir())
        command = [str(w15.PYTHON), "-IB", "-S", str(PROGRAM)]
        running(here)
        with cp.pipes(command, here, launcher.environment(here), 70) as proc:
            try:
                cp.send(proc.stdin, state)
                ready = cp.receive(proc.stdout)
                pid, end = ready["pid"], ready["end"]
                assert type(pid) is int and pid > 0 and pid != self.pid
                assert type(end) is float and time.monotonic() < end <= time.monotonic() + 55
                assert ready["ticket"]["name"] == session.name and ready["tree"] == w15.tree(here)
                if reopened:
                    session.unchanged()
                    assert ready["ticket"] == saved["ticket"] and ready["tree"] == saved["tree"]
                    print("Reopened the same result. No work repeated.")
                else:
                    print("Links checked. Five files packed and verified.")
                self.ask("V  Allow one text read of this saved site" if reopened else
                         "V  Allow one text read of this site", "v", end)
                assert ready["tree"] == w15.tree(here)
                text = self.read(proc, ready)
                if not reopened:
                    print("\n" + session.name.title() + "  /  Site text\n" + text)
                    self.ask("\nS  Save site and checks for this trial and close the desk", "s", end)
                    session.unchanged()
                    cp.send(proc.stdin, "s")
                closed = cp.receive(proc.stdout)
                assert closed == dict(closed=pid, ticket=ready["ticket"], tree=ready["tree"])
                assert not proc.stdout.read(1) and proc.wait(timeout=3) == 0
            finally:
                if proc.poll() is None:
                    proc.stdin.close()
                    proc.wait(timeout=3)
        session.unchanged()
        running(here)
        self.pid = pid
        if reopened:
            print("\n" + session.name.title() + "  /  Saved site text\n" + text, flush=True)

    def run(self):
        class LocalSession(cp.Session):
            def unchanged(self):
                # Check this trial's STOP on every W16 check, including before transfer.
                running(self.here)
                super().unchanged()

        print("HIVE  /  Disposable local trial\n"
              "Sample files only. No export or web access.\n"
              "Only the text reader has Linux file restrictions.\n"
              "Each desk stays open for up to 55 seconds.\n"
              "One key then Enter. Q quits and deletes trial files.")
        choice = self.ask("\n1  Prints     2  Glass", "12")
        name = {"1": "prints", "2": "glass"}[choice]
        print("\n" + name.title() + "  /  " + ("Woodcut portfolio" if name == "prints" else "Glass gallery"))
        self.ask("B  Check local links and pack five files", "b")
        print("Opening the desk and building. Please wait.", flush=True)
        with tempfile.TemporaryDirectory(dir=w15.PACKET, prefix="desk-") as tmp:
            self.here = Path(tmp)
            self.session = LocalSession(self.here, name, pins[launcher.READER])
            self.visit(False)
            print("\nDesk closed. You have 2 minutes to reopen the save.\n"
                  "Leaving this trial deletes it.")
            self.ask("R  Open the same save in a fresh desk", "r")
            print("Checking the saved files and records.", flush=True)
            self.visit(True)
        assert not os.path.lexists(self.here) and pins == preflight()
        print("\nTrial complete. Temporary files removed.")


def main():
    try:
        if len(sys.argv) != 1:
            raise Invalid
        if not sys.flags.no_site:
            signal.signal(signal.SIGINT, interrupt)
        setup()
        if sys.flags.no_site:
            child()
        else:
            Trial(sys.stdin.buffer.raw).run()
        return 0
    except (Quit, KeyboardInterrupt):
        error = "Cancelled. Trial closed."
    except EOFError:
        error = "Input ended. Trial closed."
    except TimeoutError:
        error = "Time ran out. Trial closed."
    except Invalid:
        error = "Unexpected answer. Trial closed. Use a listed key."
    except Exception as exc:
        error = ("STOP in effect. Trial closed." if str(exc) == "STOP" else
                 "Could not verify files or permission. Trial stopped.")
    if not sys.flags.no_site:
        print("Cancelled. Trial closed." if INTERRUPTED else error, flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
