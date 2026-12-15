"""Run -IB at the assigned root with test, contract or security. Private test only."""
import base64
import csv
import ctypes as ct
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import ssl
import stat
import subprocess
import sys
import time

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
PACKETS = BASE / "ledger/overseer/packets"
PACKET = PACKETS / "W19-PAIR/a1"
RUNNER = BASE / "scaffold/runner"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
SITE = PYTHON.parents[1] / "Lib/site-packages"
SCRIPT = RUNNER / "test_paired_trial.py"
PINS = {
    "runner/paired_trial.py": "eca8fd66b8e132dbc4c2760d37dbe9c2fda8bd17e7097fdfcb18cb04794b63e4",
    "runner/processes.py": "af739cae6204c5bb40d7a73ccf07f944c62e20fb4bdf5aea903df7e36f8a2c9c",
    "runner/run_workorder.py": "1a37ea0e967a4510afa264f4c00ed268550c879c7cb0aea7a16d68c57c3f87f5",
    "runner/continuation.py": "c663b7a8c373e92759fffc75e401ce85ec8933b308d0f6fde1c897928149643b",
    "runner/stage_receipt.py": "4299d4f944b40d5b6512640a96e98bd8b0d83eff2c0f8a5dfdd1736b8f291037",
    "runner/resource_window.py": "ee17d2f562e2c844524e1a5bd9a97556b26fdd690e63ce600283376e499798c5",
    "runner/file_primitives.py": "5d009c7cf1e0233c9442baa2c05d30fbf7bdd8912348b3aa33b70ff6eac48cec",
    "durable/owned_pipeline.py": "5500d50516dea4d862697c14a47e193adbb7a0088a09d5f7863abad99fc5c267",
    "durable/local_query.py": "4f34586529b96bfb84f94d7d5c4bc1921bcf46ca76551bc9e93a12b7c44400cb",
    "durable/receipt_effect.py": "bd6eb0425f2de148b1d4a194193fe6e898cfd603238df3469bcc4241d23676c8",
    "durable/executor_bridge.py": "d90fea8b729e951f89e3b4bf8c368b252141d3e8d641c09ec5676c82fdecf277",
    "durable/executor_dependencies.json": "80e92fcd3aae6adfce1bfa2877ea6433971639c79da1c72276bb3d96959861ce",
}


def stopped():
    return any(os.path.lexists(p) for p in (BASE / "STOP", PACKETS.parent / "STOP", Path.cwd() / "STOP"))


def plain(path):
    for p in (*reversed(path.parents), path):
        assert not p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    assert path.resolve(strict=True) == path


def checked(path, pin):
    plain(path)
    data = path.read_bytes()
    if path == RUNNER / "paired_trial.py":
        data = data.replace(b"\r\n", b"\n")
    assert sha256(data).hexdigest() == pin
    return data


def preflight():
    assert sys.version_info[:2] == (3, 11) and sys.flags.isolated and sys.dont_write_bytecode
    assert os.name == "nt" and Path(sys.executable) == PYTHON and not stopped()
    assert Path(__file__).resolve() == SCRIPT
    plain(PACKET)
    w05 = json.loads(checked(PACKETS / "W05/a1/s9-dbos-preflight.json",
                            "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"))
    tls = json.loads(checked(PACKETS / "W19/a1/s9-tls-dependencies.json",
                            "5f3c9019b1d619f12c49e8956054f508a811c612c2ce5e90066d54ce4de9f4c9"))["evidence"]
    pins = json.loads(checked(BASE / "pins.yaml",
                             "5edd01af540d26e6cbff3d8439cc0d18ba57c015385936f8606a6b8d44e5f6ef"))
    checked(PYTHON, w05["interpreter_sha256"])
    assert w05["lock_sha256"] == pins["python_lock"]["sha256"]
    lock = checked(BASE / "requirements.lock", w05["lock_sha256"]).decode().lower()
    for name, pin in PINS.items():
        checked(BASE / "scaffold" / name, pin)
    records = {dist: entry["record_hash"] for dist, entry in w05["records"].items()}
    for name, info in tls.items():
        assert pins["tools"][name]["sha256_manifest_digest"] == w05["lock_sha256"]
        assert info["version"] == pins["tools"][name]["version"]
        records[f"{name}-{info['version']}.dist-info"] = info["record_sha256"]
    checked_dirs = set()
    for dist, digest_pin in records.items():
        name, version = dist.removesuffix(".dist-info").rsplit("-", 1)
        assert f"\n{name.replace('_', '-')}=={version} " in "\n" + lock
        record = checked(SITE / dist / "RECORD", digest_pin)
        native = {}
        for label, digest, size in csv.reader(record.decode().splitlines()):
            rel = Path(label)
            # The SDK header and script entry points are outside site-packages.
            if (not digest or rel.as_posix().startswith("../../Scripts/") or
                    rel.as_posix() == "../../include/site/python3.11/greenlet/greenlet.h"):
                continue
            assert not rel.anchor and ".." not in rel.parts and ":" not in label
            path = SITE / rel
            if path.parent not in checked_dirs:
                plain(path.parent)
                checked_dirs.add(path.parent)
            assert not path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            raw = path.read_bytes()
            assert len(raw) == int(size) and digest == "sha256=" + base64.urlsafe_b64encode(
                sha256(raw).digest()).decode().rstrip("=")
            if rel.suffix.lower() in {".pyd", ".dll"}:
                native[rel.as_posix()] = sha256(raw).hexdigest()
        if name in tls:
            assert native == tls[name]["native"]
    assert not stopped()


