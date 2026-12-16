from pathlib import Path
import runpy
import sqlite3
import unittest

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

mod = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/update_rehearsal.py"))
manifest, admit, domain = mod["manifest"], mod["admit"], mod["DOMAIN"]


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.public = self.key.public_key()
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        mod["provision"](self.db)

    def submit(self, raw, payload=b"fixture"):
        return admit(self.db, self.public, raw, self.key.sign(domain + raw), payload)

    def test_restart_and_tamper(self):
        result = mod["rehearsal"]()
        self.assertEqual(result["checks"], dict(replay="refused", downgrade="refused", tamper="refused"))

    def test_wrong_signer_domain_and_modified_manifest(self):
        raw = manifest(1, b"fixture")
        for sig in [self.key.sign(raw), self.key.sign(domain + raw + b"x"),
                    Ed25519PrivateKey.generate().sign(domain + raw), b""]:
            with self.assertRaises(InvalidSignature):
                admit(self.db, self.public, raw, sig, b"fixture")

    def test_signed_invalid_claims(self):
        raw = manifest(1, b"fixture")
        for bad in [raw + b" ", b'{"sequence":1,' + raw[1:], raw.replace(b"bootc", b"debian"),
                    raw.replace(b'"sequence":1', b'"sequence":true'), b" " * 1025]:
            with self.assertRaises(ValueError):
                self.submit(bad)
        self.assertEqual(self.submit(raw), 1)

    def test_failed_candidate_does_not_raise_floor(self):
        with self.assertRaises(ValueError):
            self.submit(manifest(8, b"other"))
        for seq in (2, 4):
            self.assertEqual(self.submit(manifest(seq, b"fixture")), seq)

    def test_lost_state_fails_closed(self):
        self.db.execute("DELETE FROM trusted")
        with self.assertRaises(ValueError):
            self.submit(manifest(2, b"fixture"))

    def test_sequence_bounds(self):
        for seq in (True, -1, 0, 2**63, "1", 1.0):
            with self.assertRaises(ValueError):
                manifest(seq, b"fixture")


if __name__ == "__main__":
    unittest.main()
