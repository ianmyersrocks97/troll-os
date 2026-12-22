"""G1 CPU boundary test, Windows x64 only. Run at the worktree root via pinned Python -IB.

EXTEND W31's Windows Job Object and AppContainer controls with two nominated pipes.
This entry point only runs the synthetic test. The separate Notes adapter can add
one read-only handle under the broker's grant. No service or model is started here.
"""
from contextlib import contextmanager, ExitStack
import ctypes as C
from ctypes import wintypes as W
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import secrets
import select
import socket
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
ORIGINAL = Path("D:/Plans/hexGenieOS/runtime")
PYTHON = ORIGINAL / "python-no-build-s0-02-fix/Scripts/python.exe"
ARCHIVE = ORIGINAL / "downloads/llama-b12977-bin-win-cuda-13.5-x64.zip"
SOURCE = ROOT / "ops/g1_worker.cs"
COMPLETION = ROOT / "ops/g1_worker_completion.cs"
BASE = ROOT / "ledger/overseer/packets/HX-MASTER/a2/admission-a.json"
FILES = ("libomp.dll", "ggml-base.dll", "ggml.dll", "ggml-cpu-x64.dll",
         "llama.dll", "llama-common.dll", "mtmd.dll", "llama-server-impl.dll", "llama-server.exe")
PACKET_HASH = "06e388b28116b4dc6387cf24b0d982e2e0765ef078306a61f3e8c8149928bcdd"
PUBLISHER = "9498ee96fc0f1864422d0d9cc82edb0d5e604e3dc1b4dc80560d356a5d623a6e"
LIMIT = 256 << 20
CPU = 2000  # 1/100 percent, 20 percent of all host CPU time.
MAX_REPLY = 8192


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def source_hash(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def guard(work=None):
    require(sys.platform == "win32" and __debug__ and sys.flags.isolated
            and sys.dont_write_bytecode and C.sizeof(C.c_void_p) == 8
            and Path(sys.executable) == PYTHON and ROOT == Path.cwd()
            and ROOT.parent == Path("D:/hive-work") and (ROOT / ".git").is_file()
            and RUNTIME.resolve() == RUNTIME, "wrong launch context")
    dirs = [ROOT, RUNTIME, ROOT / "ledger/overseer", BASE.parent,
            ROOT / "ledger/overseer/packets/W31-BOX/a1", ROOT / "profile", ROOT / "profile/state"]
    if work is not None:
        require(work.parent == RUNTIME and work.name.startswith("g1-worker-")
                and work.is_dir() and work.resolve() == work, "outside disposable workspace")
        dirs.extend((work, work / "input", work / "state"))
    require(not any(os.path.lexists(d / "STOP") for d in dirs), "STOP")


# W31's launcher has a deliberately separate worktree guard. Reuse only its
# verified Win32 ABI, OS handles, library bindings and read-only helpers.
ABI = ROOT / "tools/windows_isolation.py"
require(ABI.resolve() == ABI and source_hash(ABI) ==
        "4c5b91ce2e0391b77cc2d3a5115b057f18f4811a7a55a78c6682d3d73ed18943", "W31 pin")
sys.path.insert(0, str(ROOT / "tools"))
import windows_isolation as box
sys.path.pop(0)
require(Path(box.__file__).resolve() == ABI, "wrong W31 module")

bind, checked, ref = box.bind, box.checked, C.byref
P, D, S = box.P, box.D, box.S
kernel, security, userenv = box.kernel, box.security, box.userenv


def packet():
    sys.path.insert(0, str(ROOT))
    try:
        from ops.g1_journey import encode, synthetic_request
        raw = encode(synthetic_request())
    finally:
        sys.path.pop(0)
    require(len(raw) == 689 and hashlib.sha256(raw).hexdigest() == PACKET_HASH,
            "synthetic packet changed")
    return raw


def pinned_json(path, expected):
    require(path.resolve(strict=True) == path, "indirect admission record")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected, "tool or evidence pin")
    return json.loads(raw)


