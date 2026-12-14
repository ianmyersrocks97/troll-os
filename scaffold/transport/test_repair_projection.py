"""Offline Inspect proxy controls. Only the isolated child imports Inspect."""
import asyncio
import base64
from collections import deque
from contextlib import asynccontextmanager, contextmanager, nullcontext
import csv
from hashlib import sha256
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
PACKET = ROOT / "ledger/overseer/packets/REC-01-PRIVATE/a1"
RUNTIME = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix")
MODES = ("test", "contract", "security")


def check_pins():
    python = RUNTIME / "Scripts/python.exe"
    site = RUNTIME / "Lib/site-packages"
    record = site / "inspect_ai-0.3.297.dist-info/RECORD"
    pins = {
        python: "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082",
        ROOT / "requirements.lock": "ee13041e3fe3907ba983ea052275b3200dfdb00166cfabc105d185b272f20ef1",
        record: "dce093bd6904e67a518f34c994ec621c788396b8e1f43f763fe58fae615fd4de",
    }
    if (Path(sys.executable) != python or not sys.flags.isolated or not sys.dont_write_bytecode
            or any(sha256(path.read_bytes()).hexdigest() != pin for path, pin in pins.items())):
        raise SystemExit("wrong runtime or pins")
    rows = {name: digest for name, digest, _ in csv.reader(record.read_text().splitlines())}
    for name in ("inspect_ai/util/_sandbox/events.py", "inspect_ai/log/_transcript.py"):
        digest = sha256((site / name).read_bytes()).digest()
        if rows[name] != "sha256=" + base64.urlsafe_b64encode(digest).decode().rstrip("="):
            raise SystemExit("Inspect source mismatch")


