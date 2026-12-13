"""Real Inspect API, private connected socket pairs, synthetic engine. No model."""
import asyncio
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path
from threading import Event
import unittest
from unittest.mock import patch

from anyio import CancelScope
from inspect_ai.util import sandbox, sandboxenv, SandboxUserUnsupportedError
from inspect_ai.util._sandbox.context import (
    init_sandbox_environments_sample, cleanup_sandbox_environments_sample,
)
from inspect_repair import COMMANDS, FILES, IMAGE, repair_provider, _READ, _WRITE
from test_exec_core import CID, SyntheticEngine
from exec_core import ExecCore, Failed, Rejected


class Controls(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine = SyntheticEngine()
        self.engine.profile["Config"]["Image"] = IMAGE
        self.addCleanup(self.engine.close)
        self.leases = self.releases = 0
        self.cid = CID
        self.provider = repair_provider(self.acquire)

    @asynccontextmanager
    async def acquire(self):
        self.leases += 1
        try:
            yield self.engine.connect, self.cid
        finally:
            self.releases += 1

    async def open(self):
        envs = await self.provider.sample_init("hive_repair", None, {})
        self.addAsyncCleanup(self.provider.sample_cleanup, "hive_repair", None, envs, True)
        return envs["default"]

    async def test_inspect_registry_proxy_and_real_cleanup(self):
        self.assertEqual(version("inspect_ai"), "0.3.297")
        root = Path(__file__).resolve().parents[2]
        self.assertIn(IMAGE, (root / "pins.yaml").read_text(encoding="utf8"))
        self.assertIn(IMAGE, (root / "evals/hive_repair/compose.yaml").read_text())
        name = "rec01_offline_control"
        sandboxenv(name)(self.provider)
        envs = await init_sandbox_environments_sample(
            self.provider, "hive_repair", None, {}, None, {"cid": "ignored"})
        try:
            sb = sandbox()
            with sb.no_events():
                self.engine.stdout, self.engine.stderr, self.engine.code = b"result\n", b"failure\n", 7
                r = await sb.exec(COMMANDS[0], timeout=5)
                self.assertEqual((r.success, r.returncode, r.stdout, r.stderr),
                                 (False, 7, "result\n", "failure\n"))
                self.assertFalse(self.engine.create["AttachStdin"])
                self.assertFalse(self.engine.eof_seen)
                self.assertEqual(self.engine.create["Cmd"], COMMANDS[0])
                self.engine.stdout, self.engine.stderr, self.engine.code = b"Rfixture", b"", 0
                self.assertEqual(await sb.read_file(FILES[0]), "fixture")
        finally:
            await cleanup_sandbox_environments_sample(name, "hive_repair", None, envs, False)
        self.assertEqual((self.leases, self.releases), (1, 1))
        with self.assertRaises(Rejected):
            await sb.as_type(self.provider).exec(COMMANDS[0])

    async def test_only_one_scoped_lease_and_cleanup_on_bad_id(self):
        for task, config in (("other", None), ("hive_repair", "untrusted")):
            with self.assertRaises(Rejected):
                await self.provider.sample_init(task, config, {})
        self.assertEqual(self.leases, 0)
        self.cid = "unsafe"
        with self.assertRaises(Rejected):
            await self.provider.sample_init("hive_repair", None, {})
        self.assertEqual((self.leases, self.releases), (1, 1))
        self.assertFalse(self.engine.requests)

    async def test_refuse_shell_user_environment_paths_and_unbounded_data(self):
        sb = await self.open()
        for opts in ({"cwd": "/"}, {"env": {"X": "y"}}, {"input": "x"}, {"timeout": 6}):
            with self.assertRaises(Rejected):
                await sb.exec(COMMANDS[0], **opts)
        with self.assertRaises(SandboxUserUnsupportedError):
            await sb.exec(COMMANDS[0], user="root")
        with self.assertRaises(Rejected):
            await sb.exec(["sh", "-c", "true"])
        for file in ("/workspace/../module.py", "/tmp/module.py", "module.py", "/workspace/other"):
            with self.assertRaises(Rejected):
                await sb.write_file(file, b"")
            with self.assertRaises(Rejected):
                await sb.read_file(file)
        with self.assertRaises(Rejected):
            await sb.write_file(FILES[0], b"x"*1048577)
        self.assertFalse(self.engine.requests)

    async def test_stdin_and_separate_readback(self):
        sb = await self.open()
        original = self.engine.connect
        for contents in ("café", b"\x00\n\xff", b""):
            data = contents.encode() if isinstance(contents, str) else contents
            reader = SyntheticEngine(stdout=b"R" + data)
            reader.profile = self.engine.profile
            self.addCleanup(reader.close)
            self.engine.stdin = b""
            calls = iter([original] * 4 + [reader.connect] * 4)
            sb.connect = lambda deadline: next(calls)(deadline)
            await sb.write_file(FILES[0], contents)
            self.assertEqual(self.engine.stdin, data)
            self.assertTrue(self.engine.eof_seen)
            self.assertEqual(self.engine.create["Cmd"][-3:], [_WRITE, FILES[0], str(len(data))])
            self.assertEqual(reader.create["Cmd"][-2:], [_READ, FILES[0]])
            self.assertFalse(reader.eof_seen)
            self.assertIsNone(next(calls, None))

    async def test_lost_output_is_not_an_empty_file(self):
        sb = await self.open()
        with self.assertRaisesRegex(Rejected, "file_read_unconfirmed"):
            await sb.write_file(FILES[0], b"")
        with self.assertRaises(Rejected):
            await sb.exec(COMMANDS[0])

    async def test_cancellation_joins_worker_and_cannot_retry(self):
        self.engine.mode = "stall"
        sb = await self.open()
        task = asyncio.create_task(sb.exec(COMMANDS[1]))
        self.assertTrue(await asyncio.to_thread(self.engine.started.wait, 2))
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(self.engine.deleted.is_set())
        self.assertFalse(self.engine.child_alive.is_set())
        with self.assertRaises(Rejected):
            await sb.exec(COMMANDS[1])

    async def _check_cancel_during_join(self, *, mixed=False):
        sb = await self.open()
        entered, stopped, finish = Event(), Event(), Event()
        events = []
        scope = CancelScope()

        def worker(core, cmd, *, stdin, cancel):
            entered.set()
            if cancel.wait(2):
                stopped.set()
            if finish.wait(2):
                events.append(("worker exit", self.releases))
            raise Failed("cancelled")

        async def run():
            with scope:
                await sb.exec(COMMANDS[0])

        with patch.object(ExecCore, "run", worker):
            task = asyncio.create_task(run())
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 2))
                if mixed:
                    scope.cancel()
                else:
                    task.cancel("first")
                self.assertTrue(await asyncio.to_thread(stopped.wait, 2))
                cleanup = asyncio.create_task(self.provider.sample_cleanup(
                    "hive_repair", None, {"default": sb}, True))
                task.cancel("second")
                await asyncio.sleep(0)
                if mixed:
                    task.cancel("third")
                await asyncio.wait({cleanup}, timeout=.05)
                early = (task.done(), self.releases)
            finally:
                finish.set()
            self.assertEqual(early, (False, 0))
            with self.assertRaises(asyncio.CancelledError) as caught:
                await task
            if not mixed:
                self.assertEqual(caught.exception.args, ("first",))
            await cleanup
        self.assertEqual(events, [("worker exit", 0)])
        await self.provider.sample_cleanup("hive_repair", None, {"default": sb}, True)
        self.assertEqual((self.leases, self.releases), (1, 1))
        with self.assertRaises(Rejected):
            await sb.exec(COMMANDS[0])

    async def test_repeated_native_cancel_waits_for_failing_worker(self):
        await self._check_cancel_during_join()

    async def test_anyio_then_native_cancels_wait_for_failing_worker(self):
        await self._check_cancel_during_join(mixed=True)

    async def test_fault_aborts_entire_sample(self):
        sb = await self.open()
        self.engine.mode = "truncated"
        with self.assertRaises(Failed):
            await sb.exec(COMMANDS[0])
        self.assertTrue(self.engine.deleted.is_set())
        with self.assertRaises(Rejected):
            await sb.read_file(FILES[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
