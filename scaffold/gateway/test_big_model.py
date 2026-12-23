"""The opt-in big-model lane. Every server is a fake: no model is loaded and LM Studio is never touched."""
import contextlib
import copy
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import zipfile
from types import SimpleNamespace

import psutil
import pytest

from scaffold.gateway import big_model, vram_swap
from scaffold.v4_runtime import router as router_mod

REAL = big_model.declaration()
GPT = {"identifier": vram_swap.INCIDENT_MODEL, "contextLength": 8192, "parallel": 4, "status": "idle"}

# Stands in for Basalt's server: 503 on /health while "loading", then loaded=true, and completions.
FAKE_SERVER = """
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
port, model, mode = int(sys.argv[1]), sys.argv[2], sys.argv[3]
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, body, code=200):
        data = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        if mode == "loading": return self.reply({"loaded": False}, 503)
        self.reply({"loaded": True, "model": model, "max_context": 4096 if mode == "small" else 1048576})
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.reply({} if mode == "broken" else {"choices": [{"message": {"content": "ready"}}]})
HTTPServer(("127.0.0.1", port), H).serve_forever()
"""


def _digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def lane_env(tmp_path, monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    tool, lane, pack = copy.deepcopy(REAL)
    runtime, data = tmp_path / "runtime", tmp_path / "data"
    (runtime / "bin").mkdir(parents=True)
    with zipfile.ZipFile(runtime / "r.zip", "w") as z:
        z.writestr("top/bin/basalt.exe", b"engine")
        z.writestr("top/serve/server.py", b"code")
    (runtime / "serve").mkdir()
    (runtime / "bin/basalt.exe").write_bytes(b"engine")
    (runtime / "serve/server.py").write_bytes(b"code")
    (runtime / "serve_long.py").write_bytes(b"wrapper")
    (tmp_path / "python.exe").write_bytes(b"python")
    weights = tmp_path / "pack.basalt"
    weights.write_bytes(b"weights")
    tool.update(runtime_path=str(runtime), data_path=str(data), archive="r.zip",
                archive_sha256=_digest((runtime / "r.zip").read_bytes()),
                binaries={"bin/basalt.exe": _digest(b"engine"), "serve_long.py": _digest(b"wrapper")},
                python={"path": str(tmp_path / "python.exe"), "sha256": _digest(b"python"),
                        "base_path": str(tmp_path / "python.exe"), "base_sha256": _digest(b"python")})
    lane.update(port=port, base_url=f"http://127.0.0.1:{port}/v1")
    pack.update(path=str(weights), size_bytes=7, sha256=_digest(b"weights"), status="ADMITTED")
    env = SimpleNamespace(tool=tool, lane=lane, pack=pack, runtime=runtime, weights=weights, calls=[],
                          spawned=[], mode="ok", lms=[], lms_after_load=None, free_c=20e9, free_c_after=None,
                          free_ram=40 * 2**30, free_commit=48 * 2**30, free_vram=15000,
                          restore_error=None, state=data / big_model.STATE_NAME)

    def spawn(tool, lane, pack):
        env.calls.append("spawn")
        env.spawned.append(subprocess.Popen(
            [sys.executable, "-c", FAKE_SERVER, str(port), lane["model_id"], env.mode]))
        return env.spawned[-1]

    def complete(url, model, timeout, **extra):
        if url == big_model.EVERYDAY_URL:
            env.calls.append("everyday-answered")
            return {}
        choice = real_complete(url, model, timeout, **extra)
        if env.lms_after_load is not None:      # LM Studio's just-in-time load while the big one loaded
            env.lms = env.lms_after_load
        if env.free_c_after is not None:
            env.free_c = env.free_c_after
        return choice

    def restore():
        env.calls.append("restore")
        if env.restore_error:
            raise RuntimeError(env.restore_error)
        env.lms = env.lms + [dict(GPT)]

    def unload():
        env.calls.append("unload")
        env.lms = []
        return ""

    def run_lms(*args):
        if args[0] == "unload":
            env.calls.append("unload-jit")
            env.lms = [r for r in env.lms if r["identifier"] != args[1]]
            return ""
        return json.dumps(env.lms)

    real_port_open, real_complete = big_model.port_open, big_model._complete
    monkeypatch.setattr(big_model, "declaration", lambda: (tool, lane, pack))
    monkeypatch.setattr(big_model, "spawn", spawn)
    monkeypatch.setattr(big_model, "_complete", complete)
    monkeypatch.setattr(big_model, "_on_d", lambda p: not str(p).startswith("C:"))
    monkeypatch.setattr(big_model, "port_open", lambda p: False if p == 8080 else real_port_open(p))
    monkeypatch.setattr(big_model, "available_commit", lambda: env.free_commit)
    monkeypatch.setattr(big_model, "POLL_S", 0.05)
    monkeypatch.setattr(big_model, "STOP_TIMEOUT_S", 5)
    monkeypatch.setattr(big_model.shutil, "disk_usage", lambda p: SimpleNamespace(free=env.free_c))
    monkeypatch.setattr(big_model.psutil, "virtual_memory", lambda: SimpleNamespace(available=env.free_ram))
    monkeypatch.setattr(vram_swap, "tenant_lock", contextlib.nullcontext)
    monkeypatch.setattr(vram_swap, "_check_priority", lambda: None)
    monkeypatch.setattr(vram_swap, "_wait_for_free", lambda need: {"free_mib": env.free_vram})
    monkeypatch.setattr(vram_swap, "unload_lmstudio", unload)
    monkeypatch.setattr(vram_swap, "restore_lmstudio", restore)
    monkeypatch.setattr(vram_swap, "_run_lms", run_lms)
    monkeypatch.setattr(vram_swap, "status", lambda: {"vram": None})
    yield env
    for p in env.spawned:
        p.kill()
        p.wait()


def _restored(env):
    return env.calls[-2:] == ["restore", "everyday-answered"]


def test_declaration_is_pinned():
    tool, lane, pack = REAL
    assert tool["version"] == "v0.10.0" and tool["sha256"] == tool["binaries"][tool["engine"]]
    hashes = [tool["archive_sha256"], tool["python"]["sha256"], tool["python"]["base_sha256"], pack["sha256"],
              *tool["binaries"].values()]
    assert all(re.fullmatch("[0-9a-f]{64}", h) for h in hashes)
    assert {"bin/cublas64_13.dll", "bin/cublasLt64_13.dll", tool["wrapper"]} <= set(tool["binaries"])
    assert re.fullmatch("[0-9a-f]{40}", pack["revision"]) and pack["license"] == "apache-2.0"
    assert pack["size_bytes"] == 34_384_266_513 and pack["path"].startswith("D:/Models/basalt/")
    assert (lane["name"], lane["port"], lane["context_tokens"], lane["load_timeout_s"]) == \
           ("local-big", 10102, 1048576, 2700)
    assert lane["args"] == ["--health-loading", "503", "--kv", "nvfp4", "--ple-io", "ram", "--spec", "0",
                            "--vram-reserve-mib", "2816", "--conversation-cache-min-free-mib", "65536"]
    assert lane["guards"]["min_free_ram_bytes"] >= 33 * 2**30 and lane["guards"]["min_free_commit_bytes"] >= 47 * 2**30  # host copy + pinned + GPU allocations all count as commit
    assert lane["opt_in"] is True and lane["autostart"] is False
    assert router_mod.LOCAL_ENDPOINTS[lane["name"]] == lane["base_url"]


def test_default_routing_unchanged_and_big_model_only_by_name():
    plain = router_mod.DirectRouter()
    assert (plain.endpoint, plain.model, plain.timeout_s) == ("http://127.0.0.1:8080/v1", "local-second", 120.0)
    assert {k: v for k, v in router_mod.LOCAL_ENDPOINTS.items() if k != "local-big"} == {
        "llama_swap": "http://127.0.0.1:8080/v1", "strata": "http://127.0.0.1:8081/v1",
        "lm_studio": "http://127.0.0.1:1234/v1", "ollama": "http://127.0.0.1:11434/v1"}
    big = big_model.router()
    assert (big.endpoint, big.model) == (REAL[1]["base_url"], REAL[1]["model_id"])


@pytest.mark.parametrize("asked", [["qwen4-35b-a3b-nvfp4", "32768"], ["another/model", "1048576"], ["qwen4-35b-a3b-nvfp4"]])
def test_start_for_a_different_pin_is_refused_before_anything_is_unloaded(lane_env, capsys, asked):
    assert big_model.main(["start", *asked]) == 1
    assert lane_env.calls == [] and lane_env.spawned == [] and not lane_env.state.exists()
    assert "align the HIVE roster and pins.yaml" in "".join(capsys.readouterr())


def test_start_with_the_pinned_id_and_context_starts(lane_env):
    assert big_model.main(["start", REAL[1]["model_id"], str(REAL[1]["context_tokens"])]) == 0
    assert big_model.main(["stop"]) == 0


def test_start_then_stop_restores_everyday_model(lane_env):
    assert big_model.main(["start"]) == 0
    server = lane_env.spawned[0]
    assert server.poll() is None and lane_env.calls == ["unload", "spawn"]
    assert json.loads(lane_env.state.read_text())["procs"][0][0] == server.pid
    report = big_model.status()
    assert report["healthy"] is True and report["problems"] == []
    assert big_model.main(["start"]) == 1          # a second start is refused, nothing else happens
    bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        assert big_model.main(["stop"]) == 0
        assert bystander.poll() is None            # only the PIDs it started
    finally:
        bystander.kill()
        bystander.wait()
    assert server.wait(timeout=10) is not None and not big_model.port_open(lane_env.lane["port"])
    assert lane_env.calls == ["unload", "spawn", "restore", "everyday-answered"]
    assert not lane_env.state.exists() and big_model.status()["healthy"] is None


def test_status_unhealthy_when_both_are_resident(lane_env):
    big_model.start()
    lane_env.lms = [dict(GPT)]
    report = big_model.status()
    assert report["healthy"] is False and "both models resident" in report["problems"][0]
    assert big_model.main(["status"]) == 1


@pytest.mark.parametrize("mode, message", [("broken", "no completion"), ("small", "live server has")])
def test_wrong_or_broken_server_is_killed_and_everyday_restored(lane_env, mode, message):
    lane_env.mode = mode
    with pytest.raises(RuntimeError, match=message):
        big_model.start()
    assert lane_env.spawned[0].wait(timeout=10) is not None
    assert _restored(lane_env) and not lane_env.state.exists()


def test_load_timeout(lane_env):
    lane_env.mode, lane_env.lane["load_timeout_s"] = "loading", 1
    with pytest.raises(RuntimeError, match="did not load within 1 s"):
        big_model.start()
    assert lane_env.spawned[0].wait(timeout=10) is not None
    assert _restored(lane_env) and not lane_env.state.exists()


def test_pid_is_saved_before_any_wait(lane_env, monkeypatch):
    seen = []
    monkeypatch.setattr(big_model, "_wait_ready",
                        lambda process, *a: seen.append(json.loads(lane_env.state.read_text())["procs"][0][0]))
    big_model.start()
    assert seen == [lane_env.spawned[0].pid]


def test_child_is_killed_when_its_pid_cannot_be_saved(lane_env, monkeypatch):
    real_save = big_model._save

    def save(path, state):
        if state["procs"]:
            raise OSError("disk full")
        real_save(path, state)

    monkeypatch.setattr(big_model, "_save", save)
    with pytest.raises(OSError, match="disk full"):
        big_model.start()
    assert lane_env.spawned[0].poll() is not None
    assert _restored(lane_env) and not lane_env.state.exists()


def test_crash_between_spawn_and_save_never_restores_over_the_orphan(lane_env, capsys):
    """The helper died right after Popen: empty PID list, server listening."""
    lane_env.state.parent.mkdir(parents=True)
    lane_env.state.write_text(json.dumps({"procs": []}))
    orphan = big_model.spawn(lane_env.tool, lane_env.lane, lane_env.pack)
    for _ in range(200):
        if big_model.port_open(lane_env.lane["port"]):
            break
    assert big_model.main(["stop"]) == 1
    assert "may still be running" in capsys.readouterr().out
    assert orphan.poll() is None and lane_env.calls == ["spawn"] and lane_env.state.exists()
    orphan.kill()
    orphan.wait()
    for _ in range(100):                           # a venv launcher's child dies a moment after it
        if not big_model.port_open(lane_env.lane["port"]):
            break
    assert big_model.main(["stop"]) == 0           # once it is gone, stop restores
    assert _restored(lane_env) and not lane_env.state.exists()


def _orphan(env, port=None):
    """A child with our exact command line that is alive but not listening yet."""
    (env.runtime / env.tool["wrapper"]).write_text("import time; time.sleep(60)")
    env.spawned.append(subprocess.Popen([sys.executable, str(env.runtime / env.tool["wrapper"]),
                                         "--port", str(port or env.lane["port"])]))
    return env.spawned[-1]


def test_crash_before_save_with_port_still_closed_stops_the_orphan_first(lane_env):
    lane_env.state.parent.mkdir(parents=True)
    lane_env.state.write_text(json.dumps({"procs": []}))
    orphan, other_port = _orphan(lane_env), _orphan(lane_env, port=1)
    assert not big_model.port_open(lane_env.lane["port"])
    assert big_model.main(["stop"]) == 0
    assert orphan.wait(timeout=10) is not None and other_port.poll() is None
    assert _restored(lane_env) and not lane_env.state.exists()


def test_process_older_than_our_start_is_not_adopted(lane_env):
    lane_env.state.parent.mkdir(parents=True)
    lane_env.state.write_text(json.dumps({"procs": []}))
    older = _orphan(lane_env)
    later = psutil.Process(older.pid).create_time() + 60
    os.utime(lane_env.state, (later, later))
    assert big_model._unrecorded(lane_env.tool, lane_env.lane, lane_env.state) == []


def test_ctrl_c_right_after_spawn_kills_the_child(lane_env, monkeypatch):
    def spawn_then_interrupt(*a):
        _orphan(lane_env)
        raise KeyboardInterrupt
    monkeypatch.setattr(big_model, "spawn", spawn_then_interrupt)
    monkeypatch.setattr(big_model, "_verify_runtime", lambda tool: None)
    assert big_model.main(["start"]) == 130
    assert lane_env.spawned[0].wait(timeout=10) is not None
    assert _restored(lane_env) and not lane_env.state.exists()


@pytest.mark.parametrize("restore_interrupted", [False, True])
def test_ctrl_c_during_unload(lane_env, monkeypatch, capsys, restore_interrupted):
    def interrupted(*a):
        raise KeyboardInterrupt
    monkeypatch.setattr(vram_swap, "unload_lmstudio", interrupted)
    if restore_interrupted:                        # a second Ctrl+C, during the undo
        monkeypatch.setattr(vram_swap, "restore_lmstudio", interrupted)
    assert big_model.main(["start"]) == 130
    assert lane_env.state.exists() is restore_interrupted
    assert ("run `stop`" in capsys.readouterr().out) is restore_interrupted
    if not restore_interrupted:
        assert _restored(lane_env)


def test_restore_failure_keeps_state_for_a_retry(lane_env):
    big_model.start()
    lane_env.restore_error = "lms load failed"
    assert big_model.main(["stop"]) == 1 and lane_env.state.exists()
    lane_env.restore_error = None
    assert big_model.main(["stop"]) == 0 and not lane_env.state.exists()


def test_restore_failure_during_undo_keeps_state(lane_env):
    lane_env.mode, lane_env.restore_error = "broken", "lms load failed"
    with pytest.raises(RuntimeError, match="lms load failed"):
        big_model.start()
    assert lane_env.spawned[0].wait(timeout=10) is not None and lane_env.state.exists()


@pytest.mark.parametrize("jit, expected", [
    ([dict(GPT)], ["everyday-answered"]),                                  # same settings: keep it
    ([dict(GPT, contextLength=131072)], ["unload-jit", "restore", "everyday-answered"]),
    ([{"identifier": "other"}], ["restore", "everyday-answered"]),
])
def test_lm_studio_reappearing_during_load_aborts(lane_env, jit, expected):
    lane_env.lms_after_load = jit
    with pytest.raises(big_model.Refused, match="LM Studio loaded a model"):
        big_model.start()
    assert lane_env.spawned[0].wait(timeout=10) is not None
    assert lane_env.calls == ["unload", "spawn", *expected] and not lane_env.state.exists()


def test_c_drive_rechecked_after_load(lane_env):
    lane_env.free_c_after = 14e9
    with pytest.raises(big_model.Refused, match="GB free"):
        big_model.start()
    assert _restored(lane_env) and not lane_env.state.exists()


def test_failed_start_restores_even_when_everyday_was_already_unloaded(lane_env, monkeypatch):
    monkeypatch.setattr(vram_swap, "unload_lmstudio", lambda: False)
    lane_env.free_ram = 0
    with pytest.raises(big_model.Refused, match="RAM"):
        big_model.start()
    assert lane_env.calls == ["restore", "everyday-answered"]


def _unadmit(env):
    env.pack["status"] = "HASH_VERIFIED_NOT_ADMITTED"


@pytest.mark.parametrize("break_it, message", [
    (_unadmit, "not admitted"),
    (lambda e: e.pack.update(path="C:/Models/x.basalt"), "must be on D:"),
    (lambda e: e.tool.update(runtime_path="C:/x"), "must be on D:"),
    (lambda e: setattr(e, "free_c", 14e9), "GB free"),
    (lambda e: (e.runtime / "bin/basalt.exe").write_bytes(b"other"), "missing or changed"),
    (lambda e: (e.runtime / "serve_long.py").write_bytes(b"other"), "missing or changed"),
    (lambda e: (e.runtime / "serve/server.py").write_bytes(b"evil"), "differs from the pinned release"),
    (lambda e: (e.runtime / "json.py").write_bytes(b"evil"), "unexpected files"),
    (lambda e: e.tool["python"].update(sha256="0" * 64), "interpreter"),
    (lambda e: e.weights.write_bytes(b"WEIGHTS"), "pack changed"),
])
def test_refuses_before_touching_the_everyday_model(lane_env, break_it, message):
    break_it(lane_env)
    with pytest.raises(big_model.Refused, match=message):
        big_model.start()
    assert lane_env.calls == [] and not lane_env.state.exists()


@pytest.mark.parametrize("field, value, message", [("free_ram", 20 * 2**30, "RAM free"),
                                                   ("free_commit", 20 * 2**30, "commit free"),
                                                   ("free_vram", 9000, "VRAM free")])
def test_low_memory_after_unload_refuses_and_restores(lane_env, field, value, message):
    setattr(lane_env, field, value)
    with pytest.raises(big_model.Refused, match=message):
        big_model.start()
    assert lane_env.calls == ["unload", "restore", "everyday-answered"] and not lane_env.state.exists()


def test_busy_everyday_model_is_left_alone(lane_env, monkeypatch):
    def busy():
        raise vram_swap.GpuBusy("LM Studio has a different tenant or configuration")
    monkeypatch.setattr(vram_swap, "unload_lmstudio", busy)
    assert big_model.main(["start"]) == 1
    assert lane_env.calls == [] and not lane_env.state.exists()


def test_pack_hash_is_cached_until_the_file_changes(lane_env, monkeypatch):
    cache, hashed = lane_env.state.parent / big_model.HASH_CACHE_NAME, []
    real = big_model._sha256
    monkeypatch.setattr(big_model, "_sha256", lambda p: hashed.append(p) or real(p))
    big_model._verify_pack(lane_env.pack, cache)
    big_model._verify_pack(lane_env.pack, cache)
    assert len(hashed) == 1
    lane_env.weights.write_bytes(b"WEIGHTS")
    with pytest.raises(big_model.Refused, match="pack changed"):
        big_model._verify_pack(lane_env.pack, cache)
    assert len(hashed) == 2


def test_spawn_command_and_environment(tmp_path, monkeypatch):
    """The real spawn(), with a stand-in wrapper that writes down what the child actually received."""
    tool, lane, pack = copy.deepcopy(REAL)
    runtime, data, out = tmp_path / "runtime", tmp_path / "data", tmp_path / "seen.json"
    runtime.mkdir()
    (runtime / tool["wrapper"]).write_text(
        "import json, os, sys\n"
        f"open({str(out)!r}, 'w').write(json.dumps([sys.argv[1:], dict(os.environ), os.getcwd()]))\n")
    tool.update(runtime_path=str(runtime), data_path=str(data), python={"path": sys.executable})
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    assert big_model.spawn(tool, lane, pack).wait(timeout=60) == 0
    argv, env, cwd = json.loads(out.read_text())
    assert argv == ["--model", str(big_model.Path(pack["path"])), "--engine-bin", str(runtime / "bin/basalt.exe"),
                    "--host", "127.0.0.1", "--port", "10102", "--alias", lane["model_id"],
                    "--max-context", str(lane["context_tokens"]), *lane["args"]]
    env = {k.upper(): v for k, v in env.items()}
    for name in ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "HF_HOME", "CUDA_CACHE_PATH"):
        assert env[name].startswith(str(data)), name
    assert "OPENAI_API_KEY" not in env and env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert big_model.Path(cwd) == runtime


