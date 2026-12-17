"""Run: D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe -IB ops/independent_evaluation/test_handoff.py

Real inputs: only the PUBLIC kit zip (receipts/W25-custodian-s14.zip, read and extracted to a temp dir, never
executed) and the public helper sources. Everything else is fake and transient (made-up results and hashes).
No cases, ratings, network, git, service or custodian run."""
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import handoff as ho
import preflight as pf
import w25_result_check as wc

KIT_PATH = ROOT / "receipts" / ho.KIT
sha = lambda b: hashlib.sha256(b).hexdigest()


def build_bytes():
    return ho.make_zip(ho.read_sources(KIT_PATH))


def extract(data, dest):
    zipfile.ZipFile(io.BytesIO(data)).extractall(dest)
    return Path(dest) / ho.TOP


def run_checker(folder):
    p = subprocess.run([sys.executable, "-IB", str(Path(folder) / ho.CHECKER)], capture_output=True, text=True,
                       timeout=60, cwd=str(Path(folder).parent))
    return p.returncode, p.stdout


def rezip(members, **kw):
    """Hand-made archive (for tamper tests). members: [(name, bytes)]."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", kw.get("ctype", zipfile.ZIP_STORED)) as z:
        for n, d in members:
            zi = zipfile.ZipInfo(n, (1980, 1, 1, 0, 0, 0))
            zi.compress_type, zi.create_system, zi.external_attr = kw.get("ctype", zipfile.ZIP_STORED), 3, 0o100644 << 16
            z.writestr(zi, d)
    return buf.getvalue()


def members_of(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    return [(i.filename, z.read(i)) for i in z.infolist()]


class PublicKit(unittest.TestCase):
    def test_real_kit_integrity(self):
        data = KIT_PATH.read_bytes()
        self.assertEqual((len(data), sha(data)), (ho.KIT_SIZE, ho.KIT_SHA))
        self.assertEqual(ho.kit_problems(data), [])
        self.assertEqual(len(zipfile.ZipFile(KIT_PATH).infolist()), ho.KIT_ENTRIES)

    def test_kit_tampering_is_caught(self):
        data = KIT_PATH.read_bytes()
        self.assertIn("kit_sha256", ho.kit_problems(data[:-1] + b"\x01"))
        self.assertTrue(ho.kit_problems(data[:1000]))
        self.assertTrue(ho.kit_problems(b"not a zip"))
        members = members_of(data)
        other = [(n, d + b"x" if n.endswith("custodian.py") else d) for n, d in members]
        self.assertTrue(any(p.startswith("kit_sum:") for p in ho.kit_problems(rezip(other))))
        self.assertIn("kit_entries", ho.kit_problems(rezip(members + [("extra.txt", b"x")])))

    def test_helper_pins_match_real_kit_and_doc(self):
        """Public pins in the result checker agree with the kit's own custodian.py and IAN-EVALUATION.md."""
        z = zipfile.ZipFile(KIT_PATH)
        cust = z.read("ledger/overseer/packets/HX-MASTER/a1/custodian.py")
        text = cust.decode()
        self.assertEqual(re.search(r"^IMPL='([0-9a-f]{64})'", text, re.M).group(1), wc.PINS["implementation"])
        self.assertEqual(re.search(r"^POLICY='([0-9a-f]{64})'", text, re.M).group(1), wc.PINS["policy"])
        self.assertEqual(sha(z.read("scaffold/durable/extraction_shadow.py")), wc.PINS["implementation"])
        self.assertEqual(sha(z.read("ledger/overseer/packets/W28/a1/evaluation-freeze.json")), wc.PINS["policy"])
        self.assertEqual(sha(cust), wc.PINS["runner"])
        self.assertEqual(sha(b"correction"), wc.PINS["rule"])
        doc = (ROOT / "docs" / "genesis-1217" / "IAN-EVALUATION.md").read_text(encoding="utf-8")
        for v in list(wc.PINS.values()) + [ho.KIT_SHA]:
            self.assertIn(v, doc)
        self.assertIn("115,935", doc)
        self.assertEqual(ho.KIT_SIZE, 115935)

    def test_preflight_helper_accepts_real_kit_zip_and_extraction(self):
        self.assertEqual(pf.verdict(pf.check_zip(KIT_PATH)), 0)  # preflight's own code, real pins
        with tempfile.TemporaryDirectory() as t:
            kit = Path(os.path.realpath(t)) / "s14-kit"
            zipfile.ZipFile(KIT_PATH).extractall(kit)  # read-only use of the public zip; nothing is run
            old = pf.KIT_ROOT
            try:
                pf.KIT_ROOT = str(kit.parent) + os.sep
                rows = {r["check"]: r["status"] for r in pf.check_kit(kit)}
            finally:
                pf.KIT_ROOT = old
            self.assertEqual(rows["sha256sums_lines"], "PASS")
            self.assertEqual(rows["sha256sums_match"], "PASS")
            self.assertEqual(rows["kit_location"], "PASS")


