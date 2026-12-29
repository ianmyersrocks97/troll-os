"""media_lane with a fake card, `lms` and processes: STUBBED, nothing is spawned or loaded and no GPU is touched."""
import contextlib
import subprocess
import sys
import time

import psutil
import pytest

from scaffold.gateway import big_model, lms_lane, media_lane as m, vram_swap

GPT = vram_swap.INCIDENT_MODEL


@pytest.fixture
def card(tmp_path, monkeypatch):
    c = {"gpt": True, "ports": set(), "killed": [], "restore_fails": False}

    def unload():
        c["gpt"] = False

    def restore():
        if c["restore_fails"]:
            raise RuntimeError("lms load failed")
        c["gpt"] = True

    class Process:
        pid = 111
        returncode = None

        def poll(self):
            return None

        def wait(self, timeout):
            return 0

    def spawn(command, cwd, env, log, tied=False):
        c["tied"] = tied
        if "--port" in command:
            c["ports"].add(int(command[command.index("--port") + 1]))
        return Process()

    def kill(procs):
        c["killed"].append(procs)
        c["ports"].clear()

    monkeypatch.setattr(m, "OUT_ROOT", tmp_path / "out")
    monkeypatch.setattr(m, "INPUT_ROOT", tmp_path)
    monkeypatch.setattr(m, "_data_dir", lambda: tmp_path)
    monkeypatch.setattr(m, "_spawn", spawn)
    monkeypatch.setattr(m, "_verify", lambda engine: None)
    monkeypatch.setattr(m, "_commit_free_gib", lambda: 52)
    monkeypatch.setattr(vram_swap, "_wait_for_free", lambda need: {"free_mib": c.get("free", 15000)})
    monkeypatch.setattr(m, "_kill", kill)
    monkeypatch.setattr(m, "_wait_ready", lambda *a: None)
    monkeypatch.setattr(vram_swap, "tenant_lock", contextlib.nullcontext)
    monkeypatch.setattr(vram_swap, "_check_priority", lambda: None)
    monkeypatch.setattr(vram_swap, "unload_lmstudio", unload)
    monkeypatch.setattr(big_model, "restore_everyday", restore)
    monkeypatch.setattr(big_model, "port_open", lambda port: port in c["ports"])
    monkeypatch.setattr(big_model, "_record", lambda process, path, state: big_model._save(path, state.update(procs=[[process.pid, 1.0]]) or state))
    monkeypatch.setattr(big_model, "_identities", lambda processes: [[111, 1.0]])
    monkeypatch.setattr(big_model, "_tree", lambda recorded: [type("P", (), {"pid": pid}) for pid, _ in recorded])
    monkeypatch.setenv("HIVE_SWAP_OWNER", "token")
    return c


def test_start_takes_the_card_and_stop_gives_it_back(card):
    m.start("sdxl-base-1.0")
    now = m.status("sdxl-base-1.0")
    assert not card["gpt"] and now["started"] and now["healthy"] is True and now["owner"] == "token"
    assert m.status("juggernaut-xl")["healthy"] is False
    m.stop("sdxl-base-1.0")
    assert card["gpt"] and card["killed"] == [[[111, 1.0]]] and m.status("sdxl-base-1.0")["started"] is False


def test_a_server_we_did_not_start_is_left_alone(card):
    card["ports"].add(m.COMFY_PORT)
    with pytest.raises(big_model.Refused):
        m.start("sdxl-base-1.0")
    m.stop("sdxl-base-1.0")
    assert card["gpt"] and not card["killed"] and m.status("sdxl-base-1.0")["port_open"] is True


def test_another_tenant_is_refused_and_nothing_is_recorded(card, monkeypatch):
    def busy():
        raise vram_swap.GpuBusy("different tenant")
    monkeypatch.setattr(vram_swap, "unload_lmstudio", busy)
    with pytest.raises(vram_swap.GpuBusy):
        m.start("sdxl-base-1.0")
    assert not m._state_path("sdxl-base-1.0").exists() and not card["killed"]


def test_card_held_by_another_lane_is_refused(card, tmp_path):
    (tmp_path / lms_lane.STATE_NAME).write_text("{}")
    with pytest.raises(big_model.Refused):
        m.start("ltx-2.5-22b-dev-int8")
    assert card["gpt"]


