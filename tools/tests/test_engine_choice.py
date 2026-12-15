"""Test-only W12 rollup. No report input, executable selection or runtime dispatch."""
import hashlib
import json
import secrets
import stat
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from statistics import median
from threading import Timer
from time import perf_counter_ns as now

ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = ROOT / "ledger/overseer"
PACKET = LEDGER / "packets/W12/a1"
SYSTEM = Path("C:/Users/ianmy/AppData/Local/Programs/Python/Python311")
PY = SYSTEM / "python.exe"
PCM, GEO = "W12-PCM", "W12-GEO"
DRIVERS = {PCM: "tools/tests/test_compare_pcm.py", GEO: "tools/tests/test_compare_geometry.py"}
ARMS = {PCM: ("w08", "audioop"), GEO: ("scalar", "numpy")}
SECOND, CAP = 10**9, 16384
TEXT = {
    DRIVERS[PCM]: "29d38a594df025c20353c1a6b0e3efa89aa069c95ccaef6039f50de2af392735",
    DRIVERS[GEO]: "5c8c2c92e7bfaa4f093025fa9b58ace1959058ae6251933787eac368309fbc18",
    "tools/compare_pcm.py": "acf7992d7f5d1e68aea108b2da4cbb980d0ba0a91e549d32fae282fe9dd86483",
    "tools/compare_geometry.py": "bf3c785e2b1f3ff8b95a3fad663dd29aa918c9c1aec5f310915becdf1ab901fe",
    "catalog/HIVE_catalog_620_flagged_v2.csv": "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae",
    "reports/W08_MEDIA.md": "ded4b6fc9c9246d7fe8cb07513befd434390512c932f1284ea9084270227df90",
    "reports/W08_NATIVE.md": "1215c0a08ae590f1d515c4c209102fd0748e4432d53970302e8edd7de3eb2bdb",
    "reports/W10_PROVISIONER.md": "9d9231f93053239c9e9223eb1249eee308c7d0f48374e7a59e222226ee3249c0",
}
EXACT = {
    PY: "5f7b89a612c9b8af1d6456cdfcd1dbe5ca630849e79aebced9bee9a6694952ec",
    SYSTEM / "python311.dll": "0817a2a657a24c0d5fbb60df56960f42fc66b3039d522ec952dab83e2d869364",
    PACKET / "s9-numpy-pins.json": "3cadc244995a95c190717a9dbeb5ed8102da2d95fd981a0b2a720bb4ba72086a",
    PACKET / "s9-tetrahedra.json": "83e8edbcd48136fbbc26fc914208d0edc6f22dc46445d3e21e7cb56a780e2e64",
}
# Accepted revision, integration.json SHA-256 and review.md SHA-256.
ACCEPTED = {
    PCM: ("161163e8a7439ab828ba0ef2b86695e78146fa44",
          "d792b1014917e4d158434006db2fde9805a45de9096c3eb13cfe248cbaa471b8",
          "7fa0ecd0a9bccecfb9e9d652c349feaa4a0ad9ccd6bb054f5028b6bef082b444"),
    GEO: ("6a793626c540af106ee30305abfe9e34e02ad114",
          "79ba97df12a68e146c393ef6be1a1080532e27429889505983eb9281408cec20",
          "4a52805d0273f6e456bddfa95a385a6aa8e7b72b1258ea2d356dc9d0254b7128"),
}


def check(ok):
    if not ok:
        raise ValueError("trial evidence refused")


def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verified(data, digest, text=False):
    if text:
        clean = data.replace(b"\r\n", b"\n")
        check(b"\r" not in clean and data in (clean, clean.replace(b"\n", b"\r\n")))
        data = clean
    check(sha(data) == digest)
    return data


def pinned(path, digest, text=False):
    info = path.lstat()
    check(path.resolve(strict=True) == path and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
          and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT and info.st_size <= 8_000_000)
    with path.open("rb") as handle:
        data = handle.read(info.st_size + 1)
    check(len(data) == info.st_size)
    return verified(data, digest, text)


