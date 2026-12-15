"""Run with python -IB. Only 'test' reads the two real artifacts."""
from contextlib import ExitStack, nullcontext
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import stat
import struct
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.append(str(Path(__file__).absolute().parent))
import check_model_profiles as check


def u(n):
    return struct.pack("<I", n)


def big(n):
    return struct.pack("<Q", n)


def string(raw):
    return big(len(raw)) + raw


def field(label, kind, value):
    return string(label) + u(kind) + value


def tensor(label=b"a", dims=(2, 4), kind=0, offset=0):
    return string(label) + u(len(dims)) + b"".join(map(big, dims)) + u(kind) + big(offset)


def toy(*, extra=(), arch=string(b"toy"), context=u(128), heads=4, entries=(tensor(),)):
    # Construct just a directory. Each default tensor would occupy one 32-byte block.
    fields = (field(b"general.architecture", 8, arch),
              field(b"toy.context_length", 4, context),
              field(b"toy.attention.head_count", 4, u(heads)),
              field(b"toy.attention.head_count_kv", 4, u(2)), *extra)
    data = b"GGUF" + u(3) + big(len(entries)) + big(len(fields))
    data += b"".join(fields + entries)
    return data + bytes(-len(data) % 32)


def parse(data, payload=32):
    return check.directory(data, len(data) + payload, time.monotonic() + 5)


def controls():
    with ExitStack() as stack:
        return check.controls(stack, time.monotonic() + 10)


class Real(unittest.TestCase):
    def test_both(self):
        start = time.perf_counter()
        try:
            result = check.inspect()
        except Exception:
            raise AssertionError("real profile check refused") from None
        print("seconds", round(time.perf_counter() - start, 3))
        print(json.dumps(result, sort_keys=True))
        n, i = (result["profiles"][k] for k in ("nanbeige", "incumbent"))
        self.assertEqual((n["bytes"], i["bytes"]), (2793675360, 12109565632))
        self.assertNotEqual(i["sha256"], n["sha256"])
        self.assertEqual((n["file_type"], i["file_type"]), (15, 38))
        self.assertEqual(n["tensor_types"], {"Q6_K": 52, "Q4_K": 88, "F32": 45,
                                              "Q8_0": 4, "Q5_K": 12})
        self.assertEqual(i["tensor_types"], {"MXFP4": 72, "Q8_0": 98, "F32": 289})
        self.assertEqual((n["declared_context"], i["declared_context"]), (524288, 131072))
        config = result["configured"]
        self.assertEqual(config["default_order"], ["hive-default", "local-second"])
        self.assertEqual(config["nanbeige"]["configured_context"], 4096)
        self.assertEqual(config["nanbeige"]["reasoning"], "off")
        self.assertIsNone(config["incumbent"]["thinking"])
        self.assertIsNone(config["incumbent"]["configured_context"])
        self.assertIsNone(result["s0_05_input_tokens"])
        self.assertIsNone(result["s0_05_output_tokens"])
        self.assertEqual(result["current"]["execution"], "NOT_RUN")
        self.assertTrue(all(v is None for k, v in result["current"].items() if k != "execution"))


