from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from cryptography.exceptions import InvalidTag
from w28_relay import Client, Receiver, Relay, fixture, pair_out_of_band, replay


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "projection.sqlite"
        self.task, self.digest = fixture()

    def pair(self):
        host, phone = Client("windows-fixture"), Receiver(self.path)
        pair_out_of_band(host, phone)
        return host, phone

    def test_history(self):
        self.assertEqual(replay(self.path)["accepted_before_withdraw"], 1)

    def test_withdraw_before_delivery(self):
        host, phone = self.pair()
        phone.withdraw(host, Relay())
        host, phone = self.pair()
        with self.assertRaises(PermissionError):
            phone.resume(host.seal(phone.name, self.task))

    def test_tamper_or_wrong_checkpoint(self):
        host, phone = self.pair()
        original = host.seal(phone.name, self.task)
        with self.assertRaises(InvalidTag):
            phone.resume(replace(original, sealed=original.sealed[:-1]))
        for field in (dict(job="unrelated"), dict(effect_id="other"), dict(cursor="57"), dict(revision=2)):
            with self.assertRaises(PermissionError):
                phone.resume(host.seal(phone.name, replace(self.task, **field)))
        self.assertIsNone(phone.read())
        self.assertEqual(phone.resume(original), self.task)

    def test_concurrent_fresh_pairs(self):
        def deliver(pair):
            host, phone = pair
            try:
                phone.resume(host.seal(phone.name, self.task))
            except PermissionError:
                return False
            return True
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(deliver, [self.pair(), self.pair()])), 1)
        self.assertEqual(Receiver(self.path).read(), self.digest)

    def test_reopen_new_process(self):
        host, phone = self.pair()
        phone.resume(host.seal(phone.name, self.task))
        code = ("import sys;sys.path.insert(0,sys.argv[1]);from w28_relay import Receiver;"
                "print(Receiver(sys.argv[2]).read())")
        value = subprocess.check_output([sys.executable, "-IB", "-c", code,
                                         str(Path(__file__).resolve().parent), str(self.path)])
        self.assertEqual(value.strip().decode(), self.digest)
