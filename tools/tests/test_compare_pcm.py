"""python -IB tools/tests/test_compare_pcm.py test|contract|security"""
import sys
import time

ENTERED = time.perf_counter_ns()
import csv
import hashlib
import importlib.util
import io
import json
import os
import re
import secrets
import subprocess
import tempfile
from pathlib import Path
from threading import Timer

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W12-PCM/a1"
SCRIPT = BASE / "tools/tests/test_compare_pcm.py"
SYSTEM = Path("C:/Users/ianmy/AppData/Local/Programs/Python/Python311")
PY = SYSTEM / "python.exe"
VENV = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
SYSTEM_PINS = {
    "python.exe": "5f7b89a612c9b8af1d6456cdfcd1dbe5ca630849e79aebced9bee9a6694952ec",
    "python311.dll": "0817a2a657a24c0d5fbb60df56960f42fc66b3039d522ec952dab83e2d869364",
    "Lib/wave.py": "5787bc028a48c2b1cc970d603def5190c51cdf0e42daad44c5aadcd6ff4ba971",
    "LICENSE.txt": "e502c6b880ff58d614901495a9009c136539cd0b1e2a2abb8fc00b934c203419",
}
SOURCES = {
    "tools/compare_pcm.py": "acf7992d7f5d1e68aea108b2da4cbb980d0ba0a91e549d32fae282fe9dd86483",
    "scaffold/runner/media_primitives.py": "b6c8d12d2676170f5bf77b272fcb6a06a1cdfd178dc0dbca029c46a65fdf9ee4",
    "scaffold/runner/file_primitives.py": "ee9b79105e7daa3847e41b335aa213274d4a7099aae9ffd239cd72e9cc4df2c1",
    "scaffold/runner/stage_receipt.py": "5071c495b43e23b6849554f25b36cd3fe783968fc9bfe1240ba0547fc6efb2e3",
    "scaffold/durable/executor_bridge.py": "64ad5749fd3d5ccc651f060c49d241c86d6b42b12e13b1b478a37759a8cd7bfa",
    "scaffold/durable/receipt_effect.py": "bd6eb0425f2de148b1d4a194193fe6e898cfd603238df3469bcc4241d23676c8",
}
HISTORY = LEDGER / "packets/W08-MEDIA/a1"
INTEGRATION = "443e0f6b434a2d5c9dc74549ad7daa37ad19a8800a9f815d6622a5a44d772b68"
CATALOG = "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae"
BATCH = "a5ac83fa807f9066c0d778b5823cc5f01eedcc824f9b6ca98f9fd0de217ff02d"


def check(condition):
    if not condition:
        raise ValueError("unverified trial")


def running():
    check(PACKET.resolve(strict=True) == PACKET)
    for root in BASE, LEDGER, PACKET:
        try:
            (root / "STOP").lstat()
        except FileNotFoundError:
            continue
        raise PermissionError


def lf(raw):
    clean = raw.replace(b"\r\n", b"\n")
    check(b"\r" not in clean and raw in (clean, clean.replace(b"\n", b"\r\n")))
    return clean


def pinned(path, digest, text=False):
    check(path.resolve(strict=True) == path and path.stat().st_size <= 20_000_000)
    data = path.read_bytes()
    if text:
        data = lf(data)
    check(hashlib.sha256(data).hexdigest() == digest)
    return data


def preflight():
    running()
    check(Path(__file__).resolve(strict=True) == SCRIPT and sys.flags.isolated and sys.dont_write_bytecode
          and sys.platform == "win32" and sys.implementation.name == "cpython"
          and sys.version_info[:3] == (3, 11, 9) and sys.byteorder == "little" and sys.dllhandle
          and Path(sys.base_prefix) == SYSTEM and Path(sys._base_executable) == PY)
    for name, digest in SYSTEM_PINS.items():
        pinned(SYSTEM / name, digest)
    check(Path(importlib.util.find_spec("wave").origin) == SYSTEM / "Lib/wave.py")
    for name, digest in SOURCES.items():
        pinned(BASE / name, digest, text=True)
    csv_bytes = pinned(BASE / "catalog/HIVE_catalog_620_flagged_v2.csv", CATALOG, text=True)
    rows = csv.DictReader(io.StringIO(csv_bytes.decode("utf-8-sig")))
    check([(r["id"], r["capability"], r["minimum_proof"]) for r in rows
           if r["family"] == "audio" and r["id"] in ("HIVE-323", "HIVE-324")] == [
               ("HIVE-323", "Convert audio formats", "decode and expected sample count"),
               ("HIVE-324", "Trim and normalize audio", "timing and loudness")])
    proof = json.loads(pinned(HISTORY / "integration.json", INTEGRATION))
    workflow = proof["after"]["workflow"]
    check(workflow["exit"] == 0 and workflow["revision"] == proof["commit"])
    pinned(HISTORY / "after-workflow.log", workflow["sha256"])
    pf = json.loads(pinned(LEDGER / "packets/W05/a1/s9-dbos-preflight.json",
                           "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"))
    check(Path(pf["python"]) == VENV)
    pinned(VENV, pf["interpreter_sha256"])
    pinned(BASE / "requirements.lock", pf["lock_sha256"], text=True)
    for name, entry in pf["records"].items():
        pinned(VENV.parents[1] / "Lib/site-packages" / name / "RECORD", entry["record_hash"])
    pinned(BASE / "evals/hive_sql/data/shop.sqlite",
           "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392")


