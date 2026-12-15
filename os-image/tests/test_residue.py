"""W34 offline controls. No input files are created or modified."""
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import check_residue as check


SHA = "9d247f86d9d89ad6fd695d2770cd7473d753fc5afb737f5eb8d38a72be87410e"
PINS = ["a" * 64, "b" * 64, "local/test@sha256:" + "c" * 64]
LAYER = "sha256:" + "d" * 64
ROW = {"id": "1" * 16, "location": {"path": "/moved", "layerID": LAYER},
       "metadata": {"type": "RegularFile", "size": 11584},
       "digests": [{"algorithm": "sha256", "value": SHA}]}
DOC = {"descriptor": {"name": "syft"}, "schema": {"version": "16.1.13"},
       "source": {"type": "image", "id": PINS[0],
                  "metadata": {"manifestDigest": "sha256:" + PINS[0], "imageID": "sha256:" + PINS[1],
                               "repoDigests": [PINS[2]], "layers": [{"digest": LAYER}],
                               "os": "linux", "architecture": "amd64"}},
       "artifacts": [], "files": [ROW]}
DENY = {"status": "BLOCKED", "release": False, "build": False, "sign": False,
        "vm": False, "legal_clearance": False, "coverage_complete": False}


def invoke(args, raw=b""):
    output = io.BytesIO()
    with patch.object(sys, "argv", ["checker", *args]), \
         patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(raw))), \
         patch.object(sys, "stdout", SimpleNamespace(buffer=output)):
        code = check.main()
    data = output.getvalue()
    if len(data) > 1024 or b"CANARY" in data:
        raise AssertionError("unexpected output")
    return code, json.loads(data)


def candidate(doc=DOC, pins=PINS):
    raw = doc if type(doc) is bytes else json.dumps(doc).encode()
    return invoke(["candidate", check.w20.digest(raw), *pins], raw)


class Contract(unittest.TestCase):
    def test_archive(self):
        # Independently join the two Syft sections while the one tree is live.
        compare = check.compare

        def reconcile(doc, known):
            rpm_paths = {(r["digest"]["value"], r["size"], r["path"])
                         for a in doc["artifacts"] if a["type"] == "rpm" and
                         a["name"] in names for r in a["metadata"]["files"]
                         if r["mode"] & 0o170000 == 0o100000 and r["size"]}
            self.assertEqual(rpm_paths, {(h, n, p) for (h, n), paths in known.items() for p in paths})
            hits = {(d["value"], f["metadata"]["size"], f["location"]["path"])
                    for f in doc["files"] for d in f.get("digests", [])
                    if d["algorithm"] == "sha256" and (d["value"], f["metadata"]["size"]) in known}
            self.assertTrue(rpm_paths <= hits)
            extras = hits - rpm_paths
            self.assertEqual(len(extras), 4)
            for _, _, path in extras:
                self.assertRegex(path, r"^/sysroot/ostree/repo/objects/[0-9a-f]{2}/[0-9a-f]{62}\.file$")
            self.assertEqual({p for h, n, _ in extras for p in known[h, n]},
                             {"/usr/bin/gs", "/usr/lib64/libijs-0.35.so", "/usr/lib64/libgs.so.10.06",
                              "/usr/lib64/libjbig2dec.so.0.0.0"})
            return compare(doc, known)

        names = check.w20.packet(check.w20.S09)["gates"]["os"]["agpl_packages"]
        counts = dict(files=76235, incomplete=404, empty=116, distinct=65141, reference=421,
                      reference_sha256="eba0d605ff4ace6d982720a2fb789c9fdfed42b906ceabe487ffd2b838d754c0",
                      matched_distinct=421, matched_records=429, packaged_paths=425, ostree=4, other=0)
        with patch.object(check, "compare", reconcile):
            self.assertEqual(invoke(["historical"]),
                             (0, dict(DENY, mode="historical", finding="KNOWN_BYTES", counts=counts)))


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cached = check.history()
        cls.enterClassContext(patch.object(check, "history", return_value=cached))


