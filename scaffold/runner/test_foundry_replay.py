import unittest
from unittest.mock import patch

import foundry_replay as subject


class Foundry(unittest.TestCase):
    def test_manifest(self):
        manifest = subject.pinned("foundry-capabilities.json", subject.MANIFEST)
        self.assertFalse(manifest["effects"] or manifest["required_grants"])
        for key in ("network", "camera_access", "device_discovery", "actuation"):
            self.assertIs(manifest[key], False)
        self.assertIsNone(manifest["physical_evidence"])
        with self.assertRaises(ValueError):
            subject.pinned("foundry-sim.json", "0" * 64)

    def test_resume(self):
        full = subject.replay()
        self.assertEqual(full["origin"], "SIM")
        self.assertFalse(full["physical"] or full["device_access"] or full["effects"])
        self.assertEqual(full["cursor"], 8)
        ready = iter((True, True, True, False))
        first = subject.replay(ready=lambda: next(ready))
        self.assertFalse(first["complete"])
        end = subject.replay(cursor=first["cursor"])
        self.assertTrue(end["complete"])
        self.assertEqual(first["frames"] + end["frames"], full["frames"])
        self.assertEqual(subject.replay(cursor=8)["frames"], [])
        self.assertFalse(subject.replay(ready=lambda: None)["frames"])
        for cursor in (True, -1, 9, 1.5):
            with self.assertRaises(ValueError):
                subject.replay(cursor=cursor)

    def test_invalid_stream(self):
        manifest = subject.pinned("foundry-capabilities.json", subject.MANIFEST)
        for index, value in [(0, 2), (1, 500), (2, 256), (3, -180001), (2, True)]:
            data = subject.pinned("foundry-sim.json", manifest["sha256_lf"])
            data["samples"][0][index] = value
            with patch.object(subject, "pinned", side_effect=[manifest, data]):
                with self.assertRaises(ValueError):
                    subject.replay()

    def test_credit(self):
        result = subject.community()
        self.assertEqual(result["answer"], 564)
        self.assertEqual(result["replay_points"], 1)
        self.assertFalse(result["real_credit"])