def verify():
    guard()
    for path, expected in [
        (PYTHON, "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082"),
        (box.CSC, "eca02e6b15cde93009a59a3d129d5a77fb5008f2e1cf62cf573b6737c747ecc3"),
        (box.ACL, "cb9e55d4c02f4e55100724d2da9a1267f49e196bd39fcdf36cec6ea6314fad2a"),
    ]:
        require(path.resolve() == path and box.digest(path) == expected, "tool or evidence pin")
    require(SOURCE.resolve() == SOURCE and source_hash(SOURCE) ==
            "d56efca593fd937b65d9899d1be1bb073c64a0fef6f4dc18fc042333c88aa232",
            "probe source pin")
    require(COMPLETION.resolve() == COMPLETION and source_hash(COMPLETION) ==
            "7d5290b1ae82c6f5ce0979d66ec9d87c27897c305dde675f5bb3b8f89e1de010",
            "completion source pin")
    admission = pinned_json(BASE, "97c0e9751291a5a060d283e93a54716ad94a7cd6c9b234c2c9fc0c86bab82d71")
    evidence = admission["tools"]["llama.cpp"]
    path = ROOT / "pins.yaml"
    require(path.resolve(strict=True) == path, "indirect admission record")
    try:
        pins = json.loads(path.read_bytes())["tools"]["llama.cpp"]
    except (ValueError, KeyError, TypeError):
        raise RuntimeError("tool or evidence pin") from None
    # Only the entry used here, canonical JSON; unrelated pins.yaml edits do not matter.
    used = json.dumps({"tools": {"llama.cpp": pins}}, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    require(hashlib.sha256(used).hexdigest() ==
            "69d8ce115a84a1758e49a9cdbee43d6bc3c7648bf29974d2f4616400e0ec8539", "tool or evidence pin")
    require(pins["status"] == "HASH_VERIFIED_INSTALLED" and
            pins["version"] == evidence["version"] == "b12977" and
            pins["sha256"] == PUBLISHER and evidence["publisher_digest"] == "sha256:" + PUBLISHER,
            "publisher pin")
    return {name: evidence["files"][name] for name in FILES}, admission


def stage(work, manifest, env):
    """Read only the CPU and server closure from the verified archive. No extraction of paths."""
    guard(work)
    folder = work / "input"
    folder.mkdir()
    require(ARCHIVE.resolve() == ARCHIVE, "indirect archive")
    with ARCHIVE.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == PUBLISHER, "archive pin")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            for name in FILES:
                guard(work)
                match, = [p for p in archive.infolist() if Path(p.filename).name == name]
                data = archive.read(match)
                require(hashlib.sha256(data).hexdigest() == manifest[name], "member pin")
                with (folder / name).open("xb") as out:
                    out.write(data)
    # Compile a verified copy. No reopening a previously checked source by name.
    inputs = []
    for source, expected in ((SOURCE, "d56efca593fd937b65d9899d1be1bb073c64a0fef6f4dc18fc042333c88aa232"),
                             (COMPLETION, "7d5290b1ae82c6f5ce0979d66ec9d87c27897c305dde675f5bb3b8f89e1de010")):
        data = source.read_bytes().replace(b"\r\n", b"\n")
        require(hashlib.sha256(data).hexdigest() == expected, "worker source changed")
        copy = work / source.name
        with copy.open("xb") as stream:
            stream.write(data)
        inputs.append(str(copy))
    exe = folder / "worker.exe"
    subprocess.run([str(box.CSC), "/noconfig", "/nologo", "/target:exe", "/platform:x64",
                    "/reference:" + str(box.CSC.parent / "System.dll"), "/out:" + str(exe),
                    *inputs], env=env, cwd=work, capture_output=True,
                   timeout=20, check=True)
    (folder / "control").write_bytes(b"fixture")
    return dict(manifest, **{"worker.exe": box.digest(exe), "control": box.digest(folder / "control")})


def verify_stage(work, staged):
    guard(work)
    folder = work / "input"
    require(folder.resolve() == folder and set(staged) == set(FILES) | {"worker.exe", "control"}
            and {f.name for f in folder.iterdir()} == set(staged), "unexpected staged file")
    for name, expected in staged.items():
        f = folder / name
        require(f.resolve() == f and box.digest(f) == expected, "staged file changed")


