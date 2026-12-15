"""python -IB scaffold/runner/test_data_primitives.py test|contract|security"""
import csv
import hashlib
import io
import json
import os
import re
import secrets
import statistics
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W08-DATA/a1"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
CATALOG = BASE / "catalog/HIVE_catalog_620_flagged_v2.csv"
SHOP = BASE / "evals/hive_sql/data/shop.sqlite"
SHOP_SHA = "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392"
IDS = dict(data_csv="HIVE-070", data_json="HIVE-070", data_active="HIVE-141",
           data_shop="HIVE-143", data_validate="HIVE-145", data_join="HIVE-146", data_summary="HIVE-147")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pins():
    assert Path(__file__).resolve() == BASE / "scaffold/runner/test_data_primitives.py"
    assert PACKET.resolve() == PACKET and not (LEDGER / "STOP").exists() and not (PACKET / "STOP").exists()
    raw = (LEDGER / "packets/W05/a1/s9-dbos-preflight.json").read_bytes()
    assert sha(raw) == "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"
    proof = json.loads(raw)
    assert Path(sys.executable) == PYTHON == PYTHON.resolve() == Path(proof["python"])
    assert proof["interpreter_sha256"] == "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082"
    assert sha(PYTHON.read_bytes()) == proof["interpreter_sha256"]
    assert sha((BASE / "requirements.lock").read_bytes()) == proof["lock_sha256"]
    assert all(sha((PYTHON.parents[1] / "Lib/site-packages" / name / "RECORD").read_bytes()) == item["record_hash"]
               for name, item in proof["records"].items())
    assert sha(SHOP.read_bytes()) == SHOP_SHA
    assert sha(CATALOG.read_bytes()) == "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae"
    for path, digest in (
        ("scaffold/runner/stage_receipt.py", "4299d4f944b40d5b6512640a96e98bd8b0d83eff2c0f8a5dfdd1736b8f291037"),
        ("scaffold/runner/file_primitives.py", "ee9b79105e7daa3847e41b335aa213274d4a7099aae9ffd239cd72e9cc4df2c1"),
        ("evals/hive_sql/sqlcheck.py", "f238c18a5785de9ac762baa4a0c853e315d2a9da8e712b7316678bd08ad840ac"),
    ):
        data = (BASE / path).read_bytes()
        if path.endswith("/file_primitives.py"):
            data = data.replace(b"\r\n", b"\n")
        assert sha(data) == digest


def launch(group):
    """W04 isolated launcher. Only known test names and line numbers escape the child."""
    assert Path.cwd().resolve() == BASE
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="data-") as tmp:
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
        output = result.stdout.decode("ascii", errors="replace").splitlines()
        for line in output:
            if re.fullmatch(r"(?:PASS|FAIL) test_[a-z_]+(?: at [0-9]+)?", line):
                print(line)
        assert result.returncode == 0 and not result.stderr and output == ["PASS " + name for name in names]
    assert not Path(tmp).exists()