class Test(Controls):
    def test_stripped_and_copied(self):
        code, result = candidate()
        self.assertEqual((code, result["finding"], result["counts"]["other"]), (1, "KNOWN_BYTES", 1))
        self.assertEqual(DENY.items() <= result.items(), True)
        copy = deepcopy(ROW)
        copy["id"], copy["location"]["path"] = "2" * 16, "/another/CANARY"
        code, result = candidate(dict(DOC, files=[ROW, copy]))
        self.assertEqual((code, result["counts"]["matched_distinct"],
                          result["counts"]["matched_records"]), (1, 1, 2))

    def test_context_and_paths(self):
        for path in ["/usr/bin/gs", "/sysroot/ostree/repo/objects/84/" + "0" * 62 + ".file"]:
            doc = deepcopy(DOC)
            doc["artifacts"] = [{"name": "libgs-CANARY", "type": "rpm", "id": "3" * 16,
                                 "metadata": {"files": [ROW]}}]
            doc["files"][0]["location"]["path"] = path
            doc["files"][0]["digests"][0]["value"] = "e" * 64
            doc["files"].append({"id": "4" * 16, "location": ROW["location"]})
            code, result = candidate(doc)
            self.assertEqual((code, result["finding"], result["counts"]["incomplete"]),
                             (0, "NO_MATCH_OBSERVED", 1))
            self.assertTrue(DENY.items() <= result.items())


class Security(Controls):
    invalid = 2, dict(DENY, finding="INVALID_EVIDENCE")

    def test_rows(self):
        for bad in [dict(ROW, metadata=dict(ROW["metadata"], size=size))
                    for size in (11583, True, -1, 0, 11584.0, "11584")] + [
                dict(ROW, digests=[]), dict(ROW, digests=ROW["digests"] * 2),
                dict(ROW, digests=[{"algorithm": "sha1", "value": "a" * 40}]),
                dict(ROW, digests=[{"algorithm": "sha256", "value": "CANARY"}]),
                dict(ROW, location={"path": "/../CANARY", "layerID": LAYER}),
                dict(ROW, location={"path": "/ok", "layerID": "sha256:" + "0" * 64}),
                dict(ROW, metadata={"type": "SymbolicLink", "size": 11584}),
                {k: v for k, v in ROW.items() if k != "digests"}]:
            self.assertEqual(candidate(dict(DOC, files=[bad])), self.invalid)
        for rows in ([], [None], [ROW, ROW], [ROW, dict(ROW, id="2" * 16)],
                     [ROW, dict(ROW, location={"path": "/other", "layerID": LAYER})],
                     [{"id": ROW["id"], "location": ROW["location"]}],
                     [dict(ROW, metadata=dict(ROW["metadata"], size=0),
                           digests=[{"algorithm": "sha256", "value": check.EMPTY}])]):
            self.assertEqual(candidate(dict(DOC, files=rows)), self.invalid)

    def test_input(self):
        raw = json.dumps(DOC).encode()
        for bad in (b"", b"{", b"\xff", raw + raw, b'{"files":[],' + raw[1:],
                    b'{"bad":NaN,' + raw[1:], b'{"bad":1e999,' + raw[1:], b"[" * 2000,
                    dict(DOC, artifacts=None), dict(DOC, source=dict(DOC["source"], id="0" * 64))):
            self.assertEqual(candidate(bad), self.invalid)
        for i in range(3):
            pins = PINS.copy()
            pins[i] = pins[i][:-1] + "f"
            self.assertEqual(candidate(pins=pins), self.invalid)
        self.assertEqual(invoke(["candidate", "0" * 64, *PINS], raw), self.invalid)
        self.assertEqual(invoke(["candidate", "CANARY"]), self.invalid)
        with patch.object(check, "LIMIT", len(raw) - 1):
            self.assertEqual(candidate(raw), self.invalid)
        with patch.object(check, "history", side_effect=OSError("CANARY")):
            self.assertEqual(candidate(), self.invalid)


if __name__ == "__main__":
    modes = {"test": Test, "contract": Contract, "security": Security}
    if len(sys.argv) != 2 or sys.argv[1] not in modes:
        sys.exit("Expected test, contract or security")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(modes[sys.argv[1]])
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