@contextmanager
def profile(work, env):
    guard(work)
    create = bind(userenv, "CreateAppContainerProfile", C.c_long,
                  W.LPCWSTR, W.LPCWSTR, W.LPCWSTR, P, D, P)
    delete = bind(userenv, "DeleteAppContainerProfile", C.c_long, W.LPCWSTR)
    sid, label = P(), P()
    name = "HexGenie.Worker." + secrets.token_hex(12)
    hr = create(name, name, "Disposable CPU test", None, 0, ref(sid))
    require(hr == 0, f"create profile {hr}")
    try:
        checked(bind(security, "ConvertSidToStringSidW", W.BOOL, P, P)(sid, ref(label)))
        try:
            value = C.wstring_at(label.value)
        finally:
            bind(kernel, "LocalFree", P, P)(label)
        require(value.startswith("S-1-15-2-"), "unexpected SID")
        guard(work)
        subprocess.run([str(box.ACL), str(work / "input"), "/grant", "*" + value + ":(OI)(CI)(RX)"],
                       cwd=work, env=env, capture_output=True, check=True, timeout=10)
        yield sid
    finally:
        bind(security, "FreeSid", P, P)(sid)
        hr = delete(name)
        require(hr == 0, f"delete profile {name} {hr}")


def verify_token(process, sid):
    token = P()
    checked(bind(security, "OpenProcessToken", W.BOOL, P, D, P)(process, 8, ref(token)))
    try:
        query = bind(security, "GetTokenInformation", W.BOOL, P, D, P, D, P)
        needed = D()
        flag = D()
        checked(query(token, 29, ref(flag), 4, ref(needed)))  # TokenIsAppContainer
        require(flag.value == 1, "not an AppContainer")
        # W31 AppContainer. No LPAC claim or ambient capabilities.
        for key in (30, 31):
            query(token, key, None, 0, ref(needed))
            require(4 <= needed.value <= 65536, "invalid token length")
            buf = C.create_string_buffer(needed.value)
            checked(query(token, key, buf, C.sizeof(buf), ref(needed)))
            if key == 30:
                require(D.from_buffer(buf).value == 0, "unexpected capability")
            else:
                actual = P.from_buffer(buf)
                require(actual and bind(security, "EqualSid", W.BOOL, P, P)(actual, sid),
                        "AppContainer SID mismatch")
    finally:
        box.close(token)


def job_limits(job, memory=LIMIT, configure=False):
    limits = box.Limits()
    rate = (D * 2)(1 | 4, CPU)
    flags = 0x2000 | 8 | 0x100  # kill-on-close, active process count, process memory
    if configure:
        limits.basic.flags = flags
        limits.basic.count, limits.process_memory = 1, memory
        setinfo = bind(kernel, "SetInformationJobObject", W.BOOL, P, D, P, D)
        for key, value in ((9, limits), (15, rate)):
            checked(setinfo(job, key, ref(value), C.sizeof(value)))
    query = bind(kernel, "QueryInformationJobObject", W.BOOL, P, D, P, D, P)
    for key, value in ((9, limits), (15, rate)):
        checked(query(job, key, ref(value), C.sizeof(value), None))
    require(limits.basic.flags & flags == flags and limits.basic.count == 1 and
            limits.process_memory == memory and tuple(rate) == (5, CPU), "job limit mismatch")
    return limits.peak_process


@contextmanager
def pipe():
    rd, wr = os.pipe()
    with os.fdopen(rd, "rb", buffering=0) as source, os.fdopen(wr, "wb", buffering=0) as sink:
        yield source, sink


def drain(fd, reply):
    available = D()
    peek = bind(kernel, "PeekNamedPipe", W.BOOL, P, P, D, P, P, P)
    if not peek(msvcrt.get_osfhandle(fd), None, 0, None, ref(available), None):
        if C.get_last_error() == 109:  # ERROR_BROKEN_PIPE after normal exit
            return
        raise C.WinError(C.get_last_error())
    if available.value:
        require(len(reply) + available.value <= MAX_REPLY, "worker reply overflow")
        reply.extend(os.read(fd, available.value))