def create_home(home):
    # Protected DACL on a NEW directory only. Inheritable full access for its creator.
    class Attributes(ct.Structure):
        _fields_ = [("size", ct.c_ulong), ("descriptor", ct.c_void_p), ("inherit", ct.c_int)]
    descriptor = ct.c_void_p()
    convert = ct.windll.advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW
    assert convert("D:P(A;OICI;FA;;;CO)(A;;FA;;;OW)", 1, ct.byref(descriptor), None)
    try:
        attrs = Attributes(ct.sizeof(Attributes), descriptor, 0)
        assert ct.windll.kernel32.CreateDirectoryW(str(home), ct.byref(attrs))
    finally:
        ct.windll.kernel32.LocalFree(descriptor)


def environment(home):
    env = dict.fromkeys(("TMP", "TEMP", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                         "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "HIVE_STATE_DIR"), str(home))
    return dict(env, SYSTEMROOT=r"C:\Windows", WINDIR=r"C:\Windows", SYSTEMDRIVE="C:",
                PATH=str(PYTHON.parent) + r";C:\Windows\System32", HIVE_RESOURCE_FIXTURE="1",
                DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true", DBOS_DISABLE_TELEMETRY="true")


def launch(mode):
    assert Path.cwd() == BASE
    home = PACKET / ("profile-" + secrets.token_hex(8))
    create_home(home)
    try:
        plain(home)
        sys.path.insert(0, str(RUNNER))
        import processes
        result = processes.owned_run([str(PYTHON), "-IB", "-S", str(SCRIPT), "_" + mode],
                                     home, environment(home), "", home / "out", home / "err",
                                     68, lambda: "STOP" if stopped() else None)
        assert "Windows" in result["tree_control"] and not result["stop_reason"]
        assert result["stderr"]["bytes"] == 0
        lines = (home / "out").read_text().splitlines()
        for line in lines:
            assert re.fullmatch(r"(PASS|FAIL|COUNT|PAIR) [a-z0-9= ._,-]{1,350}", line)
            print(line)
        assert lines and lines[-1] == "PASS " + mode and result["exit_code"] == 0
    finally:
        shutil.rmtree(home)
    assert not home.exists()
    print("PASS job_cleanup seconds", result["elapsed_seconds"])


def scope(event, args):
    if event.startswith("socket.") or event in ("os.system", "os.exec", "os.startfile", "os.spawn"):
        raise PermissionError
    if event == "subprocess.Popen":
        assert sys.argv[1] != "_worker" and args[0] in (None, str(PYTHON))
        assert args[1] == subprocess.list2cmdline([str(PYTHON), "-IB", "-S", str(SCRIPT), "_worker"])
    if event == "open" and args[2] & (os.O_CREAT | os.O_WRONLY | os.O_RDWR | os.O_TRUNC | os.O_APPEND):
        if not isinstance(args[0], int):
            assert Path(args[0]).resolve().is_relative_to(Path.cwd())


def denied(callback, *args):
    try:
        callback(*args)
    except p.Denied as exc:
        assert not str(exc)
        return
    raise AssertionError


def dispatch(attempt, pipe):
    attempt.start(pipe, attempt.header, p.PUBLIC[attempt.grant.work_id])


def audit(task, count, expected):
    import continuation as c
    d = task.d
    job, = d.s.jobs()
    state = d.meta(job)
    history = state["history"]
    assert job["state"] == expected and state["lease"] is None
    assert not any(row["pending"] for row in history) and d.debit() == 0
    assert len(history) == count == state["attempt"] == state["context"]["number"]
    assert history[-1]["attempt"] == count and state["context"]["summary"]["last_attempt"] == count - 1
    assert list(d.root.rglob("receipt*.json")) == ([task.path] if expected == "PROMOTED" else [])
    if expected == "PROMOTED":
        before, data = task.path.stat(), task.path.read_bytes()
        ok, _, receipt = c.receipt_effect.validate_file(task.path, task.spec["work_id"])
        assert ok and receipt["verdict"] == dict(sha256=task.spec["digest"],
                                                  generation=job["generation"], attempt=count)
        assert c.usage(receipt) == 0 and receipt["usage"] == history[-1]["usage"]
        assert all(receipt["usage"][k] is None for k in ("peak_ram", "peak_vram", "energy_j", "gpu_minutes"))
        assert job["result"]["sha256"] == history[-1]["sha256"] == sha256(data).hexdigest()
        assert c.receipt_effect.write_once(task.path, receipt) == "exists_identical"
        try:
            c.receipt_effect.write_once(task.path, dict(receipt, verdict={"sha256": "0" * 64}))
        except c.receipt_effect.Conflict:
            pass
        else:
            raise AssertionError
        assert task.path.read_bytes() == data and os.path.samestat(before, task.path.stat())
        assert task.path.stat().st_mtime_ns == before.st_mtime_ns
        assert d.s.get_job(job["id"]) == job and d.meta(job) == state
        assert all(t not in data for t in (b"PRIVATE", b"BEGIN", b"\\", b"fixture.bin",
                                            str(Path.cwd()).encode(), *p.PUBLIC.values()))
    return sum(row["input_bytes"] for row in history)


def ms(start):
    return round((time.perf_counter() - start) * 1000, 2)


def comparison(host):
    outcomes = []
    # ABBA. Both tasks occupy both the first-use and warm positions in each arm.
    for i, forward in enumerate((False, True, True, False)):
        ids = tuple(p.PUBLIC)
        if i >= 2:
            ids = ids[::-1]
        start = time.perf_counter()
        with p.connection(forward) as pipe:
            setup = ms(start)
            assert pipe.peer == pipe.approved and pipe.child.pid != os.getpid()
            assert pipe.tls.version() == "TLSv1.3"
            before, answers, payload, times = pipe.tx + pipe.rx, {}, 0, []
            for wid in ids:
                tick = time.perf_counter()
                with p.task(host, wid) as task:
                    a = p.Attempt(task, pipe.approved)
                    dispatch(a, pipe)
                    answer = a.answer(pipe)
                    rec = a.commit(pipe, answer)
                    times.append(ms(tick))
                    answers[wid] = rec["verdict"]["sha256"]
                    assert answer[32:] == sha256(p.PUBLIC[wid]).digest()
                    denied(a.commit, pipe, answer)
                    denied(p.Attempt, task, pipe.approved)
                    payload += audit(task, 1, "PROMOTED")
            tick = time.perf_counter()
            with p.task(host, ids[0]) as task:
                a = p.Attempt(task, pipe.approved)
                dispatch(a, pipe)
                a.cancel.set()
                denied(a.answer, pipe)
                a.stop("cancel")
                payload += audit(task, 1, "BLOCKED")
            assert payload == sum(map(len, p.PUBLIC.values())) + len(p.PUBLIC[ids[0]])
            cancel = ms(tick)
            work = pipe.tx + pipe.rx - before
            cleanup = time.perf_counter()
        assert pipe.child.returncode == 0 and (0 < pipe.copied < pipe.tx + pipe.rx if forward else not pipe.copied)
        outcomes.append((answers, payload, work))
        print("PAIR", "copy" if forward else "direct", "order", i + 1,
              "ab" if ids[0].endswith("A") else "ba", "setup_ms", setup, "first_ms", times[0],
              "warm_ms", times[1], "close_ms", ms(cleanup), "tx", pipe.tx, "rx", pipe.rx,
              "work_bytes", work, "copied", pipe.copied, "input", payload, "cancel_ms", cancel,
              "attempts 3 accepted 2 cancelled 1 errors 0 receipts 2", flush=True)
    assert outcomes[0] == outcomes[1] and outcomes[2] == outcomes[3]
    assert sum(item[1] for item in outcomes) == 19200
    print("COUNT attempts 12 accepted 8 cancelled 4 errors 0 receipts 8 replay_unchanged 8 input 19200")


def recovery(host):
    """Drop a verified transport with uncommitted work. Reclaim on a fresh pair."""
    with p.task(host, "HX-PAIR-A") as task:
        local = task.local()
        with p.connection() as old:
            first = p.Attempt(task, old.approved)
            dispatch(first, old)
            delayed = first.answer(old)
            old.child.kill()
            assert old.child.wait(timeout=2) != 0
            denied(first.commit, old, delayed)
            first.stop("disconnect")
        assert audit(task, 1, "RETRY_READY") == 128
        with p.connection() as active:
            assert active.peer != old.peer
            fresh = p.Attempt(task, active.approved)
            assert fresh.job["generation"] > first.job["generation"]
            assert fresh.job["owner"] != first.job["owner"]
            dispatch(fresh, active)
            denied(dispatch, fresh, active)
            correct = fresh.answer(active)
            assert delayed != correct and delayed[32:] == correct[32:] == local
            denied(fresh.commit, active, delayed)
            assert not task.path.exists()
            fresh.commit(active, correct)
            committed = task.path.read_bytes()
            denied(first.commit, active, delayed)
            denied(first.stop, "disconnect")
            denied(fresh.commit, active, delayed)
            assert task.path.read_bytes() == committed and task.local() == local
            assert audit(task, 2, "PROMOTED") == 256
            print("COUNT disconnect 1 attempts 2 accepted 1 receipts 1 bytes 256 retry 1 stale_rejected 1")
    return old.approved


def contract(host):
    from unittest.mock import patch
    old = recovery(host)
    with p.connection() as pipe:
        with p.task(host, "HX-PAIR-A") as task:
            attempt = p.Attempt(task, old)
            count = pipe.tx
            denied(dispatch, attempt, pipe)
            assert pipe.tx == count
            attempt.stop("other-peer")
            assert audit(task, 1, "BLOCKED") == 0
        print("PASS cross_peer")
        for fault in ("withdraw", "cancel", "pressure"):
            with p.task(host, "HX-PAIR-B") as task:
                a = p.Attempt(task, pipe.approved)
                dispatch(a, pipe)
                row = p.sensors()
                if fault == "withdraw":
                    a.grant.revoke()
                elif fault == "cancel":
                    a.cancel.set()
                else:
                    row["cpu"] = 100
                with patch.object(p, "sensors", return_value=row):
                    denied(a.answer, pipe)
                a.stop(fault)
                assert audit(task, 1, "BLOCKED") == 3072
                print("PASS", fault)
    with p.connection() as pipe:
        for fault in ("expiry", "stale", "withdraw_at_commit"):
            with p.task(host, "HX-PAIR-A") as task:
                a = p.Attempt(task, pipe.approved)
                dispatch(a, pipe)
                answer = a.answer(pipe)
                permit = host._permit

                def inject(grant):
                    permit(grant)
                    if grant is a.grant:
                        if fault == "expiry":
                            # Exercise actual expiration of the stored lease at the final fence.
                            a.lease["expires"] = time.time() - 1
                            task.d.checkpoint(a.job, lease=a.lease)
                        elif fault == "stale":
                            task.d.checkpoint(a.job, lease=dict(a.lease, generation=a.lease["generation"] + 1))
                        else:
                            grant.revoke()

                with patch.object(host, "_permit", side_effect=inject):
                    denied(a.commit, pipe, answer)
                # Never clear an alien reservation. Leave the lost lease for reconciliation.
                assert not task.path.exists() and task.d.s.get_job(task.jid)["state"] == "REVIEWING"
                assert task.d.meta(a.job)["history"][-1]["pending"]
                print("PASS", fault)


def security(host):
    import io
    from unittest.mock import patch
    for fault, failures in (("missing", (ssl.SSLError, EOFError)), ("wrong-worker", (p.Denied,)),
                            ("wrong-driver", (EOFError,)), ("timeout", (TimeoutError,))):
        try:
            with p.connection(fault=fault):
                raise AssertionError
        except failures:
            print("PASS", fault.replace("-", "_"), "reaped")
    for raw, failure in ((b"\x00\x00", p.Denied), (b"\xff\xff", p.Denied),
                         (b"\x00\x20test", EOFError), (b"\x01", EOFError)):
        try:
            p.Pipe(io.BytesIO(raw), None).receive()
        except failure:
            continue
        raise AssertionError
    print("PASS malformed_frame")
    with p.connection() as pipe:
        with p.task(host, "HX-PAIR-B") as task:
            a = p.Attempt(task, pipe.approved)
            count, raw = pipe.tx, p.PUBLIC[a.grant.work_id]
            for k, value in (("source", "private"), ("source", "public"), ("source", None),
                             ("owner", "another"), ("attempt", True), ("peer", "other"),
                             ("generation", -1), ("operation", "command"), ("work_id", "HX-PAIR-A"),
                             ("digest", "a" * 64), ("url", "https://invalid.invalid"),
                             ("path", "../private"), ("role", "driver")):
                denied(a.start, pipe, {**a.header, k: value}, raw)
            for data in (raw[::-1], bytearray(raw), b"unknown", None, b""):
                denied(a.start, pipe, a.header, data)
            with patch.object(p.time, "time_ns", return_value=a.grant.expires_ns):
                denied(dispatch, a, pipe)
            with patch.object(host._gateway, "decide", return_value=None) as gateway:
                denied(dispatch, a, pipe)
                gateway.assert_called_once()
            assert pipe.tx == count and not a.sent
            a.stop("unauthorized")
            assert audit(task, 1, "BLOCKED") == 0
            print("PASS source_scope_operation_role_digest_expired_gateway_denied")
        with p.task(host, "HX-PAIR-A") as task:
            local = task.local()
            a = p.Attempt(task, pipe.approved)
            dispatch(a, pipe)
            valid = a.answer(pipe)
            # Faults at the authenticated read boundary. Keep both lengths and binding intact.
            wrong = valid[:-1] + bytes([valid[-1] ^ 1])
            for malformed in (valid[:-1], valid + b"x", bytearray(valid), None, b"credential-canary",
                              valid[32:] + valid[:32], wrong):
                denied(a.commit, pipe, malformed)
                assert not task.path.exists()
            a.stop("unverified")
            assert audit(task, 1, "BLOCKED") == 128 and task.local() == local
            print("PASS changed_equal_length_malformed_local_retained")


def inside(mode):
    home = Path.cwd()
    assert sys.flags.no_site and home.parent == PACKET and re.fullmatch(r"profile-[a-f0-9]{16}", home.name)
    plain(home)
    assert dict(os.environ) == environment(home)
    in_job = ct.c_int()
    assert ct.windll.kernel32.IsProcessInJob(ct.c_void_p(-1), None, ct.byref(in_job)) and in_job.value
    sys.addaudithook(scope)
    sys.pycache_prefix = str(home / "unused-bytecode")
    sys.path.extend((str(SITE), str(BASE), str(RUNNER)))
    global p
    import paired_trial as p
    if mode == "_worker":
        try:
            p.worker()
        except ssl.SSLError as exc:
            if exc.reason == "PEER_DID_NOT_RETURN_A_CERTIFICATE":
                raise SystemExit(11) from None
            raise
        except p.Denied:
            raise SystemExit(12) from None
        return
    with (home / "policy.yaml").open("xb") as file:
        file.write(b"policy_version: 1\n")
    from scaffold.runner import file_primitives
    host = file_primitives.FileHost(home)
    import resource_window
    import continuation
    {"_test": comparison, "_contract": contract, "_security": security}[mode](host)
    print("PASS", mode[1:])


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        raise SystemExit(2)
    mode = sys.argv[1]
    try:
        preflight()
        if mode in ("test", "contract", "security"):
            launch(mode)
        elif mode in ("_test", "_contract", "_security", "_worker"):
            inside(mode)
        else:
            raise SystemExit(2)
    except SystemExit:
        raise
    except BaseException as exc:
        if mode != "_worker":
            tb = exc.__traceback__
            frames = []
            while tb:
                frames.append(str(tb.tb_lineno))
                tb = tb.tb_next
            print("FAIL", type(exc).__name__.lower(), ",".join(frames))
        raise SystemExit(1) from None
