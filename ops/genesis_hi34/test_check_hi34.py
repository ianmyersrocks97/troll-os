"""python -IB ops/genesis_hi34/test_check_hi34.py   (stdlib unittest; mutates in-memory copies only, writes nothing)"""
import base64, copy, hashlib, json, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_hi34 as C

LOCK = json.loads((C.HERE / "hi34.lock.json").read_text(encoding="utf-8"))
SNAP = json.loads(C.read_bytes("ops/genesis_hi34/upstream_snapshot.json"))
EV, BAD = C.load(LOCK)
PK = "ledger/overseer/packets/"
S8 = PK + "HX-NEXT-06/a1/ruflo-3.88-reconciliation-s8.json"
PRE = PK + "HX-NEXT-06/a1/ruflo-3.88-preflight.json"
HL = PK + "W28/a1/hi-locks.json"


def failed(ev=None, snap=None, lock=None):
    return {n for n, ok in C.checks(ev or EV, snap or SNAP, lock or LOCK) if not ok}


def mut(which, fn):
    ev, snap = copy.deepcopy(EV), copy.deepcopy(SNAP)
    fn(ev, snap)
    return failed(ev, snap)


class Positive(unittest.TestCase):
    def test_real_inputs_pass(self):
        self.assertEqual(BAD, [])
        self.assertEqual(failed(), set())

    def test_ecdsa_accepts_registry_signature_and_rejects_tamper(self):
        k = SNAP["ruflo"]["registry_keys"]["SHA256:DhQ8wR5APBvFHLF/+Tc+AYvPOdTpcIDqOhxsBHRwC7U"]["spki_b64"]
        p = SNAP["ruflo"]["npm"]["ruflo@3.88.0"]
        s = p["signatures"][0]["sig"]
        self.assertTrue(C.ecdsa_ok(k, f'ruflo@3.88.0:{p["integrity"]}', s))
        self.assertFalse(C.ecdsa_ok(k, f'ruflo@3.88.1:{p["integrity"]}', s))
        self.assertFalse(C.ecdsa_ok(k, f'ruflo@3.88.0:{p["integrity"]}', base64.b64encode(b"\x30\x00").decode()))
        self.assertFalse(C.ecdsa_ok("AAAA", "x", s))