def test_on_d():
    assert big_model._on_d("D:/Models/x") and not big_model._on_d("C:/Models/x")


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions")
def test_on_d_sees_through_a_junction(tmp_path):
    import _winapi
    _winapi.CreateJunction("C:\\Windows", str(tmp_path / "link"))
    assert not big_model._on_d(tmp_path / "link" / "x.basalt")


def test_stop_without_start_touches_nothing(lane_env):
    assert big_model.main(["stop"]) == 0
    assert lane_env.calls == []


def test_lms_progress_glyphs_do_not_break_the_restore(monkeypatch):
    """Real `lms load` output holds bytes that cp1252 cannot decode (found on the first real stop)."""
    monkeypatch.setattr(vram_swap, "_lms_or_raise", lambda: sys.executable)
    script = "import sys; sys.stdout.buffer.write('\u280f loading \u2588 done'.encode('utf-8') + bytes([0x8f]))"
    assert "done" in vram_swap._run_lms("-c", script)


def test_reused_pid_is_not_killed():
    me = psutil.Process()
    assert big_model._tree([[me.pid, me.create_time() - 100]]) == []


@pytest.mark.parametrize("owner", ["hive-token", None])
def test_status_reports_who_started_the_instance(lane_env, monkeypatch, owner):
    monkeypatch.delenv("HIVE_SWAP_OWNER", raising=False)
    if owner:
        monkeypatch.setenv("HIVE_SWAP_OWNER", owner)
    assert big_model.status()["owner"] is None
    big_model.start()
    report = big_model.status()
    assert report["owner"] == owner and report["procs"] == json.loads(lane_env.state.read_text())["procs"]
    big_model.stop()
    assert big_model.status()["owner"] is None
