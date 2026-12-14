"""Offline lease controls for the real, unregistered Inspect adapter."""
import asyncio
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
import sys
import unittest

from anyio import CancelScope

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exec_core import Rejected
from inspect_repair import COMMANDS, repair_provider


async def checkpoint():
    """Run callbacks already queued (including Task.cancel delivery)."""
    reached = asyncio.Event()
    asyncio.get_running_loop().call_soon(reached.set)
    await asyncio.wait_for(reached.wait(), 2)


class LeaseCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.started, self.finish = asyncio.Event(), asyncio.Event()
        self.cid = "c" * 64
        self.affine = self.fail_exit = False
        self.events = []
        self.provider = repair_provider(self.acquire)
        self.addCleanup(self.finish.set)

    @asynccontextmanager
    async def acquire(self):
        owner = asyncio.current_task()
        with CancelScope() if self.affine else nullcontext():
            self.events.append("entered")
            try:
                yield self.unused_connector, self.cid
            finally:
                if self.affine:
                    self.assertIs(asyncio.current_task(), owner)
                self.events.append("exit")
                self.started.set()
                await asyncio.wait_for(self.finish.wait(), 5)
                self.events.append("finished")
                if self.fail_exit:
                    raise RuntimeError("release failed")

    def unused_connector(self, deadline):
        self.fail("closed sample reached connector")

    async def open(self):
        self.envs = await asyncio.wait_for(self.provider.sample_init("hive_repair", None, {}), 2)
        return self.envs["default"]

    def close(self):
        return asyncio.create_task(self.provider.sample_cleanup("hive_repair", None, self.envs, True))

    async def interrupt(self, task):
        for reason in ("first", "second"):
            self.assertTrue(task.cancel(reason))
            await checkpoint()
            self.assertFalse(task.done())

    async def cancelled(self, task):
        with self.assertRaises(asyncio.CancelledError) as caught:
            await asyncio.wait_for(task, 2)
        self.assertEqual(caught.exception.args, ("first",))
        self.assertTrue(task.cancelled())
        self.assertEqual(self.events, ["entered", "exit", "finished"])


class Test(LeaseCase):
    async def test_interrupt_during_exit_with_concurrent_and_repeat_cleanup(self):
        await self.open()
        first = self.close()
        await asyncio.wait_for(self.started.wait(), 2)
        other = self.close()
        await self.interrupt(first)
        self.assertFalse(other.done())
        self.finish.set()
        await self.cancelled(first)
        await asyncio.wait_for(other, 2)
        await asyncio.wait_for(self.close(), 2)
        self.assertEqual(self.events, ["entered", "exit", "finished"])

    async def test_interrupt_behind_sample_lock(self):
        sb = await self.open()
        async with sb.lock:
            first = self.close()
            await checkpoint()
            await self.interrupt(first)
            self.assertTrue(sb.closed)
            self.assertFalse(self.started.is_set())
        await asyncio.wait_for(self.started.wait(), 2)
        self.finish.set()
        await self.cancelled(first)
        with self.assertRaisesRegex(Rejected, "sample_closed"):
            await sb.exec(COMMANDS[0])

    async def test_interrupt_invalid_id_rollback(self):
        self.cid = "invalid"
        init = asyncio.create_task(self.provider.sample_init("hive_repair", None, {}))
        await asyncio.wait_for(self.started.wait(), 2)
        await self.interrupt(init)
        self.finish.set()
        await self.cancelled(init)


class Contract(LeaseCase):
    async def test_cancel_during_entry_joins_acquirer(self):
        entering = asyncio.Event()

        @asynccontextmanager
        async def pending():
            try:
                entering.set()
                await asyncio.wait_for(self.finish.wait(), 5)
                yield self.unused_connector, self.cid
            finally:
                self.events.append("entry ended")

        provider = repair_provider(pending)
        init = asyncio.create_task(provider.sample_init("hive_repair", None, {}))
        await asyncio.wait_for(entering.wait(), 2)
        init.cancel("abort entry")
        with self.assertRaises(asyncio.CancelledError) as caught:
            await asyncio.wait_for(init, 2)
        self.assertEqual(caught.exception.args, ("abort entry",))
        self.assertEqual(self.events, ["entry ended"])

    async def test_cancel_at_handoff_releases_entered_lease(self):
        @asynccontextmanager
        async def handoff():
            async with self.acquire() as binding:
                init.cancel("first")
                yield binding

        provider = repair_provider(handoff)
        init = asyncio.create_task(provider.sample_init("hive_repair", None, {}))
        await asyncio.wait_for(self.started.wait(), 2)
        self.assertTrue(init.cancel("second"))
        await checkpoint()
        self.assertFalse(init.done())
        self.finish.set()
        await self.cancelled(init)

    async def test_same_task_anyio_lease_and_success(self):
        self.affine = True
        await self.open()
        first = self.close()
        await asyncio.wait_for(self.started.wait(), 2)
        self.finish.set()
        await asyncio.wait_for(first, 2)
        await asyncio.wait_for(self.close(), 2)
        self.assertEqual(self.events, ["entered", "exit", "finished"])

    async def test_anyio_cancellation_waits_for_release(self):
        await self.open()
        scope = CancelScope()

        async def cleanup():
            with scope:
                await self.provider.sample_cleanup("hive_repair", None, self.envs, True)

        task = asyncio.create_task(cleanup())
        await asyncio.wait_for(self.started.wait(), 2)
        scope.cancel()
        await checkpoint()
        self.assertFalse(task.done())
        self.finish.set()
        await asyncio.wait_for(task, 2)
        self.assertEqual(self.events, ["entered", "exit", "finished"])

    async def test_bad_id_rejected_after_release(self):
        self.cid = "invalid"
        self.finish.set()
        with self.assertRaisesRegex(Rejected, "container_id"):
            await self.open()
        self.assertEqual(self.events, ["entered", "exit", "finished"])


class Security(LeaseCase):
    async def test_exit_failure_survives_cancellation_contention_and_retry(self):
        self.fail_exit = True
        sb = await self.open()
        first = self.close()
        await asyncio.wait_for(self.started.wait(), 2)
        other = self.close()
        await self.interrupt(first)
        self.assertFalse(other.done())
        self.finish.set()
        for task in (first, other):
            with self.assertRaisesRegex(RuntimeError, "release failed"):
                await asyncio.wait_for(task, 2)
        with self.assertRaisesRegex(RuntimeError, "release failed"):
            await asyncio.wait_for(self.close(), 2)
        with self.assertRaisesRegex(Rejected, "sample_closed"):
            await sb.exec(COMMANDS[0])
        self.assertEqual(self.events, ["entered", "exit", "finished"])

    async def test_invalid_id_release_failure_propagates(self):
        self.cid = "invalid"
        self.fail_exit = True
        self.finish.set()
        with self.assertRaisesRegex(RuntimeError, "release failed"):
            await self.open()
        self.assertEqual(self.events, ["entered", "exit", "finished"])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], *(arg.capitalize() for arg in sys.argv[1:])], verbosity=2)