class Contract(unittest.TestCase):
    def test_manifest_and_historical(self):
        records, history = controls()
        self.assertEqual((history["status"], history["new_execution"]), ("BLOCKED", "NOT_RUN"))
        inc, alt = "openai/openai/gpt-oss-20b", "openai/nanbeige4.3-3b"
        default, direct = "hive-default", "local-second"
        rows = history["observations"]
        self.assertEqual([(r["requested_route"], r["served_by"], r["accuracy"]) for r in rows],
                         [(default, {inc: 13, alt: 3}, 1), (direct, {alt: 16}, 11/16),
                          (default, {inc: 14}, 0), (direct, {alt: 14}, 0),
                          (default, {inc: 5, alt: 11}, 11/16), (direct, {alt: 16}, 11/16)])
        for r in rows:
            for k in ("per_sample_verdict", "ttft_seconds", "decode_tokens_per_second"):
                self.assertIsNone(r[k])
        observed = records["nanbeige"]
        prior = dict(filename=observed["filename"], revision=observed["revision"],
                     sha256=observed["sha256"], size_bytes=observed["bytes"],
                     status="ADMITTED", license="synthetic")
        pin = dict(prior, path=check.PATHS["nanbeige"])
        check.bind("nanbeige", pin, prior, observed)
        for bad in (dict(path=pin["path"].replace("/", "\\")), dict(path=pin["path"] + ":alias"),
                    dict(path=check.PATHS["incumbent"]), dict(status="UNKNOWN"), dict(size_bytes=True),
                    dict(size_bytes=float(pin["size_bytes"])), dict(revision="0"*40)):
            self.assertRaises(ValueError, check.bind, "nanbeige", pin | bad, prior, observed)
        self.assertRaises(ValueError, check.bind, "nanbeige", pin, prior, records["incumbent"])
        self.assertRaises(ValueError, check.profile, "incumbent", observed, parse(toy()))
        self.assertRaises(ValueError, check.profile, "nanbeige",
                          dict(observed, fields=4, tensors=1), parse(toy()))

    def test_directory(self):
        array = field(b"opaque", 9, u(8) + big(2) + string(b"skip") + string(b""))
        data = toy(extra=(array, field(b"general.file_type", 4, u(15)),
                          field(b"bool", 7, b"\1"), field(b"other", 9, u(5) + big(2) + big(0))),
                   entries=(tensor(b"x", (256,), 12, 32), tensor()))
        facts = parse(data, 32 + 160)
        self.assertEqual(facts["tensor_types"], {"F32": 1, "Q4_K": 1})
        self.assertEqual(facts["file_type"], 15)
        self.assertNotIn("skip", str(facts))
        self.assertIsNone(parse(toy())["file_type"])

    def test_structure(self):
        data = toy()
        for i in range(len(data)):
            self.assertRaises(ValueError, parse, data[:i])
        for malformed in (b"XXXX" + data[4:], data[:4] + u(2) + data[8:],
                          data[:8] + big(513) + data[16:], data[:16] + big(65) + data[24:],
                          toy(arch=string(b"")), toy(arch=string(b"bad\n")), toy(heads=3),
                          toy(context=u(0)), toy(context=u(2**31)), toy(entries=())):
            self.assertRaises(ValueError, parse, malformed)
        for extra in (field(b"general.architecture", 8, string(b"toy")),
                      field(b"general.file_type", 8, string(b"15")),
                      field(b"general.file_type", 4, u(13)), field(b"general.alignment", 4, u(0)),
                      field(b"other.context_length", 4, u(128)), field(b"bad", 7, b"\2"),
                      field(b"bad", 13, b""), field(b"bad", 8, big(2**64-1)),
                      field(b"bad", 9, u(9) + big(1)), field(b"bad", 9, u(8) + big(100)),
                      field(b"bad", 9, u(4) + big(2**63)), field(b"a"*129, 4, u(0))):
            self.assertRaises(ValueError, parse, toy(extra=(extra,)))

    def test_inventory(self):
        for args in (dict(label=b"x"*65), dict(dims=()), dict(dims=(1,)*5), dict(dims=(0,)),
                     dict(dims=(2**63,)*4), dict(kind=12), dict(kind=4),
                     dict(offset=1), dict(offset=32), dict(offset=2**63)):
            self.assertRaises(ValueError, parse, toy(entries=(tensor(**args),)))
        self.assertRaises(ValueError, parse, toy(entries=(tensor(), tensor(offset=32))), 64)
        self.assertRaises(ValueError, parse, toy(entries=(tensor(), tensor(b"b"))), 64)
        self.assertRaises(ValueError, parse, toy(), 31)
        self.assertRaises(ValueError, parse, toy(), 64)


