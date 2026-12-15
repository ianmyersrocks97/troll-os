"""python -IB scaffold/runner/test_pdf_primitives.py test|contract|security"""
import base64
import csv
import hashlib
import io
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W08-PDF/a1"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
CATALOG = BASE / "catalog/HIVE_catalog_620_flagged_v2.csv"
CREATE, READ, SPLIT, MERGE = "pdf_create", "pdf_read", "pdf_split", "pdf_merge"
IDS = {CREATE: "HIVE-043", READ: "HIVE-043", SPLIT: "HIVE-044", MERGE: "HIVE-044"}
BARS = ((1, 3, 5, 7), (8, 6, 4, 2))
CHANGED = ((3, 1, 7, 5), (2, 4, 6, 8))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def running():
    assert not any(os.path.lexists(root / "STOP") for root in (BASE, LEDGER, PACKET))


def pins():
    running()
    assert Path(__file__).resolve() == BASE / "scaffold/runner/test_pdf_primitives.py"
    assert PACKET.resolve(strict=True) == PACKET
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
    assert sha((BASE / "scaffold/runner/stage_receipt.py").read_bytes()) == "4299d4f944b40d5b6512640a96e98bd8b0d83eff2c0f8a5dfdd1736b8f291037"
    for name, digest in (
        ("file_primitives.py", "ee9b79105e7daa3847e41b335aa213274d4a7099aae9ffd239cd72e9cc4df2c1"),
        ("media_primitives.py", "b6c8d12d2676170f5bf77b272fcb6a06a1cdfd178dc0dbca029c46a65fdf9ee4"),
    ):
        assert sha((BASE / "scaffold/runner" / name).read_bytes().replace(b"\r\n", b"\n")) == digest


