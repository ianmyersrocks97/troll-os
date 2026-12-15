"""Run one W20 evidence suite. Mutations and stdout capture are memory-only."""
import ast
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import stat
import sys
import time
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
SCRIPT = ROOT / "os-image/scripts/check_source_identity.py"
GATE = "scripts/image_gates.sh"
ATTR = ".gitattributes"
OLD_ID = "e9a199bac8871d1de8fda1bf9313d8918a32266e22d8b9badab488bc6f8a7d7b"
NEW_ID = "6cfdc53cbe3b6280e4130f85a8ddc037208131acef7a40914aa2b3795ac7bc6a"
BOTH_ID = "031599b7608c444e46f6ffeec413fcc753e2f74089dbca66013f9c4c84c32ba7"
GATE_LF = "ab382e4e7ee71ab49b346288aa9a98fb5072e92cc3893c4ffe078c1956f15953"
TOTAL = 107225483


def load_checker():
    if str(Path.cwd()) != str(ROOT) or sys.version_info[:2] != (3, 11):
        raise RuntimeError("wrong checkout or interpreter")
    for path in (*reversed(SCRIPT.parents), SCRIPT):
        info = path.lstat()
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise RuntimeError("redirect")
        if str(path.resolve(strict=True)) != str(path):
            raise RuntimeError("alias")
        if path == SCRIPT and not (stat.S_ISREG(info.st_mode) and info.st_nlink == 1):
            raise RuntimeError("unsafe checker")
    spec = importlib.util.spec_from_file_location("check_source_identity", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check = load_checker()


def freeze(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode("ascii")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run_once(inputs=None):
    original = check.read
    observed = {}
    source = {}

    def record(path, size, pin, *, keep=False):
        if path in observed:
            raise AssertionError("duplicate input")
        data = original(path, size, pin, keep=keep)
        observed[path] = size
        if inputs is not None and (path.is_relative_to(check.OLD) or
                                   path.is_relative_to(check.PACKETS) or
                                   path.is_relative_to(check.ROOT / "os-image")):
            # Two packets, two reviewed lanes, five dev files, manifest, binding, opaque hashes.
            inputs[path.as_posix()] = (size, pin, keep, data)
        if path.is_relative_to(check.OLD / "os-image"):
            if keep:
                raise AssertionError("opaque historical file retained")
            source[path.relative_to(check.OLD / "os-image").as_posix()] = data
        return data

    output = io.BytesIO()
    start = time.perf_counter()
    with patch.object(check, "read", record), patch.object(sys, "argv", [str(SCRIPT)]), \
            patch.object(sys, "stdout", SimpleNamespace(buffer=output)):
        check.main()
    elapsed = time.perf_counter() - start
    size = sum(observed.values())
    print(f"reconciled {len(observed)} inputs, {size} bytes in {elapsed:.3f}s", file=sys.stdout)
    if len(observed) != 75 or size != TOTAL:
        raise AssertionError("unexpected read scope")
    return output.getvalue(), source


def guard_mutants(source):
    """Yield (label, module): one require() guard, or one conjunct of it, made vacuous."""
    def sites(tree):
        return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and
                isinstance(n.func, ast.Name) and n.func.id == "require"]

    def build(tree, label):
        ast.fix_missing_locations(tree)
        module = ModuleType("check_mutant")
        module.__file__ = str(SCRIPT)
        exec(compile(tree, str(SCRIPT), "exec"), module.__dict__)
        return label, module

    yield build(ast.parse(source), "control")
    for index in range(len(sites(ast.parse(source)))):
        tree = ast.parse(source)
        call = sites(tree)[index]
        owner = next(f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and
                     any(n is call for n in ast.walk(f)))
        reason = ast.unparse(call.args[1]) if len(call.args) > 1 else "default"
        head = call.args[0]
        parts = len(head.values) if isinstance(head, ast.BoolOp) and isinstance(head.op, ast.And) else 0
        for part in [None, *range(parts)]:
            tree = ast.parse(source)
            call = sites(tree)[index]
            if part is None:
                call.args[0] = ast.Constant(True)
            else:
                call.args[0].values[part] = ast.Constant(True)
            suffix = "" if part is None else f" conjunct {part + 1}/{parts}"
            yield build(tree, f"{owner}:{call.lineno} {reason}{suffix}")


class Complete(unittest.TestCase):
    def test_all_inputs(self):
        raw, files = run_once()
        record = json.loads(raw)
        self.assertEqual(len(files), 59)
        self.assertEqual(sha(freeze(files)), OLD_ID)
        self.assertEqual(record["named_source"]["canonical_sha256"], OLD_ID)
        self.assertEqual(record["named_source"]["overlaps"], {k: files[k] for k in (ATTR, GATE)})
        dev = {k: v for lane in record["development_only"].values() for k, v in lane["entries"].items()}
        self.assertEqual(len(dev), 5)
        self.assertEqual(dev.keys() & files.keys(), {ATTR, GATE})
        self.assertEqual(dev[GATE]["lf"]["sha256"], GATE_LF)
        self.assertEqual(dev[GATE]["mode"], "100755")
        self.assertEqual({k: v["checkout"]["bytes"] - v["lf"]["bytes"] for k, v in dev.items()},
                         {ATTR: 1, GATE: 0, "tests/test_image_gate_temp.py": 319,
                          "scripts/comparison_fixture.py": 89, "tests/test_comparison_fixture.py": 430})
        gate_only = {**files, GATE: GATE_LF}
        self.assertEqual(sha(freeze(gate_only)), NEW_ID)
        self.assertEqual(sha(freeze({**gate_only, ATTR: dev[ATTR]["lf"]["sha256"]})), BOTH_ID)
        self.assertEqual(record["hypothetical_gate_only"],
                         {"canonical_sha256": NEW_ID, "path": GATE,
                          "preserve_historical_attributes": True, "applied": False})
        evidence = record["historical_only"]
        self.assertFalse(evidence["verified_source_link"])
        self.assertFalse(evidence["scan_report_read"])
        self.assertEqual(evidence["historical_secret_scan"]["findings"], 53)
        self.assertEqual(evidence["historical_secret_scan"]["status"], "FAIL")
        expected = {"os": ("FAIL", 7606, 18, 1186, 121, 87957012),
                    "litellm": ("BLOCKED", 324, 0, 2, 1, 8671896),
                    "llama_swap": ("BLOCKED", 453, 0, 74, 0, 10333417)}
        subjects = evidence["subjects"]
        self.assertEqual(set(subjects), set(expected))
        ids = set()
        for name, group in subjects.items():
            gate, detail = group["license_gate"], group["binding"]
            self.assertEqual((gate["status"], gate["components"], gate["agpl"],
                              gate["missing_license"], gate["counsel_review"],
                              group["inventory"]["bytes"]), expected[name])
            meta = detail["source_metadata"]
            self.assertEqual("sha256:" + detail["source_id"], meta["manifestDigest"])
            ids.update([meta["manifestDigest"], meta["imageID"], meta["repoDigests"][0].split("@")[1]])
        self.assertEqual(len(ids), 9)
        self.assertEqual(record["decision"].pop("status"), "BLOCKED")
        self.assertTrue(all(value is False for value in record["decision"].values()))


class Contract(unittest.TestCase):
    def test_replay(self):
        first, files = run_once()
        second, again = run_once()
        self.assertEqual(first, second)
        self.assertEqual(files, again)
        self.assertEqual(first, freeze(json.loads(first)) + b"\n")
        self.assertEqual(sha(first), "8fddf103d1afdce98e113a103309cddd5451fc7ab86c5fa2950d129610a2285d")
        self.assertEqual(len(first), 7715)
        print("replay sha256", sha(first))


class Security(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = {}
        cls.raw, cls.files = run_once(cls.inputs)
        cls.result = json.loads(cls.raw)
        cls.dev = {k: v["lf"]["sha256"] for lane in cls.result["development_only"].values()
                   for k, v in lane["entries"].items()}

    @contextmanager
    def direct(self):
        # Replay only the inputs observed by the successful real pass. Substitute
        # after byte authentication so the production semantic checks must fire.
        inputs = self.inputs.copy()
        calls = []

        def replay(path, size, pin, *, keep=False):
            name = path.as_posix()
            self.assertIn(name, self.inputs)
            calls.append(name)
            if name not in inputs:
                raise FileNotFoundError(name)
            length, digest, retain, result = inputs[name]
            self.assertEqual((size, pin, keep), (length, digest, retain))
            return result

        with patch.object(check, "read", replay), patch.object(
                check, "verify_contract", side_effect=AssertionError("output check reached")) as output:
            yield inputs, calls
            output.assert_not_called()

    def packet(self, spec):
        return json.loads(self.inputs[(check.PACKETS / spec[0]).as_posix()][3])

    def test_historical_direct(self):
        record = self.packet(check.W20)["historical"]
        manifest = (check.OLD / check.MANIFEST).as_posix()
        gate = (check.OLD / "os-image" / GATE).as_posix()
        with self.direct() as (inputs, calls):
            self.assertEqual(check.historical(record), self.files)
            self.assertCountEqual(calls, [manifest] + [(check.OLD / "os-image" / p).as_posix()
                                                       for p in self.files])
            inputs[gate] = (*inputs[gate][:3], sha(b"changed historical bytes"))
            with self.assertRaisesRegex(ValueError, "^historical content$"):
                check.historical(record)
            del inputs[gate]
            with self.assertRaisesRegex(FileNotFoundError, "image_gates"):
                check.historical(record)

        with self.direct() as (inputs, _):
            old = self.files[GATE]
            replacement = sha(b"x" * record["files"][GATE]["bytes"])
            raw = inputs[manifest][3].replace(old.encode(), replacement.encode())
            self.assertEqual(json.loads(raw), {**self.files, GATE: replacement})
            inputs[manifest] = (len(raw), sha(raw), True, raw)
            inputs[gate] = (inputs[gate][0], replacement, False, replacement)
            record["files"][GATE]["sha256"] = replacement
            record["canonical_sha256"] = sha(freeze(json.loads(raw)))
            record["manifest_sha256"] = sha(raw)
            with self.assertRaisesRegex(ValueError, "^historical map$"):
                check.historical(record)

    def test_manifest_direct(self):
        record = self.packet(check.W20)["historical"]
        manifest = (check.OLD / check.MANIFEST).as_posix()
        with self.direct() as (inputs, calls):
            missing = self.files.copy()
            del missing[ATTR]
            inputs[manifest] = (*inputs[manifest][:3], freeze(missing))
            with self.assertRaisesRegex(ValueError, "^manifest names$"):
                check.historical(record)
            inputs[manifest] = self.inputs[manifest]
            with self.assertRaisesRegex(ValueError, "^historical map$"):
                check.historical({**record, "canonical_sha256": NEW_ID})
            with self.assertRaisesRegex(ValueError, "^historical sizes$"):
                check.historical({**record, "bytes": float(record["bytes"])})
            record["files"][GATE]["sha256"] = GATE_LF
            with self.assertRaisesRegex(ValueError, "^historical entry$"):
                check.historical(record)
            del record["files"][GATE]
            with self.assertRaisesRegex(ValueError, "^historical names$"):
                check.historical(record)
            self.assertNotIn((check.OLD / "os-image" / GATE).as_posix(), calls)

    def test_subjects_direct(self):
        packet = self.packet(check.S09)
        binding = (check.OLD / check.BINDING).as_posix()
        with self.direct() as (inputs, calls):
            expected = self.result["historical_only"]
            self.assertEqual(check.subjects(packet), expected)
            self.assertCountEqual(calls, [binding] + [(check.OLD / check.CLOSEOUT / p).as_posix()
                                                      for p in check.INVENTORIES.values()])
            packet["files"].reverse()
            inputs[binding] = (*inputs[binding][:3], freeze(json.loads(inputs[binding][3])[::-1]))
            self.assertEqual(check.subjects(packet), expected)
            for key in (*check.INVENTORIES, "secret_scan"):
                with self.subTest(key=key):
                    bad = deepcopy(packet)
                    del bad["gates"][key]
                    with self.assertRaisesRegex(ValueError, "^gate names$"):
                        check.subjects(bad)

    def reject_subjects(self, packet, reason, details=None):
        with self.direct() as (inputs, _):
            if details is not None:
                name = (check.OLD / check.BINDING).as_posix()
                inputs[name] = (*inputs[name][:3], freeze(details))
            with self.assertRaisesRegex(ValueError, "^" + reason):
                check.subjects(packet)

    def test_image_bindings_direct(self):
        packet = self.packet(check.S09)
        binding = (check.OLD / check.BINDING).as_posix()
        raw = self.inputs[binding][3]
        original = json.loads(raw)
        changed = raw.replace(original[0]["source_id"].encode(), NEW_ID.encode())
        self.assertNotEqual(raw, changed)
        bad = deepcopy(packet)
        next(e for e in bad["files"] if e["path"] == check.BINDING)["sha256"] = sha(changed)
        self.reject_subjects(bad, "evidence pin", json.loads(changed))
        for key, filename in check.INVENTORIES.items():
            row = next(d for d in original if d["file"] == filename)
            count = row["artifact_count"] + 1
            for reason, change, meta in (
                    ("binding type", {"source_type": "file"}, {}),
                    ("component count", {"artifact_count": count}, {}),
                    ("component count", {"artifact_count": float(count - 1)}, {}),
                    ("manifest association", {}, {"manifestDigest": "sha256:" + NEW_ID}),
                    ("manifest association", {"source_id": OLD_ID}, {}),
                    ("subject source", {"source_id": NEW_ID}, {"manifestDigest": "sha256:" + NEW_ID}),
                    ("image platform", {}, {"os": "windows"}),
                    ("image platform", {}, {"architecture": "arm64"}),
                    ("image identity", {}, {"imageID": row["source_metadata"]["manifestDigest"]}),
                    ("repo identity", {}, {"repoDigests": ["local@sha256:" + NEW_ID]}),
                    ("image reference", {}, {"userInput": "local:v1"}),
                    ("image reference", {}, {"tags": ["local:v1"]}),
                    ("binding fields", {"verified_source_link": True}, {})):
                with self.subTest(key=key, guard=reason, fields=list(change or meta)):
                    altered = {**row, **change, "source_metadata": {**row["source_metadata"], **meta}}
                    self.reject_subjects(packet, reason, [altered if d is row else d for d in original])

            # Both sides of the count agree, but the saved licence gate differs.
            bad = deepcopy(packet)
            bad["gates"][key]["components"] = count
            self.reject_subjects(bad, "gate record " + key, [
                {**d, "artifact_count": count} if d is row else d for d in original])
            # Borrow a complete, internally valid identity from another subject.
            other = next(d for d in original if d is not row)
            borrowed = {**other, "file": filename, "artifact_count": row["artifact_count"]}
            self.reject_subjects(packet, "subject source", [borrowed if d is row else d for d in original])
            self.reject_subjects(packet, "binding names", [d for d in original if d is not row])
        self.reject_subjects(packet, "binding names", original + [original[0]])

    def test_inventory_and_report_paths_direct(self):
        packet = self.packet(check.S09)
        reports = "evidence/s0-09-continuation/gates-v1/"
        for filename in ("license-gate-os-v1.json", "license-gate-litellm-v1.json",
                         "license-gate-llama-swap-v1.json", "secret-scan-image-v1.json"):
            path = reports + filename
            for replacement in (None, "wrong/" + filename, path + ".old"):
                bad = deepcopy(packet)
                entry = next(e for e in bad["files"] if e["path"] == path)
                if replacement is None:
                    bad["files"].remove(entry)
                else:
                    entry["path"] = replacement
                self.reject_subjects(bad, "evidence paths")
            bad = deepcopy(packet)
            next(e for e in bad["files"] if e["path"] == path)["sha256"] = OLD_ID
            self.reject_subjects(bad, "evidence pin " + path)

        for filename in check.INVENTORIES.values():
            path = check.CLOSEOUT + filename
            bad = deepcopy(packet)
            entry = next(e for e in bad["files"] if e["path"] == path)
            bad["files"].remove(entry)
            self.reject_subjects(bad, "evidence paths")
            name = (check.OLD / path).as_posix()
            with self.direct() as (inputs, _):
                other = next(p for p in check.INVENTORIES.values() if p != filename)
                foreign = inputs[(check.OLD / check.CLOSEOUT / other).as_posix()][3]
                inputs[name] = (*inputs[name][:3], foreign)
                with self.assertRaisesRegex(ValueError, "^inventory content$"):
                    check.subjects(packet)
        for prefix, left, right in ((check.CLOSEOUT, "sbom-os-v1.json", "sbom-litellm.json"),
                                    (reports, "license-gate-os-v1.json", "license-gate-litellm-v1.json")):
            bad = deepcopy(packet)
            pins = {e["path"]: e for e in bad["files"]}
            a, b = pins[prefix + left], pins[prefix + right]
            for field in ("bytes", "sha256"):
                a[field], b[field] = b[field], a[field]
            self.reject_subjects(bad, "evidence pin")

    def test_gate_records_and_scope_direct(self):
        packet = self.packet(check.S09)
        for key, gate in packet["gates"].items():
            bad = deepcopy(packet)
            bad["gates"]["replacement"] = bad["gates"].pop(key)
            self.reject_subjects(bad, "gate names")
            for field, value in gate.items():
                if field == "components":
                    reason = "component count"
                else:
                    reason = "gate record " + key
                bad = deepcopy(packet)
                replacement = value + 1 if type(value) is int else None
                bad["gates"][key][field] = "PASS" if field == "status" else replacement
                self.reject_subjects(bad, reason)
        for field, value, reason in (("binding", OLD_ID, "S0-09 scope"),
                                     ("scope", "Verified rebuild", "S0-09 scope"),
                                     ("sha256", NEW_ID, "S0-09 receipt"),
                                     ("verified_source_link", True, "S0-09 fields"),
                                     ("decision", {"status": "PASS", "sign": True}, "S0-09 fields")):
            self.reject_subjects({**packet, field: value}, reason)

    def test_names(self):
        for alias in ("../file", "d:/file", "D:\\file", "//host", "X:stream", "NUL.",
                      "scripts//image_gates.sh", "scripts/./image_gates.sh", GATE.upper(),
                      GATE + " ", GATE + ":other", "scripts\\image_gates.sh", "SCRIPTS~1/file"):
            with self.subTest(alias=alias), self.assertRaises(ValueError):
                check.named_path(check.OLD, alias, self.files)
        with patch.object(sys, "argv", [str(SCRIPT), "--path"]), self.assertRaises(ValueError):
            check.main()
        with self.assertRaises(ValueError):
            check.packet(("outside", 1, "0" * 64))

    def test_metadata_and_changed_bytes(self):
        fields = dict(st_dev=1, st_ino=2, st_size=3, st_mtime_ns=4, st_ctime_ns=5,
                      st_file_attributes=0, st_mode=stat.S_IFREG, st_nlink=1)
        for change in (dict(st_ino=0), dict(st_file_attributes=1024),
                       dict(st_mode=stat.S_IFIFO), dict(st_nlink=2)):
            with self.assertRaises(ValueError):
                check.checked_meta(SimpleNamespace(**{**fields, **change}))
        with self.assertRaises(ValueError):
            check.checked_meta(SimpleNamespace(**{**fields, "st_mode": stat.S_IFDIR,
                                                   "st_file_attributes": 1024}), directory=True)
        before = check.checked_meta(SimpleNamespace(**fields))
        for data, change in ((b"abd", {}), (b"ab", {}), (b"abc", dict(st_ino=8)),
                             (b"abc", dict(st_mtime_ns=10))):
            stream = io.BytesIO(data)
            stream.fileno = lambda: 1
            fake = SimpleNamespace(open=lambda *a, **kw: stream)
            after = SimpleNamespace(**{**fields, **change})
            with patch.object(check, "inspect_path", return_value=before), \
                    patch.object(check.os, "fstat", side_effect=[SimpleNamespace(**fields), after]), \
                    self.assertRaises(ValueError):
                check.read(fake, 3, sha(b"abc"))

    def test_reviewed_line_endings_and_mode(self):
        raw, lf = b"gate \r\n", b"gate \n"
        record = {"checkout": {"sha256": sha(raw), "bytes": len(raw)},
                  "lf": {"sha256": sha(lf), "bytes": len(lf)},
                  "mode": "100755", "git_blob": hashlib.sha1(b"blob 6\0" + lf).hexdigest()}
        check.verify_blob(raw, record, "100755")
        for changed in (lf, b"gate\r\n", b"gate \r", b"gate  \r\n"):
            with self.assertRaises(ValueError):
                check.verify_blob(changed, record, "100755")
        with self.assertRaises(ValueError):
            check.verify_blob(raw, record, "100644")

    def test_bad_ledger_and_wire(self):
        for raw in (b'{"a":{"b":0,"b":1}}', b'{"x":NaN}', b'[Infinity]', b'{', b'\xff'):
            with self.assertRaises(ValueError):
                check.parse(raw)
        for raw in (self.raw.rstrip(), self.raw[:-1] + b"\r\n", self.raw + b"\n",
                    b'{"decision":false,' + self.raw[1:], b'{}', b" " * 16385):
            with self.assertRaises(ValueError):
                check.verify_contract(raw)

    def test_substitution(self):
        claim = self.result["hypothetical_gate_only"]
        for change in ({"applied": True}, {"applied": 0}, {"path": ATTR},
                       {"canonical_sha256": BOTH_ID}, {"preserve_historical_attributes": False}):
            with self.assertRaises(ValueError):
                check.comparison(self.files, self.dev, {**claim, **change})
        for bad in ({**self.dev, GATE: self.files[GATE]}, {**self.dev, GATE: self.dev[ATTR]},
                    {key: val for key, val in self.dev.items() if key != ATTR}):
            with self.assertRaises(ValueError):
                check.comparison(self.files, bad, claim)
        entry = self.result["development_only"]["REC-06-TEMP"]["entries"][GATE]
        with self.assertRaises(ValueError):
            check.verify_blob(b"not-a-gate\n", entry, entry["mode"])

    def test_recalculated_comparison(self):
        claim = self.result["hypothetical_gate_only"]
        policy = {**self.files, ATTR: self.dev[ATTR]}
        # Replacing just the old gate leaves the hypothetical digest intact.
        # A changed policy or substituted new gate can be rehashed as well.
        for source, dev, reason in (
                ({**self.files, GATE: OLD_ID}, self.dev, "comparison source"),
                (policy, {**self.dev, ATTR: self.files[ATTR]}, "comparison source"),
                (self.files, {**self.dev, GATE: self.dev[ATTR]}, "comparison gate")):
            recalculated = sha(freeze({**source, GATE: dev[GATE]}))
            with self.assertRaisesRegex(ValueError, reason):
                check.comparison(source, dev, {**claim, "canonical_sha256": recalculated})

    def test_false_claims(self):
        def refused(obj):
            with self.assertRaises(ValueError):
                check.verify_contract(freeze(obj) + b"\n")

        for key in self.result["decision"]:
            obj = deepcopy(self.result)
            obj["decision"][key] = "PASS" if key == "status" else True
            refused(obj)
        for path, value in [
            (("decision", "sign"), 0), (("decision", "extra"), False),
            (("historical_only", "verified_source_link"), True),
            (("historical_only", "historical_secret_scan", "findings"), 0),
            (("hypothetical_gate_only", "applied"), True),
            (("development_only", "REC-06-TEMP", "entries", GATE, "mode"), "100644"),
            (("development_only", "W14-FIXTURE", "merge"), "a" * 40),
            (("named_source", "files"), 58), (("unknown",), []),
        ]:
            obj = deepcopy(self.result)
            node = obj
            for part in path[:-1]:
                node = node[part]
            node[path[-1]] = value
            refused(obj)
        for name in check.INVENTORIES:
            obj = deepcopy(self.result)
            subject = obj["historical_only"]["subjects"][name]
            del subject["license_gate"]
            refused(obj)
            obj = deepcopy(self.result)
            subject = obj["historical_only"]["subjects"][name]
            binding = subject["binding"]
            binding["source_id"] = OLD_ID
            binding["source_metadata"]["manifestDigest"] = "sha256:" + OLD_ID
            refused(obj)
            for field, val in (("os", "different"), ("imageID", "sha256:" + OLD_ID),
                               ("repoDigests", ["local@sha256:" + NEW_ID])):
                obj = deepcopy(self.result)
                subject = obj["historical_only"]["subjects"][name]
                subject["binding"]["source_metadata"][field] = val
                refused(obj)
            obj = deepcopy(self.result)
            subject = obj["historical_only"]["subjects"][name]
            subject["inventory"]["sha256"] = NEW_ID
            refused(obj)
        obj = deepcopy(self.result)
        del obj["historical_only"]["historical_secret_scan"]
        refused(obj)
        obj = deepcopy(self.result)
        obj["decision"].update(status="PASS", ready=True, rebuilt=True, sign=True)
        obj["historical_only"]["verified_source_link"] = True
        refused(obj)

    # --- reviewed(): parsed-record routines first, then the replayed reads ---
    LANES = {"REC-06-TEMP": "a3", "W14-FIXTURE": "a1"}

    def lane_path(self, lane, name):
        return (check.PACKETS / lane / self.LANES[lane] / name).as_posix()

    def dev_path(self, name):
        return (check.ROOT / "os-image" / name).as_posix()

    def records(self):
        return self.packet(check.W20)["continuation"]

    def merged(self, lane, edit=None):
        data = json.loads(self.inputs[self.lane_path(lane, "integration.json")][3])
        if edit:
            edit(data)
        return data

    def review(self, lane):
        return self.inputs[self.lane_path(lane, "review.md")][3]

    def put(self, inputs, records, lane, name, raw):
        # Authentic-looking substitute: replay table and record pin agree.
        path = self.lane_path(lane, name)
        inputs[path] = (inputs[path][0], sha(raw), True, raw)
        records[lane]["integration_sha256" if name == "integration.json" else "review_sha256"] = sha(raw)

    def sync(self, inputs, records, lane, name, data=None):
        # Replay what production would pass to read() for this entry, then hand
        # back chosen bytes, as if the entry's own claims had been believed.
        entry = records[lane]["entries"][name]
        cheat = entry["checkout"] if isinstance(entry.get("checkout"), dict) else {}
        old = inputs[self.dev_path(name)]
        inputs[self.dev_path(name)] = (cheat.get("bytes"), cheat.get("sha256"), True,
                                       old[3] if data is None else data)

    def own(self, calls, lane, dev=False):
        # Reads made for this lane (earlier lanes may legitimately have been read).
        names = check.REVIEWS[lane][3]
        paths = {self.dev_path(n) for n in names}
        if not dev:
            paths |= {self.lane_path(lane, n) for n in ("integration.json", "review.md")}
        return [c for c in calls if c in paths]

    def reject_reviewed(self, reason, edit=None):
        records = self.records()
        with self.direct() as (inputs, calls):
            if edit:
                edit(inputs, records)
            with self.assertRaisesRegex(ValueError, "^" + reason + "$"):
                check.reviewed(records)
            return list(calls)

    def test_reviewed_accepts_real_and_equivalent(self):
        records = self.records()
        with self.direct() as (_, calls):
            self.assertEqual(check.reviewed(records), self.dev)
            self.assertCountEqual(calls, [self.lane_path(l, n) for l in self.LANES
                                          for n in ("integration.json", "review.md")] +
                                  [self.dev_path(n) for n in check.DEV_LF])
        # Different serialization, independently rehashed, same meaning.
        with self.direct() as (inputs, _):
            for lane in self.LANES:
                self.put(inputs, records, lane, "integration.json",
                         json.dumps(self.merged(lane), indent=1, sort_keys=True).encode())
                self.put(inputs, records, lane, "review.md", self.review(lane).replace(b"\n", b"\r\n"))
            self.assertEqual(check.reviewed(records), self.dev)
        self.assertEqual(check.DEV_LF, self.dev)

    def merged_cases(self, lane, rec):
        built, merge = rec["built"], rec["merge"]
        other = next(l for l in self.LANES if l != lane)
        flip = lambda v: v[:-1] + ("0" if v[-1] != "0" else "1")
        cases = [("integration identity", edit) for edit in (
            lambda d: d.pop("id"), lambda d: d.update(id=other), lambda d: d.update(id=lane.lower()),
            lambda d: d.update(built_commit=merge, commit=built),
            lambda d: d.update(built_commit=flip(built)), lambda d: d.update(commit=flip(merge)),
            lambda d: d.pop("commit"), lambda d: d.pop("built_commit"),
            lambda d: d.update(built_commit=None), lambda d: d.update(commit=built))]
        cases.append(("check revision", lambda d: d.update(before=d["after"], after=d["before"])))
        for stage, good, wrong in (("before", built, merge), ("after", merge, built)):
            cases += [("check roster", lambda d, s=stage: d.pop(s)),
                      ("check roster", lambda d, s=stage: d.update({s: list(d[s].values())})),
                      ("check roster", lambda d, s=stage: d.update({s: {}}))]
            cases += [("check roster", lambda d, s=stage, c=core: d[s].pop(c))
                      for core in ("test", "contract", "security")]
            for name in self.merged(lane)[stage]:
                cases += [("check exit", lambda d, s=stage, n=name, v=v: d[s][n].update(exit=v))
                          for v in (1, -1, 2, False, True, 0.0, "0", None, [0])]
                cases += [("check exit", lambda d, s=stage, n=name: d[s][n].pop("exit")),
                          ("check exit", lambda d, s=stage, n=name: d[s].update({n: 0})),
                          ("check revision", lambda d, s=stage, n=name: d[s][n].pop("revision"))]
                cases += [("check revision", lambda d, s=stage, n=name, v=v: d[s][n].update(revision=v))
                          for v in (flip(good), wrong, None, good.upper(), good[:39])]
        return cases

    def test_reviewed_integration_records(self):
        for lane, rec in self.records().items():
            check.merge_record(self.merged(lane), lane, rec)
            extra = self.merged(lane)
            extra["before"]["added"] = {"exit": 0, "revision": rec["built"]}
            check.merge_record(extra, lane, rec)
            cases = self.merged_cases(lane, rec)
            self.assertGreater(len(cases), 150)
            for reason, edit in cases:
                with self.assertRaisesRegex(ValueError, "^" + reason + "$"):
                    check.merge_record(self.merged(lane, edit), lane, rec)
                # Same substitution through reviewed(), after the pin matched.
                calls = self.reject_reviewed(reason, lambda i, r, l=lane, e=edit: self.put(
                    i, r, l, "integration.json", freeze(self.merged(l, e))))
                self.assertEqual(self.own(calls, lane, dev=True),  [])
            for bad in ([], None, 0):
                with self.assertRaisesRegex(ValueError, "^integration record$"):
                    check.merge_record(bad, lane, rec)
            foreign = next(l for l in self.LANES if l != lane)
            with self.assertRaisesRegex(ValueError, "^integration identity$"):
                check.merge_record(self.merged(foreign), lane, rec)
            self.reject_reviewed("integration identity", lambda i, r, l=lane, f=foreign: self.put(
                i, r, l, "integration.json", freeze(self.merged(f))))

    def test_reviewed_review_header(self):
        flip = lambda v: v[:-1] + ("0" if v[-1] != "0" else "1")
        for lane, rec in self.records().items():
            built, merge = rec["built"], rec["merge"]
            good = self.review(lane)
            check.review_header(good, built)
            head = b"family=claude model=claude-sonnet-5-5 built_sha=" + built.encode()
            body = good.split(b"\n", 2)[2] if good.count(b"\n") > 1 else b""
            foreign = next(l for l in self.LANES if l != lane)
            for raw in (b"REJECT\n" + head + b"\n" + body, b"ACCEPT \n" + head + b"\n" + body,
                        b"accept\n" + head + b"\n" + body, b"ACCEPTED\n" + head + b"\n" + body,
                        b"\n" + good, b"ACCEPT\n", b"ACCEPT", b"", head + b"\nACCEPT\n" + body,
                        b"ACCEPT\n" + head.replace(b"claude", b"codex", 1) + b"\n" + body,
                        b"ACCEPT\n" + head.replace(b"sonnet", b"opus", 1) + b"\n" + body,
                        b"ACCEPT\n" + head.replace(b"model=", b"role=reviewer model=", 1) + b"\n",
                        b"ACCEPT\n" + head + b" role=verifier\n" + body,
                        b"ACCEPT\n" + head + b" \n" + body,
                        b"ACCEPT\n" + head.replace(built.encode(), flip(built).encode()) + b"\n",
                        b"ACCEPT\n" + head.replace(built.encode(), merge.encode()) + b"\n",
                        b"ACCEPT\n" + head.replace(built.encode(), built.upper().encode()) + b"\n",
                        b"ACCEPT\n" + head.replace(built.encode(), built[:39].encode()) + b"\n",
                        b"ACCEPT\n" + head.replace(built.encode(), b"") + b"\n",
                        self.review(foreign)):
                with self.assertRaisesRegex(ValueError, "^review header$"):
                    check.review_header(raw, built)
                self.reject_reviewed("review header", lambda i, r, l=lane, x=raw: self.put(
                    i, r, l, "review.md", x))
            for bad in (None, 0, good.decode(), bytearray(good)):
                with self.assertRaisesRegex(ValueError, "^review build$"):
                    check.review_header(bad, built)
            for bad in (None, 1, built.upper(), built[:-1], built + "0", merge.encode(), ""):
                with self.assertRaisesRegex(ValueError, "^review build$"):
                    check.review_header(good, bad)

    def test_reviewed_record_fields(self):
        flip = lambda v: v[:-1] + ("0" if v[-1] != "0" else "1")
        for lane, rec in self.records().items():
            check.review_record(rec)
            drop = lambda k: {a: b for a, b in rec.items() if a != k}
            cases = [("record fields", [rec, None, 0, [], list(rec)][i]) for i in range(1, 5)]
            cases += [("record fields", drop(k)) for k in rec]
            cases += [("record fields", {**rec, "extra": 1}), ("record fields", {**rec, "ok": True})]
            cases += [("record revisions", {**rec, k: v}) for k, v in (
                ("built", rec["merge"]), ("merge", rec["built"]), ("built", rec["built"].upper()),
                ("merge", rec["merge"][:39]), ("built", None), ("merge", 1),
                ("built", rec["built"] + "0"), ("merge", rec["merge"].encode()))]
            cases += [("record pins", {**rec, k: v}) for k in ("integration_sha256", "review_sha256")
                      for v in (rec[k].upper(), rec[k][:63], None, 7, rec[k] + "0", rec[k].encode())]
            for reason, bad in cases:
                with self.assertRaisesRegex(ValueError, "^" + reason + "$"):
                    check.review_record(bad)
                calls = self.reject_reviewed(reason, lambda i, r, l=lane, b=bad: r.update({l: b}))
                self.assertEqual(self.own(calls, lane), [])
            # Substituted record pins cannot match the authenticated bytes.
            self.reject_reviewed("record pins", lambda i, r, l=lane: r[l].update(
                review_sha256=flip(rec["review_sha256"]).upper()))

    def test_reviewed_entry_sets_and_identity(self):
        for lane, rec in self.records().items():
            names = check.REVIEWS[lane][3]
            check.entry_set(rec, names)
            foreign = next(l for l in self.LANES if l != lane)
            entries = rec["entries"]
            first = names[0]
            cases = [{k: v for k, v in entries.items() if k != n} for n in names]
            cases += [{**entries, "scripts/extra.sh": entries[first]}, {**entries, "": entries[first]},
                      {("./" + k): v for k, v in entries.items()},
                      {k.upper(): v for k, v in entries.items()}, {},
                      {**{k: v for k, v in entries.items() if k != first}, "renamed": entries[first]},
                      self.records()[foreign]["entries"], list(entries), None, 0]
            for bad in cases:
                with self.assertRaisesRegex(ValueError, "^entry set$"):
                    check.entry_set({**rec, "entries": bad}, names)
                calls = self.reject_reviewed("entry set", lambda i, r, l=lane, b=bad: r[l].update(entries=b))
                self.assertEqual(self.own(calls, lane, dev=True), [])
            flip = lambda v: v[:-1] + ("0" if v[-1] != "0" else "1")
            for name in names:
                entry = entries[name]
                swapped = next(e for n, e in entries.items() if n != name) if len(entries) > 1 else \
                    self.records()[foreign]["entries"][check.REVIEWS[foreign][3][0]]
                for bad in (swapped, None, [], 0,
                            {**entry, "checkout": None}, {**entry, "lf": None}, {**entry, "lf": []},
                            {**entry, "lf": {**entry["lf"], "sha256": flip(entry["lf"]["sha256"])}},
                            {**entry, "lf": {**entry["lf"], "sha256": entry["lf"]["sha256"].upper()}},
                            {**entry, "lf": {"bytes": entry["lf"]["bytes"]}},
                            {**entry, "lf": {**entry["lf"], "sha256": entry["checkout"]["sha256"]
                                             if entry["checkout"]["sha256"] != entry["lf"]["sha256"]
                                             else "0" * 64}}):
                    with self.assertRaisesRegex(ValueError, "^entry identity$"):
                        check.entry_set({**rec, "entries": {**entries, name: bad}}, names)
                    calls = self.reject_reviewed("entry identity", lambda i, r, l=lane, n=name, b=bad:
                                                 r[l]["entries"].update({n: b}))
                    self.assertEqual(self.own(calls, lane, dev=True), [])
                # A file and entry that agree with each other but not with the
                # independent expectation are still refused (no self-authority).
                raw = self.inputs[self.dev_path(name)][3] + b"# forged\n"
                lf = raw.replace(b"\r\n", b"\n")
                forged = {"mode": entry["mode"], "git_blob": hashlib.sha1(
                    b"blob %d\0" % len(lf) + lf).hexdigest(),
                          "checkout": {"bytes": len(raw), "sha256": sha(raw)},
                          "lf": {"bytes": len(lf), "sha256": sha(lf)}}
                def forge(inputs, records, l=lane, n=name, e=forged, d=raw):
                    records[l]["entries"][n] = e
                    self.sync(inputs, records, l, n, d)
                calls = self.reject_reviewed("entry identity", forge)
                self.assertEqual(self.own(calls, lane, dev=True), [])

    def test_reviewed_blob_substitution(self):
        for lane, rec in self.records().items():
            for name in check.REVIEWS[lane][3]:
                raw = self.inputs[self.dev_path(name)][3]
                entry = rec["entries"][name]
                wrong_mode = "100644" if entry["mode"] == "100755" else "100755"
                flip = lambda v: v[:-1] + ("0" if v[-1] != "0" else "1")
                changed = [raw + b" ", raw[:-1] + bytes([raw[-1] ^ 1]), raw[1:], raw[:-1], b"", raw * 2,
                           raw.replace(b"\r\n", b"\n") if b"\r\n" in raw else raw.replace(b"\n", b"\r\n"),
                           raw.replace(b"\r\n", b"\n", 1) if b"\r\n" in raw else raw + b"\r\n"]
                for data in changed:
                    self.assertNotEqual(data, raw)
                    lone = b"\r" in data.replace(b"\r\n", b"\n")
                    self.reject_reviewed("line endings" if lone else "blob identity",
                                         lambda i, r, l=lane, n=name, d=data: self.sync(i, r, l, n, d))
                for data in (b"\r" + raw, raw + b"\r", raw.replace(b"\n", b"\r\r\n", 1)):
                    self.reject_reviewed("line endings", lambda i, r, l=lane, n=name, d=data:
                                         self.sync(i, r, l, n, d))
                for field, value in (("mode", wrong_mode), ("mode", "100664"), ("mode", 100755),
                                     ("mode", None), ("git_blob", flip(entry["git_blob"])),
                                     ("git_blob", entry["git_blob"].upper()),
                                     ("checkout", {**entry["checkout"], "bytes": float(entry["checkout"]["bytes"])}),
                                     ("checkout", {**entry["checkout"], "bytes": entry["checkout"]["bytes"] + 1}),
                                     ("checkout", {**entry["checkout"], "sha256": flip(entry["checkout"]["sha256"])}),
                                     ("checkout", {**entry["checkout"], "extra": 1}),
                                     ("lf", {**entry["lf"], "bytes": entry["lf"]["bytes"] + 1}),
                                     ("lf", {**entry["lf"], "extra": 1}),
                                     ("extra", True)):
                    def edit(inputs, records, l=lane, n=name, f=field, v=value):
                        records[l]["entries"][n][f] = v
                        self.sync(inputs, records, l, n)
                    self.reject_reviewed("blob identity", edit)

    def test_reviewed_lanes_and_swaps(self):
        for edit in (lambda i, r: r.pop("W14-FIXTURE"), lambda i, r: r.pop("REC-06-TEMP"),
                     lambda i, r: r.clear(), lambda i, r: r.update(extra=r["W14-FIXTURE"]),
                     lambda i, r: r.update(other=r.pop("W14-FIXTURE")),
                     lambda i, r: r.update({k.lower(): r.pop(k) for k in list(r)})):
            self.assertEqual(self.reject_reviewed("lane set", edit), [])
        for bad in ([], None, 0, "x"):
            with self.assertRaisesRegex(ValueError, "^lane set$"):
                check.reviewed(bad)
        # Whole lane records swapped: each lane's own pinned reads then disagree.
        def swap(inputs, records):
            records["REC-06-TEMP"], records["W14-FIXTURE"] = records["W14-FIXTURE"], records["REC-06-TEMP"]
        with self.direct() as (inputs, _):
            records = self.records()
            swap(inputs, records)
            with self.assertRaises(AssertionError):      # replay refuses unrecorded pins
                check.reviewed(records)
        # Review and integration files exchanged between lanes, rehashed.
        def swap_files(name, reason):
            def edit(inputs, records):
                a, b = (self.inputs[self.lane_path(l, name)][3] for l in self.LANES)
                for lane, raw in zip(self.LANES, (b, a)):
                    self.put(inputs, records, lane, name, raw)
            self.reject_reviewed(reason, edit)
        swap_files("review.md", "review header")
        swap_files("integration.json", "integration identity")
        # Same bytes accepted again afterwards: no state leaks between replays.
        with self.direct():
            self.assertEqual(check.reviewed(self.records()), self.dev)

    def test_historical_manifest_pin(self):
        record = self.packet(check.W20)["historical"]
        manifest = (check.OLD / check.MANIFEST).as_posix()
        with self.direct() as (inputs, calls):
            original = inputs[manifest][3]
            source = json.loads(original)
            raw = json.dumps(dict(reversed(list(source.items()))), separators=(",", ":")).encode()
            self.assertEqual(json.loads(raw), source)
            self.assertNotEqual(raw, original)
            raw += b" " * (6051 - len(raw))
            self.assertEqual(len(raw), 6051)
            inputs[manifest] = (6051, sha(raw), True, raw)
            record["manifest_sha256"] = sha(raw)
            self.assertEqual(sha(freeze(json.loads(raw))), OLD_ID)
            self.assertEqual(record["canonical_sha256"], OLD_ID)
            with self.assertRaisesRegex(ValueError, "^historical manifest$"):
                check.historical(record)
            self.assertNotIn((check.OLD / "os-image" / GATE).as_posix(), calls)


    # --- exact-reason controls for the primitives, historical and subject guards ---
    class FakePath:
        def __init__(self, text, info, parents=(), resolved=None, anchor="D:\\"):
            self.text, self.info, self.parents, self.anchor = text, info, parents, anchor
            self.resolved = text if resolved is None else resolved

        def lstat(self):
            return self.info

        def resolve(self, strict=False):
            return self.resolved

        def __str__(self):
            return self.text

    @staticmethod
    def meta(mode=stat.S_IFREG, **change):
        fields = dict(st_dev=1, st_ino=2, st_size=3, st_mtime_ns=4, st_ctime_ns=5,
                      st_file_attributes=0, st_mode=mode, st_nlink=1)
        return SimpleNamespace(**{**fields, **change})

    def rejects(self, reason, call, *args, **kwargs):
        with self.assertRaisesRegex(ValueError, "^" + reason + "$"):
            call(*args, **kwargs)

    def test_primitive_reasons(self):
        folder, plain = self.meta(stat.S_IFDIR), self.meta()
        parents = (self.FakePath("D:\\a", folder), self.FakePath("D:\\", folder))
        good = self.FakePath("D:\\a\\f", plain, parents)
        self.assertEqual(check.inspect_path(good), (1, 2, 3, 4, 5))
        for reason, path in (
                ("drive", self.FakePath("C:\\a\\f", plain, parents, anchor="C:\\")),
                ("parent alias", self.FakePath("D:\\a\\f", plain, (
                    self.FakePath("D:\\a", folder, resolved="D:\\b"), parents[1]))),
                ("directory type", self.FakePath("D:\\a\\f", plain, (
                    self.FakePath("D:\\a", plain), parents[1]))),
                ("path alias", self.FakePath("D:\\a\\f", plain, parents, resolved="D:\\a\\g")),
                ("file type", self.FakePath("D:\\a\\f", folder, parents)),
                ("hard link", self.FakePath("D:\\a\\f", self.meta(st_nlink=2), parents)),
                ("reparse point", self.FakePath("D:\\a\\f", self.meta(st_file_attributes=1024), parents)),
                ("file id", self.FakePath("D:\\a\\f", self.meta(st_ino=0), parents))):
            self.rejects(reason, check.inspect_path, path)
        self.rejects("directory type", check.checked_meta, plain, directory=True)
        self.rejects("file type", check.checked_meta, self.meta(stat.S_IFIFO))
        self.rejects("hard link", check.checked_meta, self.meta(st_nlink=2))

        names = {"a/b", "a\\b", "a:b", "a~1", "a\0b", "a//b", "a/./b", "a./b", "a /b", "a/", "Ã©", "a/b."}
        for name in names - {"a/b"}:
            reason = ("name characters" if any(c in name for c in "\\:~\0") else
                      "name set" if not name.isascii() else "name parts")
            self.rejects(reason, check.named_path, check.OLD, name, names)
        self.rejects("name set", check.named_path, check.OLD, 5, {5})
        self.rejects("name set", check.named_path, check.OLD, "x", {"y"})
        self.assertEqual(check.named_path(check.OLD, "a/b", names), check.OLD / "a/b")

    def read_case(self, data, size, pin, *, keep=False, seen=None, after=None, moved=None):
        before = check.checked_meta(self.meta(st_size=size))
        stream = io.BytesIO(data)
        stream.fileno = lambda: 1
        fake = SimpleNamespace(open=lambda *a, **kw: stream)
        first = self.meta(st_size=size)
        stats = [seen or first, after or first]
        paths = [before, check.checked_meta(moved) if moved else before]
        with patch.object(check, "inspect_path", side_effect=paths), \
                patch.object(check.os, "fstat", side_effect=stats):
            return check.read(fake, size, pin, keep=keep)

    def test_read_reasons(self):
        abc = sha(b"abc")
        self.assertEqual(self.read_case(b"abc", 3, abc), abc)
        self.assertEqual(self.read_case(b"abc", 3, abc, keep=True), b"abc")
        for size in (0, -1, True, 3.0, "3", None):
            self.rejects("read size", self.read_case, b"abc", size, sha(b""))
        self.rejects("read size", self.read_case, b"x" * 20001, 20001, sha(b"x" * 20001), keep=True)
        self.rejects("short read", self.read_case, b"ab", 3, abc)
        self.rejects("content hash", self.read_case, b"abd", 3, abc)
        self.rejects("opened file changed", self.read_case, b"abc", 3, abc, seen=self.meta(st_ino=9))
        self.rejects("read file changed", self.read_case, b"abc", 3, abc, after=self.meta(st_ino=9))
        self.rejects("path changed", self.read_case, b"abc", 3, abc, moved=self.meta(st_mtime_ns=9))
        with patch.object(check, "inspect_path", return_value=check.checked_meta(self.meta(st_size=4))):
            self.rejects("size mismatch", check.read, SimpleNamespace(open=None), 3, abc)

    def test_measure_and_wire_reasons(self):
        with patch.object(check, "packet", side_effect=AssertionError("read reached")):
            with patch.object(sys, "platform", "linux"):
                self.rejects("interpreter", check.measure)
            with patch.object(sys, "version_info", (3, 12, 0, "final", 0)):
                self.rejects("interpreter", check.measure)
            with patch.object(check.Path, "cwd", return_value=Path("D:/elsewhere")):
                self.rejects("checkout", check.measure)
        good = self.raw
        self.rejects("contract size", check.verify_contract, b'{"a":"' + b"x" * 16400 + b'"}\n')
        for raw in (good.rstrip(), good + b"\n", good[:-1] + b"\r\n", b"{}", b'{"b":1,"a":2}\n'):
            self.rejects("contract encoding", check.verify_contract, raw)
        self.rejects("contract digest", check.verify_contract, freeze({"a": 1}) + b"\n")
        for raw in (b'{"a":{"b":0,"b":1}}', b'{"x":NaN}', b'[Infinity]'):
            with self.assertRaisesRegex(ValueError, "^(duplicate keys|json constant)$"):
                check.parse(raw)
        self.rejects("duplicate keys", check.parse, b'{"a":1,"a":1}')
        self.rejects("json constant", check.parse, b'[NaN]')

    def test_historical_reasons(self):
        record = self.packet(check.W20)["historical"]
        manifest = (check.OLD / check.MANIFEST).as_posix()
        names = list(self.files)

        def attempt(reason, edit=None, raw=None):
            bad = deepcopy(record)
            with self.direct() as (inputs, _):
                if raw is not None:
                    inputs[manifest] = (*inputs[manifest][:3], raw)
                if edit:
                    edit(bad)
                self.rejects(reason, check.historical, bad)

        attempt("historical fields", lambda r: r.update(extra=1))
        attempt("historical fields", lambda r: r.pop("bytes"))
        attempt("historical directory", lambda r: r.update(directory="D:/Plans/hexGenieOS/other"))
        attempt("historical manifest path", lambda r: r.update(manifest="D:/Plans/other.json"))
        attempt("manifest names", raw=freeze(names))
        attempt("manifest names", raw=freeze({**self.files, names[0].upper(): "0" * 64}))
        attempt("historical names", lambda r: r.update(files=names))
        attempt("historical names", lambda r: r["files"].pop(names[0]))
        attempt("historical sizes", lambda r: r["files"][names[0]].update(extra=1))
        attempt("historical sizes", lambda r: r["files"][names[0]].update(bytes=float(r["files"][names[0]]["bytes"])))
        attempt("historical sizes", lambda r: r.update(bytes=None))
        attempt("historical total", lambda r: r.update(bytes=r["bytes"] + 1))
        attempt("historical total", lambda r: r["files"][names[0]].update(
            bytes=r["files"][names[0]]["bytes"] + 1))

    def test_comparison_reasons(self):
        claim = self.result["hypothetical_gate_only"]
        extra = {**self.dev, "scripts/extra.sh": "0" * 64}
        self.rejects("comparison overlap", check.comparison, self.files, extra, claim)
        moved = {k: v for k, v in self.dev.items() if k != ATTR}
        self.rejects("comparison overlap", check.comparison, self.files, {**moved, "scripts/x": "0" * 64}, claim)
        self.rejects("comparison overlap", check.comparison, self.files, moved, claim)
        self.rejects("comparison change", check.comparison, self.files, {**self.dev, GATE: self.files[GATE]}, claim)
        self.rejects("comparison change", check.comparison, self.files, {**self.dev, ATTR: self.files[ATTR]}, claim)
        self.assertEqual(check.comparison(self.files, self.dev, claim), claim)

    def test_subject_reasons(self):
        packet = self.packet(check.S09)
        binding = (check.OLD / check.BINDING).as_posix()
        rows = {d["file"]: d for d in json.loads(self.inputs[binding][3])}
        for key, filename in check.INVENTORIES.items():
            gate = packet["gates"][key]
            check.verify_subject(key, deepcopy(rows[filename]), gate)
            for value in (False, 1, "true", None):
                bad = {**rows[filename], "valid_json": value}
                self.rejects("binding type", check.verify_subject, key, bad, gate)
            self.rejects("binding type", check.verify_subject, key, {**rows[filename], "source_type": "file"}, gate)
            for value in (float(gate["components"]), str(gate["components"]), None):
                self.rejects("component count", check.verify_subject, key,
                             {**rows[filename], "artifact_count": gate["components"]}, {**gate, "components": value})
            meta = {**rows[filename]["source_metadata"], "extra": 1}
            self.rejects("image fields", check.verify_subject, key, {**rows[filename], "source_metadata": meta}, gate)
            lost = {k: v for k, v in rows[filename]["source_metadata"].items() if k != "tags"}
            self.rejects("image fields", check.verify_subject, key, {**rows[filename], "source_metadata": lost}, gate)
        # Three identical subject identities are refused even if each row agrees.
        same = {k: (check.IMAGES["os"][0], *v[1:]) for k, v in check.IMAGES.items()}
        details = []
        for filename in check.INVENTORIES.values():
            row = deepcopy(rows[filename])
            row["source_id"] = same["os"][0]
            row["source_metadata"]["manifestDigest"] = "sha256:" + same["os"][0]
            details.append(row)
        with self.direct() as (inputs, _), patch.object(check, "IMAGES", same):
            inputs[binding] = (*inputs[binding][:3], freeze(details))
            self.rejects("subject identities", check.subjects, packet)
        # Receipt path and evidence path set are separate guards.
        self.rejects_subjects(packet, "S0-09 receipt", receipt="D:/Plans/hexGenieOS/receipts/other.json")
        bad = deepcopy(packet)
        bad["files"].append(deepcopy(bad["files"][0]))
        self.rejects_subjects(bad, "evidence paths")
        bad = deepcopy(packet)
        bad["files"] = [e for e in bad["files"] if e is not bad["files"][0]] + [
            {**deepcopy(bad["files"][0]), "path": "evidence/extra.json"}]
        self.rejects_subjects(bad, "evidence paths")

    def rejects_subjects(self, packet, reason, **change):
        with self.direct():
            self.rejects(reason, check.subjects, {**packet, **change})

    def test_zz_guard_omissions(self):
        # Every require() guard in the trusted checker, and each conjunct of it, is
        # made vacuous one at a time in a private in-memory copy. The retained
        # negative tests above must then fail. The live checker is never altered.
        own = "test_zz_guard_omissions"
        names = [n for n in unittest.defaultTestLoader.getTestCaseNames(Security) if n != own]
        module = sys.modules[__name__]
        caught, missed = [], []
        for label, mutant in guard_mutants(SCRIPT.read_bytes().decode("utf-8")):
            result = unittest.TestResult()
            with patch.object(module, "check", mutant), \
                    patch.object(sys, "stdout", SimpleNamespace(buffer=io.BytesIO())):
                for name in names:
                    Security(name).run(result)
            found = [t.id().rsplit(".", 1)[1] for t, _ in result.failures + result.errors]
            if label == "control":
                self.assertEqual(found, [])
            elif found:
                caught.append((label, sorted(set(found))))
            else:
                missed.append(label)
        for label, found in caught:
            print("omitted", label, "-> caught by", ",".join(found))
        for label in missed:
            print("omitted", label, "-> NOT CAUGHT")
        print(f"guard omissions: {len(caught) + len(missed)} mutants, {len(caught)} caught, "
              f"{len(missed)} missed")
        self.assertEqual(missed, [])


if __name__ == "__main__":
    suites = {"test": Complete, "contract": Contract, "security": Security}
    if len(sys.argv) != 2 or sys.argv[1] not in suites:
        sys.exit("expected test, contract or security")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(suites[sys.argv[1]])
    sys.exit(0 if unittest.TextTestRunner(verbosity=2, stream=sys.stdout).run(suite).wasSuccessful() else 1)