def launch(work, sid, env, staged, mode, port, *, transfer=None):
    """No arbitrary argv or loader options. The broker only passes a verified transfer."""
    verify_stage(work, staged)
    require(0 < port < 65536, "invalid invocation")
    if mode in ("vocab", "complete"):
        from ops.g1_worker_completion import checked_transfer, headroom
        payload, model, memory = checked_transfer(transfer, mode)
        headroom(memory)
    else:
        require(mode in ("wait", "probe", "devices") and transfer is None, "invalid invocation")
        payload = b"" if mode == "devices" else packet()
        model, memory = None, LIMIT
    require(len(payload) <= 4096, "pipe request limit")
    folder = work / "input"
    args = ([folder / "llama-server.exe", "--list-devices"] if mode == "devices"
            else [folder / "worker.exe", mode, str(port)])
    if model is not None:
        args.append(str(model))
    cmd = C.create_unicode_buffer(subprocess.list2cmdline(list(map(str, args))))
    block = C.create_unicode_buffer("\0".join(k + "=" + env[k] for k in sorted(env, key=str.upper)) + "\0")
    init = bind(kernel, "InitializeProcThreadAttributeList", W.BOOL, P, D, D, P)
    update = bind(kernel, "UpdateProcThreadAttribute", W.BOOL, P, D, S, P, S, P, P)
    require(C.sizeof(box.Startup) == 112 and C.sizeof(box.Limits) == 144, "x64 only")
    with ExitStack() as stack:
        child_in, parent_out = stack.enter_context(pipe())
        parent_in, child_out = stack.enter_context(pipe())
        nominated = [msvcrt.get_osfhandle(f.fileno()) for f in (child_in, child_out)]
        if model is not None:
            require(not os.get_handle_inheritable(model), "unexpected inheritable model handle")
            nominated.append(model)
        handles = (P * len(nominated))(*nominated)
        job = P(checked(bind(kernel, "CreateJobObjectW", P, P, P)(None, None)))
        stack.callback(lambda: job and box.close(job))
        job_limits(job, memory, configure=True)
        policies = [(0x20009, box.Caps(sid, None, 0, 0)),  # no capabilities
                    (0x20002, handles),                    # two pipes and optional read-only file
                    (0x20007, C.c_uint64(1<<52)),          # deny remote images
                    (0x2000d, job),                        # atomic job assignment
                    (0x2000e, D(1))]                       # restrict child processes
        size = S()
        init(None, len(policies), 0, ref(size))
        attrs = C.create_string_buffer(size.value)
        checked(init(attrs, len(policies), 0, ref(size)))
        stack.callback(bind(kernel, "DeleteProcThreadAttributeList", None, P), attrs)
        for key, value in policies:
            checked(update(attrs, 0, key, ref(value), C.sizeof(value), None, None))
        info, proc = box.Startup(), box.Process()
        info.cb, info.attrs = C.sizeof(info), C.addressof(attrs)
        info.geometry[7] = 0x100  # STARTF_USESTDHANDLES
        info.stdin, info.stdout, info.stderr = handles[0], handles[1], handles[1]
        guard(work)
        # DETACHED_PROCESS avoids an extra console host inside the one-process job.
        # EXTENDED_STARTUPINFO | UNICODE_ENVIRONMENT | SUSPENDED | DETACHED_PROCESS
        with ExitStack() as temporary:
            for handle in handles:
                os.set_handle_inheritable(handle, True)
                temporary.callback(os.set_handle_inheritable, handle, False)
            checked(box.create(str(args[0]), cmd, None, None, True, 0x0008040c, block,
                               str(folder), ref(info), ref(proc)))
        try:
            child_in.close()
            child_out.close()
            member = W.BOOL()
            checked(bind(kernel, "IsProcessInJob", W.BOOL, P, P, P)(proc.process, job, ref(member)))
            require(member.value, "worker unassigned")
            verify_token(proc.process, sid)
            guard(work)
            if payload:
                require(parent_out.write(payload) == len(payload), "short pipe write")
            parent_out.close()
            checked(bind(kernel, "ResumeThread", D, P)(proc.thread) == 1)
            start = time.monotonic()
            reply = bytearray()
            details = {}
            while box.wait(proc.process, 25) == 258:
                guard(work)
                if model is not None:
                    headroom(0)
                require(time.monotonic() - start < (480 if mode == "complete" else 90), "worker timeout")
                drain(parent_in.fileno(), reply)
                if mode == "wait" and b"G1 READY" in reply.splitlines():
                    details["peak_bytes"] = job_limits(job)
                    before = time.monotonic()
                    checked(box.close(job))
                    job.value = None
                    require(box.wait(proc.process, 2500) == 0, "worker survived job closure")
                    details["cancel_ms"] = round((time.monotonic() - before) * 1000, 3)
                    break
            require(box.wait(proc.process, 0) == 0, "worker missing exit")
            drain(parent_in.fileno(), reply)
            code = D()
            checked(bind(kernel, "GetExitCodeProcess", W.BOOL, P, P)(proc.process, ref(code)))
            require(code.value == 0, f"{mode} exit {code.value:#x}")
            if mode == "wait":
                require("cancel_ms" in details and details["cancel_ms"] < 2500, "missing cancellation")
            else:
                details["peak_bytes"] = job_limits(job, memory)
            require(0 < details["peak_bytes"] < memory, "worker memory observation")
            return details, bytes(reply)
        finally:
            if box.wait(proc.process, 0) != 0:
                box.terminate(proc.process, 70)
                box.wait(proc.process, 2000)
            box.close(proc.thread)
            box.close(proc.process)


