"""python -IB scaffold/runner/test_media_primitives.py test|contract|security"""
import csv
import hashlib
import io
import json
import math
import os
import re
import secrets
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import wave
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W08-MEDIA/a1"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
CATALOG = BASE / "catalog/HIVE_catalog_620_flagged_v2.csv"
CONVERT, TRIM, NORMALIZE = "audio_convert", "audio_trim", "audio_normalize"
IDS = {CONVERT: "HIVE-323", TRIM: "HIVE-324", NORMALIZE: "HIVE-324"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pins():
    assert Path(__file__).resolve() == BASE / "scaffold/runner/test_media_primitives.py"
    assert PACKET.resolve() == PACKET and not any((p / "STOP").exists() for p in (BASE, LEDGER, PACKET))
    raw = (LEDGER / "packets/W05/a1/s9-dbos-preflight.json").read_bytes()
    assert sha(raw) == "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"
    proof = json.loads(raw)
    assert PYTHON == PYTHON.resolve() == Path(proof["python"])
    assert proof["interpreter_sha256"] == "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082"
    assert sha(PYTHON.read_bytes()) == proof["interpreter_sha256"]
    assert sha((BASE / "requirements.lock").read_bytes()) == proof["lock_sha256"]
    assert all(sha((PYTHON.parents[1] / "Lib/site-packages" / name / "RECORD").read_bytes()) == item["record_hash"]
               for name, item in proof["records"].items())
    assert sha((BASE / "evals/hive_sql/data/shop.sqlite").read_bytes()) == "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392"
    assert sha(CATALOG.read_bytes()) == "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae"
    for name, digest in (
        ("stage_receipt.py", "4299d4f944b40d5b6512640a96e98bd8b0d83eff2c0f8a5dfdd1736b8f291037"),
        ("file_primitives.py", "ee9b79105e7daa3847e41b335aa213274d4a7099aae9ffd239cd72e9cc4df2c1"),
    ):
        data = (BASE / "scaffold/runner" / name).read_bytes()
        assert sha(data.replace(b"\r\n", b"\n") if name == "file_primitives.py" else data) == digest


def launch(group):
    """Use W04's preflight, isolated environment and test timeout."""
    assert Path.cwd().resolve() == BASE and sys.version_info[:2] == (3, 11)
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="media-") as tmp:
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "SYSTEMROOT", "WINDIR", "COMSPEC", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE",
            "NUMBER_OF_PROCESSORS", "PATHEXT", "OS"}}
        env.update(dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                                  "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "HIVE_STATE_DIR"), tmp))
        env.update(PATH=str(PYTHON.parent) + ";" + os.path.join(os.environ["SystemRoot"], "System32"),
                   DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true", PYTHONDONTWRITEBYTECODE="1")
        assert Path(tmp).resolve() == Path(tmp)
        result = subprocess.run([str(PYTHON), "-IB", __file__, group, "--child"], env=env,
                                cwd=tmp, timeout=80, capture_output=True)
        names = unittest.defaultTestLoader.getTestCaseNames(GROUPS[group])
        outcomes = []
        for line in result.stdout.decode("ascii", errors="replace").splitlines():
            if re.fullmatch(r"(?:PASS|FAIL) test_[a-z_]+(?: at [0-9]+)?", line):
                outcomes.append(line)
            else:
                assert re.fullmatch(r"(?:vector|tone) (?:input|output) [a-f0-9]{64} \d+ \d+ \d+ \d+\.\d{4}", line)
            print(line)
        assert result.returncode == 0 and not result.stderr and outcomes == ["PASS " + name for name in names]
    assert not Path(tmp).exists()


def wav(samples, width=2, rate=8000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((1, width, rate, 0, "NONE", "not compressed"))
        out.writeframes(b"".join(s.to_bytes(width, "little", signed=width == 2) for s in samples))
    raw = buf.getvalue()
    if len(raw) % 2:  # Python wave omits the final RIFF pad.
        raw = raw[:4] + (len(raw) - 7).to_bytes(4, "little") + raw[8:] + b"\0"
    return raw


def decode(raw, width, rate, count):
    with wave.open(io.BytesIO(raw), "rb") as reader:
        assert reader.getparams()[:5] == (1, width, rate, count, "NONE")
        pcm = reader.readframes(count + 1)
        assert len(pcm) == width * count and not reader.readframes(1)
    return tuple(int.from_bytes(pcm[i:i+width], "little", signed=width == 2) for i in range(0, len(pcm), width))


def child(prefix="media"):
    directory = Path.cwd() / (prefix + "-" + secrets.token_hex(8))
    directory.mkdir()
    return directory


def approve(op, raw, **args):
    directory = child()
    req = dict(work_id="HX-W08", operation=op, capability=IDS[op], **args)
    body = dict(request=req, scope=directory.name, payload_sha256=sha(raw))
    digest = sha(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("ascii"))
    assert digest == media.input_digest(directory, req, raw)
    return req, stage.Grant("HX-W08", op, directory / "result", digest, time.time_ns() + 60_000_000_000)


def bind(grant):
    return host.bind_media(directory=grant.destination.parent, grant=grant)


def submit(op, raw, **args):
    req, grant = approve(op, raw, **args)
    return bind(grant)(req, raw)


VECTOR = (0, 127, 128, 129, 192, 64, 160, 96, 255, 128)
RAW = wav(VECTOR, 1)
SIGNED = wav((-3, -1, 0, 1, 3))


def rms(samples):
    return math.sqrt(sum(s * s for s in samples) / len(samples))


def observation(signal, phase, digest, samples, rate):
    print(signal, phase, digest, len(samples), rate, max(map(abs, samples)), f"{rms(samples):.4f}")


class Workflow(unittest.TestCase):
    def replay(self, op, raw, expected, rate=8000, **args):
        req, grant = approve(op, raw, **args)
        call = bind(grant)
        with patch.object(host._gateway, "decide", wraps=host._gateway.decide) as decision:
            answer = call(req, raw)
            self.assertEqual(answer, media.Result(IDS[op], op, wav(expected, rate=rate)))
            self.assertEqual(decode(answer.value, 2, rate, len(expected)), expected)
            self.assertEqual(call(dict(reversed(list(req.items()))), raw), answer)
            self.assertEqual(decision.call_count, 2)
            for check in decision.call_args_list:
                self.assertEqual(check.args, (dict(kind="PERMISSION_CHECK", tool=op, allowed_tools=[op],
                                                   path=str(grant.destination), allowed_roots=[str(grant.destination.parent)],
                                                   input_digest=grant.input_digest),))
        self.assertFalse(any(grant.destination.parent.iterdir()))
        return answer.value

    def test_reference_vector(self):
        self.assertEqual(sha(RAW), "b1130cc6e52609a9db02ce34a5287d4ae46c21d4e87b4654a2db0b2f2d3d145c")
        self.assertEqual(decode(RAW, 1, 8000, 10), VECTOR)
        expanded = (-32768, -256, 0, 256, 16384, -16384, 8192, -8192, 32512, 0)
        converted = self.replay(CONVERT, RAW, expanded)
        trimmed = self.replay(TRIM, converted, expanded[2:8], start=2, end=8)
        final = self.replay(NORMALIZE, trimmed, (0, 128, 8192, -8192, 4096, -4096), peak=8192)
        self.assertEqual(sha(final[44:]), "75a660c3e16e87bb98cbe7f639a691a6a1896883df9915b21afb3b24c3647de5")
        observation("vector", "input", sha(RAW), decode(converted, 2, 8000, 10), 8000)
        observation("vector", "output", sha(final[44:]), decode(final, 2, 8000, 6), 8000)

    def test_changed_tone(self):
        tone = tuple(128 + round(60 * math.sin(math.tau * n / 32)) for n in range(96))
        raw = wav(tone, 1, 12000)
        expanded = tuple((s - 128) * 256 for s in tone)
        converted = self.replay(CONVERT, raw, expanded, 12000)
        trimmed = self.replay(TRIM, converted, expanded[8:72], 12000, start=8, end=72)
        expected = tuple(math.trunc(Fraction(s * 10000, 15360) + Fraction(1 if s >= 0 else -1, 2))
                         for s in expanded[8:72])
        final = self.replay(NORMALIZE, trimmed, expected, 12000, peak=10000)
        before, after = decode(converted, 2, 12000, 96), decode(final, 2, 12000, 64)
        self.assertLess(rms(after), rms(before))
        self.assertEqual(max(map(abs, after)), 10000)
        self.assertEqual(Fraction(len(after), 12000), Fraction(2, 375))
        observation("tone", "input", sha(raw), before, 12000)
        observation("tone", "output", sha(final[44:]), after, 12000)

    def test_limits_and_rounding(self):
        samples = (0, 255) * 16373
        maximum = self.replay(CONVERT, wav(samples, 1, 48000), (-32768, 32512) * 16373, 48000)
        self.assertEqual(len(maximum), 65536)
        self.replay(TRIM, maximum, (32512,), 48000, start=32745, end=32746)
        self.replay(CONVERT, wav([128], 1), (0,))
        self.replay(TRIM, SIGNED, (-3, -1, 0, 1, 3), start=0, end=5)
        for samples, peak, expected in (
            ((-32768, -16384, 16384, 32767), 32767, (-32767, -16384, 16384, 32766)),
            ((-4, -3, -2, -1, 0, 1, 2, 3, 4), 2, (-2, -2, -1, -1, 0, 1, 1, 2, 2)),
            ((-3, -2, -1, 0, 1, 2, 3), 1, (-1, -1, 0, 0, 0, 1, 1)),
            ((0, 0), 100, (0, 0)), ((-1,), 32767, (-32767,)),
        ):
            self.replay(NORMALIZE, wav(samples), expected, peak=peak)


class Contract(unittest.TestCase):
    def test_catalog_and_file_fallback(self):
        rows = csv.DictReader(io.StringIO(CATALOG.read_text(encoding="utf-8-sig")))
        self.assertEqual(media.OPERATIONS, IDS)
        self.assertEqual([(r["id"], r["capability"]) for r in rows if r["family"] == "audio" and r["id"] in IDS.values()],
                         [("HIVE-323", "Convert audio formats"), ("HIVE-324", "Trim and normalize audio")])
        directory = child("files")
        (directory / "source").mkdir()
        req = dict(work_id="HX-W08", operation="file_list", capability="HIVE-021", argument="")
        grant = stage.Grant("HX-W08", "file_list", directory / "result",
                            files.input_digest(directory, (), req), time.time_ns() + 10**10)
        fallback = host.bind_files(directory=directory, grant=grant, manifest=())
        self.assertRaises(ValueError, bind, grant)
        self.assertEqual(fallback(approve(CONVERT, RAW)[0]), "denied")
        for _ in range(2):
            self.assertEqual(fallback(req), files.Result("HIVE-021", "file_list", ()))
        self.assertFalse(grant.destination.exists())

    def test_false_proofs(self):
        for op, raw, args, forged in (
            (CONVERT, RAW, {}, wav([0] * 10)),
            (TRIM, SIGNED, dict(start=1, end=4), wav([1, 0, -1])),
            (TRIM, SIGNED, dict(start=1, end=4), wav([-1, 0, 1], rate=16000)),
            (TRIM, SIGNED, dict(start=1, end=4), wav([-3, -1, 0])),
            (NORMALIZE, SIGNED, dict(peak=9), wav([-9, -4, 0, 3, 9])),
            (NORMALIZE, SIGNED, dict(peak=9), wav([-9, -3, 0, 3, -9])),
            (NORMALIZE, SIGNED, dict(peak=9), wav([-9, -3, 0, 3, 9])[:-1]),
            (NORMALIZE, wav([0]), dict(peak=1), wav([1])),
        ):
            with patch.object(media, "_transform", return_value=forged) as fake:
                self.assertEqual(submit(op, raw, **args), "denied")
                fake.assert_called_once()

    def test_scope_and_binding(self):
        req, grant = approve(TRIM, SIGNED, start=0, end=3)
        directory = grant.destination.parent
        for change in (dict(operation="send"), dict(expires_ns=0), dict(expires_ns=True),
                       dict(vault_ref="vault:stage:1"), dict(destination=directory / "elsewhere"),
                       dict(destination=directory / ".." / "result"), dict(work_id="HX-X/"),
                       dict(input_digest="X" * 64)):
            self.assertRaises(ValueError, host.bind_media, directory=directory, grant=replace(grant, **change))
        self.assertRaises(ValueError, host.bind_media, directory=directory, grant={})
        self.assertRaises(ValueError, host.bind_media, directory=child(), grant=grant)
        call = bind(grant)
        with patch.object(host._gateway, "decide") as gateway, patch.object(media, "_decode") as parser:
            self.assertEqual(bind(replace(grant, destination=child() / "result"))(req, SIGNED), "denied")
            self.assertEqual(bind(replace(grant, input_digest="0" * 64))(req, SIGNED), "denied")
            self.assertEqual(call(req, wav([-2, -1, 0, 1, 3])), "denied")
            for change in (dict(operation=NORMALIZE), dict(work_id="HX-OTHER"), dict(start=1),
                           dict(end=4), dict(capability="HIVE-323")):
                self.assertEqual(call(dict(req, **change), SIGNED), "denied")
            gateway.assert_not_called()
            parser.assert_not_called()

    def test_real_truncation_and_noncanonical_chunks(self):
        with wave.open(io.BytesIO(RAW[:-1]), "rb") as reader:
            self.assertEqual((reader.getnframes(), len(reader.readframes(10))), (10, 9))
        odd = wav([1, 2, 3], 1)
        damaged = [RAW[:-1], RAW[:44], RAW + b"XX", RAW[1:], odd[:-1], odd[:-1] + b"\x01",
                   SIGNED, wav([0, 0], 3), b"\0" * len(RAW)]
        for offset, replacement in (
            (0, b"RIFX"), (4, 45), (4, 47), (8, b"WVAE"), (12, b"JUNK"), (16, 18),
            (20, b"\x03\0"), (20, b"\xfe\xff"), (22, b"\x02\0"), (22, b"\0\0"),
            (24, 0), (28, 1), (32, b"\x02\0"), (34, b"\x07\0"), (36, b"LIST"),
            (40, 8), (40, 12), (40, 0xffffffff),
        ):
            chunk = replacement if type(replacement) is bytes else struct.pack("<I", replacement)
            damaged.append(RAW[:offset] + chunk + RAW[offset+len(chunk):])
        damaged.extend(wav(VECTOR, 1, rate) for rate in (1, 7999, 48001))
        with patch.object(media, "_transform") as operation:
            for raw in damaged:
                self.assertEqual(submit(CONVERT, raw), "denied")
            for raw in (RAW, SIGNED[:-1], SIGNED[:40] + struct.pack("<I", 9) + SIGNED[44:-1] + b"\0"):
                self.assertEqual(submit(NORMALIZE, raw, peak=1), "denied")
            operation.assert_not_called()


class Security(unittest.TestCase):
    def test_inert_data_and_bounds(self):
        req, grant = approve(CONVERT, RAW)
        call = bind(grant)
        calls = []

        class Foreign(str):
            def __eq__(self, other):
                calls.append("compared")
                return True

        with patch.object(host._gateway, "decide") as gateway, patch.object(media, "_decode") as parser:
            for key in ("path", "destination", "vault_ref", "input_digest", "gateway", "url", "role",
                        "grant", "prompt", "allowed_roots", "source", "output", "format", "peak"):
                self.assertEqual(call(dict(req, **{key: "synthetic"}), RAW), "denied")
            for bad in (None, [], {}, True, call, dict(req, operation=Foreign(CONVERT)), dict(req, operation="shell"),
                        dict(req, work_id=grant), dict(req, capability="x" * 9999)):
                self.assertEqual(call(bad, RAW), "denied")
            for raw in (None, memoryview(RAW), bytearray(RAW), b"", call, "path"):
                self.assertEqual(call(req, raw), "denied")
            for bad in (0, True, -1, 32768, 10**100, "2", 1.0, math.inf, -math.inf, math.nan, None, []):
                self.assertEqual(submit(NORMALIZE, SIGNED, peak=bad), "denied")
            for a, b in ((True, 2), (0, False), (0.0, 2), (1, 1), (3, 2), (-1, 4), (0, 32747)):
                self.assertEqual(submit(TRIM, SIGNED, start=a, end=b), "denied")
            self.assertEqual(submit(CONVERT, wav([0] * 32747, 1)), "denied")
            self.assertEqual(submit(NORMALIZE, wav([0] * 32747), peak=7), "denied")
            gateway.assert_not_called()
            parser.assert_not_called()
        self.assertFalse(calls)
        with patch.object(media, "_transform") as operation:
            self.assertEqual(submit(TRIM, SIGNED, start=2, end=6), "denied")
            operation.assert_not_called()

    def test_decisions_and_revocation(self):
        req, grant = approve(CONVERT, RAW)
        call = bind(grant)
        real = host._gateway.decide
        with patch.object(media, "_decode") as parser:
            for change in (dict(outcome="DENY"), dict(outcome="UNKNOWN"), dict(kind="MODEL_ROUTE"),
                           dict(inputs_sha256="a" * 64), dict(policy_version=True), dict(policy_version=2)):
                with patch.object(host._gateway, "decide", side_effect=lambda c: replace(real(c), **change)):
                    self.assertEqual(call(req, RAW), "denied")
            with patch.object(host._gateway, "decide", side_effect=[None, {}, RuntimeError("synthetic")]):
                for _ in range(3):
                    self.assertEqual(call(req, RAW), "denied")
            with patch.object(host, "_gateway") as other:
                self.assertEqual(call(req, RAW), "denied")
                other.decide.assert_not_called()

            def revoke(check):
                answer = real(check)
                grant.revoke()
                return answer

            with patch.object(host._gateway, "decide", side_effect=revoke):
                self.assertEqual(call(req, RAW), "denied")
            with patch.object(host._gateway, "decide") as gateway:
                self.assertEqual(call(req, RAW), "denied")
                self.assertRaises(ValueError, bind, grant)
                gateway.assert_not_called()
            parser.assert_not_called()

    def test_stale_stopped_and_late_revocation(self):
        req, grant = approve(CONVERT, RAW)
        call = bind(grant)
        with patch.object(media, "_decode") as parser, patch.object(host._gateway, "decide") as gateway:
            with patch.object(stage.time, "time_ns", return_value=grant.expires_ns):
                self.assertEqual(call(req, RAW), "denied")
            with patch.object(media.time, "monotonic_ns", side_effect=[0, 10**10]):
                self.assertEqual(call(req, RAW), "denied")
            for name in ("STOP", "ledger-stop"):
                with patch.object(files, "LEDGER_STOP", Path.cwd() / "ledger-stop"):
                    marker = Path.cwd() / name
                    marker.touch(exist_ok=False)
                    try:
                        self.assertEqual(call(req, RAW), "denied")
                        self.assertRaises(ValueError, bind, grant)
                    finally:
                        marker.unlink()
            gateway.assert_not_called()
            parser.assert_not_called()
        self.assertIsInstance(call(req, RAW), media.Result)
        transform = media._transform

        def revoke(*args):
            result = transform(*args)
            grant.revoke()
            return result

        with patch.object(media, "_transform", side_effect=revoke) as operation:
            self.assertEqual(call(req, RAW), "denied")
            operation.assert_called_once()

    def test_destination_and_policy_changes(self):
        req, grant = approve(CONVERT, RAW)
        call = bind(grant)
        with grant.destination.open("xb") as sentinel:
            sentinel.write(b"protected")
        self.assertEqual(call(req, RAW), "denied")
        self.assertRaises(ValueError, bind, grant)
        self.assertEqual(grant.destination.read_bytes(), b"protected")
        req, grant = approve(CONVERT, RAW)
        call = bind(grant)
        scope = grant.destination.parent
        scope.rename(Path.cwd() / "previous")
        scope.mkdir()
        self.assertEqual(call(req, RAW), "denied")
        req, grant = approve(CONVERT, RAW)
        call = bind(grant)
        with patch.object(files, "_authority", return_value=None):
            self.assertEqual(call(req, RAW), "denied")
            self.assertRaises(ValueError, bind, grant)
        self.assertFalse(any(grant.destination.parent.iterdir()))


GROUPS = {"test": Workflow, "contract": Contract, "security": Security}

if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise SystemExit(1)
    pins()
    group = sys.argv[1]
    assert group in GROUPS
    if len(sys.argv) == 2:
        launch(group)
    else:
        here = Path.cwd()
        assert sys.argv[2:] == ["--child"] and Path(sys.executable) == PYTHON
        assert here == here.resolve() == Path(os.environ["HIVE_STATE_DIR"]) and here.parent == PACKET
        assert re.fullmatch("media-[a-z0-9_]{8}", here.name) and not any(here.iterdir())
        sys.path.insert(0, str(BASE))
        from scaffold.runner import media_primitives as media, file_primitives as files, stage_receipt as stage

        with (here / "policy.yaml").open("xb") as policy:
            policy.write(b"policy_version: 1\n")
        host = media.MediaHost(here)
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(GROUPS[group])
        assert suite.countTestCases()
        for case in suite:
            assert not any((p / "STOP").exists() for p in (BASE, LEDGER, PACKET))
            result = unittest.TestResult()
            case.run(result)
            if not result.wasSuccessful() or result.skipped or result.testsRun != 1:
                trace = (result.failures + result.errors + [(None, "")])[0][1]
                lines = re.findall(r"test_media_primitives.py.*, line ([0-9]+)", trace)
                print("FAIL", case._testMethodName, "at", lines[-1] if lines else "0")
                raise SystemExit(1)
            print("PASS", case._testMethodName)
        pins()
