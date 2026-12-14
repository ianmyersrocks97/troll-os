"""Offline W02 checks. All mutations use copies or a private in-memory connection."""
import json
import re
import sqlite3
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog_migration as cm

FILES = cm.load()
PLAN = cm.project(FILES)


class Migration(unittest.TestCase):
    def test_reproducible_rollback(self):
        first = cm.rehearse(*PLAN)
        self.assertTrue(cm.encode(first).isascii())
        self.assertEqual(cm.encode(first), cm.encode(cm.rehearse(*cm.project(cm.load()))))
        r = first["rollback"]
        self.assertEqual(r["before"], r["restored"])
        self.assertNotEqual(r["before"]["snapshot_sha256"], r["staged"]["snapshot_sha256"])
        self.assertEqual(r["before"]["evidence_sha256"], r["staged"]["evidence_sha256"])
        self.assertEqual((r["before"]["records"], r["before"]["links"]), (0, 0))
        self.assertEqual((r["staged"]["records"], r["staged"]["links"]), (802, 2354))

    def test_both_directions_against_appendices(self):
        manifest = cm.rehearse(*PLAN)
        lines = dict(enumerate(FILES["catalog-input.md"].splitlines(), 174))
        expected = set()
        for i in range(180, 800):
            fields = lines[i][2:-2].split(" | ")
            for track in re.findall(r"T\d+", fields[-1]):
                expected.add(("catalog_tracks", fields[0], track))
        for i in range(805, 812):
            alias, candidate, _ = lines[i][2:-2].split(" | ")
            expected.add(("proposals", alias, candidate))
        for rel, block, fmt in (("alias_masters", range(819, 899), "HIVE-{:03}"),
                                ("alt_tracks", range(986, 1004), "T{}")):
            for i in block:
                alias, _, _, refs, _ = lines[i][2:-2].split(" | ")
                for part in refs.split(","):
                    bounds = re.findall(r"\d+", part)
                    for n in range(int(bounds[0]), int(bounds[-1]) + 1):
                        expected.add((rel, alias, fmt.format(n)))
        self.assertEqual(len(expected), 2354)
        for direction in ("forward", "reverse"):
            links = [(rel, a, b) if direction == "forward" else (rel, b, a)
                     for rel, index in manifest[direction].items()
                     for a, values in index.items() for b in values]
            self.assertEqual(len(links), len(expected))
            self.assertEqual(set(links), expected)


class Contract(unittest.TestCase):
    def test_identity_and_scope(self):
        m = cm.rehearse(*PLAN)
        d, scope = m["design"], m["scope"]
        self.assertEqual((m["families"], m["changed"]), (48, 26))
        self.assertEqual(m["dispositions"], {"M": 28, "E": 45, "A": 7})
        self.assertEqual(set(d["tracks"]), {f"T{n}" for n in range(13, 90)})
        self.assertEqual(set(d["conditional"]), {f"HIVE-{n}" for n in range(621, 628)})
        for row in d["conditional"].values():
            self.assertIs(row["active"], False)
            self.assertEqual(d["aliases"][row["alias"]]["disposition"], "A")
        self.assertEqual((scope["licensing_owner"], scope["long_work_continuity"]), ("T79", "T64"))
        for topic in ("actor", "pack retention", "role composition", "hallucination search variable",
                      "licensing", "site_visible"):
            self.assertIn(topic, scope["recorded_s02"]["815"])
        self.assertEqual((scope["actor"], scope["authority"]), (None, None))
        self.assertEqual(scope["runtime_admissions"], [])
        for field in ("site_visible", "live_entries_inspected", "production_activation"):
            self.assertIs(scope[field], False)

    def test_evidence_and_v2_preservation(self):
        import csv
        m = cm.rehearse(*PLAN)
        self.assertEqual(m["existing"], json.loads(FILES["contract-hashes.json"]))
        self.assertEqual(m["rollback"]["staged"]["evidence_counts"],
                         dict(contracts=11, configs=4, seed_ids=57, typed_ids=5,
                              operations=2, revocation_references=5))
        self.assertEqual(sum(x["impl_sha256"] is None
                             for x in m["existing"]["revocation_references"]), 2)
        for row in csv.DictReader(FILES[cm.CSV].splitlines()):
            self.assertEqual(row, m["design"]["masters"][row["id"]]["v2"])


class Security(unittest.TestCase):
    def test_source_pins_and_newlines(self):
        for name, text in FILES.items():
            self.assertEqual(cm.checked_text(name, text.replace("\n", "\r\n").encode()), text)
            with self.assertRaisesRegex(ValueError, "source digest"):
                cm.checked_text(name, text.encode() + b" ")

    def test_invalid_rows(self):
        for old, new in (("ALT:HIVE-501", "HIVE-501"), ("ALT:T50", "ALT:T49"),
                         ("HIVE-621", "HIVE-0621"), ("042\u2013060", "060\u2013042"),
                         ("HIVE-001", "HIVE-002"), ("T50 |", "T99 |")):
            altered = FILES["catalog-input.md"].replace(old, new, 1)
            with self.subTest(old=old), self.assertRaises(ValueError):
                cm.project({**FILES, "catalog-input.md": altered})

    def test_collisions_and_evidence(self):
        for domain in ("operations", "seed_ids", "typed_ids", "contracts", "revocation_references"):
            existing = deepcopy(PLAN[0])
            existing[domain].append({"id": "HIVE-627"} if domain in
                                    ("contracts", "revocation_references") else "HIVE-627")
            with self.assertRaisesRegex(ValueError, "ID collision"):
                cm.rehearse(existing, *PLAN[1:])
        existing = deepcopy(PLAN[0])
        existing["contracts"][0]["contract_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "existing evidence"):
            cm.rehearse(existing, *PLAN[1:])

    def test_inner_mutations(self):
        existing, records, edges, scope = deepcopy(PLAN)
        for corrupted in (edges[:-1], edges + edges[:1], [(*edges[0][:2], "HIVE-620"), *edges[1:]]):
            with self.assertRaisesRegex(ValueError, "source links"):
                cm.rehearse(existing, records, corrupted, scope)
        reverse = cm.grouped((rel, dst, src) for rel, src, dst in edges)
        reverse["proposals"]["HIVE-621"] = ["ALT:HIVE-532"]
        with self.assertRaisesRegex(ValueError, "emitted links"):
            cm.verify_links(reverse, reverse=True)
        records["HIVE-621"][1]["active"] = True
        with self.assertRaisesRegex(ValueError, "design or scope"):
            cm.rehearse(existing, records, edges, scope)

    def test_database_drift(self):
        class Fault(sqlite3.Connection):
            def rollback(self):
                super().rollback()
                self.execute("DELETE FROM evidence WHERE domain='configs'")

        with patch.object(cm.sqlite3, "connect", Fault), self.assertRaisesRegex(ValueError, "rollback drift"):
            cm.rehearse(*PLAN)


if __name__ == "__main__":
    suites = {"test": Migration, "contract": Contract, "security": Security}
    if len(sys.argv) != 2 or sys.argv[1] not in suites:
        sys.exit("usage: test_catalog_migration.py test|contract|security")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(suites[sys.argv[1]])
    sys.exit(not unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite).wasSuccessful())
