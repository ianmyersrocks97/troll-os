"""The licence check of the build can fail, for every kind of piece. Runs anywhere: python3 -B -m unittest test_licences"""
import sys
import tempfile
import unittest
from pathlib import Path

import licences

HERE = Path(__file__).resolve().parent
ARCH = "" if sys.platform == "win32" else ":amd64"                         # Windows allows no colon in a name


class Licences(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        for p, text in licences.rows(True, True).items():
            self.put(p, text)
        self.put(licences.APACHE, "the text")
        self.packages = []
        self.package("restic", "/usr/bin/restic"); self.package("libc6", "/lib/x86_64-linux-gnu/libc.so.6")
        self.put("usr/bin/restic", b"\x7fELF"); self.put("usr/lib/x86_64-linux-gnu/libc.so.6", b"\x7fELF")
        self.put("usr/share/troll-os/ours.py", "print()")

    def put(self, path, text="x"):
        p = self.root / path; p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode())

    def package(self, name, *files):
        self.packages.append(f"Package: {name}\nStatus: install ok installed\nArchitecture: amd64\n")
        self.put("var/lib/dpkg/status", "\n".join(self.packages))
        self.put(f"var/lib/dpkg/info/{name}{ARCH}.list", "\n".join(("/.", *files)))
        self.put(f"usr/share/doc/{name}/copyright")

    def bad(self):
        return licences.missing(self.root, least=1)

    def test_whole_then_every_piece_without_its_notice(self):
        self.assertEqual(self.bad(), [])
        self.put("usr/share/doc/restic/copyright", ""); self.assertEqual(self.bad(), ["package restic"])
        self.put("usr/share/doc/restic/copyright")
        for piece, notices in licences.PIECES.items():
            one = piece + ("6.12/updates/nvidia/nvidia.ko" if piece == "usr/lib/modules/" else "thing" if piece.endswith("/") else "")
            self.put(one, b"\x7fELF")
            for n in notices:
                self.put(n)
            self.assertEqual(self.bad(), [], piece)
            for n in notices:
                (self.root / n).unlink()
                self.assertEqual([b for b in self.bad() if not b.startswith("package ")], [f"{piece}: no {n}"])
                self.put(n)
            (self.root / one).unlink()

    def test_python_packages(self):
        d = licences.VENDOR + "{}.dist-info/"
        self.put(d.format("good-1") + "METADATA", "Name: good\nVersion: 1\n"); self.put(d.format("good-1") + "licenses/LICENSE.txt")
        self.put(d.format("sqlite_vec-0.1.9") + "METADATA", "Name: sqlite-vec\nVersion: 0.1.9\n")
        self.put(licences.VENDOR + "good/fast.so", b"\x7fELF")
        self.assertEqual(self.bad(), [])
        self.put(d.format("sqlite_vec-0.1.9") + "METADATA", "Name: sqlite-vec\nVersion: 0.2.0\n")
        self.assertEqual(self.bad(), ["Python package sqlite-vec 0.2.0"], "a new version has to be looked at")
        self.put(d.format("sqlite_vec-0.1.9") + "METADATA", "Name: sqlite-vec\nVersion: 0.1.9\n")
        (self.root / d.format("good-1") / "licenses/LICENSE.txt").unlink()
        self.assertEqual(self.bad(), ["Python package good 1"])

    def test_the_older_python_folders(self):
        """The packages that came with the base system. Libraries hidden inside one of them are named apart."""
        site = licences.RUNTIME + "dbos/site/"
        self.put(site + "yaml/_yaml.so", b"\x7fELF"); self.put(site + "pyyaml-6.dist-info/METADATA", "Name: PyYAML\nVersion: 6\n")
        self.assertEqual(self.bad(), ["Python package PyYAML 6"])
        self.put(site + "pyyaml-6.dist-info/licenses/LICENSE")
        self.assertEqual(self.bad(), [])
        self.put(licences.RUNTIME + "new/tool.so", b"\x7fELF")
        self.assertEqual(self.bad(), ["a program or model that nobody named: " + licences.RUNTIME + "new/tool.so"])

    def test_a_piece_nobody_named(self):
        self.package("mesa", "/usr/lib/libGL.so.1"); self.put("var/lib/dpkg/diversions", "/usr/lib/libGL.so.1\n/usr/lib/mesa-diverted/libGL.so.1\nglx\n")
        self.put("usr/lib/mesa-diverted/libGL.so.1", b"\x7fELF")
        self.assertEqual(self.bad(), [], "moved by dpkg, and still a package's own")
        self.put("usr/libexec/hexgenie/new-tool", b"\x7fELF"); self.put("opt/x/model.onnx")
        self.assertEqual(sorted(self.bad()), ["a program or model that nobody named: opt/x/model.onnx", "a program or model that nobody named: usr/libexec/hexgenie/new-tool"])

    def test_the_owner_image_names_what_only_it_has(self):
        """Speech, Heart voice, chat and pictures came from another worker, and the check of the finished image did not know them."""
        for path in ("usr/share/hexgenie/models/faster-whisper-small.en/model.bin", "usr/share/hexgenie/models/kokoro-en/model.onnx", "usr/share/troll-os/private-chat/x.gguf",
                     "usr/lib/hexgenie/private-dictation/ctranslate2.libs/libctranslate2.so", "usr/libexec/hexgenie/sd/sd-cli"):
            self.put(path, b"GGUF" if path.endswith("gguf") else b"\x7fELF")
        self.assertEqual([b for b in self.bad() if "nobody named" in b], [])
        self.assertTrue(all("troll-sd" in b for b in self.bad()), self.bad())

    KINDS = {"gguf": b"GGUF\3\0\0\0", "whisper": b"lmgg\x20\0", "tflite": b"\x1c\0\0\0TFL3", "ct2": b"\6\0\0\0\x0c\0WhisperSpec\0\3", "onnx": b"\x08\x09\x12\x07pytorch\x1a",
             "safetensors": (40).to_bytes(8, "little") + b'{"__metadata__":{"format":"pt"}}' + b" " * 40, "torch": b"\x80\2\x8a\nl\xfc\x9cF\xf9 j\xa8P\x19."}

    def test_a_model_anywhere_under_any_name_needs_its_approval(self):
        """In a package, in a folder that is named above, outside /usr, hidden, and with an innocent name."""
        import hashlib, io, zipfile
        look = lambda allowed={}: [b.split(": ")[1] for b in licences.strangers(self.root, allowed)]
        self.assertEqual(look(), [])
        self.package("nice", "/usr/lib/nice/data.txt")
        places = ("usr/lib/nice/data.txt", licences.VENDOR + "good/readme", "usr/share/hexgenie/models/whisper-base.en/x", "var/lib/hexgenie/.cache/a", "home/sam/photo.jpg", "etc/x.conf", "boot/y", "z")
        for kind, raw in self.KINDS.items():
            for place in places:
                with self.subTest(kind, place=place):
                    self.put(place, raw); self.assertEqual(look(), [place])
                    self.assertEqual(look({place: hashlib.sha256(raw).hexdigest()}), [])
                    self.assertEqual(look({place: "0" * 64}), [place], "changed")
                    self.assertEqual(look({"usr/other": hashlib.sha256(raw).hexdigest()}), [place], "approved for another place")
                    (self.root / place).unlink()
            box = io.BytesIO()
            with zipfile.ZipFile(box, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("a.txt", "x"); z.writestr("inside", raw)
            self.put("usr/share/pack.zip", box.getvalue()); self.assertEqual(look(), ["usr/share/pack.zip"], kind)
            (self.root / "usr/share/pack.zip").unlink()
        self.put("usr/share/known.bin", "flat numbers"); self.assertEqual(look({"usr/share/known.bin": "0" * 64}), ["usr/share/known.bin"], "one without a sign of its own")
        for raw in (b"", b"GGU", b"\x7fELF", b"PK\3\4 broken", b'{"a": 1}', b"\x08\x01", bytes(64), (10**15).to_bytes(8, "little") + b'{"', b"\x89PNG\r\n\x1a\n"):
            self.put("usr/share/known.bin", raw); self.assertEqual(look(), [], raw)

    def test_the_program_looks_for_both(self):
        text = (HERE / "licences.py").read_text("utf-8")
        self.assertIn('missing() + strangers("/", json.loads(Path(__file__).with_name("models.json")', text)
        self.assertIn('(vol / "models.json").write_text', (HERE / "build.py").read_text("utf-8"))

    def test_a_list_that_was_not_read_is_no_pass(self):
        with self.assertRaises(SystemExit):
            licences.missing(self.root)                                   # two packages are not a system
        (self.root / f"var/lib/dpkg/info/restic{ARCH}.list").unlink()
        with self.assertRaises(SystemExit):
            self.bad()

    def test_the_build_asks(self):
        text = (HERE / "builder.sh").read_text("utf-8")
        self.assertRegex(text, r"\nchroot /t /usr/bin/python3 -IB /mnt/debs/licences\.py > /tmp/log\n")
        self.assertGreater(text.index("licences.py"), text.index("install_reranker.py"), "after everything is in")
        self.assertLess(text.index("licences.py"), text.index("umount /t/mnt/debs"))
        self.assertIn("/payload/nvidia/copyright", text)
        wanted = {n for v in licences.PIECES.values() for n in v}
        self.assertNotIn(licences.OWNERS, licences.rows(True))
        self.assertLessEqual({k for k in licences.rows(True, True) if k != licences.PYTHON}, wanted)
        self.assertIn("Kevin Ngo", licences.rows()[licences.PAGES].decode()); self.assertIn("2026 kossik", licences.rows()[licences.PAGES].decode())


if __name__ == "__main__":
    unittest.main()