def isolated(mode):
    marker = ("# " + secrets.token_hex(20)).encode()
    with tempfile.TemporaryDirectory(dir=PACKET) as folder:
        env = {key: folder for key in ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA",
                                        "TEMP", "TMP", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME")}
        env.update(SYSTEMROOT=os.environ["SYSTEMROOT"], WINDIR=os.environ["SYSTEMROOT"])
        child = subprocess.run([sys.executable, "-IB", str(HERE), "--child", mode],
                               cwd=folder, env=env, input=marker, capture_output=True, timeout=60)
    if re.search(rb"[0-9a-f]{40}", child.stdout + child.stderr):
        raise SystemExit("synthetic content in logs")
    print((child.stdout + child.stderr).decode(errors="replace").replace("\r\n", "\n"), end="")
    return child.returncode


def restrict(profile):
    listeners = set()
    reads = (profile, Path(sys.base_prefix), RUNTIME)
    modules = {HERE.parent / name for name in ("inspect_repair.py", "exec_core.py",
                                               "repair_projection.py", "test_exec_core.py", HERE.name)}

    def guard(event, args):
        if event.startswith(("subprocess.", "os.exec", "os.spawn", "os.system", "socket.getaddr")):
            raise PermissionError("external access")
        if event == "socket.bind":
            if args[1] != ("127.0.0.1", 0):
                raise PermissionError("nonlocal socket")
            listeners.add(args[0])
        if event == "socket.connect":
            peer = next((sock for sock in listeners if sock.getsockname() == args[1]), None)
            if peer is None:
                raise PermissionError("not a local socket pair")
            listeners.remove(peer)
        if event == "open" and not isinstance(args[0], int):
            writing = args[2] & (os.O_CREAT | os.O_WRONLY | os.O_RDWR | os.O_TRUNC | os.O_APPEND)
            path = Path(args[0]).resolve()
            if writing and not path.is_relative_to(profile):
                raise PermissionError("outside write")
            if path not in modules and not any(path.is_relative_to(base) for base in reads):
                raise PermissionError("outside read")
        if event in ("os.mkdir", "os.remove", "os.rmdir", "os.rename"):
            for name in args[:2 if event == "os.rename" else 1]:
                if not Path(name).resolve().is_relative_to(profile):
                    raise PermissionError("outside profile")
    sys.addaudithook(guard)


if __name__ == "__main__":
    check_pins()
    if len(sys.argv) == 2 and sys.argv[1] in MODES and Path.cwd() == ROOT:
        raise SystemExit(isolated(sys.argv[1]))
    if (len(sys.argv) != 3 or sys.argv[1] != "--child" or sys.argv[2] not in MODES
            or Path.cwd().parent != PACKET or Path(os.environ["USERPROFILE"]) != Path.cwd()):
        raise SystemExit("invalid test invocation")
    restrict(Path.cwd())
    DATA = sys.stdin.buffer.read(43)
    if not re.fullmatch(rb"# [0-9a-f]{40}", DATA):
        raise SystemExit("bad control")
    sys.path.insert(0, str(HERE.parent))
    from inspect_ai.log._transcript import Transcript, init_transcript, transcript
    from inspect_ai.util import ExecResult
    from inspect_ai.util._sandbox.events import SandboxEnvironmentProxy
    from inspect_repair import COMMANDS, FILES, IMAGE, repair_provider
    from repair_projection import Action, ProjectionError, RepairProjection
    from test_exec_core import CID, SyntheticEngine


class Controls(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        init_transcript(Transcript())
        self.calls, self.flags = deque(), []
        self.entries = self.releases = 0
        self.fail_enter = self.fail_exit = False
        self.exiting, self.finish = asyncio.Event(), asyncio.Event()
        self.finish.set()
        self.provider = repair_provider(self.lease)
        self.addCleanup(self.clean_transcript)

    def clean_transcript(self):
        audit = self.flow.audit if hasattr(self, "flow") else ()
        evidence = (list(transcript().events), transcript().attachments, audit)
        self.assertFalse(DATA[2:].decode() in repr(evidence))

    @asynccontextmanager
    async def lease(self):
        if self.fail_enter:
            raise RuntimeError("entry")
        self.entries += 1
        try:
            yield self.connect, CID
        finally:
            self.exiting.set()
            await asyncio.wait_for(self.finish.wait(), 3)
            self.releases += 1
            if self.fail_exit:
                raise RuntimeError("cleanup")

    def connect(self, deadline):
        self.flags.append(self.proxy._events_enabled())
        return self.calls.popleft().connect(deadline)

    def engine(self, stdout=b"", **options):
        engine = SyntheticEngine(stdout=stdout, **options)
        engine.profile["Config"]["Image"] = IMAGE
        self.addCleanup(engine.close)
        self.calls.extend([engine] * 4)
        return engine

    async def open(self, *, auto=True):
        self.envs = await self.provider.sample_init("hive_repair", None, {})
        self.raw = self.envs["default"]
        self.proxy = SandboxEnvironmentProxy(self.raw)
        self.flow = RepairProjection(self.provider, self.proxy)
        if auto:
            self.addAsyncCleanup(self.close)

    async def close(self):
        await self.provider.sample_cleanup("hive_repair", None, self.envs, True)
        self.assertEqual((self.entries, self.releases), (1, 1))

    async def write(self):
        engine = self.engine()
        self.engine(b"R" + DATA)
        self.assertIsNone(await self.flow.perform(Action.WRITE, DATA))
        self.assertTrue(engine.stdin == DATA and engine.eof_seen)
        self.assertEqual(engine.create["Cmd"][-2], FILES[1])

    async def read(self):
        self.engine(b"R" + DATA)
        self.assertTrue(await self.flow.perform(Action.READ) == DATA.decode())

    async def ordinary(self):
        text = "# " + secrets.token_hex(20)
        before = len(transcript().events)
        self.engine()
        self.engine(b"R" + text.encode())
        await self.proxy.write_file(FILES[1], text)
        self.engine(b"R" + text.encode())
        await self.proxy.read_file(FILES[1])
        self.engine(text.encode())
        await self.proxy.exec(COMMANDS[0])
        events = transcript().events[before:]
        self.assertEqual([e.action for e in events], ["write_file", "read_file", "exec"])
        self.assertTrue([events[0].input, events[1].output, events[2].output] == [text] * 3)

    async def rejected(self, flow, action, data=None):
        with self.assertRaises(ProjectionError) as caught:
            await flow.perform(action, data)
        self.assertIsNone(caught.exception.__context__)
        self.assertEqual(caught.exception.args, ())
        self.assertTrue(self.proxy._events_enabled())


class Test(Controls):
    async def test_ordinary_private_restored(self):
        await self.open()
        await self.ordinary()
        self.assertEqual(self.flags, [True] * 16)
        await self.write()
        await self.read()
        cmd = self.engine(DATA, stderr=DATA)
        result = await self.flow.perform(Action.EXEC)
        self.assertTrue(result.success and result.stdout == result.stderr == DATA.decode())
        self.assertEqual(cmd.create["Cmd"], COMMANDS[0])
        self.assertEqual(len(transcript().events), 3)
        self.assertEqual(self.flags[16:], [False] * 16)
        self.assertEqual(self.flow.audit, (("write", "success"), ("read", "success"), ("exec", "success")))
        await self.rejected(self.flow, Action.EXEC)
        await self.ordinary()
        self.assertEqual(self.flags[32:], [True] * 16)
        self.assertFalse(self.calls)

    async def test_nonzero_exit_is_visible_only_as_failure(self):
        await self.open()
        await self.write()
        await self.read()
        self.engine(DATA, stderr=DATA, code=7)
        result = await self.flow.perform(Action.EXEC)
        self.assertTrue(result.returncode == 7 and not result.success and result.stderr == DATA.decode())
        self.assertEqual(self.flow.audit[-1], ("exec", "failure"))
        await self.rejected(self.flow, Action.EXEC)
        self.assertEqual(len(self.flags), 16)
        self.assertFalse(transcript().events)


class Contract(Controls):
    async def test_overlapping_same_and_unrelated_proxy_events(self):
        await self.open()
        other_engine = SyntheticEngine(stdout=b"Rother")
        other_engine.profile["Config"]["Image"] = IMAGE
        self.addCleanup(other_engine.close)

        @asynccontextmanager
        async def other_lease():
            yield other_engine.connect, CID

        provider = repair_provider(other_lease)
        envs = await provider.sample_init("hive_repair", None, {})
        self.addAsyncCleanup(provider.sample_cleanup, "hive_repair", None, envs, False)
        other = SandboxEnvironmentProxy(envs["default"])
        self.engine(b"Rordinary")
        async with self.raw.lock:
            ordinary = asyncio.create_task(self.proxy.read_file(FILES[0]))
            await asyncio.sleep(0)
            private = asyncio.create_task(self.write())
            await asyncio.sleep(0)
            self.assertFalse(ordinary.done() or private.done())
            self.assertTrue(self.proxy._events_enabled())
            self.assertEqual(await other.read_file(FILES[0]), "other")
            await self.rejected(self.flow, Action.WRITE, DATA)
        self.assertEqual(await ordinary, "ordinary")
        await private
        self.assertEqual(self.flags, [True] * 4 + [False] * 8)
        self.assertEqual([e.output for e in transcript().events], ["other", "ordinary"])
        self.assertEqual(self.flow.audit, (("write", "success"),))

    async def test_transport_loss_and_failed_write_confirmation(self):
        for lost in (False, True):
            await self.open(auto=False)
            send = self.engine()
            back = self.engine(b"Rwrong", mode="truncated" if lost else "normal")
            await self.rejected(self.flow, Action.WRITE, DATA)
            self.assertTrue(self.raw.closed)
            self.assertTrue(send.stdin == DATA)
            self.assertEqual(back.deleted.is_set(), lost)
            await self.rejected(self.flow, Action.WRITE, DATA)
            self.assertEqual(self.flow.audit, (("write", "failure"),))
            self.assertEqual(len(self.flags), 8)
            await self.provider.sample_cleanup("hive_repair", None, self.envs, True)
            self.flags.clear()
        self.assertFalse(transcript().events)
        self.assertEqual((self.entries, self.releases), (2, 2))

    async def test_entry_and_cleanup_fail_without_resubmission(self):
        self.fail_enter = True
        with self.assertRaisesRegex(RuntimeError, "entry"):
            await self.open()
        self.assertEqual((self.entries, self.releases), (0, 0))
        self.fail_enter, self.fail_exit = False, True
        await self.open(auto=False)
        await self.write()
        self.finish.clear()
        first = asyncio.create_task(self.close())
        await asyncio.wait_for(self.exiting.wait(), 2)
        again = asyncio.create_task(self.close())
        for _ in range(2):
            self.assertTrue(first.cancel())
            await asyncio.sleep(0)
            self.assertFalse(first.done())
        self.finish.set()
        for closer in (first, again, self.close()):
            with self.assertRaisesRegex(RuntimeError, "cleanup"):
                await closer
        self.assertEqual((self.entries, self.releases), (1, 1))
        await self.rejected(self.flow, Action.READ)
        self.assertEqual(self.flow.audit, (("write", "success"), ("read", "failure")))
        self.assertEqual(len(self.flags), 8)

    async def test_repeated_cancellation_joins_one_delete_before_release(self):
        await self.open(auto=False)
        await self.write()
        await self.read()
        engine = self.engine(mode="stall")
        connect = engine.connect
        deleting, finish = Event(), Event()

        def hold_delete(deadline):
            if engine.started.is_set():
                deleting.set()
                if not finish.wait(2):
                    raise TimeoutError()
            return connect(deadline)

        engine.connect = hold_delete
        restored = []

        async def submit():
            try:
                await self.flow.perform(Action.EXEC)
            finally:
                restored.append(self.proxy._events_enabled())
                transcript().info("restored")

        task = asyncio.create_task(submit())
        try:
            self.assertTrue(await asyncio.to_thread(engine.started.wait, 2))
            self.assertTrue(task.cancel(DATA.decode()))
            self.assertTrue(await asyncio.to_thread(deleting.wait, 2))
            close = asyncio.create_task(self.close())
            self.assertTrue(task.cancel(DATA.decode()))
            await asyncio.sleep(0)
            self.assertFalse(task.done() or close.done() or self.releases)
        finally:
            finish.set()
        with self.assertRaises(asyncio.CancelledError) as caught:
            await task
        self.assertFalse(caught.exception.args or caught.exception.__context__)
        await close
        await self.close()
        await self.rejected(self.flow, Action.EXEC)
        self.assertEqual(restored, [True])
        self.assertEqual(len(transcript().events), 1)
        self.assertEqual(self.flow.audit[-1], ("exec", "failure"))
        self.assertEqual([m for m, _ in engine.requests], ["GET", "POST", "POST", "DELETE"])
        self.assertTrue(engine.deleted.is_set() and not engine.child_alive.is_set())
        self.assertEqual(len(self.flags), 16)


class Security(Controls):
    async def test_denied_before_transport(self):
        await self.open()
        for proxy in (object(), self.raw, SandboxEnvironmentProxy(object()),
                      SandboxEnvironmentProxy(self.proxy)):
            flow = RepairProjection(self.provider, proxy)
            await self.rejected(flow, Action.WRITE, DATA)
        await self.rejected(RepairProjection(repair_provider(self.lease), self.proxy), Action.WRITE, DATA)

        class Unrelated(self.provider):
            pass

        raw = Unrelated()
        raw.closed = False
        await self.rejected(RepairProjection(Unrelated, SandboxEnvironmentProxy(raw)), Action.WRITE, DATA)
        self.assertEqual(self.flags, [])
        for action, body in ((DATA.decode(), DATA), (Action.EXEC, None), (Action.READ, None),
                             (Action.WRITE, b"\xff"), (Action.WRITE, b"x" * 1048577),
                             (Action.WRITE, DATA.decode()), (Action.WRITE, lambda: None)):
            flow = RepairProjection(self.provider, self.proxy)
            await self.rejected(flow, action, body)
            self.assertIn(flow.audit, ((("write", "failure"),), (("read", "failure"),),
                                       (("exec", "failure"),), (("denied", "failure"),)))
        with self.proxy.no_events():
            with self.assertRaises(ProjectionError):
                await self.flow.perform(Action.WRITE, DATA)
            self.assertFalse(self.proxy._events_enabled())
        self.assertTrue(self.proxy._events_enabled())
        self.assertFalse(self.flags or transcript().events)

    async def test_missing_noop_and_raising_privacy_scopes(self):
        await self.open()
        original = self.proxy.no_events

        @contextmanager
        def broken():
            with original():
                raise RuntimeError(DATA)
                yield

        for scope in (None, nullcontext, broken):
            with patch.object(self.proxy, "no_events", scope):
                flow = RepairProjection(self.provider, self.proxy)
                await self.rejected(flow, Action.WRITE, DATA)
                self.assertEqual(flow.audit, (("write", "failure"),))
        self.assertFalse(self.flags or transcript().events)
        await self.ordinary()

    async def test_scope_exit_failure_preserves_audit_and_resumes_ordinary_events(self):
        await self.open()
        original = self.proxy.no_events

        @contextmanager
        def broken():
            with original():
                yield
                raise RuntimeError(DATA)

        self.engine()
        self.engine(b"R" + DATA)
        with patch.object(self.proxy, "no_events", broken):
            await self.rejected(self.flow, Action.WRITE, DATA)
        await self.rejected(self.flow, Action.WRITE, DATA)
        self.assertEqual(self.flow.audit, (("write", "failure"),))
        self.assertEqual(self.flags, [False] * 8)
        self.assertFalse(transcript().events)
        await self.ordinary()

    async def test_malformed_read(self):
        await self.open()
        await self.write()
        self.engine(b"R" + DATA + b"\xff")
        await self.rejected(self.flow, Action.READ)
        self.assertEqual(self.flow.audit[-1], ("read", "failure"))
        self.assertFalse(transcript().events)

    async def test_malformed_command_output(self):
        await self.open()
        await self.write()
        await self.read()
        self.engine(DATA + b"\xff")
        await self.rejected(self.flow, Action.EXEC)
        self.assertEqual(self.flow.audit[-1], ("exec", "failure"))
        self.assertFalse(transcript().events)

    async def test_inconsistent_result_and_private_diagnostics(self):
        await self.open()
        await self.write()
        await self.read()
        result = ExecResult(success=True, returncode=1, stdout=DATA.decode(), stderr="")
        with patch.object(self.raw, "exec", return_value=result) as submit:
            await self.rejected(self.flow, Action.EXEC)
            await self.rejected(self.flow, Action.EXEC)
            submit.assert_awaited_once()
        self.assertEqual(self.flow.audit[-1], ("exec", "failure"))
        self.assertFalse(transcript().events)
        await self.ordinary()


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], sys.argv[2].capitalize()], verbosity=2)