def audit(event, args):
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.system")):
        raise PermissionError

    def local(path):
        if type(path) is not int and path != os.devnull:
            check(Path(path).resolve().is_relative_to(Path.cwd()))

    if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
        local(args[0])
    if event in ("os.remove", "os.chmod", "os.mkdir", "os.rmdir"):
        local(args[0])
    if event in ("os.rename", "os.link", "os.symlink"):
        local(args[0])
        local(args[1])


def builtin():
    import warnings
    from importlib.machinery import BuiltinImporter
    from importlib.util import module_from_spec

    check("audioop" in sys.builtin_module_names and "audioop" not in sys.modules)
    check(Path(sys.executable) == PY and sys.flags.no_site and sys.argv[1:] == ["audioop", "--child"])
    preflight()
    spec = BuiltinImporter.find_spec("audioop")
    check(spec and spec.loader is BuiltinImporter and spec.origin == "built-in")
    with warnings.catch_warnings(record=True) as notes:
        warnings.simplefilter("always")
        module = module_from_spec(spec)
        BuiltinImporter.exec_module(module)
    check(module.__spec__ is spec and any(w.category is DeprecationWarning and
            "audioop" in str(w.message) and "3.13" in str(w.message) for w in notes))
    return module


def child(arm):
    here = Path.cwd()
    check(arm in ("allow", "deny", "w08", "audioop") and here.parent == PACKET
          and here == here.resolve() == Path(os.environ["HIVE_STATE_DIR"])
          and re.fullmatch("trial-[a-z0-9_]{8}", here.name) and not any(here.iterdir()))
    check(Path(sys.executable) == (PY if arm == "audioop" else VENV)
          and bool(sys.flags.no_site) == (arm == "audioop"))
    nonce = sys.stdin.buffer.read(33)
    check(len(nonce) == 32 and nonce.hex() == os.environ["TRIAL_ID"])
    sys.addaudithook(audit)
    media = None
    if arm != "audioop":
        sys.path.insert(0, str(BASE))
        from scaffold.runner import media_primitives as media
        check(media.OPERATIONS == pcm.IDS and media.MAX_FRAMES == pcm.FRAMES)
    if arm in ("allow", "deny"):
        with (here / "policy.yaml").open("xb") as f:
            f.write(b"policy_version: 1\n")
        info, outputs = pcm.scoped(jobs, media, here, arm == "deny")
        check(all(p.is_dir() and not any(p.iterdir()) or p.name in ("policy.yaml", "STOP") for p in here.iterdir()))
    else:
        running()
        info, outputs = pcm.kernels(jobs, media, builtin() if arm == "audioop" else None)
        check(not any(here.iterdir()))
    running()
    info.update(arm=arm, entered_ns=ENTERED, trial=nonce.hex(), batch=BATCH)
    sys.stdout.buffer.write(pcm.canonical(info) + b"\n" + b"".join(outputs))