def running(deadline):
    check(type(deadline) is int and 0 < deadline - now() <= 150 * SECOND)
    for root in ROOT, LEDGER, PACKET, *(LEDGER / "packets" / f / "a1" for f in DRIVERS):
        try:
            (root / "STOP").lstat()
        except FileNotFoundError:
            continue
        raise PermissionError


def preflight(deadline):
    running(deadline)
    check(__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.platform == "win32"
          and sys.version_info[:3] == (3, 11, 9) and sys.implementation.name == "cpython" and sys.dllhandle
          and Path(sys.executable) == Path(sys._base_executable) == PY and Path(sys.base_prefix) == SYSTEM
          and Path.cwd().resolve(strict=True) == ROOT and PACKET.resolve(strict=True) == PACKET
          and Path(__file__).resolve(strict=True) == ROOT / "tools/tests/test_engine_choice.py")
    for name, digest in TEXT.items():
        pinned(ROOT / name, digest, True)
    for path, digest in EXACT.items():
        pinned(path, digest)
    prior = {}
    for family, (revision, manifest, review) in ACCEPTED.items():
        folder = LEDGER / "packets" / family / "a1"
        proof = json.loads(pinned(folder / "integration.json", manifest))
        note = pinned(folder / "review.md", review).splitlines()
        check(note[0] == b"ACCEPT" and note[1].endswith(("built_sha=" + proof["built_commit"]).encode())
              and proof["id"] == family and proof["commit"] == revision)
        # These data-only controls and counterexamples are historical. Never run recorded commands.
        logs = prior[family] = {}
        for group in ("test", "contract", "security", "faces" if family == GEO else "independent-rounding"):
            row = proof["after"][group]
            name = "after-" + group + ".log"
            check(row["revision"] == revision and row["exit"] == 0 and row["log"] == name)
            logs[group] = json.loads(pinned(folder / name, row["sha256"]))
    running(deadline)
    return prior


def authority(a, allow):
    check(a.keys() == {"arm", "allowed", "launch_ns", "process_ns", "gateway_ns", "submit_ns", "grants", "replays"})
    check(a["allowed"] is allow and a["arm"] == ("allow" if allow else "deny")
          and all(type(v) is int for k, v in a.items() if k not in ("arm", "allowed"))
          and a["grants"] == a["replays"] == 16 and a["launch_ns"] > 0
          and 0 < a["gateway_ns"] < a["submit_ns"] < a["process_ns"] - a["launch_ns"]
          and a["process_ns"] <= 20 * SECOND)