def test_failed_restore_keeps_the_state_so_stop_can_retry(card):
    m.start("ace-step-1.5-turbo")
    card["restore_fails"] = True
    with pytest.raises(RuntimeError, match="lms load failed"):
        m.stop("ace-step-1.5-turbo")
    assert m.status("ace-step-1.5-turbo")["started"]
    card["restore_fails"] = False
    m.stop("ace-step-1.5-turbo")
    assert card["gpt"] and not m._state_path("ace-step-1.5-turbo").exists()


def test_run_restores_even_when_the_job_fails(card, monkeypatch):
    def boom(*a):
        raise RuntimeError("job broke")
    monkeypatch.setitem(m.JOBS, "video", boom)
    with pytest.raises(RuntimeError, match="job broke"):
        m.run("ltx-2.5-22b-dev-int8", {"prompt": "a lighthouse"})
    assert card["gpt"] and not m._state_path("ltx-2.5-22b-dev-int8").exists()


def test_run_marks_video_as_ai_generated_and_leaves_a_held_engine_running(card, monkeypatch):
    def made(engine, job, out):
        (out / "v.mp4").write_bytes(b"x")
        return out / "v.mp4"
    monkeypatch.setitem(m.JOBS, "video", made)
    m.start("ltx-2.5-22b-dev-int8")
    result = m.run("ltx-2.5-22b-dev-int8", {"prompt": "a lighthouse"})
    assert result["ai_generated"] is True and m._state_path("ltx-2.5-22b-dev-int8").exists() and not card["gpt"]
    monkeypatch.setenv("HIVE_SWAP_OWNER", "someone-else")
    with pytest.raises(big_model.Refused):
        m.run("ltx-2.5-22b-dev-int8", {"prompt": "a lighthouse"})


def test_cpu_speech_never_touches_the_card(card):
    m.start("voicebox-kokoro-82m")
    assert card["gpt"] and m.status("voicebox-kokoro-82m")["healthy"] is True
    m.stop("voicebox-kokoro-82m")
    assert card["gpt"]


@pytest.mark.parametrize("engine,job", [
    ("sdxl-base-1.0", {}),
    ("sdxl-base-1.0", {"prompt": "x", "width": 1001}),
    ("sdxl-base-1.0", {"prompt": "x", "extra": 1}),
    ("sdxl-base-1.0", {"prompt": "x\x00y"}),
    ("ltx-2.5-22b-dev-int8", {"prompt": "x", "frames": 50}),
    ("ace-step-1.5-turbo", {"caption": "x", "seconds": 100000}),
    ("voicebox-kokoro-82m", {"text": "hi", "voice": "../x"}),
    ("voicebox-kokoro-82m", {"text": "hi", "voice": "af_unpinned"}),
    ("tesseract-5.4-eng", {"image": "C:/Windows/win.ini"}),
    ("tesseract-5.4-eng", {"image": "D:/nowhere.png"}),
    ("qwen3-reranker-0.6b", {"query": "q", "documents": []}),
    ("minimax-h3", {"prompt": "x"}),
])
def test_bad_input_is_refused_before_anything_is_touched(card, engine, job):
    with pytest.raises(big_model.Refused):
        m.run(engine, job)
    assert card["gpt"] and not card["ports"]


def test_nothing_is_restored_while_something_is_still_on_the_card(card):
    m.start("sdxl-base-1.0")
    card["free"] = 5000
    with pytest.raises(RuntimeError, match="still on it"):
        m.stop("sdxl-base-1.0")
    assert not card["gpt"] and m.status("sdxl-base-1.0")["started"]


@pytest.mark.parametrize("stop", [["stop"], ["stop", "sdxl-base-1.0"]])
def test_an_engine_only_its_pipeline_lists_can_be_seen_and_stopped(card, tmp_path, stop, capsys):
    card["gpt"] = False
    state = tmp_path / m.GPU_STATE
    big_model._save(state, {"model": "pantheon3d", "owner": None, "procs": []})
    assert m.main(["status"]) == 1 and '"started": true' in capsys.readouterr().out      # 1: its server is gone, which is what happened here
    assert m.status("sdxl-base-1.0")["problems"] == ["this helper holds pantheon3d, not sdxl-base-1.0"]
    assert m.main(stop) == 0 and card["gpt"] and not state.exists()


def test_only_run_ties_the_engine_to_this_process(card, monkeypatch):
    def made(engine, job, out):
        assert card["tied"] is True
        (out / "i.png").write_bytes(b"x")
        return out / "i.png"
    monkeypatch.setitem(m.JOBS, "comfy", made)
    m.run("sdxl-base-1.0", {"prompt": "x"})
    m.start("sdxl-base-1.0")
    assert card["tied"] is False


