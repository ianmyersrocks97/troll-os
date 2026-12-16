"""Offline checks. No containers, downloads, mounts or disk operations."""
import gzip
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import a2_builder_inputs as audit


class Evidence(unittest.TestCase):
    def test_dependency_closure(self):
        def rpm(name, requires, provides):
            return dict(name=name, metadata=dict(provides=provides, requires=requires))
        rows = [rpm('base', [], ['gs', 'font']), rpm('alternate', [], ['font']),
                rpm('print', ['gs'], ['printer']), rpm('client', ['printer'], []),
                rpm('desktop', ['font'], [])]
        trial = audit.excluding(rows, ['base'])
        self.assertEqual(trial['rounds'], [{'print': ['gs']}, {'client': ['printer']}])
        self.assertFalse(trial['verified_transaction'])
        with self.assertRaises(ValueError):
            audit.excluding(rows, ['missing'])

    def test_wrong_signature_subject(self):
        raw = json.dumps(dict(critical=dict(identity={"docker-reference": "registry/base:tag"},
                                            image={"docker-manifest-digest": "sha256:test"},
                                            type="cosign container image signature"))).encode()
        self.assertEqual(audit.subject(raw, "registry/base", "sha256:test"), "registry/base:tag")
        for repo, ref in [("registry/base", "sha256:other"), ("registry/bas", "sha256:test")]:
            with self.assertRaises(ValueError):
                audit.subject(raw, repo, ref)

    def test_signed_layer_bounds(self):
        raw = gzip.compress(b'fixture')
        pin = audit.digest(raw)
        desc = dict(digest="sha256:" + pin, size=len(raw))
        diff = "sha256:" + audit.digest(b'fixture')
        with tempfile.TemporaryDirectory(dir=Path.cwd() / "artifacts") as folder, \
                patch.object(audit, "CACHE", Path(folder)), patch.object(audit, "guard"):
            p = Path(folder) / pin
            p.write_bytes(raw)
            self.assertEqual(audit.expanded(desc, diff, 7, time.monotonic()+1), 7)
            for expected, cap in ((diff, 6), ("sha256:wrong", 7)):
                with self.assertRaises(ValueError):
                    audit.expanded(desc, expected, cap, time.monotonic()+1)
            p.write_bytes(b'X' + raw[1:])
            with self.assertRaisesRegex(ValueError, "compressed digest"):
                audit.expanded(desc, diff, 7, time.monotonic()+1)

    def test_wrong_publisher_key(self):
        with self.assertRaises(ValueError):
            audit.bound(b"not a key", audit.TRUST["publisher"][1])


if __name__ == "__main__":
    unittest.main()

