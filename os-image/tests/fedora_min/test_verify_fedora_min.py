"""Offline tests for verify_fedora_min. Run: python -I -B test_verify_fedora_min.py"""
import base64, copy, hashlib, json, os, shutil, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python -I does not add the script dir
import verify_fedora_min as v

PINS = v.jload(v.read(v.HERE, "candidate.json"))
META = PINS["meta_dir_default"]
HAVE = os.path.isfile(os.path.join(META, PINS["dev_minimal"]["sbom_blob"]["file"]))


def armor(raw):
    b64 = base64.b64encode(raw).decode()
    body = "\n".join(b64[i:i + 64] for i in range(0, len(b64), 64))
    crc = base64.b64encode(v._crc24(raw).to_bytes(3, "big")).decode()
    return ("-----BEGIN PGP PUBLIC KEY BLOCK-----\n\n%s\n=%s\n-----END PGP PUBLIC KEY BLOCK-----\n" % (body, crc)).encode()


def synth_key():
    body = bytes([4]) + (1).to_bytes(4, "big") + bytes([1]) + (16).to_bytes(2, "big") + b"\xc0\x01" + (3).to_bytes(2, "big") + b"\x05"
    uid = b"Test <t@example.invalid>"
    raw = bytes([0xC0 | 6, len(body)]) + body + bytes([0xC0 | 13, len(uid)]) + uid
    # independent fingerprint recipe (RFC 4880 12.2)
    fpr = hashlib.sha1(b"\x99" + len(body).to_bytes(2, "big") + body).hexdigest().upper()
    return raw, fpr


class Pgp(unittest.TestCase):
    def test_fingerprint_and_uid(self):
        raw, fpr = synth_key()
        got, uids = v.pgp_info(armor(raw))
        self.assertEqual((got, uids), (fpr, ["Test <t@example.invalid>"]))

    def test_bad_crc_rejected(self):
        raw, _ = synth_key()
        bad = armor(raw).split(b"\n=")[0] + b"\n=AAAA\n-----END PGP PUBLIC KEY BLOCK-----\n"
        with self.assertRaises(ValueError):
            v.pgp_info(bad)

    def test_not_a_key(self):
        with self.assertRaises(ValueError):
            v.pgp_info(b"hello\n\nworld\n")

    @unittest.skipUnless(HAVE, "metadata dir absent")
    def test_real_fedora44_key_matches_independent_pin(self):
        # 36F6 12DC F27F 7D1A 48A8 35E4 DBFC F71C 6D9F 90A6 is recorded in os-image/pins/os-pins.yaml guest_base
        got, uids = v.pgp_info(v.read(META, PINS["fedora_key"]["file"]))
        self.assertEqual(got, "36F612DCF27F7D1A48A835E4DBFCF71C6D9F90A6")


class Helpers(unittest.TestCase):
    def test_duplicate_key_rejected(self):
        with self.assertRaises(ValueError):
            v.jload(b'{"a":1,"a":2}')

    def test_path_escape_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "m"))
            open(os.path.join(d, "secret"), "w").write("x")
            with self.assertRaises(ValueError):
                v.read(os.path.join(d, "m"), "../secret")

    def test_oversize_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "big")
            with open(p, "wb") as f:
                f.truncate(v.MAX_FILE + 1)
            with self.assertRaises(ValueError):
                v.read(d, "big")


class Budget(unittest.TestCase):
    B = PINS["budget"]

    def test_old_recipe_reproduced(self):
        r = v.budget(self.B, 0)
        self.assertEqual(r["total_before_staging"], 61256394752)
        self.assertEqual(r["excess_before_staging"], 1256394752)
        self.assertEqual(61256394752 + self.B["old_recipe_staged"] - self.B["cap"], self.B["old_recipe_deficit_with_staging"])

    def test_candidate_numbers(self):
        r = v.budget(self.B, 437930216)
        self.assertEqual(r["staged"], 437930216 + 1843200 + 208913927)
        self.assertEqual(r["deficit_with_staging"], 1905082095)
        self.assertEqual(r["max_target_bytes"], self.B["target"] - 1905082095)
        self.assertTrue(r["fits_at_10GiB_target"])
        self.assertFalse(v.budget(self.B, 1055242124)["fits_at_10GiB_target"])

    def test_expanded_bytes_reduce_headroom(self):
        a, b = v.budget(self.B, 1000), v.budget(self.B, 1000, expanded=500)
        self.assertEqual(a["max_target_bytes"] - b["max_target_bytes"], 500)


