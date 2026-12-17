from types import SimpleNamespace
import sqlite3
import unittest
from unittest.mock import patch

import community_fixture as fixture


class Community(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE kv(key TEXT PRIMARY KEY, value TEXT)")
        self.store = SimpleNamespace(db=self.db)
        self.node = fixture.IdleNode(self.store)

    def points(self):
        return self.db.execute("SELECT coalesce(sum(value),0) FROM kv").fetchone()[0]

    def test_consent_and_scope(self):
        with self.assertRaises(PermissionError):
            self.node.run(lambda: False)
        self.node.opt_in()
        with self.assertRaises(PermissionError):
            self.node.run(lambda: False, "private")
        self.assertEqual(self.points(), 0)

    def test_credit_once_across_node_recreation(self):
        self.node.opt_in()
        result = self.node.run(lambda: False)
        self.assertEqual(result["answer"], 564)
        self.assertEqual(result["verified"], 564)
        self.assertFalse(result["monetary"])
        fresh = fixture.IdleNode(self.store)
        fresh.opt_in()
        with self.assertRaises(PermissionError):
            fresh.run(lambda: False)
        self.assertEqual(self.points(), 1)

    def test_disagreement(self):
        self.node.opt_in()
        with patch.object(fixture, "sieve", return_value=563):
            with self.assertRaises(ValueError):
                self.node.run(lambda: False)
        self.assertEqual(self.points(), 0)

    def test_mid_job_withdrawal_and_reopt(self):
        self.node.opt_in()
        polls = 0
        def withdraw():
            nonlocal polls
            polls += 1
            if polls == 5:
                self.node.withdraw()
                self.node.opt_in()
            return False
        with self.assertRaises(InterruptedError):
            self.node.run(withdraw)
        self.assertEqual(polls, 5)
        self.assertEqual(self.points(), 0)

    def test_foreground(self):
        self.node.opt_in()
        polls = iter((False, False, False, True))
        with self.assertRaises(InterruptedError):
            self.node.run(lambda: next(polls))
        self.assertEqual(self.points(), 0)

    def test_budgets(self):
        self.node.opt_in()
        for clock in ("monotonic", "process_time"):
            with patch.object(fixture, clock, side_effect=(0, 5)):
                with self.assertRaises(TimeoutError):
                    self.node.run(lambda: False)
        self.assertEqual(self.points(), 0)

    def test_pressure_or_unknown_during_sieve(self):
        for state in (None, False, 1):
            self.node.opt_in()
            readings = iter((True, True, state))
            with self.assertRaises(InterruptedError):
                self.node.run(lambda: False, resources_available=lambda: next(readings))
            self.assertEqual(self.node.credit(), 0)

    def test_preemption_at_credit_rolls_back(self):
        for reason in ("withdraw", "pressure", "foreground"):
            self.node.opt_in()
            def sample():
                if self.db.in_transaction and reason == "withdraw":
                    self.node.withdraw()
                    self.node.opt_in()
                return self.db.in_transaction and reason == "foreground"
            with self.assertRaises(InterruptedError):
                self.node.run(sample, resources_available=lambda: not (
                    self.db.in_transaction and reason == "pressure"))
            self.assertFalse(self.db.in_transaction)
            self.assertEqual(self.node.credit(), 0)

    def test_credit_readback_no_work(self):
        self.node.opt_in()
        self.node.run(lambda: False)
        self.node.withdraw()
        fresh = fixture.IdleNode(self.store)
        with patch.object(fixture, "sieve", side_effect=AssertionError("duplicate work")):
            self.assertEqual(fresh.credit(), 1)
            self.assertEqual(fresh.credit(), 1)
            fresh.opt_in()
            with self.assertRaises(PermissionError):
                fresh.run(lambda: False)
        self.assertEqual(self.points(), 1)

    def test_ambiguous_verifier_value(self):
        self.node.opt_in()
        with patch.object(fixture, "recompute", return_value=564.0):
            with self.assertRaises(ValueError):
                self.node.run(lambda: False)
        self.assertEqual(self.points(), 0)
