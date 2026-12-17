"""Offline tests only. Never load guest code, import a distribution, or modify any file."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inputs as inp
import media
import readback as rb
import trace13
import scope


class FormatTests(unittest.TestCase):
    def setUp(self):
        self.plan = media.Plan()
        self.plan.add("proof/two", b"")
        self.plan.add("image/usr/lib/example/file", b"data")
        f = BytesIO()
        self.expected = media.transfer(f, self.plan, True)
        self.raw = f.getvalue()

    def test_canonical_round_trip(self):
        self.assertEqual(media.transfer(BytesIO(self.raw), self.plan, False), self.expected)
        self.assertEqual(rb.scan(BytesIO(self.raw), self.expected)[0], self.plan.inventory())
        reverse = media.Plan()
        reverse.add("image/usr/lib/example/file", b"data")
        reverse.add("proof/two", b"")
        out = BytesIO()
        self.assertEqual(media.transfer(out, reverse, True), self.expected)
        self.assertEqual(out.getvalue(), self.raw)

    def test_no_output_on_stop(self):
        out = BytesIO()
        with patch.object(inp.os.path, "lexists", return_value=True):
            with self.assertRaisesRegex(ValueError, "STOP"):
                media.transfer(out, self.plan, True)
        self.assertFalse(out.getvalue())

    def test_paths(self):
        for name in ("image/usr/../lib", "image/usr//lib", "proof/.bad", "proof/foo.",
                     "proof/a\\b", "image/usr", "etc/passwd", "/proof/test", "wheels/all/x",
                     "proof/c:drive", "image/usr/a\x00", "image/usr/\N{SNOWMAN}", "proof/" + "A" * 230):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.plan.add(name, b"test")

    def test_collisions(self):
        for path in ("proof/two", "proof/Two", "proof/two/nested", "image/usr/LIB"):
            with self.assertRaisesRegex(ValueError, "duplicate|collision"):
                self.plan.add(path, b"test")

    def test_bounds(self):
        for size in (-1, 1 << 24, True):
            with self.assertRaises(ValueError):
                media.block("proof/a", size)
        self.plan.bytes = media.MAX
        with self.assertRaisesRegex(ValueError, "total"):
            self.plan.add("proof/new", b"1")

    def test_changed_source(self):
        self.plan.add("proof/change", b"aa", lambda: b"ab")
        with self.assertRaisesRegex(ValueError, "changed"):
            media.transfer(BytesIO(), self.plan, True)

    def test_short_write(self):
        class Short(BytesIO):
            def write(self, body):
                return len(body) - 1
        with self.assertRaisesRegex(ValueError, "short write"):
            media.transfer(Short(), self.plan, True)

    def test_changed_header_body_padding_or_end(self):
        for at in (0, 120, 512, 517, 1024, 1536, len(self.raw) - 1):
            data = bytearray(self.raw)
            data[at] ^= 1
            with self.assertRaisesRegex(ValueError, "noncanonical"):
                media.transfer(BytesIO(data), self.plan, False)
            with patch.object(tarfile, "open", side_effect=AssertionError("should reject before parse")):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    rb.scan(BytesIO(data), self.expected)

    def test_truncated_or_appended(self):
        for data in (self.raw[:-1], self.raw + b"\0", self.raw + self.raw):
            with self.assertRaises(ValueError):
                media.transfer(BytesIO(data), self.plan, False)
            with self.assertRaisesRegex(ValueError, "medium size"):
                rb.scan(BytesIO(data), self.expected)

    def test_invalid_type_or_ownership_with_recomputed_digest(self):
        for name, value in (("type", tarfile.SYMTYPE), ("mode", 0o555), ("uid", 1), ("mtime", 123)):
            info = tarfile.TarInfo.frombuf(self.raw[:512], "ascii", "strict")
            setattr(info, name, value)
            data = info.tobuf(tarfile.USTAR_FORMAT) + self.raw[512:]
            with self.assertRaisesRegex(ValueError, "member header"):
                rb.scan(BytesIO(data), dict(self.expected, media_sha256=inp.sha(data)))

    def test_unauthorized_media_path(self):
        with self.assertRaisesRegex(ValueError, "media path"):
            media.process(inp.WORK / "other.tar", True)
        with self.assertRaisesRegex(ValueError, "expected a"):
            rb.check("../a")
        with patch.object(inp, "read", return_value=b"{}"):
            with self.assertRaisesRegex(ValueError, "untrusted"):
                rb.lock()

    def test_reference_primitives(self):
        with self.assertRaises(ValueError):
            inp.verify_bytes(bytes(inp.BYTES))
        with self.assertRaisesRegex(ValueError, "oversized"):
            inp.read(inp.HERE / "media.lock.json", 10)
        with self.assertRaisesRegex(ValueError, "digest"):
            inp.read(inp.HERE / "media.lock.json", 8192, "a" * 64)
        with self.assertRaisesRegex(ValueError, "inventory"):
            trace13.hive_trace({"bad.py": b"1"})

    def test_static_graph(self):
        tree = trace13.ast.parse("from . import part\nimport yaml\nif False:\n import skipped\n")
        row = trace13.graph_row(tree, "example.init", False)
        self.assertEqual(row, {"example", "example.part", "yaml"})
        graph = {"example.init": row, "example": set(), "example.part": {"json", "example.init"}}
        self.assertEqual(trace13.reachable(graph, ["example.init"]),
                         (["example", "example.init", "example.part"], ["yaml"]))
        with self.assertRaisesRegex(ValueError, "missing entry"):
            trace13.reachable(graph, ["absent"])


@unittest.skipUnless(inp.CACHED.is_file() and (inp.CMP / "pyproject.toml").is_file(), "source inputs absent")
class LocalStaticTests(unittest.TestCase):
    def test_relative_and_dynamic_scope(self):
        evidence = json.loads(inp.read(inp.HERE / "scope.json", 32768))
        actual = scope.examine(inp.payload())
        self.assertEqual(actual, evidence)
        self.assertEqual(len(actual["outside_worker_missing_at_import"]), 2)
        self.assertEqual(len(actual["static_missing_in_functions"]), 24)
        self.assertEqual(len(actual["dynamic_loading_callers"]), 7)

    def test_source_closure(self):
        files = inp.payload()
        self.assertEqual((len(files), sum(map(len, files.values()))), (89, 1745341))
        closure = trace13.hive_trace(files)
        self.assertEqual(len(closure["worker_modules"]), 61)
        self.assertEqual(closure["worker_external"], ["yaml"])
        self.assertEqual(closure["desktop_external"], ["gi"])
        self.assertFalse(closure["linux_executes_dbos"])
        self.assertEqual(closure["missing_from_payload"], ["scaffold.runner.resource_window"])
        files.pop(inp.APP + inp.PAYLOAD_PATH)
        with self.assertRaisesRegex(ValueError, "inventory"):
            trace13.hive_trace(files)

    @unittest.skipUnless((inp.WORK / inp.WHEEL).is_file(), "6.0.3 wheel absent")
    def test_exact_supplement(self):
        inp.reference()
        data = inp.read(inp.WORK / inp.WHEEL, inp.BYTES, inp.WHEEL_SHA)
        inp.verify_bytes(data)
        with self.assertRaises(ValueError):
            inp.verify_bytes(data[:-1] + bytes([data[-1] ^ 1]))


@unittest.skipUnless(media.TARGETS["a"].is_file(), "sealed runtime media absent")
class DetachedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.expected = rb.lock()
        with media.TARGETS["a"].open("rb") as raw:
            cls.roster, cls.blobs = rb.scan(raw, cls.expected)

    def test_exact_projection(self):
        result = rb.validate(self.roster, self.blobs, self.expected)
        self.assertEqual(result["detached"], "PASS")
        self.assertEqual((result["hive_site"], result["dbos_site"], result["entries"]), (24, 643, 773))
        for phase in ("imports", "installation", "workflow"):
            self.assertEqual(result[phase], "NOT_RUN")

    @unittest.skipUnless(media.TARGETS["b"].is_file(), "second build absent")
    def test_second_build(self):
        self.assertEqual(rb.check("b"), dict(self.expected, detached="PASS"))

    def test_create_only(self):
        with self.assertRaisesRegex(ValueError, "create-only"):
            media.process(media.TARGETS["a"], True)

    def test_changed_anchor(self):
        for name in (rb.REPORT, rb.PROBE, rb.INVENTORY, "proof/dbos-cp313.lock", "proof/supplement.lock.json"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                rb.validate(self.roster, {**self.blobs, name: self.blobs[name] + b" "}, self.expected)

    def test_no_missing_or_extra_image_bytes(self):
        item = next(k for k in self.roster if k.endswith("/site/yaml/__init__.py"))
        corrupt = self.roster.copy()
        del corrupt[item]
        with self.assertRaisesRegex(ValueError, "contents"):
            rb.validate(corrupt, self.blobs, self.expected)
        corrupt["image/usr/lib/hexgenie/extra.py"] = self.roster[item]
        with self.assertRaisesRegex(ValueError, "contents"):
            rb.validate(corrupt, self.blobs, self.expected)

    def test_no_version_substitution(self):
        for phase, key, bad in (("dbos", "pyyaml", "6.0.3"), ("hive", "PyYAML", "6.0.4")):
            profiles = json.loads(self.blobs[rb.INVENTORY])["profiles"]
            profiles[phase]["versions"][key] = bad
            with self.assertRaisesRegex(ValueError, "phase versions"):
                rb.dependencies(self.blobs, profiles)

    def test_missing_damaged_swapped_wheels(self):
        hive = "wheels/hive/" + inp.WHEEL
        dbos = next(k for k in self.blobs if k.startswith("wheels/dbos/pyyaml-"))
        for name, other in ((hive, dbos), (dbos, hive)):
            for substitute in (None, b"wrong", self.blobs[other]):
                blobs = self.blobs.copy()
                if substitute is None:
                    del blobs[name]
                else:
                    blobs[name] = substitute
                with self.assertRaises(ValueError):
                    rb.validate(self.roster, blobs, self.expected)


if __name__ == "__main__":
    inp.guard()
    unittest.main()