@pytest.mark.parametrize("name", vram_swap.LANE_STATES)
def test_other_loaders_refuse_while_a_lane_holds_the_card(tmp_path, monkeypatch, name):
    monkeypatch.setattr(vram_swap, "tenant_lock", contextlib.nullcontext)
    monkeypatch.setattr(big_model, "declaration", lambda: ({"data_path": str(tmp_path)}, None, None))
    for touch in ("restore_lmstudio", "unload_lmstudio", "sample_vram_mib"):
        monkeypatch.setattr(vram_swap, touch, lambda *a: pytest.fail("the card was touched"))
    (tmp_path / name).write_text("{}")
    for command in ("restore", "unload"):
        with pytest.raises(vram_swap.GpuBusy, match=name):
            vram_swap.main([command])
    for session in (vram_swap.exclusive_gpu_session, vram_swap.exclusive_strata_session):
        with pytest.raises(vram_swap.GpuBusy, match=name), session("x"):
            pass


def test_changed_or_unpinned_weights_are_refused(tmp_path, monkeypatch):
    weight = tmp_path / "w.safetensors"
    weight.write_bytes(b"good")
    row = {"group": "reranker", "path": str(weight), "bytes": 4, "sha256": m.hashlib.sha256(b"good").hexdigest()}
    monkeypatch.setattr(m, "PINS", tmp_path / "pins.yaml")
    monkeypatch.setattr(m, "_data_dir", lambda: tmp_path)
    m.PINS.write_text(m.json.dumps({"media_models": {"files": [row], "local": {}, "generated": []}}))
    m._verify("qwen3-reranker-0.6b")
    m._verify("qwen3-reranker-0.6b")
    weight.write_bytes(b"evil")
    with pytest.raises(big_model.Refused, match="changed"):
        m._verify("qwen3-reranker-0.6b")
    with pytest.raises(big_model.Refused, match="no pinned files"):
        m._verify("sdxl-base-1.0")


def test_speech_pins_the_cache_pointer_config_and_voices():
    names = [p["path"].split("models--hexgrad--Kokoro-82M/")[1] for p in m._pins("voicebox-kokoro-82m")]
    assert "refs/main" in names and any(n.endswith("/config.json") for n in names) and any(n.endswith("/voices/af_heart.pt") for n in names)


@pytest.mark.skipif(sys.platform != "win32", reason="job objects are Win32")
def test_an_engine_that_cannot_be_tied_is_killed(tmp_path, monkeypatch):
    from scaffold.sandbox import runner
    seen = []
    real = subprocess.Popen
    monkeypatch.setattr(m.subprocess, "Popen", lambda *a, **k: seen.append(real(*a, **k)) or seen[-1])
    monkeypatch.setattr(m, "_job", None)
    monkeypatch.setattr(runner, "_create_job", lambda *a: (_ for _ in ()).throw(OSError("no job")))
    with pytest.raises(OSError):
        m._spawn([sys.executable, "-c", "pass"], None, None, tmp_path / "log", tied=True)
    assert seen[0].wait(15) is not None


def test_every_engine_has_pins():
    for engine in m.ENGINES:
        assert all(len(p["sha256"]) == 64 and p["size_bytes"] for p in m._pins(engine)), engine


# Two real process trees (plain python, no card): what a crash leaves behind.
PARENT = "import subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(120)']); print(p.pid,flush=True); time.sleep({})"


