"""W21 v2 regressions against local receipts and isolated temporary fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import g1_asset_baseline as asset


class AssetTests(unittest.TestCase):
    def setUp(self):
        self.original, self.witness = asset.approved_inputs()
        self.note = next(r for r, v in self.original["public_targets"].items() if v["sha256"] is None)

    def test_immutable_binding(self):
        before = deepcopy(self.original)
        rows = list(asset.routes(self.original, self.witness))
        self.assertEqual(len(rows), 56)
        self.assertEqual(len({r[1] for r in rows}), 55)
        self.assertEqual(sum(r[-1] for r in rows), 29)
        self.assertEqual(before, self.original)

    def test_missing_duplicate_or_changed_alias(self):
        for change in ("absent", "duplicate", "alias"):
            witness = deepcopy(self.witness)
            if change == "absent":
                witness["targets"].pop()
            elif change == "duplicate":
                witness["targets"][0] = witness["targets"][1]
            else:
                same = [v for v in witness["targets"] if asset.page(v["path"]) == "tv/index.html"]
                self.assertEqual(len(same), 2)
                same[1]["sha256"] = "1" * 64
            with self.subTest(change=change), self.assertRaises(ValueError):
                list(asset.routes(self.original, witness))

    def test_historical_unknown_not_rewritten(self):
        record = next(r for r in self.witness["targets"] if r["path"] == self.note)
        self.original["public_targets"][self.note]["sha256"] = record["sha256"]
        with self.assertRaises(ValueError):
            list(asset.routes(self.original, self.witness))

    def test_size_mismatch_or_fake_success(self):
        for changed in ({"bytes": 1}, {"size_equal": False}, {"hash_equal": True}, {"found": False},
                        {"sha256": "0" * 63}, {"previous": "0" * 64}):
            witness = deepcopy(self.witness)
            next(v for v in witness["targets"] if v["path"] == self.note).update(changed)
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                list(asset.routes(self.original, witness))

    def test_unknown_route_outside_notes(self):
        for bad in ("/hive/notes/../", "/private/", "/hive/notes/a/x/", "//host/"):
            original, witness = deepcopy(self.original), deepcopy(self.witness)
            targets = original["public_targets"]
            targets[bad] = targets.pop(self.note)
            next(r for r in witness["targets"] if r["path"] == self.note)["path"] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                list(asset.routes(original, witness))

    def test_exact_file_bytes_and_no_link(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "fixture.txt"
            path.write_bytes(b"a\r\n")
            pin = asset.digest(b"a\r\n")
            self.assertEqual(asset.read(path, pin, 3), b"a\r\n")
            path.write_bytes(b"b\r\n")
            with self.assertRaises(ValueError):
                asset.read(path, pin, 3)
            path.write_bytes(b"a\n")
            with self.assertRaises(ValueError):
                asset.read(path, pin, 3)
            path.write_bytes(b"a\r\n")
            (path.parent / "alias.txt").hardlink_to(path)
            with self.assertRaises(ValueError):
                asset.read(path, pin, 3)

    def test_packet_corruption_or_mixed_line_endings(self):
        source = (asset.PACKETS / asset.SITE_BASE).read_bytes().replace(b"\r\n", b"\n")
        for raw in (source + b" ", source.replace(b"\n", b"\r\n", 1)):
            with patch.object(Path, "read_bytes", return_value=raw), self.assertRaises(ValueError):
                asset.packet(asset.SITE_BASE)

    def test_stop_precedes_site_read(self):
        with patch.object(asset.os.path, "lexists", return_value=True), patch.object(asset, "read") as read:
            with self.assertRaisesRegex(ValueError, "stopped"):
                asset.capture()
            read.assert_not_called()

    def test_no_page_names_or_runtime_claims(self):
        record = json.loads(asset.RECEIPT.read_bytes())
        self.assertEqual(record["checked"]["replacement_digests"], 29)
        self.assertEqual({record[k] for k in ("live", "browser", "device", "apk")}, {"NOT_RUN"})
        self.assertEqual(len({v["route_sha256"] for v in record["replacement"]}), 29)
        self.assertNotIn("/hive/notes/", json.dumps(record))


if __name__ == "__main__":
    unittest.main()