def private_env(tmp):
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "PATHEXT", "OS"}}
    env.update(dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                              "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "HIVE_STATE_DIR"), tmp))
    env.update(PATH=r"C:\Windows\System32", DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true")
    return env


def launch(group):
    assert Path.cwd().resolve() == BASE and sys.version_info[:2] == (3, 11)
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="pdf-") as tmp:
        assert Path(tmp).resolve() == Path(tmp)
        env = private_env(tmp)
        env.update(PATH=str(PYTHON.parent) + ";" + env["PATH"], PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([str(PYTHON), "-IB", __file__, group, "--child"], env=env,
                                cwd=tmp, timeout=80, stdin=subprocess.DEVNULL, capture_output=True)
        names = unittest.defaultTestLoader.getTestCaseNames(GROUPS[group])
        outcomes = []
        observations = []
        for line in result.stdout.decode("ascii").splitlines():
            if re.fullmatch(r"(?:PASS|FAIL) test_[a-z_]+(?: at [0-9]+)?", line):
                outcomes.append(line)
            else:
                assert re.fullmatch(r"native (reference|changed|reordered) [a-f0-9]{64} (?:96x96=[01]{32} ){2}ok", line)
                observations.append(line.split()[1])
            print(line)
        assert result.returncode == 0 and not result.stderr and outcomes == ["PASS " + name for name in names]
        assert observations == (["reference", "changed", "reordered"] if group == "test" else [])
    assert not Path(tmp).exists()


def expected_pdf(pages):
    """Independent ASCII oracle. Derive object offsets by locating each object in the finished body."""
    refs = " ".join(f"{n} 0 R" for n in range(3, 3 + len(pages)*2, 2))
    body = ("%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
            f"2 0 obj\n<< /Type /Pages /Count {len(pages)} /Kids [{refs}] >>\nendobj\n")
    for page, number in zip(pages, range(3, 3 + len(pages)*2, 2), strict=True):
        marks = "0 g\n"
        for x, bar in zip((9, 24, 39, 54), page, strict=True):
            h = (6, 12, 18, 24, 30, 36, 42, 48)[bar-1]
            marks += f"{x} 12 9 {h} re f\n"
        body += (f"{number} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 72 72] "
                 f"/Resources << >> /Contents {number+1} 0 R >>\nendobj\n"
                 f"{number+1} 0 obj\n<< /Length {len(marks)} >>\nstream\n{marks}\nendstream\nendobj\n")
    starts = [entry.start() for entry in re.finditer(r"(?m)^[0-9]+ 0 obj$", body)]
    count = 1 + len(starts)
    entries = "".join(f"{i:010} 00000 n \n" for i in starts)
    return (body + f"xref\n0 {count}\n0000000000 65535 f \n{entries}"
            f"trailer\n<< /Size {count} /Root 1 0 R >>\nstartxref\n{len(body)}\n%%EOF\n").encode("ascii")


def child(prefix="pdf"):
    directory = Path.cwd() / (prefix + "-" + secrets.token_hex(8))
    directory.mkdir()
    return directory


def approve(op, docs=(), **args):
    directory = child()
    req = dict(work_id="HX-W08", operation=op, capability=IDS[op], **args)
    body = dict(request=req, scope=directory.name, documents_sha256=list(map(sha, docs)))
    digest = sha(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("ascii"))
    assert digest == pdf.input_digest(directory, req, docs)
    return req, stage.Grant("HX-W08", op, directory / "result", digest, time.time_ns() + 60_000_000_000)


def bind(grant):
    return host.bind_pdf(directory=grant.destination.parent, grant=grant)


def submit(op, docs=(), **args):
    req, grant = approve(op, docs, **args)
    return bind(grant)(req, docs)


# Fixed WinRT test control. No code, paths or command options from data or evidence.
POWERSHELL = "C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
NATIVE_FILES = (
    POWERSHELL, "C:/Windows/System32/WinMetadata/Windows.Data.winmd", "C:/Windows/System32/Windows.Data.Pdf.dll",
    "C:/Windows/Microsoft.Net/assembly/GAC_MSIL/System.Drawing/v4.0_4.0.0.0__b03f5f7f11d50a3a/System.Drawing.dll",
    "C:/Windows/Microsoft.Net/assembly/GAC_MSIL/System.Runtime.WindowsRuntime/v4.0_4.0.0.0__b77a5c561934e089/System.Runtime.WindowsRuntime.dll",
)
VERIFY = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
Add-Type -AssemblyName System.Drawing
$document = [Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType=WindowsRuntime]
$memory = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
$writerType = [Windows.Storage.Streams.DataWriter, Windows.Storage.Streams, ContentType=WindowsRuntime]
$readerType = [Windows.Storage.Streams.DataReader, Windows.Storage.Streams, ContentType=WindowsRuntime]
$methods = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Length -eq 1
}
$operation = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1' }
$action = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' }
function Receive-PdfValue($pending, [type]$type) {
    $task = $operation.MakeGenericMethod($type).Invoke($null, @($pending))
    if (-not $task.Wait(3000)) { throw 'timeout' }
    return $task.GetAwaiter().GetResult()
}
$inputBytes = [Convert]::FromBase64String([Console]::In.ReadLine())
if ($inputBytes.Length -gt 1024 -or $inputBytes.Length -lt 1) { throw 'size' }
$source = $memory::new()
try {
    $writer = $writerType::new($source)
    try {
        $writer.WriteBytes($inputBytes)
        $count = Receive-PdfValue ($writer.StoreAsync()) ([uint32])
        if ($count -ne $inputBytes.Length) { throw 'write' }
        $null = $writer.DetachStream()
    } finally { $writer.Dispose() }
    $source.Seek(0)
    $pdf = Receive-PdfValue ($document::LoadFromStreamAsync($source)) $document
    if ($pdf.PageCount -ne 2) { throw 'count' }
    for ($p=0; $p -lt 2; $p++) {
        $page = $pdf.GetPage($p)
        $target = $reader = $stream = $bitmap = $null
        try {
            if ($page.Size.Width -ne 96 -or $page.Size.Height -ne 96) { throw 'page' }
            $target = $memory::new()
            $render = $action.Invoke($null, @($page.RenderToStreamAsync($target)))
            if (-not $render.Wait(3000) -or $target.Size -gt 65536 -or $target.Size -le 0) { throw 'render' }
            $target.Seek(0)
            $reader = $readerType::new($target)
            $n = Receive-PdfValue ($reader.LoadAsync($target.Size)) ([uint32])
            if ($n -ne $target.Size) { throw 'length' }
            $pixels = [byte[]]::new($n)
            $reader.ReadBytes($pixels)
            $stream = [System.IO.MemoryStream]::new($pixels)
            $bitmap = [System.Drawing.Bitmap]::new($stream)
            if ($bitmap.Width -ne 96 -or $bitmap.Height -ne 96) { throw 'dimensions' }
            $sample = ''
            foreach ($x in 18,38,58,78) {
                foreach ($y in 76,68,60,52,44,36,28,20) {
                    $argb = $bitmap.GetPixel($x,$y).ToArgb()
                    if ($argb -eq -16777216) { $sample += '1' }
                    elseif ($argb -eq -1) { $sample += '0' }
                    else { throw 'color' }
                }
            }
            foreach ($x in 6,28,48,68,90) {
                if ($bitmap.GetPixel($x,76).ToArgb() -ne -1) { throw 'margin' }
            }
            [Console]::WriteLine(('{0}x{1}={2}' -f $bitmap.Width,$bitmap.Height,$sample))
        } finally {
            foreach ($item in $bitmap,$stream,$reader,$target,$page) {
                if ($null -ne $item) { $item.Dispose() }
            }
        }
    }
} finally { $source.Dispose() }
"""


def render(label, raw):
    pages = {"reference": BARS, "changed": CHANGED, "reordered": BARS[::-1]}[label]
    assert type(raw) is bytes and len(raw) <= 1024 and raw == expected_pdf(pages)
    running()
    proof = (LEDGER / "packets/W08/a1/s9-native-pdf.json").read_bytes()
    assert sha(proof) == "499f6bb174256ad7a2ea58ffe7c89c60765e14381f6a9eab5a038fdaa6cb01ed"
    assert {path: sha(Path(path).read_bytes()) for path in NATIVE_FILES} == json.loads(proof)["native_hashes"]
    with tempfile.TemporaryDirectory(dir=Path.cwd(), prefix="native-") as tmp:
        assert Path(tmp).resolve() == Path(tmp) and Path(tmp).parent.parent == PACKET
        env = private_env(tmp)
        env["PSModulePath"] = r"C:\Windows\System32\WindowsPowerShell\v1.0\Modules"
        with subprocess.Popen([POWERSHELL, "-NoProfile", "-NonInteractive", "-NoLogo", "-Command", VERIFY],
                              cwd=tmp, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            try:
                proc.stdin.write(base64.b64encode(raw) + b"\n")
                proc.stdin.close()
                assert proc.wait(timeout=16) == 0
                assert not proc.stderr.read(1)
                out = proc.stdout.read(129)
                assert len(out) <= 128
            finally:
                if proc.poll() is None:
                    proc.kill()
    records = out.decode("ascii").splitlines()
    assert len(records) == 2 and all(re.fullmatch("96x96=[01]{32}", row) for row in records)
    print("native", label, sha(raw), *records, "ok")
    return records


def pixels(pages):
    return ["96x96=" + "".join("1"*n + "0"*(8-n) for n in page) for page in pages]


class Workflow(unittest.TestCase):
    def replay(self, op, docs, expected, **args):
        before = list(map(sha, docs))
        req, grant = approve(op, docs, **args)
        call = bind(grant)
        with patch.object(host._gateway, "decide", wraps=host._gateway.decide) as decision:
            answer = call(req, docs)
            self.assertEqual(answer, pdf.Result(IDS[op], op, expected))
            self.assertEqual(call(dict(reversed(list(req.items()))), docs), answer)
            self.assertEqual(decision.call_count, 2)
            for check in decision.call_args_list:
                self.assertEqual(check.args, (dict(kind="PERMISSION_CHECK", tool=op, allowed_tools=[op],
                                                   path=str(grant.destination), allowed_roots=[str(grant.destination.parent)],
                                                   input_digest=grant.input_digest),))
        self.assertEqual(list(map(sha, docs)), before)
        self.assertFalse(any(grant.destination.parent.iterdir()))
        return answer.value

    def test_native_and_order(self):
        raw = self.replay(CREATE, (), expected_pdf(BARS), pages=BARS)
        self.replay(READ, (raw,), BARS)
        changed = self.replay(CREATE, (), expected_pdf(CHANGED), pages=CHANGED)
        self.replay(READ, (changed,), CHANGED)
        head = self.replay(SPLIT, (raw,), expected_pdf(BARS[:1]), start=0, end=1)
        tail = self.replay(SPLIT, (raw,), expected_pdf(BARS[1:]), start=1, end=2)
        reordered = self.replay(MERGE, (tail, head), expected_pdf(BARS[::-1]))
        self.replay(READ, (reordered,), BARS[::-1])
        for label, doc, pages in (("reference", raw, BARS), ("changed", changed, CHANGED),
                                  ("reordered", reordered, BARS[::-1])):
            observed = render(label, doc)
            self.assertEqual(observed, pixels(pages))
            self.assertEqual(sum(row.count("1") for row in observed), 36)
            if label != "reference":
                self.assertNotEqual(observed, pixels(BARS))

    def test_limits_and_ranges(self):
        pages = tuple((n, 8, 1, 9-n) for n in range(1, 9))
        raw = self.replay(CREATE, (), expected_pdf(pages), pages=pages)
        self.replay(READ, (raw,), pages)
        self.replay(SPLIT, (raw,), expected_pdf(pages[2:7]), start=2, end=7)
        self.replay(SPLIT, (raw,), raw, start=0, end=8)
        self.replay(MERGE, tuple(expected_pdf((p,)) for p in pages), raw)
        self.replay(MERGE, (expected_pdf(CHANGED), expected_pdf(BARS)), expected_pdf(CHANGED + BARS))


RAW, OTHER = expected_pdf(BARS), expected_pdf(CHANGED)


class Contract(unittest.TestCase):
    def test_catalog_and_fallback(self):
        rows = csv.DictReader(io.StringIO(CATALOG.read_text(encoding="utf-8-sig")))
        self.assertEqual(pdf.OPERATIONS, IDS)
        self.assertEqual([(r["id"], r["capability"]) for r in rows if r["family"] == "documents" and r["id"] in IDS.values()],
                         [("HIVE-043", "Create and read PDFs"), ("HIVE-044", "Merge and split PDFs")])
        directory = child("files")
        (directory / "source").mkdir()
        req = dict(work_id="HX-W08", operation="file_list", capability="HIVE-021", argument="")
        grant = stage.Grant("HX-W08", "file_list", directory / "result",
                            files.input_digest(directory, (), req), time.time_ns() + 10**10)
        fallback = host.bind_files(directory=directory, grant=grant, manifest=())
        self.assertRaises(ValueError, bind, grant)
        self.assertEqual(fallback(approve(READ, (RAW,))[0]), "denied")
        for _ in range(2):
            self.assertEqual(fallback(req), files.Result("HIVE-021", "file_list", ()))
        self.assertFalse(grant.destination.exists())

    def test_exact_approval(self):
        req, grant = approve(SPLIT, (RAW,), start=0, end=1)
        directory = grant.destination.parent
        for change in (dict(operation="send"), dict(expires_ns=0), dict(expires_ns=True),
                       dict(vault_ref="vault:stage:1"), dict(destination=directory / "elsewhere"),
                       dict(destination=directory / ".." / "result"), dict(work_id="HX-X/"),
                       dict(input_digest="X" * 64)):
            self.assertRaises(ValueError, host.bind_pdf, directory=directory, grant=replace(grant, **change))
        self.assertRaises(ValueError, host.bind_pdf, directory=directory, grant={})
        self.assertRaises(ValueError, host.bind_pdf, directory=child(), grant=grant)
        call = bind(grant)
        with patch.object(host._gateway, "decide") as gateway, patch.object(pdf, "_evaluate") as evaluate:
            self.assertEqual(bind(replace(grant, destination=child() / "result"))(req, (RAW,)), "denied")
            self.assertEqual(bind(replace(grant, input_digest="0" * 64))(req, (RAW,)), "denied")
            self.assertEqual(call(req, (OTHER,)), "denied")
            for change in (dict(operation=MERGE), dict(work_id="HX-OTHER"), dict(end=2), dict(capability="HIVE-043")):
                self.assertEqual(call(dict(req, **change), (RAW,)), "denied")
            req, grant = approve(CREATE, pages=BARS)
            self.assertEqual(bind(grant)(dict(req, pages=CHANGED), ()), "denied")
            req, grant = approve(MERGE, (RAW, OTHER))
            self.assertEqual(bind(grant)(req, (OTHER, RAW)), "denied")
            gateway.assert_not_called()
            evaluate.assert_not_called()

    def test_equal_count_false_outputs(self):
        original = pdf._encode
        for forged in (OTHER, expected_pdf(BARS[::-1]), RAW[:-1], RAW + b"%extra\n"):
            with patch.object(pdf, "_encode", side_effect=[forged, original(CHANGED if forged == OTHER else BARS[::-1])]):
                self.assertEqual(submit(CREATE, pages=BARS), "denied")
        with patch.object(subprocess, "Popen") as process:
            for wrong in (OTHER, expected_pdf(BARS[::-1]), RAW + b"hidden", bytearray(RAW)):
                self.assertRaises(AssertionError, render, "reference", wrong)
            process.assert_not_called()

    def test_structure_streams_and_hidden_content(self):
        damaged = [RAW[:100], RAW[:-1], RAW[1:], RAW + RAW, RAW + b"hidden", b"\0" + RAW, RAW.replace(b"\n", b"\r\n"),
                   expected_pdf(BARS * 4 + BARS[:1]), b"%PDF-1.4\n%%EOF\n"]
        for old, new in (
            (b"1.4", b"1.7"), (b"/Count 2", b"/Count 0"), (b"/Count 2", b"/Count 3"),
            (b"/Count 2", b"/Count 2 /Count 2"), (b"/Count 2", b"/Count 999999999999999"),
            (b"[3 0 R 5 0 R]", b"[5 0 R 3 0 R]"), (b"[3 0 R 5 0 R]", b"[3 0 R 3 0 R]"),
            (b"/Parent 2", b"/Parent 3"), (b"/Contents 4", b"/Contents 6"), (b"/Root 1", b"/Root 9"),
            (b"/Length ", b"/Length 0"), (b"/Length ", b"/Filter /FlateDecode /Length "),
            (b"0 g\n", b"0 g\n%secret\n"), (b"0 g\n", b"1 g\n"), (b"9 12 9 6 ", b"9 12 9 7 "),
            (b"9 12 9 6 ", b"9 12 9 0 "), (b"9 12 9 6 ", b"9 12 9 06 "), (b" re f", b" re S"),
            (b"12 9 18", b"12 9 54"), (b"endstream", b"endobj"), (b"4 0 obj", b"3 0 obj"),
            (b"/Resources << >>", b"/Resources << /Font 9 0 R >>"), (b"72 72", b"00 00"),
            (b"/Catalog", b"/Catalog /OpenAction << /S /JavaScript /JS (synthetic) >>"),
            (b"/Catalog", b"/Catalog /Names << /EmbeddedFiles 8 0 R >>"),
            (b"/Catalog", b"/Catalog /AA << /S /URI /URI (synthetic) >>"),
            (b"xref\n0 7", b"xref\n0 9"), (b"0000000009", b"0000000008"), (b"/Size 7", b"/Size 8"),
            (b"startxref\n", b"startxref\n9"), (b"%%EOF", b"%%EOF\ntrailer\n<< /Prev 0 >>\n%%EOF"),
        ):
            self.assertIn(old, RAW)
            damaged.append(RAW.replace(old, new, 1))
        with patch.object(subprocess, "Popen") as process:
            for raw in damaged:
                self.assertEqual(submit(READ, (raw,)), "denied")
            self.assertEqual(submit(SPLIT, (RAW[:-1],), start=0, end=1), "denied")
            self.assertEqual(submit(MERGE, (RAW, RAW[:-1])), "denied")
            process.assert_not_called()

    def test_ranges_and_counts(self):
        for start, end in ((0, 0), (2, 1), (-1, 1), (1, 3), (0, 9), (True, 2), (0, 1.0), (0, "1")):
            self.assertEqual(submit(SPLIT, (RAW,), start=start, end=end), "denied")
        for op, docs in ((READ, ()), (READ, (RAW, OTHER)), (MERGE, (RAW,)), (MERGE, (RAW,)*5),
                         (MERGE, (RAW,)*9), (READ, (b"x" * 4097,)), (READ, (b"",))):
            self.assertEqual(submit(op, docs), "denied")
        self.assertEqual(submit(CREATE, (RAW,), pages=BARS), "denied")


class Security(unittest.TestCase):
    def test_inert_schema_and_limits(self):
        calls = []

        class Foreign(str):
            def __eq__(self, other):
                calls.append("compared")
                return True

        req, grant = approve(CREATE, pages=BARS)
        call = bind(grant)
        with patch.object(host._gateway, "decide") as gateway, patch.object(pdf, "_evaluate") as evaluate:
            for key in ("path", "destination", "vault_ref", "input_digest", "gateway", "url", "role", "start",
                        "grant", "prompt", "allowed_roots", "source", "output", "format", "script", "budget"):
                self.assertEqual(call(dict(req, **{key: "../synthetic"}), ()), "denied")
            for bad in (None, [], {}, True, call, dict(req, operation=Foreign(CREATE)), dict(req, operation="shell"),
                        dict(req, work_id=grant), dict(req, capability="x" * 9999)):
                self.assertEqual(call(bad, ()), "denied")
            for pages in ((), BARS*5, list(BARS), (list(BARS[0]),), ((1, 2, 3),), ((1, 2, 3, 4, 5),)):
                self.assertEqual(submit(CREATE, pages=pages), "denied")
            for bar in (0, -1, 9, 10**100, 1.0, True, float("nan"), float("inf"), "1", None, [], {}):
                self.assertEqual(submit(CREATE, pages=((bar, 3, 5, 7),)), "denied")
            req, grant = approve(READ, (RAW,))
            for bad in (RAW, [RAW], (bytearray(RAW),), (memoryview(RAW),), ("../pdf",), (call,), None):
                self.assertEqual(bind(grant)(req, bad), "denied")
            gateway.assert_not_called()
            evaluate.assert_not_called()
        self.assertFalse(calls)

    def test_decision_faults_and_revocation(self):
        req, grant = approve(READ, (RAW,))
        call = bind(grant)
        real = host._gateway.decide
        with patch.object(pdf, "_evaluate") as evaluate:
            for change in (dict(outcome="DENY"), dict(outcome="UNKNOWN"), dict(kind="MODEL_ROUTE"),
                           dict(inputs_sha256="a" * 64), dict(policy_version=True), dict(policy_version=2)):
                with patch.object(host._gateway, "decide", side_effect=lambda c: replace(real(c), **change)):
                    self.assertEqual(call(req, (RAW,)), "denied")
            with patch.object(host._gateway, "decide", side_effect=[None, {}, RuntimeError("synthetic")]):
                for _ in range(3):
                    self.assertEqual(call(req, (RAW,)), "denied")
            with patch.object(host, "_gateway") as other:
                self.assertEqual(call(req, (RAW,)), "denied")
                other.decide.assert_not_called()

            def revoke(check):
                answer = real(check)
                grant.revoke()
                return answer

            with patch.object(host._gateway, "decide", side_effect=revoke):
                self.assertEqual(call(req, (RAW,)), "denied")
            with patch.object(host._gateway, "decide") as gateway:
                self.assertEqual(call(req, (RAW,)), "denied")
                self.assertRaises(ValueError, bind, grant)
                gateway.assert_not_called()
            evaluate.assert_not_called()

    def test_stop_expiry_deadline_and_release(self):
        req, grant = approve(MERGE, (RAW, OTHER))
        call = bind(grant)
        with patch.object(host._gateway, "decide") as gateway:
            with patch.object(stage.time, "time_ns", return_value=grant.expires_ns):
                self.assertEqual(call(req, (RAW, OTHER)), "denied")
            with patch.object(pdf.time, "monotonic_ns", side_effect=[0, 10**10]):
                self.assertEqual(call(req, (RAW, OTHER)), "denied")
            for name in ("STOP", "ledger-stop"):
                with patch.object(files, "LEDGER_STOP", Path.cwd() / "ledger-stop"):
                    marker = Path.cwd() / name
                    marker.touch(exist_ok=False)
                    try:
                        self.assertEqual(call(req, (RAW, OTHER)), "denied")
                        self.assertRaises(ValueError, bind, grant)
                    finally:
                        marker.unlink()
            gateway.assert_not_called()
        self.assertEqual(call(req, (RAW, OTHER)).value, expected_pdf(BARS + CHANGED))
        evaluate = pdf._evaluate

        def revoke(*args):
            result = evaluate(*args)
            grant.revoke()
            return result

        with patch.object(pdf, "_evaluate", side_effect=revoke) as operation:
            self.assertEqual(call(req, (RAW, OTHER)), "denied")
            operation.assert_called_once()

    def test_collision_identity_and_policy(self):
        req, grant = approve(CREATE, pages=BARS)
        call = bind(grant)
        with grant.destination.open("xb") as sentinel:
            sentinel.write(b"protected")
        self.assertEqual(call(req, ()), "denied")
        self.assertRaises(ValueError, bind, grant)
        self.assertEqual(grant.destination.read_bytes(), b"protected")
        req, grant = approve(CREATE, pages=BARS)
        call = bind(grant)
        scope = grant.destination.parent
        scope.rename(Path.cwd() / "previous")
        scope.mkdir()
        self.assertEqual(call(req, ()), "denied")
        req, grant = approve(CREATE, pages=BARS)
        call = bind(grant)
        with patch.object(files, "_authority", return_value=None):
            self.assertEqual(call(req, ()), "denied")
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
        assert re.fullmatch("pdf-[a-z0-9_]{8}", here.name) and not any(here.iterdir())
        sys.path.insert(0, str(BASE))
        from scaffold.runner import pdf_primitives as pdf, file_primitives as files, stage_receipt as stage

        with (here / "policy.yaml").open("xb") as policy:
            policy.write(b"policy_version: 1\n")
        host = pdf.PdfHost(here)
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(GROUPS[group])
        assert suite.countTestCases()
        for case in suite:
            running()
            result = unittest.TestResult()
            case.run(result)
            if not result.wasSuccessful() or result.skipped or result.testsRun != 1:
                trace = (result.failures + result.errors + [(None, "")])[0][1]
                lines = re.findall(r"test_pdf_primitives.py.*, line ([0-9]+)", trace)
                print("FAIL", case._testMethodName, "at", lines[-1] if lines else "0")
                raise SystemExit(1)
            print("PASS", case._testMethodName)
        pins()
