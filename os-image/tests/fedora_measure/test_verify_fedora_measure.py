"""Offline tests/mutations for verify_fedora_measure. Run: python -I -B test_verify_fedora_measure.py
Synthetic tar.gz layers only (tempdir); the real layer blobs are never needed (one optional test uses them if present)."""
import copy, gzip, hashlib, io, json, os, sys, tarfile, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python -I does not add the script dir
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fedora_min"))
import verify_fedora_measure as m
import verify_fedora_min as old

PINS = m.jload(m.read_small(m.PINS_PATH))
REPORT_TEXT = m.read_small(os.path.join(m.HERE, "measurement.json")).decode()
REPORT = m.jload(REPORT_TEXT.encode())
BLOBS = "D:/hive-work/genesis-checks-1217/fedora-measure/blobs"


def sha(b):
    return "sha256:" + hashlib.sha256(b).hexdigest()


def layer(members):
    """members: list of (name, kind, data/linkname[, mode]). Returns (gz bytes, tar bytes)."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as t:
        for mem in members:
            name, kind, arg = mem[:3]
            ti = tarfile.TarInfo(name)
            ti.mode = mem[3] if len(mem) > 3 else 0o644
            if kind == "dir":
                ti.type = tarfile.DIRTYPE
            elif kind == "sym":
                ti.type, ti.linkname = tarfile.SYMTYPE, arg
            elif kind == "hard":
                ti.type, ti.linkname = tarfile.LNKTYPE, arg
            elif kind == "chr":
                ti.type = tarfile.CHRTYPE
            else:
                ti.size = len(arg)
            t.addfile(ti, io.BytesIO(arg) if kind == "reg" else None)
    tar = raw.getvalue()
    return gzip.compress(tar, mtime=0), tar


class Scan(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)

    def put(self, gz, name="l"):
        p = os.path.join(self.d.name, name)
        with open(p, "wb") as f:
            f.write(gz)
        return p

    def scan(self, members, **kw):
        gz, tar = layer(members)
        return m.scan_layer(self.put(gz), sha(gz), len(gz), sha(tar), **kw)

    BASE = [("./usr", "dir", None), ("./usr/bin", "dir", None), ("./usr/bin/x", "reg", b"a" * 5000),
            ("./usr/bin/y", "hard", "usr/bin/x"), ("./usr/bin/z", "sym", "x"),
            ("./usr/lib/modules/7.3.8-200.fc44.x86_64/vmlinuz", "reg", b"k" * 10),
            ("./boot", "dir", None)]

    def test_happy_path_numbers(self):
        s, ent, wh, opq = self.scan(self.BASE)
        self.assertEqual(s["kinds"], {"dir": 3, "hard": 1, "reg": 2, "sym": 1})
        self.assertEqual(s["regular_file_bytes_all_members"], 5010)
        self.assertEqual(ent["usr/bin/x"], ("reg", 5000, 8192))   # 4 KiB rounding
        self.assertEqual(ent["usr/bin/y"], ("hard", 0, 0))         # hardlink adds no bytes
        self.assertEqual(ent["usr/bin/z"][2], 0)                   # short symlink is inline
        self.assertEqual(s["block_footprint_bytes"], 3 * 4096 + 8192 + 4096)
        self.assertEqual(s["largest_files"][0], ["usr/bin/x", 5000])
        self.assertEqual((wh, opq), ([], []))

    def test_boot_classes(self):
        _, ent, _, _ = self.scan(self.BASE + [("./usr/lib/efi/shim/x/EFI/BOOT/BOOTX64.EFI", "reg", b"e")])
        s = m.summarize(ent)["boot_artifacts"]["classes"]
        self.assertEqual(s["kernel_initramfs"]["paths"], ["usr/lib/modules/7.3.8-200.fc44.x86_64/vmlinuz"])
        self.assertEqual(s["efi_binaries"]["entries"], 1)
        self.assertEqual(s["boot_dir"]["entries"], 1)

    def test_whiteouts_and_opaque_are_markers_not_entries(self):
        s, ent, wh, opq = self.scan([("./etc", "dir", None), ("./etc/.wh.gone", "reg", b""), ("./var/.wh..wh..opq", "reg", b""), ("./var", "dir", None)])
        self.assertEqual((s["whiteout_markers"], s["opaque_markers"]), (1, 1))
        self.assertEqual((wh, opq), (["etc/gone"], ["var"]))
        self.assertNotIn("etc/.wh.gone", ent)

    def test_merge_whiteout_file_and_dir_and_opaque(self):
        low = {"a/f": ("reg", 1, 4096), "a/sub/g": ("reg", 1, 4096), "b/h": ("reg", 1, 4096), "c/k": ("reg", 1, 4096), "a": ("dir", 0, 4096)}
        up = {"c/new": ("reg", 1, 4096)}
        final, removed = m.merge([(low, [], []), (up, ["a/sub", "b/h"], ["c"])])
        self.assertEqual(sorted(final), ["a", "a/f", "c/new"])
        self.assertEqual(removed, 3 * 4096)  # a/sub/g, b/h, c/k

    def test_upper_layer_overrides_same_path(self):
        final, _ = m.merge([({"x": ("reg", 10, 4096)}, [], []), ({"x": ("reg", 99, 4096)}, [], [])])
        self.assertEqual(final["x"][1], 99)

    def test_wrong_compressed_digest_refused_before_parse(self):
        gz, tar = layer(self.BASE)
        with self.assertRaisesRegex(m.ScanError, "compressed sha256"):
            m.scan_layer(self.put(gz), sha(gz + b"x"), len(gz), sha(tar))

    def test_wrong_length_refused(self):
        gz, tar = layer(self.BASE)
        with self.assertRaisesRegex(m.ScanError, "length"):
            m.scan_layer(self.put(gz), sha(gz), len(gz) + 1, sha(tar))

    def test_wrong_diff_id_refused(self):
        gz, tar = layer(self.BASE)
        with self.assertRaisesRegex(m.ScanError, "diff_id"):
            m.scan_layer(self.put(gz), sha(gz), len(gz), sha(tar + b"0"))

    def test_truncated_gzip_refused(self):
        gz, tar = layer(self.BASE)
        cut = gz[:-20]
        with self.assertRaises(m.ScanError):
            m.scan_layer(self.put(cut), sha(cut), len(cut), sha(tar))

    def test_not_gzip_refused(self):
        junk = b"not a layer" * 100
        with self.assertRaises(m.ScanError):
            m.scan_layer(self.put(junk), sha(junk), len(junk), sha(junk))

    def test_decompression_bomb_stops_at_cap(self):
        gz, tar = layer([("big", "reg", b"\0" * 20_000_000)])
        self.assertLess(len(gz), 100_000)
        with self.assertRaisesRegex(m.ScanError, "bomb"):
            m.scan_layer(self.put(gz), sha(gz), len(gz), sha(tar), max_unc=1_000_000)

    def test_entry_cap(self):
        with self.assertRaisesRegex(m.ScanError, "entries"):
            self.scan([("f%d" % i, "reg", b"") for i in range(10)], max_entries=3)

    def test_hostile_names_are_counted_not_acted_on(self):
        before = set(os.listdir(self.d.name))
        s, ent, _, _ = self.scan([("/abs/evil", "reg", b"x"), ("../escape", "reg", b"x"), ("ok/../../up", "reg", b"x"),
                                  ("dev/null", "chr", None), ("usr/bin/su", "reg", b"x", 0o4755), ("l", "sym", "/etc/passwd"), ("m", "sym", "../../x")])
        h = s["hazards"]
        self.assertEqual((h["absolute_name"], h["dotdot_name"], h["device_or_fifo"], h["setuid_setgid"], h["abs_symlink"], h["dotdot_link"]), (1, 2, 1, 1, 1, 1))
        self.assertEqual(set(os.listdir(self.d.name)) - before, {"l"})  # only our own input file exists; nothing extracted
        self.assertFalse(os.path.exists(os.path.join(self.d.name, "..", "escape")))

    def test_long_name_flagged(self):
        s, _, _, _ = self.scan([("a/" + "b" * 5000, "reg", b"")])
        self.assertEqual(s["hazards"]["long_name"], 1)


class Arithmetic(unittest.TestCase):
    def test_fit_matches_fedora_min_budget(self):
        b = PINS["budget"]
        comp = PINS["dev_minimal"]["compressed_layer_bytes"]
        for exp in (0, 12345, 10**9):
            for bib in (True, False):
                a, o = m.fit(b, comp, exp, bib), old.budget(b, comp, use_bib=bib, expanded=exp)
                self.assertEqual((a["max_target_bytes"], a["margin_bytes"]), (o["max_target_bytes"], o["margin_at_10GiB_target"]))

    def test_zero_expanded_reproduces_published_margin(self):
        self.assertEqual(m.fit(PINS["budget"], PINS["dev_minimal"]["compressed_layer_bytes"], 0, True)["margin_bytes"], 242401553)

    def test_pins_equal_fedora_min_pins(self):
        self.assertEqual(REPORT["candidate"]["manifest"], PINS["dev_minimal"]["manifest"]["digest"])


class Report(unittest.TestCase):
    def run_v(self, obj, rescan=None):
        return m.verify(obj, m.dumps(obj), PINS, rescan)

    def failing(self, obj, rescan=None):
        return {r["id"] for r in self.run_v(obj, rescan).failed}

    def mut(self, fn):
        o = copy.deepcopy(REPORT)
        fn(o)
        return o

    def test_committed_report_passes_with_open_trust_gaps(self):
        r = self.run_v(REPORT)
        self.assertEqual(r.failed, [])
        self.assertTrue(r.open_items)

    def test_each_mutation_is_caught(self):
        cases = {
            "pin digest": (lambda o: o["layers"][0].__setitem__("digest", "sha256:" + "0" * 64), "layers.pinned"),
            "pin diff_id": (lambda o: o["layers"][1].__setitem__("diff_id", "sha256:" + "1" * 64), "layers.pinned"),
            "diff unverified": (lambda o: o["layers"][0].__setitem__("uncompressed_sha256", "sha256:" + "2" * 64), "layer0.diff_id_verified"),
            "candidate hash": (lambda o: o["candidate"].__setitem__("candidate_json_sha256", "sha256:" + "3" * 64), "pins.candidate_json_sha256"),
            "manifest": (lambda o: o["candidate"].__setitem__("manifest", "sha256:" + "4" * 64), "pins.manifest"),
            "footprint": (lambda o: o["layers"][0].__setitem__("block_footprint_bytes", o["layers"][0]["block_footprint_bytes"] - 4096), "estimate.recomputed"),
            "entries": (lambda o: o["layers"][0].__setitem__("entries_after_whiteout_markers", 1), "estimate.recomputed"),
            "estimate shrunk": (lambda o: o["estimate"].__setitem__("expanded_conservative_bytes", 1), "estimate.recomputed"),
            "factor 1": (lambda o: o["estimate"]["assumptions"].__setitem__("factor", 1), "estimate.conservative"),
            "fits flipped": (lambda o: o["estimate"]["fit_global_cap"]["with_bib"].__setitem__("fits", True), "estimate.fit_flags"),
            "name hazard": (lambda o: o["layers"][0]["hazards"].__setitem__("dotdot_name", 1), "layer0.path_hazards_zero"),
            "hazard key dropped": (lambda o: o["layers"][0]["hazards"].pop("device_or_fifo"), "layer0.path_hazards_zero"),
            "kernel path": (lambda o: o["merged"]["module_dirs_file_bytes"].__setitem__("6.0.0", 1), "kernel.path_matches_sbom"),
            "kernel/efi gone": (lambda o: o["merged"]["boot_artifacts"]["classes"].pop("efi_binaries"), "boot.kernel_and_efi_present"),
            "top-level sum": (lambda o: o["merged"]["top_level"]["usr"].__setitem__("file_bytes", 1), "merged.consistent"),
            "members vs kinds": (lambda o: o["layers"][1].__setitem__("tar_members", 99), "layer1.sizes_plausible"),
            "bomb bound": (lambda o: o["layers"][0].__setitem__("uncompressed_tar_bytes", m.MAX_UNCOMPRESSED + 1), "layer0.bounds"),
            "trust gap edited": (lambda o: o["trust_gap"].pop(), "trust_gap.complete"),
            "leaked path": (lambda o: o["fetch"].__setitem__("note", "C:\\Users\\someone\\x"), "report.sanitized"),
            "leaked secret word": (lambda o: o["fetch"].__setitem__("note", "Bearer abc"), "report.sanitized"),
            "extra key": (lambda o: o.__setitem__("extra", 1), "report.keys"),
        }
        for label, (fn, want) in cases.items():
            with self.subTest(label):
                self.assertIn(want, self.failing(self.mut(fn)))

    def test_rescan_catches_what_arithmetic_cannot(self):
        o = self.mut(lambda x: x["layers"][0].__setitem__("uncompressed_tar_bytes", x["layers"][0]["uncompressed_tar_bytes"] + 512))
        self.assertEqual(self.failing(o), set())  # derived checks alone cannot see it...
        fresh = {k: REPORT[k] for k in ("layers", "merged", "estimate")}
        self.assertIn("rescan.equal", self.failing(o, rescan=fresh))  # ...rescan equality does
        o2 = self.mut(lambda x: x["layers"][0]["largest_files"].reverse())
        self.assertIn("rescan.equal", self.failing(o2, rescan=fresh))
        self.assertEqual(self.failing(REPORT, rescan=fresh), set())

    def test_duplicate_json_key_rejected(self):
        with self.assertRaises(ValueError):
            m.jload(b'{"a":1,"a":2}')

    def test_report_is_deterministic_text(self):
        self.assertEqual(m.dumps(REPORT), REPORT_TEXT)

    def test_verifier_module_has_no_network_imports(self):
        with open(m.__file__, encoding="utf-8") as f:
            src = f.read()
        for bad in ("import socket", "urllib", "http.client", "requests", "subprocess", "extractall", "extract(", "os.system"):
            self.assertNotIn(bad, src)


@unittest.skipUnless(os.path.isfile(os.path.join(BLOBS, PINS["dev_minimal"]["layers"][1]["digest"].replace(":", "_"))), "layer blobs not in scratch")
class RealBlobs(unittest.TestCase):
    def test_rescan_reproduces_committed_report(self):
        full = m.build_report(BLOBS, PINS, REPORT["checked_on"])
        self.assertEqual(m.dumps(full), REPORT_TEXT)


if __name__ == "__main__":
    unittest.main(verbosity=1)