class Build(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = build_bytes()

    def test_allowlist_is_exact_and_nothing_else(self):
        names = [i.filename for i in zipfile.ZipFile(io.BytesIO(self.data)).infolist()]
        self.assertEqual(names, [ho.TOP + "/" + n for n in ho.ALLOW])
        self.assertEqual(len(names), 6)
        self.assertEqual(ho.ALLOW, ["START-HERE.md", "W25-custodian-s14.zip", "preflight.py",
                                    "w25_result_check.py", "check_extraction.py", "SHA256SUMS"])
        blob = b"".join(d for _, d in members_of(self.data) if not _.endswith(ho.KIT))
        for banned in (b"ratings_rehearsal", b"rating-rehearsal-draft", b"test_independent", b"test_handoff"):
            self.assertNotIn(banned, blob)

    def test_members_use_fixed_metadata(self):
        for i in zipfile.ZipFile(io.BytesIO(self.data)).infolist():
            self.assertEqual((i.compress_type, i.date_time, i.create_system, i.external_attr, i.extra, i.comment),
                             (zipfile.ZIP_STORED, (1980, 1, 1, 0, 0, 0), 3, 0o100644 << 16, b"", b""))

    def test_kit_is_inside_byte_identical(self):
        inner = dict(members_of(self.data))[ho.TOP + "/" + ho.KIT]
        self.assertEqual(inner, KIT_PATH.read_bytes())
        self.assertEqual(sha(inner), ho.KIT_SHA)

    def test_deterministic_and_pinned(self):
        self.assertEqual(sha(build_bytes()), sha(self.data))
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            pa, da, _ = ho.build(a, KIT_PATH)
            os.chdir(b)  # a different working directory must not change a byte
            try:
                pb, db, _ = ho.build(Path(b) / "o", KIT_PATH)
            finally:
                os.chdir(str(HERE))
            self.assertEqual(da, db)
            self.assertEqual(pa.read_bytes(), self.data)
            self.assertEqual((Path(a) / (ho.OUT_NAME + ".sha256")).read_text(), "%s  %s\n" % (da, ho.OUT_NAME))
            with self.assertRaises(FileExistsError):  # create-only
                ho.build(a, KIT_PATH)
        self.assertIsNotNone(ho.EXPECTED_ZIP_SHA256, "pin the first verified build")
        self.assertEqual(sha(self.data), ho.EXPECTED_ZIP_SHA256)

    def test_verify_accepts_build_and_rejects_tampering(self):
        self.assertEqual(ho.verify_zip(self.data), [])
        m = members_of(self.data)
        idx = {n: k for k, (n, _) in enumerate(m)}

        def swap(name, fn):
            mm = list(m)
            mm[idx[ho.TOP + "/" + name]] = (ho.TOP + "/" + name, fn(mm[idx[ho.TOP + "/" + name]][1]))
            return rezip(mm)
        self.assertIn("pin:preflight.py", ho.verify_zip(swap("preflight.py", lambda b: b + b"#")))
        self.assertIn("pin:w25_result_check.py", ho.verify_zip(swap("w25_result_check.py", lambda b: b[:-1])))
        self.assertIn("guide", ho.verify_zip(swap("START-HERE.md", lambda b: b + b"x")))
        self.assertIn("checker", ho.verify_zip(swap("check_extraction.py", lambda b: b + b"\n")))
        self.assertIn("sums", ho.verify_zip(swap("SHA256SUMS", lambda b: b.replace(b"0", b"1", 1))))
        self.assertTrue(ho.verify_zip(swap(ho.KIT, lambda b: b[:-1])))
        self.assertEqual(ho.verify_zip(rezip(m + [(ho.TOP + "/extra.txt", b"x")])), ["member_list"])
        self.assertEqual(ho.verify_zip(rezip(list(reversed(m)))), ["member_list"])
        self.assertEqual(ho.verify_zip(rezip(m[:-1])), ["member_list"])
        self.assertTrue(any(p.startswith("member_fields") for p in ho.verify_zip(rezip(m, ctype=zipfile.ZIP_DEFLATED))))
        self.assertEqual(ho.verify_zip(b"junk"), ["not_zip"])
        self.assertEqual(ho.verify_zip(b"\x00" * (ho.MAX_ZIP + 1)), ["zip_too_big"])

    def test_build_refuses_changed_helper(self):
        with tempfile.TemporaryDirectory() as t:
            for n in ho.HELPERS:
                (Path(t) / n).write_bytes((HERE / n).read_bytes() + b"\n#changed")
            with self.assertRaises(SystemExit):
                ho.read_sources(KIT_PATH, pkg=t)

    def test_build_refuses_bad_kit(self):
        with tempfile.TemporaryDirectory() as t:
            bad = Path(t) / "k.zip"
            bad.write_bytes(KIT_PATH.read_bytes()[:-5])
            with self.assertRaises(SystemExit):
                ho.read_sources(bad)


class Extraction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = build_bytes()

    def fresh(self, t):
        return extract(self.data, t)

    def test_clean_extraction_passes(self):
        with tempfile.TemporaryDirectory() as t:
            folder = self.fresh(t)
            code, out = run_checker(folder)
            self.assertEqual(code, 0, out)
            self.assertIn("RESULT: PASS", out)
            self.assertIn("admission: false", out)
            self.assertEqual(run_checker(folder)[0], 0)  # repeatable, read-only
            self.assertEqual(sorted(p.name for p in folder.iterdir()), sorted(ho.ALLOW))
            # checker accepts an explicit folder argument too
            p = subprocess.run([sys.executable, "-IB", str(folder / ho.CHECKER), str(folder)], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0)

    def test_sha256sums_file_matches_coreutils_format(self):
        with tempfile.TemporaryDirectory() as t:
            folder = self.fresh(t)
            lines = (folder / "SHA256SUMS").read_text().splitlines()
            self.assertEqual(len(lines), 5)
            for ln in lines:
                h, n = ln.split("  ", 1)
                self.assertEqual(sha((folder / n).read_bytes()), h)

    def test_every_damage_fails(self):
        def tamper_helper(f): (f / "preflight.py").write_bytes((f / "preflight.py").read_bytes() + b" ")
        def tamper_kit(f): (f / ho.KIT).write_bytes(KIT_PATH.read_bytes()[:-1] + b"\x01")
        def tamper_guide(f): (f / ho.GUIDE_NAME).write_text("changed")
        def missing(f): (f / "w25_result_check.py").unlink()
        def extra(f): (f / "notes.txt").write_text("x")
        def subdir(f): (f / "ratings").mkdir()
        def no_sums(f): (f / "SHA256SUMS").unlink()
        def junk_sums(f): (f / "SHA256SUMS").write_bytes(b"\xff\xfe")
        def short_sums(f): (f / "SHA256SUMS").write_text((f / "SHA256SUMS").read_text().splitlines()[0] + "\n")
        def swapped_kit(f):  # a valid zip, but not the pinned kit
            (f / ho.KIT).write_bytes(rezip([("SHA256SUMS", b"")]))
        for fn in (tamper_helper, tamper_kit, tamper_guide, missing, extra, subdir, no_sums, junk_sums, short_sums, swapped_kit):
            with tempfile.TemporaryDirectory() as t:
                folder = self.fresh(t)
                fn(folder)
                code, out = run_checker(folder)
                self.assertEqual(code, 1, (fn.__name__, out))
                self.assertIn("RESULT: FAIL", out)

    def test_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            folder = self.fresh(t)
            target = folder.parent / "elsewhere.py"
            target.write_bytes((folder / "preflight.py").read_bytes())
            (folder / "preflight.py").unlink()
            try:
                os.symlink(target, folder / "preflight.py")
            except (OSError, NotImplementedError):
                self.skipTest("symlinks not permitted on this host")
            self.assertEqual(run_checker(folder)[0], 1)


class Helpers(unittest.TestCase):
    """The shipped result checker works on fake lines using the REAL public pins (no real result exists here)."""

    def fake(self, n=20, corpus="fake-corpus"):
        o = {"schema": wc.SCHEMA, "rehearsal": False, "admission": False, "case_count": n,
             "metrics": {"baseline": {"calls": n, "exact": n - 3, "wrong": 3, "unavailable": 0},
                         "selected": {"calls": n, "exact": n, "wrong": 0, "unavailable": 0},
                         "wins": 3, "regressions": 0, "tied": n - 3, "unknown": 0, "exact_delta": 3},
             "hashes": {"corpus": sha(corpus.encode()), **wc.PINS}}
        o["result_sha256"] = sha(wc.encode(o))
        return o

    def test_shipped_result_checker_runs_from_extraction(self):
        with tempfile.TemporaryDirectory() as t:
            folder = extract(build_bytes(), t)
            o = self.fake()
            good = Path(t) / "r.json"
            good.write_text(json.dumps(o))
            run = lambda *a: subprocess.run([sys.executable, "-I", str(folder / "w25_result_check.py"), *a],
                                            capture_output=True, text=True, timeout=60)
            r = run(str(good), "--corpus-sha", o["hashes"]["corpus"])
            self.assertEqual(r.returncode, 0, r.stdout)
            v = json.loads(r.stdout)
            self.assertEqual((v["valid"], v["digest_ok"], v["admission"]), (True, True, False))
            self.assertEqual(run(str(good), "--corpus-sha", "0" * 64).returncode, 2)  # wrong CORPUS_SHA
            o["admission"] = True
            good.write_text(json.dumps(o))
            self.assertEqual(run(str(good), "--corpus-sha", o["hashes"]["corpus"]).returncode, 2)

    def test_shipped_preflight_runs_and_reports_honestly(self):
        """On this (non-target) host the shipped preflight must NOT pass; the kit zip rows must."""
        with tempfile.TemporaryDirectory() as t:
            folder = extract(build_bytes(), t)
            r = subprocess.run([sys.executable, "-I", str(folder / "preflight.py"), "--zip", str(folder / ho.KIT), "--json"],
                               capture_output=True, text=True, timeout=60)
            out = json.loads(r.stdout)
            rows = {c["check"]: c["status"] for c in out["checks"]}
            self.assertEqual([rows["zip_bytes"], rows["zip_sha256"], rows["zip_entries"]], ["PASS"] * 3)
            if sys.platform != "linux":
                self.assertEqual((r.returncode, out["verdict"]), (1, "FAIL"))

    def test_no_ratings_calculator_shipped_as_return(self):
        self.assertNotIn("ratings_rehearsal.py", ho.ALLOW)
        self.assertNotIn("ratings_rehearsal", (HERE / "handoff.py").read_text(encoding="utf-8"))


class Guide(unittest.TestCase):
    def test_guide_text(self):
        g = ho.GUIDE
        g.encode("ascii")
        self.assertIn("admission", g)
        self.assertIn("`admission: false`", g)
        self.assertNotIn(ho.EXPECTED_ZIP_SHA256 or "x" * 64, g)  # a ZIP cannot name its own hash
        self.assertNotIn("\r", g)
        known = set(ho.ALLOW) | {"custodian.py"}
        self.assertLessEqual(set(re.findall(r"[\w-]+\.py", g)), known)
        for cmd in ("check_extraction.py", "preflight.py --zip", "--probe-landlock-abi", "--rehearse", "--sealed",
                    "w25_result_check.py", "sha256sum -c SHA256SUMS"):
            self.assertIn(cmd, g)
        self.assertEqual(zipfile.ZipFile(io.BytesIO(build_bytes())).read(ho.TOP + "/" + ho.GUIDE_NAME).decode(), g)

    def test_handoff_md_embeds_guide_verbatim(self):
        md = (HERE / "HANDOFF.md").read_text(encoding="utf-8")
        self.assertIn(ho.GUIDE, md)

    def test_guide_commands_match_helper_cli(self):
        src = (HERE / "preflight.py").read_text() + (HERE / "w25_result_check.py").read_text()
        for flag in ("--zip", "--kit", "--probe-landlock-abi", "--corpus-sha", "--rehearsal"):
            self.assertIn('"%s"' % flag, src)


class Constraints(unittest.TestCase):
    banned = ["socket", "urllib", "http.client", "requests", "ftplib", "smtplib", "subprocess", "shutil", "os.remove",
              "os.unlink", "unlink(", "rmtree", "os.system", "shell=True", "write_text", "write_bytes", "git ", "pip ",
              "chmod", "os.rename", "os.environ", "eval(", "exec("]

    def test_builder_source(self):
        src = (HERE / "handoff.py").read_text(encoding="utf-8")
        for b in self.banned:
            self.assertNotIn(b, src, b)
        self.assertEqual((src.count('"xb"'), src.count('"x"')), (1, 1))  # the only writes: create-only
        self.assertIsNone(re.search(r"open\(.*\"(w|wb|a|ab|r\+|w\+)\"", src))
        for b in ("importlib", "runpy", "compile(", "__import__"):  # never loads or runs kit code
            self.assertNotIn(b, src, b)

    def test_shipped_checker_is_read_only(self):
        src = ho.checker_source().decode()
        for b in self.banned + ["mkdir", "makedirs"]:
            self.assertNotIn(b, src, b)
        self.assertEqual(re.findall(r"open\([^)]*\)", src), ['open(p, "rb")'])


if __name__ == "__main__":
    unittest.main(verbosity=2)
