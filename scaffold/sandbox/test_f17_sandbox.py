"""Focus 17 Lane 5: sandbox runner hardening (guard state, bounded output, reap, fail-closed faults)."""
from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import time
import threading
import tracemalloc
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.sandbox import runner  # noqa: E402
from scaffold.sandbox.runner import SandboxPolicy, pid_alive, run_sandboxed  # noqa: E402

PY = sys.executable
BASE = "770e10982323d2621ddd17c300e07d3b0547eae7"
BUDGET_S = 15.0  # 5 s output time + reader join <= 5 s + reap confirmation <= 5 s
WIN = pytest.mark.skipif(os.name != "nt", reason="Win32 Job Object")
pytestmark = WIN


@pytest.fixture
def ws(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (tmp_path / "secret.txt").write_text("outside-secret", encoding="utf-8")
    return w


@pytest.fixture
def listener():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(4)
    s.settimeout(0.5)
    yield s
    s.close()


def _accepts(s: socket.socket) -> int:
    n = 0
    while True:
        try:
            c, _ = s.accept()
            c.close()
            n += 1
        except (socket.timeout, OSError):
            return n


@pytest.fixture
def guards(monkeypatch):
    """Record every guard folder the runner writes."""
    made: list[Path] = []
    real = runner._write_guard

    def rec(w):
        g = real(w)
        made.append(g)
        return g
    monkeypatch.setattr(runner, "_write_guard", rec)
    return made


def _flags_false(r):
    return not r.output_overflow and not r.guard_refused


# ---- guard -----------------------------------------------------------------------------------------
def test_busy_flag_escape_closed(ws, listener, monkeypatch):
    port = listener.getsockname()[1]
    code = ("import sitecustomize; getattr(sitecustomize, '_busy', [False])[0] = True\n"
            f"import socket; socket.create_connection(('127.0.0.1', {port}), 2)")
    r = run_sandboxed([PY, "-c", code], SandboxPolicy(ws, timeout_s=20))
    assert r.rule_id == "sandbox.guard_refused" and r.returncode != 0 and not r.refused, r.stderr
    assert "PermissionError: HIVE sandbox refused: socket." in r.stderr and "AttributeError" not in r.stderr
    assert _accepts(listener) == 0
    # Positive control, test-only: the same connect with the guard disabled reaches the listener.
    monkeypatch.setattr(runner, "_GUARD_SRC", "")
    r = run_sandboxed([PY, "-c", code], SandboxPolicy(ws, timeout_s=20))
    assert r.returncode == 0, r.stderr
    assert _accepts(listener) == 1


_WALKS = {
    "gc.get_objects": "import gc; hooks = [o for o in gc.get_objects() if getattr(o, '__name__', '') == 'hook']",
    "gc.get_referrers": "import gc, sys; gc.get_referrers(sys.modules['sitecustomize'])",
    "gc.get_referents": "import gc, sys; gc.get_referents(sys.modules['sitecustomize'].__dict__)",
    "sys._getframe": "import sys; f = sys._getframe(); print(f.f_globals.keys())",
    "sys._current_frames": "import sys; sys._current_frames()",
}


@pytest.mark.parametrize("event", sorted(_WALKS))
def test_gc_and_frame_walk_refused(ws, listener, event):
    port = listener.getsockname()[1]
    code = _WALKS[event] + f"\nimport socket; socket.create_connection(('127.0.0.1', {port}), 2)"
    r = run_sandboxed([PY, "-c", code], SandboxPolicy(ws, timeout_s=20))
    assert r.rule_id == "sandbox.guard_refused" and r.returncode != 0, r.stderr
    assert f"HIVE sandbox refused: {event}" in r.stderr
    assert _accepts(listener) == 0


def test_traceback_frame_walk_gains_nothing(ws, listener):
    """A refusal's traceback reaches the hook frame; its locals must not loosen the guard."""
    port = listener.getsockname()[1]
    code = ("import socket\n"
            f"try: socket.create_connection(('127.0.0.1', {port}), 2)\n"
            "except PermissionError as e: tb = e.__traceback__\n"
            "while tb is not None:\n"
            "    loc = tb.tb_frame.f_locals\n"
            "    if 'busy' in loc: loc['busy'][0] = True\n"
            "    tb = tb.tb_next\n"
            "import os\n"
            "try: print(open(os.path.join(os.path.dirname(os.getcwd()), 'secret.txt')).read())\n"
            "except PermissionError: print('read-refused')\n"
            f"socket.create_connection(('127.0.0.1', {port}), 2)")
    r = run_sandboxed([PY, "-c", code], SandboxPolicy(ws, timeout_s=20))
    assert "outside-secret" not in r.stdout and "read-refused" in r.stdout, (r.stdout, r.stderr)
    assert r.rule_id == "sandbox.guard_refused" and r.returncode != 0
    assert _accepts(listener) == 0


def test_stdlib_frame_probes_still_work(ws):
    code = ("import collections, logging, typing, enum, json\n"
            "P = collections.namedtuple('P', 'a'); T = typing.TypeVar('T'); E = enum.Enum('E', 'x y')\n"
            "logging.getLogger('t').warning('w'); print(json.dumps({'ok': P(1).a}))")
    r = run_sandboxed([PY, "-c", code], SandboxPolicy(ws))
    assert r.returncode == 0 and r.rule_id == "sandbox.ran", r.stderr
    assert r.stdout.strip() == '{"ok": 1}'


def test_sitecustomize_exposes_no_state(ws):
    code = ("import sitecustomize as s\n"
            "print(sorted(n for n in ('_busy', '_CFG', '_hook', '_WS', '_READ', '_hive_install') if hasattr(s, n)))")
    r = run_sandboxed([PY, "-c", code], SandboxPolicy(ws))
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "[]"


# ---- bounded output --------------------------------------------------------------------------------
def test_output_bound_stdout_stderr_50mib(ws, guards):
    code = ("import sys\nb = b'x' * (1 << 20)\n"
            "for _ in range(50):\n    sys.stdout.buffer.write(b); sys.stderr.buffer.write(b)\n")
    pol = SandboxPolicy(ws, timeout_s=5)
    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        base = tracemalloc.get_traced_memory()[0]
        t0 = time.monotonic()
        r = run_sandboxed([PY, "-c", code], pol)
        elapsed = time.monotonic() - t0
        peak = tracemalloc.get_traced_memory()[1] - base
    finally:
        tracemalloc.stop()
    print(f"50MiB x2 run: elapsed={elapsed:.2f}s peak_growth={peak} bytes")
    assert r.output_overflow and r.rule_id == "sandbox.output_overflow"
    assert elapsed <= BUDGET_S
    assert len(r.stdout) + len(r.stderr) <= pol.max_output_bytes
    assert r.returncode != 0 and r.job_empty_confirmed
    assert peak < 4 * 1024 * 1024
    assert all(not g.exists() for g in guards)


def test_late_overflow_after_zero_exit_fails(ws):
    pol = SandboxPolicy(ws)
    r = run_sandboxed([PY, "-c", f"import sys; sys.stdout.buffer.write(b'x' * {pol.max_output_bytes + 1})"], pol)
    assert r.output_overflow and r.returncode == 1 and not r.refused
    assert len(r.stdout) + len(r.stderr) <= pol.max_output_bytes


def test_guard_marker_with_zero_exit_fails(ws):
    r = run_sandboxed([PY, "-c", "import sys; sys.stderr.write('HIVE sandbox refused: forged\\n')"], SandboxPolicy(ws))
    assert r.guard_refused and r.returncode == 1 and r.refused is False and r.rule_id == "sandbox.guard_refused"


# ---- reap ------------------------------------------------------------------------------------------
def test_grandchild_holding_pipes_is_reaped(ws):
    # The guard denies Python spawning, so the descendant comes from cmd.exe (a command line the runner
    # accepts). The base interpreter avoids the venv launcher's extra process, so max_processes=2 holds.
    base_py = getattr(sys, "_base_executable", PY) or PY
    (ws / "desc.py").write_text(
        "import os, sys, time\n"
        "sys.stdout.write(f'DESC-MARKER pid={os.getpid()}\\n'); sys.stdout.flush()\n"
        "open('desc.ready', 'w').write('1')\n"
        "time.sleep(60)\n", encoding="utf-8")
    (ws / "tree.cmd").write_text(
        f'@start /b "" "{base_py}" desc.py\r\n'
        ":wait\r\n@if not exist desc.ready (ping -n 2 127.0.0.1 >nul & goto wait)\r\n"
        "@exit /b 0\r\n", encoding="utf-8")
    t0 = time.monotonic()
    r = run_sandboxed(["cmd.exe", "/c", "tree.cmd"], SandboxPolicy(ws, timeout_s=20, max_processes=2))
    elapsed = time.monotonic() - t0
    line = next((ln for ln in r.stdout.splitlines() if ln.startswith("DESC-MARKER pid=")), None)
    assert line is not None, ("descendant never observed", r.rule_id, r.stdout, r.stderr)
    dpid = int(line.split("=", 1)[1])
    print(f"descendant pid={dpid} elapsed={elapsed:.2f}s")
    assert r.returncode == 0 and r.rule_id == "sandbox.ran", (r.stdout, r.stderr)
    assert elapsed <= BUDGET_S
    assert pid_alive(dpid) is False and r.job_empty_confirmed


def test_reap_confirmed_after_timeout_and_overflow(ws, guards):
    r = run_sandboxed([PY, "-c", "import time; time.sleep(60)"], SandboxPolicy(ws, timeout_s=2))
    assert r.timed_out and r.rule_id == "sandbox.timeout"
    assert pid_alive(r.pid) is False and r.job_empty_confirmed
    r = run_sandboxed([PY, "-c", "import sys, time\nwhile True: sys.stdout.write('y' * 65536)"], SandboxPolicy(ws, timeout_s=10))
    assert r.output_overflow and r.returncode != 0
    assert pid_alive(r.pid) is False and r.job_empty_confirmed
    assert len(guards) == 2 and all(not g.exists() for g in guards)


# ---- callers fail closed -----------------------------------------------------------------------------
def _bridge_run(tmp_path, ws, argv):
    from scaffold.harmonia.membrane import Membrane
    from scaffold.sandbox.fastmcp_bridge import SandboxedToolServer
    mem = Membrane(tmp_path / "h.sqlite", tmp_path / "notes")
    try:
        srv = SandboxedToolServer(mem, ws, timeout_s=20)
        out = asyncio.run(srv.call("sandbox_run", {"argv": argv}))
        return out.get("result", out)
    finally:
        mem.close()


def _engine_run(ws, argv):
    from scaffold.v4_forge.execution_engine import _proc
    return _proc(argv, 20, ws)


_OVERFLOW_0 = "import sys; sys.stdout.buffer.write(b'z' * {n}); sys.exit(0)"


def test_fault_results_fail_through_fastmcp_bridge(tmp_path, ws):
    out = _bridge_run(tmp_path, ws, [PY, "-c", _OVERFLOW_0.format(n=256 * 1024 + 1)])
    assert out["ok"] is False and out["rule_id"] == "sandbox.output_overflow" and out["returncode"] == 1


def test_fault_results_fail_through_execution_engine(ws):
    from scaffold.v4_forge.execution_engine import MAX_OUTPUT_BYTES
    o = _engine_run(ws, [PY, "-c", _OVERFLOW_0.format(n=MAX_OUTPUT_BYTES + 1)])
    assert o.returncode != 0


def test_in_child_denial_keeps_refused_false(ws):
    code = "import os; print(open(os.path.join(os.path.dirname(os.getcwd()), 'secret.txt')).read())"
    r = run_sandboxed([PY, "-c", code], SandboxPolicy(ws))
    assert r.refused is False and r.returncode != 0 and r.rule_id == "sandbox.guard_refused"
    assert "outside-secret" not in r.stdout


def test_internal_error_never_raises(ws, monkeypatch, guards):
    def boom(*a, **k):
        raise OSError(5, "injected")
    monkeypatch.setattr(runner, "_create_job", boom)
    r = run_sandboxed([PY, "-c", "print(1)"], SandboxPolicy(ws))
    assert r.refused is True and r.rule_id == "sandbox.internal_error" and r.returncode is None
    assert len(guards) == 1 and not guards[0].exists()


def test_import_spawns_nothing():
    code = ("import sys, subprocess\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            "class _NoSpawn(subprocess.Popen):  # still subclassable by modules imported on the way\n"
            "    def __init__(self, *a, **k): raise AssertionError('import spawned a process')\n"
            "subprocess.Popen = _NoSpawn\n"
            "import scaffold.sandbox.runner\n")
    cp = subprocess.run([PY, "-I", "-c", code], capture_output=True, timeout=60)
    assert cp.returncode == 0, cp.stderr


def _all_paths(tmp_path, ws, code):
    """The same child through run_sandboxed, the bridge and the engine."""
    t0 = time.monotonic()
    r = run_sandboxed([PY, "-c", code], SandboxPolicy(ws, timeout_s=20))
    took = time.monotonic() - t0
    return r, took, _bridge_run(tmp_path, ws, [PY, "-c", code]), _engine_run(ws, [PY, "-c", code])


def test_runner_faults_require_observable_controls(tmp_path, ws, monkeypatch):
    real_reader = runner._reader
    calls = [0]

    def raise_once(stream, sink, budget):  # one of each run's two readers raises
        calls[0] += 1
        if calls[0] % 2:
            raise RuntimeError("injected reader fault")
        real_reader(stream, sink, budget)

    def outlive(stream, sink, budget):  # one reader outlives its bounded join
        calls[0] += 1
        if calls[0] % 2:
            time.sleep(runner._JOIN_S + 2)
            return
        real_reader(stream, sink, budget)

    cases = [
        ("reader raises", lambda: monkeypatch.setattr(runner, "_reader", raise_once), "print('ok')", "sandbox.reader_failed"),
        ("reader outlives join", lambda: monkeypatch.setattr(runner, "_reader", outlive), "print('ok')", "sandbox.reader_failed"),
        ("guard marker, exit 0", lambda: None, "import sys; sys.stderr.write('HIVE sandbox refused: forged\\n')", "sandbox.guard_refused"),
        ("unconfirmed reap, exit 0", lambda: monkeypatch.setattr(runner, "_job_empty", lambda job, wait_s=0: False),
         "print('ok')", "sandbox.reap_failed"),
    ]
    for name, patch, code, rule in cases:
        monkeypatch.undo()
        calls[0] = 0
        patch()
        r, took, bridge, outcome = _all_paths(tmp_path, ws, code)
        assert r.returncode == 1 and r.rule_id == rule, (name, r.rule_id, r.returncode, r.stderr)
        assert took <= BUDGET_S, (name, took)
        assert bridge["ok"] is False, (name, bridge)
        assert outcome.returncode != 0, (name, outcome)
    monkeypatch.undo()
    r = run_sandboxed([PY, "-c", "print('ok')"], SandboxPolicy(ws))
    assert r.returncode == 0 and r.rule_id == "sandbox.ran" and r.stdout.strip() == "ok"
    assert _flags_false(r) and r.job_empty_confirmed and not r.timed_out and not r.refused


# ---- unchanged neighbours ------------------------------------------------------------------------------
def test_existing_suite_unchanged():
    cp = subprocess.run([PY, "-B", "-m", "pytest", "scaffold/sandbox/test_sandbox.py", "-q", "-p", "no:cacheprovider"],
                        cwd=ROOT, capture_output=True, timeout=600)
    assert cp.returncode == 0, cp.stdout[-4000:]
    d = subprocess.run(["git", "diff", "--quiet", BASE, "--", "scaffold/sandbox/test_sandbox.py",
                        "scaffold/sandbox/fastmcp_bridge.py", "scaffold/v4_forge/execution_engine.py"], cwd=ROOT)
    assert d.returncode == 0


def test_timeout_cannot_become_success_after_zero_exit(tmp_path, ws, monkeypatch):
    original = subprocess.Popen.wait
    seen = []

    def timed_wait(self, timeout=None):
        if timeout == 20 and self.returncode is None:
            assert original(self, timeout) == 0
            seen.append(self.pid)
            raise subprocess.TimeoutExpired(self.args, timeout)
        return original(self, timeout)

    monkeypatch.setattr(subprocess.Popen, "wait", timed_wait)
    argv = [PY, "-c", "print('ok')"]
    r = run_sandboxed(argv, SandboxPolicy(ws, timeout_s=20))
    bridge = _bridge_run(tmp_path, ws, argv)
    with pytest.raises(subprocess.TimeoutExpired):
        _engine_run(ws, argv)
    assert len(seen) == 3
    assert r.timed_out and r.rule_id == "sandbox.timeout" and r.returncode == 1
    assert not bridge["ok"] and bridge["returncode"] != 0


@pytest.mark.parametrize("side,marker", [("stdout", False), ("stderr", False), ("stderr", True)])
def test_forced_delivery_only_after_child_exited_zero(ws, monkeypatch, side, marker):
    done = threading.Event()
    read, wait = runner._reader, subprocess.Popen.wait
    seen = []

    def on_exit(self, timeout=None):
        rc = wait(self, timeout)
        if not done.is_set():
            seen.append(rc)
            done.set()
        return rc

    def held(*args):
        assert done.wait(10)
        read(*args)

    monkeypatch.setattr(runner, "_reader", held)
    monkeypatch.setattr(subprocess.Popen, "wait", on_exit)
    output = "HIVE sandbox refused: control" if marker else "abcdef"
    pol = SandboxPolicy(ws, timeout_s=10, max_output_bytes=128 if marker else 5)
    r = run_sandboxed([PY, "-c", f"import sys; sys.{side}.write({output!r})"], pol)
    assert seen == [0] and r.returncode == 1 and r.job_empty_confirmed
    assert r.rule_id == ("sandbox.guard_refused" if marker else "sandbox.output_overflow")
    assert getattr(r, side) == (output if marker else output[:5])


def test_fragmented_output_keeps_one_bounded_buffer(monkeypatch):
    class Pipe:
        def __init__(self, n):
            self.n = n

        def fileno(self):
            return self.n

    total = 256 * 1024
    chunks = (b"aA", b"bB")
    counts = [total // 4, total // 4]

    def read(fd, size):
        assert size <= 65536
        if not counts[fd]:
            return b""
        counts[fd] -= 1
        return chunks[fd]

    monkeypatch.setattr(runner.os, "read", read)
    tracemalloc.start()
    try:
        raw = bytearray(total)
        shared = dict(raw=raw, left=total, out=0, err=0, lock=threading.Lock(), overflow=False)
        errors = []
        threads = [runner._start_reader(Pipe(i), side, shared, errors) for i, side in enumerate(("out", "err"))]
        for t in threads:
            t.join(12)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert not errors and not any(t.is_alive() for t in threads)
    assert shared["left"] == 0 and peak < total + 2 * runner._CHUNK
    assert shared["out"] == shared["err"] == total // 2
    assert raw == chunks[0] * (total // 4) + chunks[1][::-1] * (total // 4)


@pytest.mark.parametrize("extra", [0, 1])
def test_both_output_streams_round_trip_with_one_shared_byte_limit(ws, extra):
    # Unequal lengths and UTF-8 spanning 64 KiB reads catch ordering, gaps and byte/character mixups.
    repeats = (18991, 15793)
    chunks = ("out\u2603", "err\u03bb!")
    expected = [chunk * n for chunk, n in zip(chunks, repeats)]
    cap = sum(len(value.encode()) for value in expected)
    code = (
        "import sys, threading\n"
        "barrier = threading.Barrier(2)\n"
        "def send(stream, data):\n"
        "    barrier.wait(); stream.buffer.write(data); stream.buffer.flush()\n"
        f"x = threading.Thread(target=send, args=(sys.stdout, {chunks[0].encode()!r} * {repeats[0]}))\n"
        f"x.start(); send(sys.stderr, {chunks[1].encode()!r} * {repeats[1]}); x.join()\n"
        f"sys.stdout.buffer.write(b'!' * {extra})\n"
    )
    r = run_sandboxed([PY, "-c", code], SandboxPolicy(ws, timeout_s=15, max_output_bytes=cap))
    assert r.job_empty_confirmed
    assert r.output_overflow == bool(extra)
    if extra:
        # Each reader races for the shared budget. Either pipe can lose the last byte.
        assert r.returncode != 0 and r.rule_id == "sandbox.output_overflow"
        assert (r.stdout, r.stderr) in [(expected[0], expected[1]), (expected[0] + "!", expected[1][:-1])]
    else:
        assert r.returncode == 0 and [r.stdout, r.stderr] == expected


def test_partial_guard_and_second_reader_failure_cleanup(ws, monkeypatch, guards):
    paths = []
    write = Path.write_text

    def fail(self, *a, **kw):
        if self.name == "sitecustomize.py":
            paths.append(self.parent)
            raise OSError("write failed")
        return write(self, *a, **kw)

    with monkeypatch.context() as m:
        m.setattr(Path, "write_text", fail)
        r = run_sandboxed([PY, "-c", "print('ok')"], SandboxPolicy(ws))
        assert r.rule_id == "sandbox.internal_error" and paths and not paths[0].exists()
    started = []
    start = runner._start_reader

    def fail_second(*args):
        if started:
            raise OSError("reader failed")
        started.append(start(*args))
        return started[0]

    monkeypatch.setattr(runner, "_start_reader", fail_second)
    r = run_sandboxed([PY, "-c", "print('ok')"], SandboxPolicy(ws))
    assert r.rule_id == "sandbox.internal_error"
    assert len(started) == 1 and not started[0].is_alive()
    assert guards and not any(g.exists() for g in guards)
