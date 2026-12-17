"""Local mock only. No socket, environment key or provider."""
from dataclasses import replace
from datetime import timedelta
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import uuid4

from external_benchmark import Benchmark, EXPIRY, Request, Route


class ProviderPolicy(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(db.close)
        db.execute("CREATE TABLE kv(key TEXT PRIMARY KEY, value TEXT)")
        self.db = db
        self.req = Request(uuid4(), Route("mock", "arbitrary-model"), "synthetic", "sum 2 and 4")
        self.router = Mock()
        self.router.external_routes.return_value = (self.req.route,)
        self.router.benchmark_once.return_value = dict(ok=True, usage=dict(
            input_tokens=8, output_tokens=1, cache_read_tokens=4, paid_usd="36.55"))
        self.clock = Mock(return_value=EXPIRY - timedelta(seconds=1))
        self.runbook = Benchmark(SimpleNamespace(db=db), self.router,
            lambda kind, text: (kind, text) in (("synthetic", self.req.text), ("redacted", "[removed]")),
            Mock(return_value=True), clock=self.clock)

    def test_off_by_default(self):
        with self.assertRaises(PermissionError):
            self.runbook.run(self.req)
        self.router.external_routes.assert_not_called()
        self.router.benchmark_once.assert_not_called()

    def test_meter_across_former_caps(self):
        self.runbook.enabled = True
        for _ in range(2):
            result = self.runbook.run(replace(self.req, effect=uuid4()))
            self.assertEqual(result["usage"], self.router.benchmark_once.return_value["usage"])
        self.assertEqual(self.runbook.confirm.call_count, 2)
        self.assertEqual(self.router.benchmark_once.call_count, 2)
        self.assertNotIn(self.req.text, str(self.db.execute("SELECT value FROM kv").fetchall()))

    def test_redacted(self):
        self.runbook.enabled = True
        result = self.runbook.run(replace(self.req, kind="redacted", text="[removed]"))
        self.assertEqual(result["status"], "ok")

    def test_no_unapproved_data_or_destinations(self):
        self.runbook.enabled = True
        for delta in (dict(kind="document"), dict(text=b"audio"), dict(text="private"),
                      dict(kind="screen"), dict(route=Route("mock", "unknown"))):
            with self.assertRaises(PermissionError):
                self.runbook.run(replace(self.req, **delta))
        self.router.benchmark_once.assert_not_called()
        self.runbook.confirm.assert_not_called()

    def test_confirmation_declined(self):
        self.runbook.enabled = True
        self.runbook.confirm.return_value = False
        with self.assertRaises(PermissionError):
            self.runbook.run(self.req)
        self.router.benchmark_once.assert_not_called()

    def test_expiring_during_confirmation(self):
        self.runbook.enabled = True
        self.clock.side_effect = [EXPIRY - timedelta(seconds=1), EXPIRY]
        with self.assertRaises(PermissionError):
            self.runbook.run(self.req)
        self.router.benchmark_once.assert_not_called()

    def test_offline_during_confirmation(self):
        self.runbook.enabled = True
        def disable(req):
            self.runbook.enabled = False
            return True
        self.runbook.confirm.side_effect = disable
        with self.assertRaises(PermissionError):
            self.runbook.run(self.req)
        self.router.benchmark_once.assert_not_called()

    def test_timeout_replay_and_log_privacy(self):
        self.runbook.enabled = True
        self.router.benchmark_once.side_effect = TimeoutError("EXCLUDED-CANARY")
        result = self.runbook.run(self.req)
        self.assertEqual(result["status"], "unknown")
        self.assertIsNone(result["usage"]["paid_usd"])
        self.assertNotIn("EXCLUDED-CANARY", str(self.db.execute("SELECT value FROM kv").fetchall()))
        with self.assertRaises(PermissionError):
            self.runbook.run(self.req)
        self.router.benchmark_once.assert_called_once()

    def test_partial_failure_metering(self):
        self.runbook.enabled = True
        self.router.benchmark_once.return_value = dict(ok=False, usage=dict(
            input_tokens=-1, output_tokens=True, paid_usd="NaN", cache_read_tokens=0))
        result = self.runbook.run(self.req)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["usage"], dict(input_tokens=None, output_tokens=None,
                                               paid_usd=None, cache_read_tokens=0))
