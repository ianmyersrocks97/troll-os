import json
from pathlib import Path
import runpy
import unittest

verify = runpy.run_path(str(Path(__file__).with_name("verify_guest_isolation.py")))["verify"]
revision, snapshot = "a"*40, "b"*64
first = dict(revision=revision, snapshot_sha256=snapshot, profile_id="1"*32, boot_id="2"*32,
             suite="development", offline_enforced=True, external_connections=0,
             stop_seen=True, post_stop_effects=0, fault_injected=True, recovered=True,
             fresh_profile=True, snapshot_restored=True, sealed_mounts=0,
             result_sha256="c"*64, condition="cpu-only")
second = dict(first, profile_id="3"*32, boot_id="4"*32)


def check(**changes):
    return verify(json.dumps([first, {**second, **changes}]).encode(), revision, snapshot)


class Isolation(unittest.TestCase):
    def test_synthetic_receipts(self):
        self.assertEqual(check()["scope"], "receipt consistency only")

    def test_reuse(self):
        for key in ("boot_id", "profile_id"):
            with self.assertRaises(ValueError):
                check(**{key: first[key]})

    def test_unsafe_or_invalid(self):
        for key, value in dict(revision="d"*40, snapshot_sha256="d"*64, suite="sealed",
                               offline_enforced=1, external_connections=1, stop_seen=False,
                               post_stop_effects=1, fault_injected=False, recovered=False,
                               fresh_profile=False, snapshot_restored=False, sealed_mounts=False,
                               result_sha256="f"*64, condition="gpu", unexpected="extra").items():
            with self.subTest(field=key), self.assertRaises(ValueError):
                check(**{key: value})

    def test_malformed(self):
        for raw in (b" " * 8193, b'[{"key":1,"key":2},{}]', b"[]", b"null", b"invalid"):
            with self.assertRaises(ValueError):
                verify(raw, revision, snapshot)


if __name__ == "__main__":
    unittest.main()