class Negative(unittest.TestCase):
    def test_ruflo_mutations(self):
        r = "ruflo"
        cases = {
            "tag swapped": (lambda e, s: s[r]["tags"].__setitem__("v3.88.0", s[r]["tags"]["v3.87.0"]), {"ruflo.tags_differ", "ruflo.provenance_commit_matches_tag"}),
            "attested commit swapped": (lambda e, s: s[r]["attestations"]["ruflo@3.88.0"].__setitem__("git_commit", "0" * 40), {"ruflo.provenance_commit_matches_tag"}),
            "attested digest swapped": (lambda e, s: s[r]["attestations"]["ruflo@3.88.0"].__setitem__("sha512_hex", "00" * 64), {"ruflo.integrity_equals_attested_digest"}),
            "integrity swapped": (lambda e, s: s[r]["npm"]["ruflo@3.88.0"].__setitem__("integrity", s[r]["npm"]["ruflo@3.87.0"]["integrity"]),
                                  {"ruflo.integrity_equals_attested_digest", "ruflo.registry_signatures_verify", "lock.snapshot_sha256"}),
            "signature missing": (lambda e, s: s[r]["npm"]["ruflo@3.88.0"]["signatures"].pop(), {"ruflo.registry_signatures_verify"}),
            "unknown signing key": (lambda e, s: s[r]["npm"]["ruflo@3.88.0"]["signatures"][0].__setitem__("keyid", "SHA256:x"), {"ruflo.registry_signatures_verify"}),
            "cli dependency drift": (lambda e, s: s[r]["npm"]["@claude-flow/cli@3.88.0"]["dependencies"].__setitem__("evil", "1.0.0"), {"ruflo.manifest_drift_3.87_to_3.88_is_size_only"}),
            "postinstall removed": (lambda e, s: s[r]["npm"]["@claude-flow/cli@3.88.0"]["scripts"].remove("postinstall"), {"ruflo.install_script_declared_postinstall"}),
            "prebuild digest": (lambda e, s: s[r]["better_sqlite3"].__setitem__("asset_sha256", "0" * 64), {"ruflo.better_sqlite3_prebuild_matches_upstream_asset"}),
            "native count": (lambda e, s: e[S8]["native"].pop(), {"ruflo.three_native_build_dirs"}),
            "native not install-flagged": (lambda e, s: e[S8]["lock_install_flags"].remove("node_modules/hnswlib-node"), {"ruflo.native_builds_declare_install"}),
            "terms count": (lambda e, s: e[S8]["no_terms"].pop(), {"ruflo.five_entries_without_terms"}),
            "terms duplicate": (lambda e, s: e[S8]["no_terms"].__setitem__(1, e[S8]["no_terms"][0]), {"ruflo.five_entries_without_terms"}),
            "upstream gained a license": (lambda e, s: s[r]["no_license_field_latest"]["shared"].__setitem__("license", "MIT"), {"ruflo.upstream_latest_also_declares_no_license"}),
            "lock hash drift": (lambda e, s: e[PRE].__setitem__("lock_sha256", "0" * 64), {"ruflo.one_lock_across_records"}),
            "probe hash drift": (lambda e, s: e[PRE].__setitem__("raw_sha256", "0" * 64), {"ruflo.one_probe_across_records"}),
            "archive total drift": (lambda e, s: e[S8]["summary"].__setitem__("unique_verified", 543), {"ruflo.archive_check_totals"}),
            "false vs zero": (lambda e, s: e[S8]["summary"].__setitem__("changed", False), {"ruflo.archive_check_totals"}),
            "false vs zero (mismatches)": (lambda e, s: e[PRE].__setitem__("archive_mismatches", False), {"ruflo.local_counts"}),
            "runtime elevated": (lambda e, s: e[S8].__setitem__("runtime", "PASS"), {"ruflo.runtime_not_run_everywhere"}),
            "cross-spawn regressed": (lambda e, s: e[PK + "HX-NEXT-06/a1/s9-windows-advisories.json"]["current_ruflo"]["resolved"]["node_modules/cross-spawn"].__setitem__("version", "7.0.6"), {"ruflo.cross_spawn_fixed_version_installed"}),
        }
        for name, (fn, want) in cases.items():
            with self.subTest(name):
                got = mut(name, fn)
                if want: self.assertTrue(want <= got, f"{name}: expected {want}, got {got}")
                else: self.assertEqual(got, set())

    def test_gascity_mutations(self):
        g, rc = "gascity", "receipts/targets/TGT-09.json"
        first = "contrib/mayor-chat/package.json"
        cases = {
            "pin swapped": (lambda e, s: s[g].__setitem__("tag_v1.5.2_commit", s[g]["tag_v1.5.3_commit"]), {"gascity.pin_is_tag_commit_everywhere"}),
            "file hash drift": (lambda e, s: s[g]["files"][first].__setitem__("sha256", "0" * 64), {"gascity.files_match_repo_sha256_and_upstream_blob", "lock.snapshot_sha256"}),
            "repo hash drift": (lambda e, s: e[HL]["rows"]["TGT-09"]["manifests"].__setitem__(first, "0" * 64), {"gascity.files_match_repo_sha256_and_upstream_blob"}),
            "extra file": (lambda e, s: s[g]["files"].__setitem__("evil.sh", dict(s[g]["files"][first])), {"gascity.files_match_repo_sha256_and_upstream_blob"}),
            "missing file": (lambda e, s: s[g]["files"].pop(first), {"gascity.files_match_repo_sha256_and_upstream_blob"}),
            "manifest omitted": (lambda e, s: e[HL]["rows"]["TGT-09"]["manifests"].pop(first), {"gascity.lock_set_covers_receipt"}),
            "install scripts drift": (lambda e, s: e[HL]["rows"]["TGT-09"]["lock_summary"]["contrib/openclaw-bridge/package-lock.json"].__setitem__("requires_install_script", 0), {"gascity.seven_install_script_entries"}),
            "integrity-less remote": (lambda e, s: e[HL]["rows"]["TGT-09"]["lock_summary"]["contrib/mayor-chat/package-lock.json"].__setitem__("remote_without_integrity", 1), {"gascity.seven_install_script_entries"}),
            "AGPL appears": (lambda e, s: e[HL]["rows"]["TGT-09"]["lock_summary"]["contrib/mayor-chat/package-lock.json"]["terms"].__setitem__("AGPL-3.0-only", 1), {"gascity.no_agpl_and_open_terms_pinned"}),
            "terms count drift": (lambda e, s: e[HL]["rows"]["TGT-09"]["lock_summary"]["contrib/mayor-chat/package-lock.json"]["terms"].__setitem__("LGPL-3.0-or-later", 6), {"gascity.no_agpl_and_open_terms_pinned"}),
            "notice marker added": (lambda e, s: e[HL]["rows"]["TGT-09"]["notices"]["internal/rollout/notice.go"].__setitem__("markers", ["MIT"]), {"gascity.notice_markers_only_license_file"}),
            "newer tag hides drift": (lambda e, s: s[g]["files"]["go.sum"].__setitem__("blob_v153", s[g]["files"]["go.sum"]["blob_v152"]), {"gascity.v1.5.3_drift_is_go_mod_and_sum_only"}),
            "tag claimed signed": (lambda e, s: s[g].__setitem__("tag_v1.5.2_verified", True), {"gascity.signature_status_recorded"}),
            "cross-spawn cleared": (lambda e, s: e[rc].__setitem__("cross_spawn_affected", False), {"gascity.cross_spawn_still_affected"}),
        }
        for name, (fn, want) in cases.items():
            with self.subTest(name):
                got = mut(name, fn)
                self.assertTrue(want <= got, f"{name}: expected {want}, got {got}")

    def test_no_permission_escalation(self):
        for rel in ("receipts/targets/TGT-02.json", "receipts/targets/TGT-09.json"):
            for key, val in (("eligible", True), ("runtime", "PASS"), ("tested_fallback", True), ("admission", "ADMITTED"), ("disposition", "ADOPT"), ("incumbent_decision", "REPLACE")):
                with self.subTest(rel=rel, key=key):
                    got = mut(key, lambda e, s: e[rel].__setitem__(key, val))
                    self.assertIn("lock.no_activation_in_receipts", got)

    def test_lock_and_snapshot_hash_pins(self):
        lock = copy.deepcopy(LOCK); lock["snapshot_sha256"] = "0" * 64
        self.assertIn("lock.snapshot_sha256", failed(lock=lock))
        lock = copy.deepcopy(LOCK); lock["expected"]["cli_unpacked_delta"] += 1
        self.assertIn("ruflo.manifest_drift_3.87_to_3.88_is_size_only", failed(lock=lock))
        lock = copy.deepcopy(LOCK); lock["files"][PRE] = "0" * 64
        ev, bad = C.load(lock)
        self.assertEqual(len(bad), 1)
        self.assertNotIn(PRE, ev)
        self.assertTrue(any(not ok for _, ok in C.checks(ev, SNAP, lock)))

    def test_queue_text_drift(self):
        got = mut("q", lambda e, s: e.__setitem__("ledger/overseer/OWNER_QUEUE.md", "resolved"))
        self.assertIn("queue.rows_unchanged", got)