def media(data, prior):
    check(data.keys() == {"activation", "authority", "batch", "builtin_deprecation", "cases", "experiment",
                          "incumbent", "kernel_trials", "semantic_gate", "w08_sha256"})
    check(data["batch"] == "a5ac83fa807f9066c0d778b5823cc5f01eedcc824f9b6ca98f9fd0de217ff02d"
          and data["incumbent"] == "W08" and data["builtin_deprecation"] is True)
    authority(data["authority"], True)
    deny = prior["security"]
    authority(deny["denied_authority"], False)
    check(deny["candidate_commands"] == 0 and deny["revocations"] == 15 and deny["workspace_stop"] == 1
          and prior["contract"]["false_proofs"] == 5 and prior["contract"]["children"] == 0)

    rows, refs = data["cases"], data["w08_sha256"]
    # Full ordered case records and W08 output identities from accepted after-test, excluding all times.
    check(sha(canonical([rows, refs])) == "320814351a4aa4468a70e672badc01b99c2e88861c64a640f8bb4f234d669448")
    changes = {}
    for r, ref in zip(rows, refs, strict=True):
        n = r["differences"]
        check(r["peak_ok"] is True and r["bytes"] == 44 + 2*r["frames"] and r["signed_error"] == -n
              and r["max_abs_error"] == int(n > 0) and (r["output_sha256"] == ref) == (n == 0))
        if n:
            changes[r["case"]] = n
    check(len(rows) == 16 and sum(r["frames"] for r in rows) == 98617 and sum(changes.values()) == 24580
          and changes == dict(ties=1, thirds=2, edges=1, all0=6144, all1=10240, all2=8192))

    # Five PCM16 words at 8 kHz, including both signs of a half-step at peak 1.
    def witness(*words):
        header = bytes.fromhex("524946462e00000057415645666d74201000000001000100401f0000803e000002001000646174610a000000")
        return sha(header + struct.pack("<5h", *words))

    check(rows[8]["input_sha256"] == witness(-2, -1, 0, 1, 2) and refs[8] == witness(-1, -1, 0, 1, 1)
          and rows[8]["output_sha256"] == witness(-1, -1, 0, 0, 1))
    probe = prior["independent-rounding"]
    for row, d in zip(probe["measurements"], (2, 4, 8, 16, 32), strict=True):
        # Per residue block: negative half ties agree, positive half ties differ.
        signs = [16384 - 32768//d, 16384]
        check(row == dict(gain=f"1/{d}", samples=65536, changed_by_sign=signs, changed=sum(signs),
                          equal_peak=True, maximum_difference=1))
    check(sum(r["changed"] for r in probe["measurements"]) == probe["changed"] == 132096
          and probe["activation"] == "NOT_RUN"
          and probe["measurements"][1]["changed"] == sum(r["differences"] for r in rows[-3:]))
    gate = "FAIL" if changes else "PASS"
    check(data["semantic_gate"] == gate)
    return dict(semantic_gate=gate, discrepancies=changes, separate_five_gain_probe=probe["changed"],
                grants=16, replays=16, retained_denials=16)


def geometry(data, prior):
    check(data.keys() == {"activation", "batch", "experiment", "fallback", "first", "input_bytes",
                          "median_wall_ns", "output_bytes", "output_sha256", "runs"})
    check(data["batch"] == "a8b3bc09c6f038b4f086a42459f4cf76bffd92edd98d71f364288ed41e69d519"
          and data["fallback"] == "scalar" and type(data["input_bytes"]) is type(data["output_bytes"]) is int
          and data["input_bytes"] == 4577 and data["output_bytes"] == sum(84 + 50*n for n in (12, 16, 240)))
    faces = prior["faces"]["results"]
    volumes = [5*7*4, (46+4)*17, 35990*5]
    for row, n, volume in zip(faces, (12, 16, 240), volumes, strict=True):
        check(row["flipped_faces_denied"] == n and row["volume6"] == volume*6)
    replay, contract = prior["security"], prior["contract"]
    check([row["verified"] for row in faces] == data["output_sha256"] == replay["output_sha256"]
          and replay["verified_scalar_replay"] is True and replay["empty_scratch"] is True
          and replay["preflight_spawns"] == 0 and replay["activation"] == "NOT_RUN"
          and contract["seam"] == dict(same_bounds=True, distinct_faces=12, volume6=840, watertight=False)
          and contract["order_controls"] == 2 and contract["children"] == 0)
    return dict(semantic_gate="PASS", signed_volumes=volumes, retained_flips=268, retained_scalar_replay=True)


def assess(family, data, prior, elapsed):
    check(data["experiment"] == "PASS" and data["activation"] == "NOT_RUN"
          and prior["contract"]["contract"] == prior["security"]["security"] == "PASS")
    pcm = family == PCM
    result = media(data, prior) if pcm else geometry(data, prior)
    incumbent, candidate = ARMS[family]
    key = "kernel_trials" if pcm else "runs"
    order = [incumbent, candidate, candidate, incumbent, candidate, incumbent, incumbent, candidate]
    runs = data[key]
    check(type(runs) is list and [r["arm"] for r in runs] == order)
    total = data["authority"]["process_ns"] if pcm else 0
    series = {arm: [] for arm in ARMS[family]}
    for row in runs:
        if pcm:
            check(row.keys() == {"arm", "cold_ns", "warm_ns", "launch_ns", "process_ns", "traced_peak_bytes"}
                  and type(row["warm_ns"]) is list and type(row["traced_peak_bytes"]) is int
                  and 0 < row["traced_peak_bytes"] <= 16*1024**2)
            batches = [row["cold_ns"], *row["warm_ns"]]
            wall, setup = row["process_ns"], {}
        else:
            check(row.keys() == {"arm", "compute_ns", "setup_ns", "import_ns", "launch_ns", "wall_ns"})
            batches = row["compute_ns"]
            wall, setup = row["wall_ns"], {k: row[k] for k in ("setup_ns", "import_ns")}
        parts = [row["launch_ns"], *setup.values(), *batches]
        check(type(batches) is list and len(batches) == 6 and type(wall) is int
              and all(type(v) is int and v > 0 for v in parts)
              and max(batches) < (10 if pcm else 1)*SECOND
              and sum(parts) < wall <= (20 if pcm else 15)*SECOND)
        total += wall
        series[row["arm"]].append(dict(launch_ns=row["launch_ns"], first_ns=batches[0], wall_ns=wall,
                                        warm_ns=batches[1:], **setup))
    check(type(elapsed) is int and 0 < total < min(elapsed, 60*SECOND))

    stats = {}
    for arm, samples in series.items():
        stats[arm] = {}
        for metric in samples[0]:
            values = [x[metric] for x in samples]
            if metric == "warm_ns":
                values = sum(values, [])
            stats[arm][metric] = [min(values), median(values), max(values)]
    wall = {a: stats[a]["wall_ns"][1] for a in stats}
    winner = min(ARMS[family], key=wall.get)
    if not pcm:
        check(canonical(data["median_wall_ns"]) == canonical(wall) and data["first"] == winner)
    consistent = all(b["wall_ns"] < a["wall_ns"] for a, b in zip(*series.values(), strict=True))
    warm_win = stats[candidate]["warm_ns"][1] < stats[incumbent]["warm_ns"][1]
    if result["semantic_gate"] != "PASS":
        verdict = "wrong_output"
    elif wall[incumbent] == wall[candidate]:
        verdict = "tie"
    elif winner == incumbent:
        verdict = "slower"
    elif not consistent or not warm_win:
        verdict = "inconsistent_or_launch_only"
    else:
        verdict = "review_only"
    return dict(**result, retain=incumbent, candidate=verdict, lowest_median_wall=winner, min_median_max=stats)


def binding(family, nonce, start, end, raw):
    return sha(canonical([nonce, family, ACCEPTED[family][0], TEXT[DRIVERS[family]], start, end, sha(raw)]))


def capture(family, nonce, deadline):
    check(family in DRIVERS)
    preflight(deadline)
    cmd = [str(PY), "-IB", str(ROOT / DRIVERS[family]), "test"]
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="choice-") as tmp:
        check(Path(tmp).resolve(strict=True) == Path(tmp))
        env = dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                             "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "HIVE_STATE_DIR"), tmp)
        env.update(SYSTEMROOT=r"C:\Windows", WINDIR=r"C:\Windows", PATH=r"C:\Windows\System32",
                   DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true")
        running(deadline)
        start = now()
        limit = min(deadline, start + 80*SECOND)
        with subprocess.Popen(cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            timer = Timer((limit-now())/SECOND, proc.kill)
            timer.start()
            try:
                raw = proc.stdout.read(CAP+1)
                check(len(raw) <= CAP and not proc.stderr.read(1))
                code = proc.wait(timeout=2)
                check(code == 0)
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
        end = now()
        check(start < end < limit and not any(Path(tmp).iterdir()))
    check(not Path(tmp).exists())
    preflight(deadline)
    return start, end, raw, code, binding(family, nonce, start, end, raw)


def verify_capture(family, nonce, earliest, deadline, captured):
    start, end, raw, code, digest = captured
    check(type(code) is int and code == 0 and type(start) is type(end) is int
          and earliest <= start < end <= now() < deadline and end - start < 80*SECOND
          and type(raw) is bytes and len(raw) <= CAP and digest == binding(family, nonce, start, end, raw))


def decode(raw):
    check(type(raw) is bytes and 0 < len(raw) <= CAP)
    data = json.loads(raw)
    check(type(data) is dict and raw in (canonical(data)+b"\n", canonical(data)+b"\r\n"))
    return data


def fresh(family, raw, prior):
    data = decode(raw)
    key = "kernel_trials" if family == PCM else "runs"
    rows = data[key]
    old = prior["test"][key]
    if family == PCM:
        rows = rows + [data["authority"]]
        old = old + [prior["test"]["authority"]]
    check(len(set(map(canonical, rows))) == len(rows) and set(map(canonical, old)).isdisjoint(map(canonical, rows)))
    return data


def trial(history, deadline):
    # No serialized input path. Consume only these two private pipes, in order, once per run.
    nonce = secrets.token_hex(32)
    start = now()
    records = {}
    for family in PCM, GEO:
        captured = capture(family, nonce, deadline)
        verify_capture(family, nonce, start, deadline, captured)
        entered, end, raw, code, digest = captured
        data = fresh(family, raw, history[family])
        report = assess(family, data, history[family], end-entered)
        records[family] = dict(binding=digest, exit=code, start_ns=entered, end_ns=end,
                               stdout_sha256=sha(raw), observations=data, comparison=report)
        start = end
    running(deadline)
    return dict(experiment="PASS", activation="NOT_RUN", run=nonce, trials=records)


def refused(call):
    try:
        call()
    except (ValueError, TypeError, KeyError, PermissionError):
        return
    raise AssertionError("missing refusal")


def contract(history):
    from copy import deepcopy
    from unittest.mock import patch
    count = 0
    with patch.object(subprocess, "Popen") as spawn:
        for family, prior in history.items():
            base = prior["test"]
            pcm = family == PCM
            key = "kernel_trials" if pcm else "runs"
            wall = "process_ns" if pcm else "wall_ns"
            warm = "warm_ns" if pcm else "compute_ns"
            assess(family, base, prior, 80*SECOND)  # Only for fixture validation.
            edits = [
                (("activation",), "PASS"), (("experiment",), "FAIL"), (("batch",), "0"*64),
                (("artifact",), "result"), ((key,), base[key][:-1]), ((key,), base[key][::-1][1:] + base[key][:1]),
                ((key, 0, warm), [1]), ((key, 0, warm, 1), True), ((key, 0, warm, 2), -1),
                ((key, 0, "launch_ns"), 0), ((key, 0, wall), 1), ((key, 0, wall), 21*SECOND),
            ]
            if pcm:
                edits += [(("semantic_gate",), "PASS"), (("authority", "allowed"), False),
                          (("authority", "replays"), 15), (("authority", "grants"), 16.0),
                          (("cases", 8, "output_sha256"), base["w08_sha256"][8]),
                          (("cases", 8, "peak_ok"), 1), (("cases", 8, "differences"), 0),
                          (("w08_sha256", 1), base["w08_sha256"][0]), (("cases",), base["cases"][1:])]
            else:
                edits += [(("fallback",), "numpy"), (("first",), "numpy"), (("median_wall_ns", "scalar"), 1),
                          (("output_sha256",), base["output_sha256"][::-1]), (("output_bytes",), 13653)]
            for keys, value in edits:
                changed = deepcopy(base)
                target = changed
                for k in keys[:-1]:
                    target = target[k]
                target[keys[-1]] = value
                refused(lambda: assess(family, changed, prior, 80*SECOND))
                count += 1
            refused(lambda: assess(family, base, prior, 1))
            packet = canonical(base) + b"\n"
            refused(lambda: fresh(family, packet, prior))
            for invalid in (packet[:-2], packet+b"x", b'{"x":0,"x":1}' + b"\n", b'{"x":NaN}\n', b"x"*(CAP+1)):
                refused(lambda: decode(invalid))

        # Synthetic cost reversals never authorize a switch. Both arms still pay all measured intervals.
        prior = history[GEO]
        for offset, verdict in ((0, "tie"), (1, "slower"), (-1, "review_only")):
            record = deepcopy(prior["test"])
            for row in record["runs"]:
                row["wall_ns"] = 4*SECOND + (offset if row["arm"] == "numpy" else 0)
                row["compute_ns"] = [1 if row["arm"] == "numpy" else 2]*6
            record.update(first="scalar" if offset >= 0 else "numpy",
                          median_wall_ns=dict(scalar=float(4*SECOND), numpy=float(4*SECOND+offset)))
            result = assess(GEO, record, prior, 80*SECOND)
            check(result["candidate"] == verdict and result["retain"] == "scalar")
        record["output_sha256"][0] = "0"*64
        refused(lambda: assess(GEO, record, prior, 80*SECOND))
        spawn.assert_not_called()
    return dict(contract="PASS", children=0, rejected_edits=count, stale_reports=2,
                synthetic=["tie", "correct_slower", "review_only", "fast_wrong_refused"])


def security(history, deadline):
    from copy import deepcopy
    from unittest.mock import patch
    with patch.object(subprocess, "Popen") as spawn:
        nonce = "0"*64
        at = now() - SECOND
        packet = canonical(history[PCM]["test"]) + b"\n"
        digest = binding(PCM, nonce, at, at+1, packet)
        sample = (at, at+1, packet, 0, digest)
        verify_capture(PCM, nonce, at, deadline, sample)
        refused(lambda: verify_capture(GEO, nonce, at, deadline, sample))
        refused(lambda: verify_capture(PCM, "1"*64, at, deadline, sample))
        refused(lambda: verify_capture(PCM, nonce, at+1, deadline, sample))
        for altered in ((*sample[:3], 1, digest), (*sample[:4], "0"*64), (at, at+1, packet[:-1], 0, digest)):
            refused(lambda: verify_capture(PCM, nonce, at, deadline, altered))
        for table in TEXT, EXACT:
            for path in table:
                with patch.dict(table, {path: "0"*64}):
                    refused(lambda: capture(PCM, nonce, deadline))
        lf = b"a\nb\n"
        crlf = lf.replace(b"\n", b"\r\n")
        check(verified(crlf, sha(lf), True) == verified(lf, sha(lf), True))
        refused(lambda: verified(crlf, sha(lf)))
        for broken in b"a\r\nb\n", b"a\rb\n", b"a\r\r\nb\r\n":
            refused(lambda: verified(broken, sha(lf), True))
        refused(lambda: capture(GEO, nonce, now()-1))
        refused(lambda: capture("../other", nonce, deadline))
        with tempfile.TemporaryDirectory(dir=PACKET, prefix="choice-") as tmp:
            (Path(tmp) / "STOP").touch(exist_ok=False)
            with patch.object(sys.modules[__name__], "PACKET", Path(tmp)):
                refused(lambda: capture(PCM, nonce, deadline))
        check(not Path(tmp).exists())
        for family in PCM, GEO:
            prior = deepcopy(history[family])
            if family == PCM:
                prior["security"]["denied_authority"]["allowed"] = True
            else:
                prior["security"]["verified_scalar_replay"] = False
            refused(lambda: assess(family, prior["test"], prior, 80*SECOND))
            other = history[GEO if family == PCM else PCM]["test"]
            refused(lambda: fresh(family, canonical(other)+b"\n", prior))
        spawn.assert_not_called()
    return dict(security="PASS", children=0, pins=len(TEXT)+len(EXACT), swapped=2, bad_captures=6,
                stop=1, expired=1, false_authority=1, false_fallback=1)


if __name__ == "__main__":
    try:
        check(len(sys.argv) == 2 and sys.argv[1] in ("test", "contract", "security"))
        deadline = now() + 150*SECOND
        history = preflight(deadline)
        if sys.argv[1] == "test":
            result = trial(history, deadline)
        elif sys.argv[1] == "contract":
            result = contract(history)
        else:
            result = security(history, deadline)
        check(preflight(deadline) == history)
        output = canonical(result)
        check(len(output) <= CAP)
        print(output.decode("ascii"))
    except Exception as exc:
        import traceback
        print("refused", type(exc).__name__, [f.lineno for f in traceback.extract_tb(exc.__traceback__)][-5:])
        raise SystemExit(1)