def _gone(pid):
    deadline = time.monotonic() + 15
    while psutil.pid_exists(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    return not psutil.pid_exists(pid)


def test_a_child_is_still_killed_after_its_parent_is_gone(tmp_path):
    parent = subprocess.Popen([sys.executable, "-c", PARENT.format(120)], stdout=subprocess.PIPE, text=True)
    child = int(parent.stdout.readline())
    state = {"procs": big_model._identities([psutil.Process(parent.pid)])}
    m._remember(tmp_path / "none.json", state)
    parent.kill()
    parent.wait()
    assert psutil.pid_exists(child)
    m._kill(state["procs"])
    assert _gone(child)


@pytest.mark.skipif(sys.platform != "win32", reason="job objects are Win32")
def test_a_tied_engine_dies_with_a_killed_helper(tmp_path):
    helper = ("import sys,time; from scaffold.gateway import media_lane as m\n"
              "p=m._spawn([sys.executable,'-c','import time;time.sleep(120)'],None,None,sys.argv[1],tied=True)\n"
              "print(p.pid,flush=True); time.sleep(120)")
    root = m.PINS.parent
    process = subprocess.Popen([sys.executable, "-B", "-c", helper, str(tmp_path / "log")], cwd=root, stdout=subprocess.PIPE, text=True)
    engine = int(process.stdout.readline())
    assert psutil.pid_exists(engine)
    process.kill()
    process.wait()
    assert _gone(engine)


def test_low_memory_commit_stops_the_engine(monkeypatch, tmp_path):
    class Running:
        args = ["engine"]

        def wait(self, timeout):
            raise m.subprocess.TimeoutExpired(self.args, timeout)

    monkeypatch.setattr(m, "_commit_free_gib", lambda: 1.0)
    with pytest.raises(RuntimeError, match="memory commit"):
        m._wait(Running(), 60, "engine.log", tmp_path / "none.json", {"procs": []})


@pytest.mark.parametrize("free", [None, 32.8, 45.99])
def test_ltx_commit_before_any_desktop_changes(card, monkeypatch, free):
    monkeypatch.setattr(m, "_commit_free_gib", lambda: free)
    with pytest.raises(m.LowCommit, match="46 GiB"):
        m.start("ltx-2.5-22b-dev-int8")
    assert card["gpt"] and not m._state_path("ltx-2.5-22b-dev-int8").exists()


@pytest.mark.parametrize("video", [True, False])
def test_low_memory_profile_only_for_ltx(tmp_path, monkeypatch, video):
    install = tmp_path / "wan"
    install.mkdir()
    owner = install / "wgp_config.json"
    owner.write_bytes(b'{"video_profile":4,"audio_profile":3.5}')
    saved = owner.read_bytes()
    out = tmp_path / "job"
    out.mkdir()
    monkeypatch.setattr(m, "WAN", install)
    monkeypatch.setattr(m, "OUT_ROOT", out)
    monkeypatch.setattr(m, "PRIVATE_ROOT", out)
    monkeypatch.setattr(m, "_commit_free_gib", lambda: 46)
    expected = out / ("clip.mp4" if video else "original.wav")
    def run(engine, cmd, cwd, env, log, timeout):
        assert cmd[cmd.index("--config")+1] == out / "wan-config"
        assert ((out / "wan-config") / owner.name).read_bytes() == saved
        assert cmd[-2:] == ["--profile", "5"] if video else "--profile" not in cmd
        expected.write_bytes(b"stub")
    monkeypatch.setattr(m, "_run_cli", run)
    engine = "ltx-2.5-22b-dev-int8" if video else "ace-step-1.5-turbo"
    job = {"prompt": "a flower"} if video else {"caption": "piano", "seconds": 10}
    assert m._job_wan(engine, m.validate(engine, job), out) == expected
    assert owner.read_bytes() == saved


def test_restoring_the_everyday_model_starts_a_server_that_went_away(monkeypatch):
    said = []
    monkeypatch.undo()
    monkeypatch.setattr(big_model, "lms_loaded", list)
    monkeypatch.setattr(big_model.vram_swap, "_run_lms", lambda *a: said.append(a[0]))
    monkeypatch.setattr(big_model, "_complete", lambda *a, **k: said.append("asked"))
    for there, expected in ((False, ["load", "server", "asked"]), (True, ["load", "asked"])):
        said.clear()
        monkeypatch.setattr(big_model, "port_open", lambda port, there=there: there)
        big_model.restore_everyday()
        assert said == expected


def test_a_day_with_little_memory_reads_the_models_from_their_files(monkeypatch, tmp_path):
    monkeypatch.setattr(m, "OUT_ROOT", tmp_path)
    monkeypatch.delenv("HIVE_COMFY_HEADROOM_GB", raising=False)
    assert "--fast-disk" not in m._server("sdxl-base-1.0")[1]
    monkeypatch.setenv("HIVE_COMFY_HEADROOM_GB", "6")
    assert "--fast-disk" in m._server("sdxl-base-1.0")[1]


def test_workers_reach_the_card_helpers_through_the_lane():
    """creator_worker and generate_gods use lane.big_model. The lane imports it only when somebody asks."""
    code = ("import sys; from scaffold.gateway import media_lane as lane; "
            "assert 'scaffold.gateway.big_model' not in sys.modules; "
            "assert lane.big_model.Refused and lane.lms_lane and lane.vram_swap; assert not hasattr(lane, 'other')")
    subprocess.run([sys.executable, "-B", "-c", code], check=True, timeout=60)