def ack(reply):
    lines = [line for line in reply.splitlines() if line.startswith(b"G1 ")]
    require(len(lines) == 1, "missing or duplicate acknowledgment")
    match = re.fullmatch(rb"G1 ACK 689 ([a-f0-9]{64}) (10013|10061|10060)", lines[0])
    require(match and match[1].decode("ascii") == PACKET_HASH, "bad acknowledgment")
    return (dict(bytes=689, sha256=match[1].decode("ascii"), schema="g1-notes-input-v1"),
            {10013: "WSAEACCES", 10061: "WSAECONNREFUSED", 10060: "WSAETIMEDOUT"}[int(match[2])])


def environment(work):
    env = dict.fromkeys(("TEMP", "TMP", "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA"), str(work))
    env.update(SystemDrive="C:", SystemRoot=r"C:\Windows", WINDIR=r"C:\Windows",
               PATH=r"C:\Windows\System32", COMPLUS_EnableDiagnostics="0", OMP_NUM_THREADS="1")
    return env


def check():
    manifest, _ = verify()
    packet()
    RUNTIME.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=RUNTIME, prefix="g1-worker-") as name:
        work = Path(name)
        guard(work)
        env = environment(work)
        outside = work / "outside"
        outside.write_bytes(secrets.token_bytes(32))
        before = box.digest(outside)
        staged = stage(work, manifest, env)
        with profile(work, env) as sid, socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(2)
            listener.settimeout(2)
            port = listener.getsockname()[1]
            devices, text = launch(work, sid, env, staged, "devices", port)
            require(text.splitlines() == [b"Available devices:", b"  (none)"],
                    "unexpected server device listing")
            cancel, _ = launch(work, sid, env, staged, "wait", port)
            box.positive(listener)
            probe, reply = launch(work, sid, env, staged, "probe", port)
            require(not select.select([listener], [], [], 0.1)[0], "unexpected worker connection")
            box.positive(listener)
            handoff, network = ack(reply)
            verify_stage(work, staged)
            require(box.digest(outside) == before and not os.path.lexists(work / "attempt"),
                    "outside modified")
    require(not os.path.lexists(work), "disposable files remain")
    return dict(status="CPU_SMOKE_ONLY", activation=False, model_loaded=False, gateway="NOT_RUN",
                appcontainer=True, lpac=False, capabilities=0,
                handles="stdin and merged stdout pipes only",
                cpu_rate_percent=CPU // 100, process_limit=1, memory_limit=LIMIT,
                child_launch="denied", outside_read="denied", outside_write="denied",
                input_write="denied", tcp_loopback=network, parent_connections=2, worker_connections=0,
                scope="Only tested fixture paths and one TCP loopback socket. No general egress claim.",
                build="b12977", archive_sha256=PUBLISHER, source_sha256=source_hash(SOURCE),
                completion_sha256=source_hash(COMPLETION), binary_sha256=staged["worker.exe"],
                ggml_cpu_add=[8, -1, 7, 5], ggml_threads=1,
                llama_gpu_offload=False, server_available_accelerators=[], server=devices,
                handoff=handoff, probe=probe, cancel=cancel, profile_deleted=True, work_removed=True)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