class Security(unittest.TestCase):
    def test_tamper_before_parse(self):
        # Change one verified input in memory, retaining all other real bindings.
        digest = check.stream_digest
        for name, old, new in (
            (check.GATEWAY, b"hive-default", b"local-second"),
            (check.SWAP, b"reasoning off", b"reasoning on "),
            (check.PINS, b"ADMITTED", b"REJECTED"),
            (check.PREFLIGHT, b"NOT_RUN", b"SUCCESS"),
            (check.PUBLIC, b'"incumbent_thinking": null', b'"incumbent_thinking": true'),
            (check.PUBLIC, b'"correct": 16', b'"correct": 15'),
            (check.PUBLIC, b'"status": "BLOCKED"', b'"status": "SUCCESS"'),
        ):
            def edited(stream, size, expected, deadline):
                if Path(stream.name) == check.ROOT / name:
                    raw = stream.read(size)
                    self.assertIn(old, raw)
                    stream = BytesIO(raw.replace(old, new, 1))
                return digest(stream, size, expected, deadline)
            with patch.object(check, "stream_digest", edited):
                self.assertRaisesRegex(ValueError, "artifact binding", controls)

    def test_stream(self):
        def scan(data, size=3, deadline=None):
            return check.stream_digest(BytesIO(data), size, sha256(b"abc").hexdigest(),
                                       time.monotonic()+1 if deadline is None else deadline)
        self.assertEqual(scan(b"abc"), b"abc")
        for raw in (b"bac", b"abcx", b"ab", b""):
            self.assertRaises(ValueError, scan, raw)
        self.assertRaisesRegex(ValueError, "timeout", scan, b"abc", 3, 0)
        with patch.object(check, "CHUNK", 1), patch.object(Path, "lstat",
                side_effect=[FileNotFoundError()] * len(check.STOPS) + [object()]):
            self.assertRaisesRegex(ValueError, "stop", scan, b"abc")

    def test_links_and_lifetime(self):
        info = dict(st_ino=5, st_dev=2, st_size=12, st_mtime_ns=99,
                    st_mode=stat.S_IFREG, st_nlink=1, st_file_attributes=0)
        path = check.PINS
        with patch.object(Path, "open") as opened:
            for key in ("other", "PINS.YAML", "pins.yaml:alias", "local-second"):
                self.assertRaises(ValueError, check.window(key).__enter__)
                self.assertRaises(ValueError, check.window(key, 12).__enter__)
            for attr in (dict(st_mode=stat.S_IFREG),
                         dict(st_mode=stat.S_IFDIR, st_file_attributes=1024)):
                with patch.object(Path, "lstat", return_value=SimpleNamespace(**(info | attr))):
                    self.assertRaises(ValueError, check.window(path).__enter__)
            opened.assert_not_called()
            for delta in (dict(st_ino=6), dict(st_dev=1), dict(st_size=13), dict(st_mtime_ns=98),
                          dict(st_mode=stat.S_IFDIR), dict(st_nlink=2), dict(st_file_attributes=1024)):
                before, after = SimpleNamespace(**info), SimpleNamespace(**(info | delta))
                value = ([], check.regular(before))
                with patch.object(check, "snapshot", return_value=value), \
                        patch.object(check.os, "fstat", side_effect=[before, after]):
                    with self.assertRaises(ValueError), check.window(path):
                        pass
            with patch.object(check, "snapshot", side_effect=[value, value, ([(1, 2)], value[1])]), \
                    patch.object(check.os, "fstat", return_value=before):
                with self.assertRaises(ValueError), check.window(path):
                    pass

    def test_missing_or_identical_alternate(self):
        locked = controls()
        fake = nullcontext((None, ((1, 1), 123, 456)))
        for responses, error in (([FileNotFoundError()], FileNotFoundError), ([fake, fake], ValueError)):
            with patch.object(check, "controls", return_value=locked), \
                    patch.object(check, "window", side_effect=responses), \
                    patch.object(check, "stream_digest") as read:
                self.assertRaises(error, check.inspect)
                read.assert_not_called()


if __name__ == "__main__":
    groups = {"test": Real, "contract": Contract, "security": Security}
    if len(sys.argv) != 2 or sys.argv[1] not in groups:
        raise SystemExit("choose test, contract or security")
    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2)
    unittest.main(argv=[sys.argv[0], groups[sys.argv[1]].__name__], testRunner=runner)
