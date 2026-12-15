"""Offline W08 integration tests. Fixed public and synthetic cases only."""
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
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W08/a1"
RUNNER = BASE / "scaffold/runner"
SYSTEM = Path("C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe")
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
SHOP = BASE / "evals/hive_sql/data/shop.sqlite"
SHOP_SHA = "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392"
CATALOG = BASE / "catalog/HIVE_catalog_620_flagged_v2.csv"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def wire(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def checked(path, digest):
    assert path.resolve(strict=True) == path and path.stat().st_size <= 8_388_608
    raw = path.read_bytes()
    assert sha(raw) == digest
    return raw


def stopped():
    return any(os.path.lexists(p / "STOP") for p in (BASE, LEDGER, PACKET))


def pins():
    assert not stopped() and PACKET.resolve(strict=True) == PACKET
    assert Path(__file__).resolve() == RUNNER / "test_native_workflow.py"
    checked(SYSTEM, "5f7b89a612c9b8af1d6456cdfcd1dbe5ca630849e79aebced9bee9a6694952ec")
    pre = json.loads(checked(LEDGER / "packets/W05/a1/s9-dbos-preflight.json",
                             "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"))
    assert Path(pre["python"]) == PYTHON and pre["records"]
    checked(PYTHON, pre["interpreter_sha256"])
    checked(BASE / "requirements.lock", pre["lock_sha256"])
    for name, record in pre["records"].items():
        checked(PYTHON.parents[1] / "Lib/site-packages" / name / "RECORD", record["record_hash"])
    checked(SHOP, SHOP_SHA)
    checked(SHOP.parents[1] / "sqlcheck.py", "f238c18a5785de9ac762baa4a0c853e315d2a9da8e712b7316678bd08ad840ac")
    checked(CATALOG, "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae")
    prior = json.loads(checked(PACKET / "s9-file-scope.json",
                               "4149338ef20c7b47c539ccf2f3693479ab95c25f53c90f5b664b615516885bd7"))
    for name, digest in prior["checked_files"].items():
        checked(BASE / name, digest)
    # Pin the approved modules and their separate test fixtures before importing either.
    for name, digest in (
        ("file", "5d009c7cf1e0233c9442baa2c05d30fbf7bdd8912348b3aa33b70ff6eac48cec"),
        ("data", "9f9e95ff79236e478f9c49e563b3544fa7c28612f85259f02a2f3effacd09721"),
        ("media", "6169d07424f855687bd741ece44c5c263be9da0156e832996ec8bef1f1d9521c"),
        ("pdf", "d66195d6739ae18ad1799cff0c6a532fb0f1f690de2e03725fd2bc0a8958d13f"),
        ("tool", "25bc88320f26533e538c64096e4f4f6b3bef21dc6e0584a6d931fca76f2560ee"),
        ("test_file", "7cb5f83308576608185d7e8c108a32ed222259d666ab16938085c2ed684a87ab"),
        ("test_data", "7df134acfec58a410014b6824b024ac433f9384bf549282441f79d283855f513"),
        ("test_media", "dd6b931e180923f8ccd408daaacbf7387ca7e50520c4fc2edf99f61b119ee2f4"),
        ("test_pdf", "08a639f2a39e2c8e96dfc11a734c8449a5206dd1a4b55f4196528e1ed1fb2097"),
        ("test_tool", "ecde236cf8df660f00803e66cc7c80de1536aeec67a0bd7d0a42f9ab65914582"),
    ):
        checked(RUNNER / (name + "_primitives.py"), digest)


def environment(tmp):
    env = dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                         "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "HIVE_STATE_DIR"), str(tmp))
    env.update(SystemRoot=r"C:\Windows", WINDIR=r"C:\Windows", SYSTEMDRIVE="C:", OS="Windows_NT",
               PROCESSOR_ARCHITECTURE="AMD64", PATH=str(PYTHON.parent) + r";C:\Windows\System32",
               DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true",
               PYTHONDONTWRITEBYTECODE="1")
    return env


def scope(prefix):
    assert not stopped()
    folder = Path.cwd() / (prefix + "-" + secrets.token_hex(8))
    folder.mkdir()
    return folder


def grant_for(request, destination, digest, ttl=60_000_000_000):
    return stage.Grant(request["work_id"], request["operation"], destination, digest, time.time_ns() + ttl)


def permitted(grant, submit, *args):
    """Observe the original gateway at use, including replay. Never replace a binding or decision."""
    assert not stopped()
    path, op = grant.destination, grant.operation
    with patch.object(host._gateway, "decide", wraps=host._gateway.decide) as seen:
        result = submit(*args)
    seen.assert_called_once_with(dict(kind="PERMISSION_CHECK", tool=op, allowed_tools=[op], path=str(path),
                                      allowed_roots=[str(path.parent)], input_digest=grant.input_digest))
    return result


def answer(module, request, grant, submit, *args):
    result = permitted(grant, submit, request, *args)
    assert type(result) is module.Result
    assert (result.operation, result.capability) == (request["operation"], request["capability"])
    assert not grant.destination.exists()
    grant.revoke()
    assert submit(request, *args) == "denied"
    return result.value


def data_step(work, op, approved=b"", actual=b""):
    folder = scope("data")
    request = dict(operation=op, capability=data_tests.IDS[op], work_id=work)
    grant = grant_for(request, folder / "result", data.input_digest(folder, request, approved))
    submit = host.bind_data(directory=folder, grant=grant)
    return answer(data, request, grant, submit, actual)


def pdf_step(work, op, approved, actual):
    folder = scope("pdf")
    request = dict(operation=op, capability=pdf_tests.IDS[op], work_id=work)
    create = op == "pdf_create"
    expected = dict(request, pages=approved) if create else request
    docs = () if create else (approved,)
    grant = grant_for(request, folder / "result", pdf.input_digest(folder, expected, docs))
    submit = host.bind_pdf(directory=folder, grant=grant)
    return answer(pdf, dict(request, pages=actual) if create else request, grant, submit, () if create else (actual,))


def bind_archive(work, op, approved, actual):
    folder = scope("files")
    request = dict(operation=op, capability=file_tests.IDS[op], work_id=work, argument="")
    manifest = tuple((name, sha(raw)) for name, raw in approved)
    source = folder / "source"
    source.mkdir()
    for (name, _), (observed, raw) in zip(approved, actual, strict=True):
        assert observed == name
        with (source / name).open("xb") as f:
            f.write(raw)
    grant = grant_for(request, folder / "result", files.input_digest(folder, manifest, request))
    return request, grant, host.bind_files(directory=folder, grant=grant, manifest=manifest)


def archive_step(work, op, approved, actual):
    request, grant, submit = bind_archive(work, op, approved, actual)
    result = answer(files, request, grant, submit)
    assert all((grant.destination.parent / "source" / name).read_bytes() == raw for name, raw in approved)
    return result


def reference_pairs(sample):
    """No join or grouped count here. Count the base records independently."""
    if sample == "changed":
        counts = [n for n in range(8) for _ in range(n + 1)]
        pairs = list(enumerate(counts, 1))
    else:
        assert sample == "public" and not stopped()
        checked(SHOP, SHOP_SHA)
        assert not any(os.path.lexists(str(SHOP) + suffix) for suffix in ("-wal", "-shm", "-journal"))
        customers = sqlcheck.run_readonly(SHOP, "SELECT id FROM customers ORDER BY id LIMIT 257")
        orders = sqlcheck.run_readonly(SHOP, "SELECT customer_id, id FROM orders ORDER BY id LIMIT 257")
        checked(SHOP, SHOP_SHA)
        assert len(customers) == len({k for k, in customers}) == 40
        assert len(orders) == len({i for _, i in orders}) == 120
        totals = Counter(k for k, _ in orders)
        pairs = [(k, totals[k]) for k, in customers]
        assert sum(n for _, n in pairs) == len(orders)
    return tuple(sorted(pairs, key=lambda row: (-row[1], row[0])))


def typed(pairs):
    return wire([dict(customer_id=k, order_count=n, tier=None) for k, n in pairs])


def index_csv(freq):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(("page", "bar", "orders", "customers"))
    for order, count in enumerate(freq):
        page, bar = divmod(order, 4)
        writer.writerow((page + 1, bar + 1, order, count))
    return out.getvalue().encode("ascii")


def page_streams(raw, pages):
    """Validate this exact two-page profile by following the tree and checking every byte."""
    assert type(raw) is bytes and len(raw) <= 4096
    source = io.BytesIO(raw)
    assert source.readline() == b"%PDF-1.4\n"
    offsets = []

    def line(expected):
        assert source.readline() == expected + b"\n"

    def obj(number):
        offsets.append(source.tell())
        line(b"%d 0 obj" % number)

    obj(1)
    line(b"<< /Type /Catalog /Pages 2 0 R >>")
    line(b"endobj")
    obj(2)
    line(b"<< /Type /Pages /Count 2 /Kids [3 0 R 5 0 R] >>")
    line(b"endobj")
    streams = []
    for number, bars in zip((3, 5), pages, strict=True):
        obj(number)
        line(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 72 72] /Resources << >> /Contents %d 0 R >>" % (number + 1))
        line(b"endobj")
        obj(number + 1)
        length = re.fullmatch(rb"<< /Length ([1-9][0-9]) >>\n", source.readline())
        assert length
        line(b"stream")
        stream = source.read(int(length[1]))
        expected = b"0 g\n" + b"".join(b"%d 12 9 %d re f\n" % (x, 6 * count)
                                       for x, count in zip((9, 24, 39, 54), bars, strict=True))
        assert stream == expected
        streams.append(stream)
        line(b"")
        line(b"endstream")
        line(b"endobj")
    start = source.tell()
    line(b"xref")
    line(b"0 7")
    line(b"0000000000 65535 f ")
    for offset in offsets:
        line(b"%010d 00000 n " % offset)
    line(b"trailer")
    line(b"<< /Size 7 /Root 1 0 R >>")
    line(b"startxref")
    line(str(start).encode())
    line(b"%%EOF")
    assert source.read() == b""
    return streams


@dataclass(frozen=True)
class Report:
    table: bytes
    index: bytes
    chart: bytes
    archive: bytes

    def members(self):
        return (("chart.pdf", self.chart), ("index.csv", self.index), ("orders.csv", self.table))


class Trial:
    """Trusted local test. Derive approvals before any producer response."""
    def __init__(self, sample):
        self.sample = sample
        self.pairs = reference_pairs(sample)
        self.payload = typed(self.pairs)
        counts = [n for _, n in self.pairs]
        assert all(type(n) is int and 0 <= n <= 7 for n in counts)
        self.freq = tuple(counts.count(i) for i in range(8))
        assert all(1 <= n <= 8 for n in self.freq)
        self.pages = self.freq[:4], self.freq[4:]
        self.summary = data.Summary(len(counts), sum(counts), self.freq[0], min(counts), max(counts),
                                    statistics.mean(map(Fraction, counts)), statistics.median(list(map(Fraction, counts))))
        self.table = ("customer_id,order_count,tier\n" + "".join(f"{k},{n},\n" for k, n in self.pairs)).encode("ascii")
        lines = [f"{p},{b},{i},{self.freq[i]}\n" for i, (p, b) in
                 enumerate((p, b) for p in (1, 2) for b in range(1, 5))]
        self.index = ("page,bar,orders,customers\n" + "".join(lines)).encode("ascii")
        # The required exact page profile and archive format determine unique bytes.
        plan = dict(source=SHOP_SHA if sample == "public" else "triangular-36", payload=sha(self.payload),
                    profile="W08-two-page-canonical-deflate6", members={
                        "chart.pdf": self.pages, "index.csv": sha(self.index), "orders.csv": sha(self.table)})
        self.work = "HX-W08-" + sha(wire(plan)).upper()

    def build(self):
        pairs = data_step(self.work, "data_shop") if self.sample == "public" else self.pairs
        assert pairs == self.pairs and all(type(k) is type(n) is int for k, n in pairs)
        rows = data_step(self.work, "data_validate", self.payload, typed(pairs))
        assert rows == tuple((k, n, None) for k, n in self.pairs)
        payload = typed([(k, n) for k, n, _ in rows])
        table = data_step(self.work, "data_csv", self.payload, payload)
        assert table == self.table
        restored = data_step(self.work, "data_json", self.table, table)
        assert restored == self.payload
        summary = data_step(self.work, "data_summary", self.payload, restored)
        assert summary == self.summary and type(summary.mean) is type(summary.median) is Fraction
        freq = Counter(row["order_count"] for row in json.loads(restored))
        assert freq == dict(enumerate(self.freq))
        pages = tuple(tuple(freq[n] for n in range(i, i + 4)) for i in (0, 4))
        index = index_csv(sum(pages, ()))
        assert index == self.index
        chart = pdf_step(self.work, "pdf_create", self.pages, pages)
        page_streams(chart, self.pages)  # Only a complete, checked document may become an input.
        assert pdf_step(self.work, "pdf_read", chart, chart) == self.pages
        expected = (("chart.pdf", chart), ("index.csv", self.index), ("orders.csv", self.table))
        partial = Report(table, index, chart, b"")
        archive = archive_step(self.work, "file_pack", expected, partial.members())
        approved = file_tests.make_zip(expected)
        assert archive == approved
        actual = archive_step(self.work, "file_unpack", (("archive.zip", approved),), (("archive.zip", archive),))
        assert actual == expected
        return replace(partial, archive=archive)

    def verify(self, report):
        assert report.table == self.table and report.index == self.index
        streams = page_streams(report.chart, self.pages)
        assert report.archive == file_tests.make_zip(report.members())
        with zipfile.ZipFile(io.BytesIO(report.archive)) as z:
            assert z.testzip() is None
            assert tuple((i.filename, z.read(i)) for i in z.infolist()) == report.members()
        counts = [int(row["order_count"]) for row in csv.DictReader(io.StringIO(report.table.decode("ascii")))]
        return dict(sample=self.sample, rows=len(counts), orders=sum(counts),
                    frequencies=[counts.count(n) for n in range(8)], table_sha256=sha(report.table),
                    index_sha256=sha(report.index), pdf_sha256=sha(report.chart),
                    page_sha256=list(map(sha, streams)), zip_sha256=sha(report.archive))


def stage_binding(work, directory, purpose="preview", ttl=60_000_000_000):
    request = dict(work_id=work, operation="stage_receipt", filename="receipt.json", purpose=purpose)
    grant = grant_for(request, directory / "receipt.json", sha(wire(request)), ttl)
    return grant, host.bind(directory=directory, grant=grant), request


def preview(trial, report, directory):
    evidence = trial.verify(report)  # Refuse before binding, even if a replacement ZIP is internally consistent.
    grant, submit, request = stage_binding(trial.work, directory)
    conflict = stage_binding(trial.work, directory, "preflight")
    assert permitted(grant, submit, request) == "created"
    path = grant.destination
    identity, raw = path.stat(), path.read_bytes()
    expected = dict(work_id=trial.work, input_digest=grant.input_digest, status="NOT_RUN",
                    usage={}, verdict={"purpose": "preview"}, routes_used=[{"kind": "stub"}])
    assert stage.receipt_effect.validate_file(path, trial.work) == (True, "ok", expected)
    replay = permitted(grant, submit, request)
    assert replay == "exists_identical" and os.path.samestat(identity, path.stat()) and path.read_bytes() == raw
    outcome = permitted(*conflict)
    assert outcome == "conflict" and os.path.samestat(identity, path.stat()) and path.read_bytes() == raw
    grant.revoke()
    assert submit(request) == "denied"
    items = list(directory.iterdir())
    assert items == [path]
    return dict(evidence, receipt_sha256=sha(raw), receipt_files=len(items),
                replayed=replay == "exists_identical", conflict_preserved=outcome == "conflict")


def process_pins():
    for name, digest in (
        ("scaffold/runner/processes.py", "af739cae6204c5bb40d7a73ccf07f944c62e20fb4bdf5aea903df7e36f8a2c9c"),
        ("scaffold/runner/run_workorder.py", "1a37ea0e967a4510afa264f4c00ed268550c879c7cb0aea7a16d68c57c3f87f5"),
        ("scaffold/runner/harness_adapter.py", "83ff9500cdc73973c3ce56efddbb7e31a350fc2fc6f0d405f492b767953a12d5"),
        ("tools/telemetry.py", "01277238f851d738cb06781b2522a16296f548f52d7c30038816f889373171fa"),
        ("tools/ledger_rollup.py", "737c83a4137a830bde67aa3f45017faceeaf3a879acb24f6e92777d08332479e"),
    ):
        checked(BASE / name, digest)


TOOL_CASES = ["PASS test_changed_symbol", "PASS test_private_zip_smoke",
              "PASS test_real_regression_and_replay", "PASS test_system_and_git"]


class Workflow(unittest.TestCase):
    def test_reports_and_repeat(self):
        observations = []
        for sample in ("public", "changed"):
            trial = Trial(sample)
            report = trial.build()
            assert report == trial.build()
            observations.append(preview(trial, report, scope("stage")))
        first, second = observations
        assert all(first[k] != second[k] for k in first if k.endswith("_sha256"))
        assert all(a != b for a, b in zip(first["page_sha256"], second["page_sha256"], strict=True))
        for observation in observations:
            print(wire(observation).decode("ascii"))

    def test_windows_job_four_tool_cases_including_real_regression(self):
        process_pins()
        sys.path.insert(0, str(RUNNER))
        import processes
        assert Path(processes.__file__).resolve() == RUNNER / "processes.py"

        def scratch():
            # Directory identities only. Never open other tasks' scratch or logs.
            return {(root, entry.inode()) for root in (tool_tests.PACKET, LEDGER / "packets/W03-TEST/a1")
                    for entry in os.scandir(root) if entry.is_dir(follow_symlinks=False)}

        before = scratch()
        folder = scope("supervised")
        out, err = folder / "out", folder / "err"

        def guard():
            if stopped():
                return "STOP"
            if out.stat().st_size > 4096 or err.stat().st_size:
                return "OUTPUT_LIMIT"

        assert os.name == "nt" and not stopped()
        result = processes.owned_run([SYSTEM, "-IB", "scaffold/runner/test_tool_primitives.py", "test"],
                                     BASE, environment(folder), "", out, err, 95, guard)
        assert result["tree_control"] == "Windows kill-on-close Job assigned before child resumes"
        assert result["exit_code"] == 0 and result["stop_reason"] is None and guard() is None
        assert result["stderr"]["bytes"] == 0 and result["stdout"]["sha256"] == sha(out.read_bytes())
        assert out.read_text(encoding="ascii").splitlines() == TOOL_CASES
        assert scratch() == before
        process_pins()


class Contract(unittest.TestCase):
    def test_reviewed_operations_and_catalog(self):
        catalog = list(csv.DictReader(io.StringIO(CATALOG.read_text(encoding="utf-8-sig"))))
        names, ids = set(), set()
        for module, prior, digest in (
            (files, file_tests, "61bef4700af0e999eccb66a9c0d0722ff24bf0829c9b8ea1ef8ed1e0738f4643"),
            (data, data_tests, "06749a03b5a07123fb22e4a8c3c172a1e656fe420bc595af5e0b18dba1e8070a"),
            (media, media_tests, "443e0f6b434a2d5c9dc74549ad7daa37ad19a8800a9f815d6622a5a44d772b68"),
            (pdf, pdf_tests, "dea314346a8779c780f0e47edb6cd9c80cb0d41ed74ead7277b012a874aa1c6d"),
            (tools, tool_tests, "366221520cf88d600df44e727cf5c7b91e46bd86b669f1528a032ea63df292fc"),
        ):
            assert module.OPERATIONS == prior.IDS and names.isdisjoint(prior.IDS)
            names.update(prior.IDS)
            ids.update(prior.IDS.values())
            packet = prior.PACKET
            record = json.loads(checked(packet / "integration.json", digest))
            assert record["id"] == packet.parent.name
            review = (packet / "review.md").read_text(encoding="utf-8").splitlines()
            assert review[0] == "ACCEPT" and review[1].endswith("built_sha=" + record["built_commit"])
            for phase, key in (("before", "built_commit"), ("after", "commit")):
                runs = record[phase]
                assert {"test", "contract", "security", "workflow", "fallback"} <= runs.keys()
                assert all(run["exit"] == 0 and run["revision"] == record[key] for run in runs.values())
                for group in ("test", "contract", "security"):
                    assert runs[group]["command"][1:] == ["-IB", "scaffold/runner/" + Path(prior.__file__).name, group]
            result = record["after"]["test"]
            assert result["log"] == "after-test.log"
            log = checked(packet / "after-test.log", result["sha256"]).decode("ascii").splitlines()
            assert [s for s in log if s.startswith("PASS ")] == [
                "PASS " + name for name in unittest.defaultTestLoader.getTestCaseNames(prior.Workflow)]
            if prior is tool_tests:
                assert log == TOOL_CASES
            if prior is media_tests:
                assert any(s.endswith(" 64 12000 10000 7054.2767") and s.startswith("tone output ") for s in log)
            if prior is pdf_tests:
                assert sum(s.startswith("native ") and s.endswith(" ok") for s in log) == 3
        assert len(names) == 26 and len(ids) == 21
        assert all(sum(row["id"] == cap for row in catalog) == 1 for cap in ids)


class Security(unittest.TestCase):
    def test_wrong_table_chart_index_and_archive_before_preview(self):
        trial = Trial("public")
        report = trial.build()
        assert trial.freq[0] == trial.freq[1]
        # Reassign all zeros and ones. The total, ordered histogram and chart still agree.
        swapped = sorted(((k, 1 - n if n < 2 else n) for k, n in trial.pairs), key=lambda row: (-row[1], row[0]))
        assert Counter(n for _, n in swapped) == Counter(n for _, n in trial.pairs)
        wrong = ("customer_id,order_count,tier\n" + "".join(f"{k},{n},\n" for k, n in swapped)).encode()
        assert wrong != trial.table and len(wrong) == len(trial.table)
        lines = trial.table.splitlines(keepends=True)
        assert trial.pairs[0][1] == trial.pairs[1][1]
        lines[1], lines[2] = lines[2], lines[1]
        tied = b"".join(lines)
        assert tied != trial.table
        bad_pages = trial.pages[::-1]
        reversed_pdf = pdf_step("HX-W08-NEGATIVE", "pdf_create", bad_pages, bad_pages)
        page_streams(reversed_pdf, bad_pages)
        assert bad_pages != trial.pages
        wrong_index = index_csv(tuple(reversed(trial.freq)))
        assert wrong_index != trial.index
        folder = scope("stage")
        wrong_tree = report.chart.replace(b"[3 0 R 5 0 R]", b"[5 0 R 3 0 R]")
        for forged in (replace(report, table=wrong), replace(report, table=tied), replace(report, chart=reversed_pdf),
                       replace(report, chart=wrong_tree), replace(report, index=wrong_index)):
            consistent = replace(forged, archive=file_tests.make_zip(forged.members()))
            self.assertRaises(AssertionError, preview, trial, consistent, folder)
            assert not any(folder.iterdir())
        altered = report.archive + b"\0"
        self.assertRaises(AssertionError, preview, trial, replace(report, archive=altered), folder)
        assert not any(folder.iterdir())
        request, grant, submit = bind_archive("HX-W08-NEGATIVE", "file_unpack",
                                               (("archive.zip", altered),), (("archive.zip", altered),))
        assert permitted(grant, submit, request) == "denied" and not grant.destination.exists()

    def test_changed_source_and_wrong_task(self):
        trial = Trial("changed")
        report = trial.build()
        request, grant, submit = bind_archive(trial.work, "file_pack", report.members(), report.members())
        source = grant.destination.parent / "source/orders.csv"
        source.write_bytes(trial.table.replace(b",7,", b",6,", 1))
        assert source.read_bytes() != trial.table and submit(request) == "denied"
        assert not grant.destination.exists()
        folder = scope("stage")
        approved, send, preview_request = stage_binding(trial.work, folder)
        other = Trial("public")
        assert trial.work != other.work and send(dict(preview_request, work_id=other.work)) == "denied"
        assert not any(folder.iterdir())
        approved.revoke()
        assert send(preview_request) == "denied" and not any(folder.iterdir())

    def test_expired_revoked_and_real_stop(self):
        trial = Trial("changed")
        trial.verify(trial.build())
        for mode in ("expired", "revoked", "stop"):
            folder = scope("stage")
            ttl = 250_000_000 if mode == "expired" else 60_000_000_000
            grant, send, request = stage_binding(trial.work, folder, ttl=ttl)
            if mode == "stop":
                stop = Path.cwd() / "STOP"
                stop.touch(exist_ok=False)
                try:
                    assert permitted(grant, send, request) == "denied"
                finally:
                    stop.unlink()
            else:
                if mode == "expired":
                    time.sleep(0.26)
                else:
                    grant.revoke()
                assert not grant.active() and send(request) == "denied"
            assert not any(folder.iterdir())


GROUPS = {"test": Workflow, "contract": Contract, "security": Security}


def observation(line, sample):
    """Only the agreed public aggregate schema can cross the child boundary."""
    obj = json.loads(line)
    assert obj.pop("sample") == sample
    for name in ("rows", "orders"):
        value = obj.pop(name)
        assert type(value) is int and 0 < value <= 256
    freq = obj.pop("frequencies")
    assert len(freq) == 8 and all(type(n) is int and 1 <= n <= 8 for n in freq)
    streams = obj.pop("page_sha256")
    assert type(streams) is list and len(streams) == 2
    for name in ("table", "index", "pdf", "zip", "receipt"):
        streams.append(obj.pop(name + "_sha256"))
    assert all(re.fullmatch("[0-9a-f]{64}", digest) for digest in streams)
    assert obj == dict(receipt_files=1, replayed=True, conflict_preserved=True)
    return wire(json.loads(line)).decode("ascii")


def launch(group):
    assert Path.cwd() == BASE == BASE.resolve() and Path(sys.executable) == SYSTEM
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="native-") as tmp:
        assert Path(tmp) == Path(tmp).resolve() and not stopped()
        with subprocess.Popen([PYTHON, "-IB", __file__, group, "--child"], cwd=tmp, env=environment(tmp),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            with ThreadPoolExecutor(2) as pool:
                out = pool.submit(child.stdout.read, 4097)
                err = pool.submit(child.stderr.read, 1)
                try:
                    child.wait(timeout=120)
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.wait(timeout=5)
            assert len(out.result()) <= 4096
            lines = out.result().decode("ascii").splitlines()
        for line in lines:
            if re.fullmatch(r"FAIL test_[a-z_]+ at [0-9]+", line):
                print(line)
        assert child.returncode == 0 and not err.result()
        names = unittest.defaultTestLoader.getTestCaseNames(GROUPS[group])
        output = [observation(lines.pop(0), s) for s in ("public", "changed")] if group == "test" else []
        assert names and lines == ["PASS " + name for name in names]
    assert not Path(tmp).exists()
    pins()
    print(*output, *lines, sep="\n")


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise SystemExit(1)
    assert len(sys.argv) in (2, 3) and sys.argv[1] in GROUPS
    group = sys.argv[1]
    pins()
    if len(sys.argv) == 2:
        launch(group)
    else:
        here = Path.cwd()
        assert sys.argv[2:] == ["--child"] and Path(sys.executable) == PYTHON
        assert here == here.resolve() == Path(os.environ["HIVE_STATE_DIR"]) and here.parent == PACKET
        assert re.fullmatch("native-[a-z0-9_]{8}", here.name) and not any(here.iterdir())
        sys.path.insert(0, str(BASE))
        from evals.hive_sql import sqlcheck
        from scaffold.runner import stage_receipt as stage, file_primitives as files, data_primitives as data
        from scaffold.runner import media_primitives as media, pdf_primitives as pdf, tool_primitives as tools
        from scaffold.runner import test_file_primitives as file_tests, test_data_primitives as data_tests
        from scaffold.runner import test_media_primitives as media_tests, test_pdf_primitives as pdf_tests
        from scaffold.runner import test_tool_primitives as tool_tests

        class NativeHost(data.DataHost, pdf.PdfHost):
            pass

        with (here / "policy.yaml").open("xb") as policy:
            policy.write(b"policy_version: 1\n")
        host = NativeHost(here)
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(GROUPS[group])
        assert suite.countTestCases()
        for case in suite:
            assert not stopped()
            result = unittest.TestResult()
            case.run(result)
            if not result.wasSuccessful() or result.skipped or result.testsRun != 1:
                trace = (result.failures + result.errors + [(None, "")])[0][1]
                lines = re.findall(r"test_native_workflow.py.*, line ([0-9]+)", trace)
                print("FAIL", case._testMethodName, "at", lines[-1] if lines else "0")
                raise SystemExit(1)
            print("PASS", case._testMethodName)
