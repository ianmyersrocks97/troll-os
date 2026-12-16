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