def launch(arm, deadline=None):
    preflight()
    check(arm in ("allow", "deny", "w08", "audioop"))
    exe = PY if arm == "audioop" else VENV
    cmd = [str(exe), "-IB"] + (["-S"] if arm == "audioop" else []) + [str(SCRIPT), arm, "--child"]
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="trial-") as tmp:
        check(Path(tmp).resolve() == Path(tmp))
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "SYSTEMROOT", "WINDIR", "COMSPEC", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE",
            "NUMBER_OF_PROCESSORS", "PATHEXT", "OS"}}
        env.update(dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                                  "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "HIVE_STATE_DIR"), tmp))
        nonce = secrets.token_bytes(32)
        env.update(PATH=str(exe.parent) + ";" + os.path.join(os.environ["SystemRoot"], "System32"),
                   DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true", TRIAL_ID=nonce.hex())
        running()
        if arm in ("w08", "audioop"):
            check(type(deadline) is int and 0 < deadline - time.perf_counter_ns() <= 60 * 10**9)
        start = time.perf_counter_ns()
        with subprocess.Popen(cmd, env=env, cwd=tmp, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT) as proc:
            timer = Timer(20, proc.kill)
            timer.start()
            try:
                proc.stdin.write(nonce)
                proc.stdin.close()
                data = proc.stdout.read(262145)
                if len(data) <= 262144 and proc.wait(timeout=2):
                    if re.fullmatch(rb"child refused [a-zA-Z]+ \[[\d, ]+\]\r?\n", data):
                        print(data.decode("ascii").strip())
                    raise ValueError("child failed")
                check(len(data) <= 262144)
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
        end = time.perf_counter_ns()
    check(not Path(tmp).exists())
    header, _, raw = data.partition(b"\n")
    check(len(header) < 2048)
    info = json.loads(header)
    check(header == pcm.canonical(info) and info.pop("trial") == nonce.hex()
          and info.pop("batch") == BATCH and info["arm"] == arm)

    def elapsed(ns):
        return type(ns) is int and 0 < ns < end - start

    if arm in ("allow", "deny"):
        check(info.keys() == {"allowed", "grants", "replays", "gateway_ns", "submit_ns", "arm", "entered_ns"}
              and info["allowed"] is (arm == "allow") and info["grants"] == info["replays"] == len(jobs)
              and elapsed(info["gateway_ns"]) and elapsed(info["submit_ns"]) and info["gateway_ns"] < info["submit_ns"])
    else:
        check(info.keys() == {"arm", "entered_ns", "warm_ns", "cold_ns", "traced_peak_bytes"}
              and type(info["warm_ns"]) is list and len(info["warm_ns"]) == pcm.WARM
              and all(elapsed(t) for t in [info["cold_ns"], *info["warm_ns"]])
              and type(info["traced_peak_bytes"]) is int and 0 < info["traced_peak_bytes"] <= 16 * 1024**2)
    check(type(info["entered_ns"]) is int)
    info["launch_ns"] = info.pop("entered_ns") - start
    info["process_ns"] = end - start
    check(0 < info["launch_ns"] < info["process_ns"] <= 20 * 10**9)
    outputs = []
    for target in expected:
        size = 44 + len(target[1]) * 2
        outputs.append(raw[:size])
        raw = raw[size:]
    check(not raw)
    rows = tuple(pcm.compare(job, goal, result) for job, goal, result in zip(jobs, expected, outputs, strict=True))
    return info, rows, outputs


def trial(plan):
    check(pcm.batch_id(plan) == BATCH)
    deadline = time.perf_counter_ns() + 60 * 10**9
    info, baseline, _ = launch("allow")
    check(info["allowed"] is True and pcm.exact(baseline))
    runs = []
    candidate = None
    for pair in pcm.ORDER:
        for arm in pair:
            result, rows, outputs = launch(arm, deadline)
            runs.append(result)
            if arm == "w08":
                check(baseline == rows)
            else:
                if candidate is None:
                    candidate = rows
                    check(pcm.decode(outputs[8], 2)[1] == (-1, -1, 0, 0, 1))
                    check(pcm.decode(outputs[9], 2)[1] == (-1, -1, -1, 0, 0, 0, 1))
                check(candidate == rows)
    preflight()
    check(time.perf_counter_ns() < deadline and not pcm.exact(candidate))
    check(all(r["peak_ok"] and r["max_abs_error"] <= 1 and r["signed_error"] == -r["differences"]
              for r in candidate) and sum(r["differences"] for r in candidate) == 24580)
    check([row["case"] for row in candidate if row["differences"]] ==
          ["ties", "thirds", "edges", "all0", "all1", "all2"])
    check(sum(r["differences"] for r in candidate[-3:]) == 24576)
    return dict(experiment="PASS", semantic_gate="FAIL", activation="NOT_RUN", incumbent="W08",
                batch=BATCH, builtin_deprecation=True, authority=info, kernel_trials=runs,
                cases=candidate, w08_sha256=[r["output_sha256"] for r in baseline])


def refused(call):
    try:
        call()
    except ValueError:
        return
    raise AssertionError("expected refusal")


def contract():
    from unittest.mock import patch
    baseline = [pcm.wav(samples, rate) for rate, samples in expected]
    check(pcm.sha(jobs[0].raw) == "b1130cc6e52609a9db02ce34a5287d4ae46c21d4e87b4654a2db0b2f2d3d145c")
    check(pcm.sha(baseline[2][44:]) == "75a660c3e16e87bb98cbe7f639a691a6a1896883df9915b21afb3b24c3647de5")
    check(expected[3][1] == tuple(range(-32768, 32768, 256)) and len(baseline[5]) == 65536)
    check(expected[8][1] == (-1, -1, 0, 1, 1) and expected[9][1] == (-1, -1, 0, 0, 0, 1, 1))
    check(expected[12][1] == (-32767, -16384, 16384, 32766))
    sweep = tuple(s for job in jobs[-3:] for s in pcm.decode(job.raw, 2)[1][:-1])
    check(sweep == tuple(range(-32768, 32768)))
    # Same rate, length and peak; catch permutation and the wrong tie rule.
    for index, fake in [(1, tuple(reversed(expected[1][1]))), (8, (-1, -1, 0, 0, 1))]:
        row = pcm.compare(jobs[index], expected[index], pcm.wav(fake, 8000))
        check(row["peak_ok"] and row["differences"] and not pcm.exact([row] * 16))
    check(not pcm.compare(jobs[8], expected[8], pcm.wav((0,) * 5, 8000))["peak_ok"])
    for raw in pcm.wav((0,) * 4, 8000), pcm.wav(expected[8][1], 8001):
        refused(lambda: pcm.compare(jobs[8], expected[8], raw))
    original, odd = jobs[0].raw, jobs[4].raw
    bad = (original[:-1], original + b"x", bytearray(original), odd[:-1] + b"x",
           original[:22] + b"\x02" + original[23:], pcm.wav((1,), 7999, 1),
           pcm.wav((1,), 48001, 1), pcm.wav((0,) * 32747, 8000, 1), b"x" * 65537,
           pcm.wav((0, 255), 8000), original[:-1] + b"\x01")
    edits = (dict(peak=True), dict(peak=0), dict(peak=32768), dict(peak=2),
             dict(peak=float("nan")), dict(operation="play"), dict(capability="HIVE-323"),
             dict(path="out"), dict(end=8))
    with patch.object(subprocess, "Popen") as spawn:
        for raw in bad:
            refused(lambda: trial((jobs[0]._replace(raw=raw), *jobs[1:])))
        for change in edits:
            item = jobs[8]._replace(request=dict(jobs[8].request, **change))
            refused(lambda: trial((*jobs[:8], item, *jobs[9:])))
        refused(lambda: trial(jobs[::-1]))
        spawn.assert_not_called()
    return dict(contract="PASS", independent_words=len(sweep), bad_plans=len(bad)+len(edits)+1,
                false_proofs=5, children=0)


def security():
    from unittest.mock import patch
    with patch.object(subprocess, "Popen") as spawn:
        for mapping in SYSTEM_PINS, SOURCES:
            for name in mapping:
                with patch.dict(mapping, {name: "0" * 64}):
                    refused(lambda: trial(jobs))
        with patch.object(sys.modules[__name__], "INTEGRATION", "0" * 64):
            refused(lambda: trial(jobs))
        with patch.object(sys.modules[__name__], "CATALOG", "0" * 64):
            refused(lambda: trial(jobs))
        for name, digest in SOURCES.items():
            data = pinned(BASE / name, digest, text=True)
            check(data == lf(data.replace(b"\n", b"\r\n")))
            refused(lambda: lf(data + b"\r\n"))
        with patch.object(sys, "builtin_module_names", ()):
            refused(builtin)
        refused(lambda: launch("audioop", deadline=time.perf_counter_ns() - 1))
        spawn.assert_not_called()

    # Actual successful submissions, followed by failed replays under revoke and STOP.
    blocked = launch("deny")
    info, rows, _ = blocked
    check(info["allowed"] is False and pcm.exact(rows))
    with patch.object(sys.modules[__name__], "launch", return_value=blocked) as attempted:
        refused(lambda: trial(jobs))
        attempted.assert_called_once_with("allow")
    return dict(security="PASS", revocations=15, workspace_stop=1, denied_authority=info,
                candidate_commands=0, pin_controls=len(SOURCES)+len(SYSTEM_PINS)+2)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit(1)
    preflight()
    import wave  # Resolve stdlib before adding the checkout.
    spec = importlib.util.spec_from_file_location("compare_pcm", BASE / "tools/compare_pcm.py")
    pcm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pcm)
    jobs = pcm.fixtures()
    check(pcm.batch_id(jobs) == BATCH)
    if len(sys.argv) == 3 and sys.argv[2] == "--child":
        try:
            child(sys.argv[1])
        except Exception as error:
            import traceback
            print("child refused", type(error).__name__, [f.lineno for f in traceback.extract_tb(error.__traceback__)][-5:])
            raise SystemExit(1)
    else:
        check(Path.cwd() == BASE and Path(sys.executable) == PY and len(sys.argv) == 2)
        expected = tuple(map(pcm.oracle, jobs))
        if sys.argv[1] == "test":
            summary = trial(jobs)
        elif sys.argv[1] == "contract":
            summary = contract()
        elif sys.argv[1] == "security":
            summary = security()
        else:
            raise SystemExit(1)
        data = pcm.canonical(summary)
        check(len(data) <= 16384)
        print(data.decode("ascii"))
