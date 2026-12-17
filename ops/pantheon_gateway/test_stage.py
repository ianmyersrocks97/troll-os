"""Offline stage checks. No model calls, image extraction or registry requests."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import stage


class StageChecks(unittest.TestCase):
    def setUp(self):
        stage.OUT.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=stage.OUT)
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name) / "blob"
        self.pin = sha256(b"expected").hexdigest()

    def put(self, payload):
        stage.stage_stream(self.target, BytesIO(payload), 8, self.pin, time.monotonic()+10)

    def test_reject_substitution_and_truncation(self):
        for raw in (b"tampered", b"short", b"expected+"):
            with self.assertRaises(ValueError):
                self.put(raw)
            self.assertFalse(list(self.target.parent.iterdir()))

    def test_preserve_target(self):
        self.target.write_bytes(b"old")
        with self.assertRaises(ValueError):
            self.put(b"expected")
        self.assertEqual(self.target.read_bytes(), b"old")

    def test_publish_only_matching_bytes(self):
        self.put(b"expected")
        stage.regular(self.target, 8, self.pin)
        self.assertEqual(self.target.read_bytes(), b"expected")

    def test_stop(self):
        with patch.object(stage, "guard", side_effect=ValueError("STOP")):
            with self.assertRaises(ValueError):
                self.put(b"expected")
        self.assertFalse(list(self.target.parent.iterdir()))

    def test_offline_never_contacts_registry(self):
        with patch.object(stage, "response", side_effect=AssertionError("network")):
            if (stage.LAYOUT / "index.json").exists():
                self.assertEqual(stage.verify()["layers"], 30)
            else:
                with self.assertRaises(FileNotFoundError):
                    stage.verify()