def encode(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode("ascii")


def payload(rows):
    return encode([dict(customer_id=k, order_count=n, tier=t) for k, n, t in rows])


def tables(customers, orders):
    return encode(dict(customers=[dict(customer_id=k, tier=t) for k, t in customers],
                       orders=[dict(order_id=i, customer_id=k) for i, k in orders]))


def child(prefix):
    directory = Path.cwd() / (prefix + "-" + secrets.token_hex(8))
    directory.mkdir()
    return directory


def approval(op="data_shop", raw=b""):
    directory = child("data")
    req = dict(work_id="HX-W08", operation=op, capability=IDS[op])
    digest = sha(encode(dict(scope=directory.name, request=req, payload_sha256=sha(raw),
                             fixture=SHOP_SHA if op == "data_shop" else None)))
    assert d.input_digest(directory, req, raw) == digest
    return req, stage.Grant("HX-W08", op, directory / "result", digest, time.time_ns() + 60_000_000_000)


def bind(grant):
    return host.bind_data(directory=grant.destination.parent, grant=grant)


def run(op="data_shop", raw=b""):
    req, grant = approval(op, raw)
    return bind(grant)(req, raw)


ROWS = ((7, 2, None), (1, 0, "basic"), (3, 2, "plus"), (2, 1, None))
CSV = b"customer_id,order_count,tier\n7,2,\n1,0,basic\n3,2,plus\n2,1,\n"


class Workflow(unittest.TestCase):
    def replay(self, op, raw, expected=None):
        req, grant = approval(op, raw)
        submit = bind(grant)
        with patch.object(host._gateway, "decide", wraps=host._gateway.decide) as decisions:
            answer = submit(req, raw)
            self.assertIs(type(answer), d.Result)
            self.assertEqual((answer.capability, answer.operation), (IDS[op], op))
            if expected is not None:
                self.assertEqual(answer.value, expected)
                if type(expected) is tuple:
                    self.assertEqual(encode(answer.value), encode(expected))
            self.assertEqual(submit(dict(reversed(list(req.items()))), raw), answer)
            self.assertEqual(decisions.call_count, 2)
            for call in decisions.call_args_list:
                self.assertEqual(call.args, (dict(kind="PERMISSION_CHECK", tool=op, allowed_tools=[op],
                                                  path=str(grant.destination), allowed_roots=[str(grant.destination.parent)],
                                                  input_digest=grant.input_digest),))
        self.assertFalse(any(grant.destination.parent.iterdir()))
        return answer.value

    def test_public_workflow(self):
        before = (SHOP.stat().st_ino, SHOP.stat().st_mtime_ns, sha(SHOP.read_bytes()))
        with patch.object(sqlcheck, "run_readonly", wraps=sqlcheck.run_readonly) as owner:
            pairs = self.replay("data_shop", b"")
            self.assertEqual(owner.call_count, 6)
            self.assertTrue(all(c.args[0] == SHOP and c.args[1].startswith("SELECT ")
                                and ";" not in c.args[1] for c in owner.call_args_list))
        self.assertEqual((SHOP.stat().st_ino, SHOP.stat().st_mtime_ns, sha(SHOP.read_bytes())), before)
        self.assertTrue(all(type(v) is int for pair in pairs for v in pair))
        self.assertEqual(len(set(k for k, _ in pairs)), 40)
        self.assertEqual(pairs, tuple(sorted(pairs, key=lambda row: (-row[1], row[0]))))
        rows = tuple((k, n, None) for k, n in pairs)
        self.assertEqual(self.replay("data_validate", payload(rows), rows), rows)
        raw = payload(tuple(reversed(rows)))
        active = self.replay("data_active", raw, tuple(row for row in rows if row[1] > 0))
        self.assertEqual(len(active), 34)
        self.replay("data_summary", raw, d.Summary(40, 120, 6, 0, 7, Fraction(3), Fraction(3)))
        self.replay("data_json", self.replay("data_csv", raw), raw)

    def test_typed_roundtrip_and_aggregates(self):
        raw = payload(ROWS)
        self.replay("data_json", self.replay("data_csv", raw, CSV), raw)
        self.replay("data_active", raw, (ROWS[2], ROWS[0], ROWS[3]))
        self.replay("data_active", payload(((1, 0, None),)), ())
        for subset in (ROWS, ROWS[1:], ROWS[2:3]):
            values = [Fraction(n) for _, n, _ in subset]
            answer = self.replay("data_summary", payload(subset),
                                 d.Summary(len(values), sum(values), values.count(0), min(values), max(values),
                                           statistics.mean(values), statistics.median(values)))
            self.assertIs(type(answer.mean), Fraction)
            self.assertIs(type(answer.median), Fraction)

    def test_deduplicated_join(self):
        customers = [(3, None), (2, "basic"), (3, None), (5, "plus")]
        orders = [(7, 3), (2, 3), (7, 3), (1, 5)]
        joined = self.replay("data_join", tables(customers, orders), ((2, 0, "basic"), (3, 2, None), (5, 1, "plus")))
        self.assertEqual(len(joined), len(set(customers)))
        self.assertEqual(sum(n for _, n, _ in joined), len(set(orders)))
        self.replay("data_join", tables(customers, []), ((2, 0, "basic"), (3, 0, None), (5, 0, "plus")))

    def test_bounds(self):
        rows = tuple((999999 - i, 256, "basic") for i in range(256))
        self.replay("data_validate", payload(rows).ljust(65536), rows)
        self.replay("data_join", tables([(1, None)], [(i + 1, 1) for i in range(256)]), ((1, 256, None),))


class Contract(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual(d.OPERATIONS, IDS)
        rows = csv.DictReader(io.StringIO(CATALOG.read_text(encoding="utf-8-sig")))
        self.assertEqual(sorted(row["id"] for row in rows if row["family"] == "data" and row["id"] in IDS.values()),
                         sorted(set(IDS.values())))
        self.assertTrue(set(files.OPERATIONS).isdisjoint(IDS))

    def test_incumbent_file_fallback(self):
        # A separate, independently approved W08-FILES operation for the same host.
        directory = child("files")
        (directory / "source").mkdir()
        manifest = ()
        req = dict(work_id="HX-W08", operation="file_list", capability="HIVE-021", argument="")
        grant = stage.Grant("HX-W08", "file_list", directory / "result",
                            files.input_digest(directory, manifest, req), time.time_ns() + 10**10)
        submit = host.bind_files(directory=directory, grant=grant, manifest=manifest)
        self.assertRaises(ValueError, bind, grant)
        self.assertEqual(submit(approval()[0]), "denied")
        self.assertEqual(submit(req), files.Result("HIVE-021", "file_list", ()))
        self.assertFalse(grant.destination.exists())

    def test_independent_sql_comparison(self):
        # Corrupt one observation at a time. The other queries still use the real owner.
        real = sqlcheck.run_readonly
        inner = []

        def omit_zero(pairs):
            inner.extend(row for row in pairs if row[1])
            return inner

        for index, mutate in (
            (0, omit_zero), (0, lambda rows: rows + [rows[-1]]),
            (0, lambda rows: [[k, n or 1] for k, n in rows]),  # COUNT(*) on a left join
            (0, lambda rows: sorted(rows, key=lambda r: (-r[1], -r[0]))),
            (0, lambda rows: [[k, float(n)] for k, n in rows]),
            (0, lambda rows: [[k, n or False] for k, n in rows]),
            (0, lambda rows: [[k, n or None] for k, n in rows]),
            (1, lambda rows: rows + [rows[0]]), (2, lambda rows: rows + [rows[-1]]),
            (2, lambda rows: [[i, 999999] for i, k in rows]), (2, lambda rows: rows[:-1]),
        ):
            def corrupt(path, sql):
                rows = real(path, sql)
                return mutate(rows) if owner.call_count == index + 1 else rows

            with patch.object(sqlcheck, "run_readonly", side_effect=corrupt) as owner:
                self.assertEqual(run(), "denied")
                self.assertGreater(owner.call_count, index)
        self.assertEqual(len(inner), 34)

    def test_schema_and_join_refusals(self):
        for rows in ((), ROWS * 2, ((1, 257, None),), ((0, 0, None),), ((1, -1, None),),
                     ((1, 1.0, None),), ((1, "0", None),), ((2, None, None),),
                     ((1, True, None),), ((1, 0, "null"),), ((True, 0, 1),), ((1000000, 0, None),),
                     tuple((i + 1, 1, None) for i in range(257))):
            self.assertEqual(run("data_validate", payload(rows)), "denied")
        good = [(1, None), (2, "basic")]
        for customers, orders in (([], []), (good, [(3, 4)]), (good, [(3, 1), (3, 2)]),
                                  (good + [(1, "plus")], []), (good, [(True, 1)]), (good, [(1, True)]),
                                  (good, [(1, None)]), (good, [(3, 1)] * 257)):
            self.assertEqual(run("data_join", tables(customers, orders)), "denied")

    def test_conversion_drift(self):
        with patch.object(d, "_to_csv", return_value=CSV.replace(b"7,2,\n", b"7,2,plus\n")):
            self.assertEqual(run("data_csv", payload(ROWS)), "denied")
        for changed in (ROWS[:-1], ROWS[:-1] + ((2, True, None),), ROWS[:-1] + ((2, 1.0, None),)):
            with patch.object(d, "_csv_rows", return_value=changed):
                self.assertEqual(run("data_csv", payload(ROWS)), "denied")

    def test_grant_and_payload_binding(self):
        raw = payload(ROWS)
        req, grant = approval("data_validate", raw)
        for update in (dict(operation="file_list"), dict(operation="stage_receipt"), dict(work_id="../bad"),
                       dict(expires_ns=True), dict(expires_ns=0), dict(input_digest="bad"),
                       dict(vault_ref="vault:stage:1"), dict(destination=grant.destination.with_name("other"))):
            self.assertRaises(ValueError, bind, replace(grant, **update))
        with patch.object(host._gateway, "decide") as gateway, patch.object(d, "_transform") as transform:
            self.assertEqual(bind(grant)(req, raw + b" "), "denied")
            for update in (dict(operation="data_summary"), dict(work_id="HX-OTHER"), dict(input_digest="0"*64),
                           dict(destination=child("data") / "result")):
                changed = replace(grant, **update)
                forged = dict(req, operation=changed.operation, work_id=changed.work_id, capability=IDS[changed.operation])
                self.assertEqual(bind(changed)(forged, raw), "denied")
            gateway.assert_not_called()
            transform.assert_not_called()


class Security(unittest.TestCase):
    def test_untrusted_envelope(self):
        req, grant = approval()
        submit = bind(grant)

        calls = []

        class Trap(str):
            def __eq__(self, other):
                calls.append(1)
                raise AssertionError

        with patch.object(host._gateway, "decide") as gateway, patch.object(d, "_fixture") as fixture:
            for bad in (None, {}, dict(req, operation=Trap("data_shop")), dict(req, work_id="HX-OTHER"),
                        dict(req, operation="data_join"), dict(req, capability="HIVE-070"),
                        dict(req, path=str(SHOP)), dict(req, grant=grant), dict(req, expected=[]),
                        dict(req, sql="SELECT 1"), dict(req, receipt="NOT_RUN"), dict(req, root="..")):
                self.assertEqual(submit(bad), "denied")
            for raw in (bytearray(), b"x" * 65537, b"SELECT 1", b"UPDATE orders SET id=0", b"file:other.sqlite"):
                self.assertEqual(submit(req, raw), "denied")
                if type(raw) is bytes:
                    self.assertEqual(run("data_shop", raw), "denied")
            gateway.assert_not_called()
            fixture.assert_not_called()
            self.assertFalse(calls)

    def test_invalid_text_and_formula_cells(self):
        raw = payload(ROWS)
        for bad in (b"", b"\xff", b"[" * 2048, raw + b"[]", raw.replace(b"2,", b"2.0,"),
                    raw.replace(b"2,", b"2e0,"), raw.replace(b"0,", b"NaN,"),
                    raw.replace(b"0,", b"Infinity,"), raw.replace(b"null", b'""'),
                    raw.replace(b'"customer_id"', b'"unexpected"'), raw.replace(b"{", b'{"customer_id":7,'),
                    raw.replace(b"{", b'{"extra":true,'), raw.ljust(65537)):
            self.assertEqual(run("data_csv", bad), "denied")
        for bad in (CSV[:-1], CSV + b"\n", CSV.replace(b"7,", b"07,"), CSV.replace(b"7,", b'"7",'),
                    CSV.replace(b"2,", b"2.0,"), CSV.replace(b"plus", b"null"), CSV + b"1,0,\n",
                    CSV.replace(b"tier", b"customer_id"), CSV + b'3,1,"plus\n', CSV.replace(b",basic", b"")):
            self.assertEqual(run("data_json", bad), "denied")
        with patch.object(d, "_to_csv") as writer:
            for text in ("=1+1", "+123", "-2", "@sum", "\t=1", " +2", "\r=1", "=CANARY()"):
                self.assertEqual(run("data_csv", payload(((1, 1, text),))), "denied")
                self.assertEqual(run("data_json", CSV.replace(b"basic", text.encode())), "denied")
            writer.assert_not_called()

    def test_decision_before_access(self):
        req, grant = approval()
        submit = bind(grant)
        real = host._gateway.decide
        with patch.object(d, "_fixture") as fixture, patch.object(sqlcheck, "run_readonly") as owner:
            for changes in (dict(kind="MODEL_ROUTE"), dict(outcome="DENY"), dict(outcome="UNKNOWN"),
                            dict(inputs_sha256="a" * 64), dict(policy_version=True), dict(policy_version=2)):
                with patch.object(host._gateway, "decide", side_effect=lambda c: replace(real(c), **changes)):
                    self.assertEqual(submit(req), "denied")
            with patch.object(host._gateway, "decide", side_effect=[None, {"outcome": "ALLOW"}, RuntimeError()]):
                for _ in range(3):
                    self.assertEqual(submit(req), "denied")
            with patch.object(host, "_gateway") as impostor:
                self.assertEqual(submit(req), "denied")
                impostor.decide.assert_not_called()

            def revoke(check):
                answer = real(check)
                grant.revoke()
                return answer

            with patch.object(host._gateway, "decide", side_effect=revoke):
                self.assertEqual(submit(req), "denied")
            self.assertRaises(ValueError, bind, grant)
            fixture.assert_not_called()
            owner.assert_not_called()

    def test_stop_expiry_and_scope(self):
        req, grant = approval()
        submit = bind(grant)
        with patch.object(d, "_fixture") as fixture:
            with patch.object(stage.time, "time_ns", return_value=grant.expires_ns):
                self.assertEqual(submit(req), "denied")
            with patch.object(d.time, "monotonic_ns", side_effect=(0, 10**10)):
                self.assertEqual(submit(req), "denied")
            with patch.object(files, "LEDGER_STOP", Path.cwd() / "policy.yaml"):
                self.assertEqual(submit(req), "denied")
            stop = Path.cwd() / "STOP"
            stop.touch(exist_ok=False)
            try:
                self.assertEqual(submit(req), "denied")
            finally:
                stop.unlink()
            grant.destination.touch(exist_ok=False)
            self.assertEqual(submit(req), "denied")
            self.assertRaises(ValueError, bind, grant)
            self.assertEqual(grant.destination.read_bytes(), b"")
            fixture.assert_not_called()

    def test_policy_and_workspace_identity(self):
        req, grant = approval()
        submit = bind(grant)
        real = files._regular
        policy = Path.cwd() / "policy.yaml"

        def replacement(path, limit):
            identity = real(path, limit)
            return (identity[0], identity[1] + 1, *identity[2:]) if path == policy else identity

        with patch.object(d, "_fixture") as fixture:
            with patch.object(files, "_regular", side_effect=replacement):
                self.assertEqual(submit(req), "denied")
            directory = grant.destination.parent
            directory.rename(directory.with_name("old-" + directory.name))
            directory.mkdir()
            self.assertEqual(submit(req), "denied")
            fixture.assert_not_called()

    def test_sidecar_refusal(self):
        real = Path.lstat
        for suffix in ("-wal", "-journal", "-shm"):
            def sidecar(path):
                return real(SHOP) if path == SHOP.with_name(SHOP.name + suffix) else real(path)

            with patch.object(Path, "lstat", sidecar), patch.object(sqlcheck, "run_readonly") as owner:
                self.assertEqual(run(), "denied")
                owner.assert_not_called()

    def test_fixture_pin_and_abort(self):
        req, grant = approval()
        submit = bind(grant)
        read = files._read

        def damaged(path, identity):
            return b"wrong" if path == SHOP else read(path, identity)

        with patch.object(files, "_read", side_effect=damaged), patch.object(sqlcheck, "run_readonly") as owner:
            self.assertEqual(submit(req), "denied")
            owner.assert_not_called()
        real = sqlcheck.run_readonly
        for abort_after in (1, 3):
            req, grant = approval()

            def interrupt(path, sql):
                rows = real(path, sql)
                if owner.call_count == abort_after:
                    grant.revoke()
                return rows

            with patch.object(sqlcheck, "run_readonly", side_effect=interrupt) as owner:
                self.assertEqual(bind(grant)(req), "denied")
                self.assertEqual(owner.call_count, abort_after)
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
        assert sys.argv[2:] == ["--child"] and here == here.resolve() == Path(os.environ["HIVE_STATE_DIR"])
        assert here.parent == PACKET and re.fullmatch("data-[a-z0-9_]{8}", here.name) and not any(here.iterdir())
        sys.path.insert(0, str(BASE))
        from evals.hive_sql import sqlcheck
        from scaffold.runner import data_primitives as d, file_primitives as files, stage_receipt as stage

        with (here / "policy.yaml").open("xb") as policy:
            policy.write(b"policy_version: 1\n")
        host = d.DataHost(here)
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(GROUPS[group])
        assert suite.countTestCases()
        for case in suite:
            assert not (LEDGER / "STOP").exists() and not (PACKET / "STOP").exists()
            result = unittest.TestResult()
            case.run(result)
            if not result.wasSuccessful() or result.skipped or result.testsRun != 1:
                trace = (result.failures + result.errors + [(None, "")])[0][1]
                lines = re.findall(r"test_data_primitives.py.*, line ([0-9]+)", trace)
                print("FAIL", case._testMethodName, "at", lines[-1] if lines else "0")
                raise SystemExit(1)
            print("PASS", case._testMethodName)
        pins()