class Security(unittest.TestCase):
    def test_read_bytes_refuses_unsafe_paths(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "ok.txt").write_text("x")
            (root / "big.bin").write_bytes(b"0" * (C.MAX_BYTES + 1))
            try:
                (root / "link.txt").symlink_to(root / "ok.txt")
                links = True
            except OSError:
                links = False  # symlinks need privilege on Windows; skip that one case
            self.assertEqual(C.read_bytes("ok.txt", root), b"x")
            bad = ["../ok.txt", "nope.txt", "big.bin", str(root / "ok.txt"), "sub/../../ok.txt"] + (["link.txt"] if links else [])
            for rel in bad:
                with self.subTest(rel=rel), self.assertRaises((ValueError, OSError)):
                    C.read_bytes(rel, root)

    def test_checker_imports_no_network_or_process_modules(self):
        import ast
        tree = ast.parse((C.HERE / "check_hi34.py").read_text(encoding="utf-8"))
        mods = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        mods |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertEqual(mods, {"base64", "hashlib", "json", "re", "sys", "pathlib"})
        calls = {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
        self.assertFalse(calls & {"write_text", "write_bytes", "unlink", "mkdir", "rename", "system", "run", "Popen"})
        self.assertNotIn("open", {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)})

    def test_checker_does_not_modify_inputs(self):
        before = {rel: hashlib.sha256(C.read_bytes(rel)).hexdigest() for rel in LOCK["files"]}
        C.checks(EV, SNAP, LOCK)
        after = {rel: hashlib.sha256(C.read_bytes(rel)).hexdigest() for rel in LOCK["files"]}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main(verbosity=1)
