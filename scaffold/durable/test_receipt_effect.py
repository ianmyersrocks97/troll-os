"""Run with python -IB scaffold/durable/test_receipt_effect.py test|contract|security."""
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import receipt_effect as effect

PACKET = HERE.parents[1] / "ledger/overseer/packets/W05-RECEIPT/a1"
GOOD = dict(work_id="first", input_digest="d", status="NOT_RUN", routes_used=[{"kind": "stub"}],
            verdict={}, usage={})
TEXT = effect.canonical(GOOD)


class Fixture(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory(dir=PACKET))
        self.path = Path(root) / "out.json"

    def files(self):
        return {p.name: p.read_bytes() for p in self.path.parent.iterdir()}


class Publication(Fixture):
    def test_replay_and_conflict(self):
        p = self.path
        self.assertEqual(effect.write_once(p, GOOD), "created")
        before = self.files()
        self.assertEqual(effect.write_once(p, dict(reversed(list(GOOD.items())))), "exists_identical")
        for change in (dict(work_id="second"), dict(status="FAIL"), dict(usage={"calls": 1})):
            self.assertRaises(effect.Conflict, effect.write_once, p, {**GOOD, **change})
        self.assertEqual(self.files(), before)

    def test_prefix_recovery(self):
        for i, prefix in enumerate((TEXT[:len(TEXT)//2], TEXT.replace("\n", "\r\n")[:29], "{\r", "")):
            p = self.path.with_name(f"{i}.json")
            p.write_bytes(prefix.encode())
            self.assertEqual(effect.write_once(p, GOOD), "reconciled_partial")
            self.assertEqual(effect.write_once(p, GOOD), "exists_identical")
            self.assertEqual([f.read_bytes() for f in p.parent.glob(p.name + ".partial.*")], [prefix.encode()])
            self.assertEqual(effect.validate_file(p, "first"), (True, "ok", GOOD))

    def test_competing_publication(self):
        link = os.link
        barrier = Barrier(2, timeout=5)

        def together(*args):
            barrier.wait()
            link(*args)

        def publish(receipt):
            try:
                return effect.write_once(p, receipt)
            except effect.Conflict:
                return "conflict"

        for second, loser in ((GOOD, "exists_identical"), (dict(GOOD, work_id="second"), "conflict")):
            p = self.path.with_name(loser)
            with patch.object(os, "link", together), ThreadPoolExecutor(max_workers=2) as workers:
                self.assertCountEqual(workers.map(publish, [GOOD, second]), ["created", loser])
            self.assertIn(effect.validate_file(p)[2], (GOOD, second))
        self.assertEqual(set(self.files()), {"exists_identical", "conflict"})


class Contract(Fixture):
    def test_validators(self):
        import crash_matrix
        checks = crash_matrix.validator_negatives(self.path.parent)
        self.assertEqual(checks["status"], "PASS", checks)
        for status in effect.STATUSES:
            rec = dict(GOOD, status=status, routes_used=["short", {"kind": "stub"}])
            self.assertEqual(effect.validate_text(json.dumps(rec)), (True, "ok", rec))

    def test_invalid_incoming_never_mutates(self):
        bad = [dict(GOOD, status=x) for x in ([], {}, None, "INVALID")]
        bad += [{k: v for k, v in GOOD.items() if k != key} for key in GOOD]
        bad += [dict(GOOD, work_id=" "), dict(GOOD, input_digest=0), dict(GOOD, verdict=False),
                dict(GOOD, usage=[]), dict(GOOD, routes_used=[None]), dict(GOOD, routes_used=[" "]),
                dict(GOOD, extra=[float("nan")]), dict(GOOD, usage={"n": float("inf")})]
        p = self.path
        p.write_bytes(b"{")
        for item in bad:
            with self.subTest(item=item):
                self.assertFalse(effect.validate_text(json.dumps(item))[0])
                self.assertRaises(ValueError, effect.write_once, p.parent / "new/file", item)
                self.assertRaises(ValueError, effect.write_once, p, item)
                self.assertEqual(self.files(), {p.name: b"{"})

    def test_ambiguous_existing(self):
        for raw in (b"{}", b"[]", b"other", b"\xff", b'{"status":',
                    json.dumps(dict(GOOD, status=[])).encode(),
                    *[("{" + field + "," + TEXT[1:]).encode() for field in (
                        '"status":"FAIL"', '"extra":{"key":1,"key":2}', '"n":NaN',
                        '"n":Infinity', '"n":-Infinity', '"n":1e999')]):
            with self.subTest(raw=raw):
                self.path.write_bytes(raw)
                self.assertFalse(effect.validate_file(self.path)[0])
                self.assertRaises(effect.Conflict, effect.write_once, self.path, GOOD)
                self.assertEqual(self.files(), {self.path.name: raw})


class Security(Fixture):
    def test_unreadable_and_collision(self):
        p = self.path
        p.write_bytes(b"{")
        with patch.object(Path, "read_bytes", side_effect=PermissionError):
            self.assertRaises(PermissionError, effect.write_once, p, GOOD)
        evidence = p.with_name(f"{p.name}.partial.{p.stat().st_mtime_ns}")
        evidence.write_bytes(b"protected")
        before = self.files()
        self.assertRaises(effect.Conflict, effect.write_once, p, GOOD)
        self.assertEqual(self.files(), before)

    def test_stale_recovery(self):
        p = self.path
        p.write_bytes(b"{")
        winner = json.dumps(dict(GOOD, work_id="winner")).encode()
        with patch.object(os, "fsync", side_effect=lambda _: p.write_bytes(winner)):
            self.assertRaises(effect.Conflict, effect.write_once, p, GOOD)
        self.assertEqual(self.files(), {p.name: winner})

    def test_replaced_after_preserving_partial(self):
        p = self.path
        p.write_bytes(b"{")
        replacement = p.with_name("other")
        winner = json.dumps(dict(GOOD, work_id="winner")).encode()
        replacement.write_bytes(winner)
        link = os.link

        def swap(src, dst):
            link(src, dst)
            replacement.replace(p)

        with patch.object(os, "link", swap):
            self.assertRaises(effect.Conflict, effect.write_once, p, GOOD)
        self.assertEqual(p.read_bytes(), winner)
        self.assertEqual([f.read_bytes() for f in p.parent.glob(p.name + ".partial.*")], [b"{"])

    def test_stage_cleanup_and_sentinels(self):
        p = self.path
        for tag in ("elsewhere", os.getpid()):
            p.with_name(f".{p.name}.{tag}.tmp").write_bytes(b"keep")
        before = self.files()
        for failure in ("fsync", "link"):
            with patch.object(os, failure, side_effect=OSError("injected")):
                self.assertRaises(OSError, effect.write_once, p, GOOD)
            self.assertEqual(self.files(), before)
        self.assertEqual(effect.write_once(p, GOOD), "created")
        self.assertEqual(self.files(), {**before, p.name: p.read_bytes()})


if __name__ == "__main__":
    groups = {"test": Publication, "contract": Contract, "security": Security}
    argv = [sys.argv[0], groups[sys.argv[1]].__name__] if sys.argv[1:] else None
    unittest.main(argv=argv, testRunner=unittest.TextTestRunner(stream=sys.stdout, verbosity=2))
