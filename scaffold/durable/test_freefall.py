"""Synthetic HIVE kv and in-memory MCP streams only."""
import asyncio
from dataclasses import replace
import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from freefall import CAPS, Discovery, Frame, Replay, Step


class Effects(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(db.close)
        db.execute("CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT)")
        self.store = SimpleNamespace(db=db)
        self.frame = Frame("GenieFixture", "disposable", 1)
        self.observe = Mock(return_value=(self.frame, "unchecked"))
        self.adapter = Replay(self.store, self.observe, Mock(), Mock())
        self.step = Step("j", self.adapter.epoch, self.frame, "effect", "fixture-01")

    def test_surface(self):
        for name in CAPS:
            self.assertTrue(callable(getattr(self.adapter, name)))

    def test_crash_then_restart_observe_without_resend(self):
        def crash(action):
            self.assertEqual(action, "toggle")
            value = self.store.db.execute("SELECT value FROM kv").fetchone()[0]
            self.assertEqual(json.loads(value)["state"], "dispatched")
            raise TimeoutError
        with self.assertRaises(TimeoutError):
            self.adapter.act(self.step, crash)
        self.adapter.release.assert_called_once()
        self.adapter.stop_peer.assert_called_once()
        fresh = Replay(self.store, self.observe, Mock(), Mock())
        self.assertEqual(fresh.mode, "Guide")
        with self.assertRaises(PermissionError):
            fresh.act(replace(self.step, epoch=fresh.epoch), self.fail)
        self.observe.return_value = replace(self.frame, revision=2), "checked"
        self.assertTrue(fresh.verify(self.step))

    def test_database_failure_cannot_suppress_stop(self):
        # Preserve the dispatched record, make every later write fail.
        def fail_store(action):
            self.store.db.execute("PRAGMA query_only=ON")
            return "accepted"

        with self.assertRaises(sqlite3.OperationalError):
            self.adapter.act(self.step, fail_store)
        self.adapter.release.assert_called_once()
        self.adapter.stop_peer.assert_called_once()
        self.assertNotEqual(self.adapter.epoch, self.step.epoch)
        self.assertEqual(self.adapter.mode, "Guide")
        row = self.store.db.execute("SELECT value FROM kv").fetchone()
        self.assertEqual(json.loads(row[0])["state"], "dispatched")
        self.store.db.execute("PRAGMA query_only=OFF")
        fresh = Replay(self.store, self.observe, Mock(), Mock())
        with self.assertRaises(PermissionError):
            fresh.act(replace(self.step, epoch=fresh.epoch), self.fail)
        self.observe.return_value = replace(self.frame, revision=2), "checked"
        self.assertTrue(fresh.verify(self.step))

    def test_late_fixture_result_never_verifies(self):
        with patch("freefall.monotonic", return_value=1) as clock:
            def late(_):
                clock.return_value = 6
                self.observe.return_value = replace(self.frame, revision=2), "checked"
                return "late"
            with self.assertRaises(TimeoutError):
                self.adapter.act(self.step, late)
        self.adapter.release.assert_called_once()
        self.adapter.stop_peer.assert_called_once()
        row = self.store.db.execute("SELECT value FROM kv").fetchone()
        self.assertEqual(json.loads(row[0])["state"], "unknown")

    def test_ack_is_not_evidence(self):
        self.assertFalse(self.adapter.act(self.step, lambda _: "accepted"))

    def test_already_checked_cannot_toggle(self):
        self.observe.return_value = self.frame, "checked"
        with self.assertRaises(PermissionError):
            self.adapter.act(self.step, self.fail)

    def test_takeover_during_effect(self):
        def takeover(action):
            self.adapter.stop()
            self.observe.return_value = replace(self.frame, revision=2), "checked"
            return "accepted"
        self.assertFalse(self.adapter.act(self.step, takeover))
        self.assertTrue(self.adapter.verify(self.step))

    def test_denied(self):
        for attr, value in [("effect_class", v) for v in
                            ("irreversible", "external-send", "financial", "credential")] + [
                            ("mode", "Drive"), ("mode", "Background"), ("intent", "send")]:
            with self.assertRaises(PermissionError):
                self.adapter.act(replace(self.step, **{attr: value}), self.fail)

    def test_change_after_preview(self):
        for change in [dict(revision=2), dict(focused=False), dict(window="other"),
                       dict(process="other"), dict(interrupted=True)]:
            effect = str(change)
            step = replace(self.step, epoch=self.adapter.epoch, effect=effect)
            self.observe.side_effect = [(self.frame, "unchecked"), (replace(self.frame, **change), "unchecked")]
            with self.assertRaises(PermissionError):
                self.adapter.act(step, self.fail)
            self.assertNotEqual(self.adapter.epoch, step.epoch)


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.reader = asyncio.StreamReader()
        self.output = []
        self.abort = Mock()
        self.client = Discovery(self.reader, self, self.abort, .1)

    async def drain(self):
        pass

    def write(self, data):
        self.output.append(json.loads(data))

    def reply(self, seq, result):
        self.reader.feed_data(json.dumps(dict(jsonrpc="2.0", id=seq, result=result)).encode() + b"\n")

    def setup_tools(self, names):
        self.reply(1, dict(protocolVersion="2025-06-18", capabilities={"tools": {}}))
        self.reply(3, dict(tools=[dict(name="freefall_" + name, inputSchema={"type": "object"})
                                  for name in names]))

    async def test_stop_and_no_planner(self):
        self.setup_tools(["observe", "act", "stop"])
        await self.client.run("discover")
        for op in ["act", "freefall_run_task", "freefall_decide"]:
            with self.assertRaises(PermissionError):
                await self.client.run(op)
        self.reply(4, {})
        await self.client.run("stop")
        self.assertEqual(self.output[-1]["params"], dict(name="freefall_stop", arguments={}))
        self.assertEqual(len(self.output), 4)

    async def test_deadline_quarantines(self):
        with self.assertRaises(TimeoutError):
            await self.client.run("discover")
        self.abort.assert_called_once()
        self.assertEqual(self.client.state, "unknown")
        with self.assertRaises(RuntimeError):
            await self.client.run("discover")

    async def test_bad_schema(self):
        self.setup_tools(["act", "stop", "observe", "act"])
        with self.assertRaises(ValueError):
            await self.client.run("discover")
        self.abort.assert_called_once()