@unittest.skipUnless(HAVE, "metadata dir absent")
class RealMetadata(unittest.TestCase):
    def copy_meta(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        shutil.copytree(META, d.name, dirs_exist_ok=True, ignore=shutil.ignore_patterns("gl"))
        return d.name

    def run_v(self, meta, pins=PINS):
        rep, out = v.verify(meta, pins)
        return {r["id"]: r["status"] for r in rep.rows}, out

    def test_pristine_has_no_fail_and_known_blockers(self):
        st, out = self.run_v(META)
        self.assertNotIn("FAIL", st.values())
        for k in ("dev.sig.cryptographic", "std.signature", "budget.expanded_size", "rpm.signatures", "dev.sbom.unresolved_licences"):
            self.assertEqual(st[k], "UNVERIFIED")
        self.assertEqual(st["budget.old_layout_alone"], "BLOCKER")
        self.assertTrue(out["dev_minimal"]["with_bib"]["fits_at_10GiB_target"])
        self.assertFalse(out["official_standard"]["with_bib"]["fits_at_10GiB_target"])
        self.assertEqual(v.main([]), 2)

    def test_changed_byte_fails_digest(self):
        m = self.copy_meta()
        p = os.path.join(m, "devmin-manifest-amd64.json")
        b = bytearray(open(p, "rb").read())
        b[-3] ^= 1
        open(p, "wb").write(b)
        st, _ = self.run_v(m)
        self.assertEqual(st["dev.manifest.digest"], "FAIL")

    def test_missing_file_fails_not_crashes(self):
        m = self.copy_meta()
        os.remove(os.path.join(m, "devmin-att-dsse.json"))
        st, _ = self.run_v(m)
        self.assertEqual(st["dev.att_blob"], "FAIL")

    def test_wrong_signature_digest_in_payload(self):
        m = self.copy_meta()
        pl = json.loads(open(os.path.join(m, "devmin-sig-payload.json"), "rb").read())
        pl["critical"]["image"]["docker-manifest-digest"] = "sha256:" + "0" * 64
        nb = json.dumps(pl).encode()
        open(os.path.join(m, "devmin-sig-payload.json"), "wb").write(nb)
        pins = copy.deepcopy(PINS)
        pins["dev_minimal"]["sig_payload"]["digest"] = v.dig(nb)  # attacker re-pins the file; binding must still fail
        st, _ = self.run_v(m, pins)
        self.assertEqual(st["dev.sig.layer_binds_payload"], "FAIL")  # manifest layer digest no longer matches payload
        self.assertEqual(st["dev.sig.payload_digest"], "FAIL")

    def test_injected_agpl_in_sbom_fails(self):
        m = self.copy_meta()
        p = os.path.join(m, "devmin-sbom.spdx.json")
        s = json.loads(open(p, "rb").read())
        s["packages"][1]["licenseDeclared"] = "AGPL-3.0-only"
        nb = json.dumps(s).encode()
        open(p, "wb").write(nb)
        sm = json.loads(open(os.path.join(m, "devmin-sbom-manifest.json"), "rb").read())
        sm["layers"][0].update(digest=v.dig(nb), size=len(nb))
        smb = json.dumps(sm).encode()
        open(os.path.join(m, "devmin-sbom-manifest.json"), "wb").write(smb)
        pins = copy.deepcopy(PINS)
        pins["dev_minimal"]["sbom_blob"]["digest"] = v.dig(nb)
        pins["dev_minimal"]["sbom_manifest"]["digest"] = v.dig(smb)
        st, _ = self.run_v(m, pins)
        self.assertEqual(st["dev.sbom.no_agpl_token"], "FAIL")

    def test_noassertion_rpm_fails(self):
        m = self.copy_meta()
        p = os.path.join(m, "devmin-sbom.spdx.json")
        s = json.loads(open(p, "rb").read())
        for pk in s["packages"]:
            if pk["name"] == "bootc":
                pk["licenseDeclared"] = "NOASSERTION"
        nb = json.dumps(s).encode()
        open(p, "wb").write(nb)
        sm = json.loads(open(os.path.join(m, "devmin-sbom-manifest.json"), "rb").read())
        sm["layers"][0].update(digest=v.dig(nb), size=len(nb))
        smb = json.dumps(sm).encode()
        open(os.path.join(m, "devmin-sbom-manifest.json"), "wb").write(smb)
        pins = copy.deepcopy(PINS)
        pins["dev_minimal"]["sbom_blob"]["digest"] = v.dig(nb)
        pins["dev_minimal"]["sbom_manifest"]["digest"] = v.dig(smb)
        st, _ = self.run_v(m, pins)
        self.assertEqual(st["dev.sbom.rpm_licences_declared"], "FAIL")

    def test_wrong_key_fingerprint_pin_fails(self):
        pins = copy.deepcopy(PINS)
        pins["fedora_key"]["fingerprint"] = "0" * 40
        st, _ = self.run_v(META, pins)
        self.assertEqual(st["key.fingerprint"], "FAIL")

    def test_official_referrers_nonempty_fails(self):
        m = self.copy_meta()
        p = os.path.join(m, "referrers-amd.json")
        open(p, "w").write('{"schemaVersion":2,"manifests":[{"digest":"sha256:%s"}]}' % ("1" * 64))
        st, _ = self.run_v(m)
        self.assertEqual(st["std.referrers-amd.json"], "FAIL")


if __name__ == "__main__":
    unittest.main()
