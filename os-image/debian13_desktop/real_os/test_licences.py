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
        for p, text in licences.rows(True).items():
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
        self.assertLessEqual({k for k in licences.rows(True) if k != licences.PYTHON}, wanted)
        self.assertIn("Kevin Ngo", licences.rows()[licences.PAGES].decode()); self.assertIn("2026 kossik", licences.rows()[licences.PAGES].decode())


if __name__ == "__main__":
    unittest.main()
