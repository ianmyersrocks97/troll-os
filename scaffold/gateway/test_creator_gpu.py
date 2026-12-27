"""Fault injection for the parent lease. Never query or touch a real GPU, model or session."""
from contextlib import contextmanager, nullcontext
import json
import os
from pathlib import Path
import subprocess

import pytest

from scaffold.capabilities.core import Blocked
from scaffold.gateway import creator, creator_gpu as gpu, creator_worker as worker
from scaffold.gateway import big_model, media_lane, vram_swap as vram

IMAGE = "sdxl-base-1.0"
VISION = "qwen3.5-4b"


@pytest.fixture
def machine(tmp_path, monkeypatch):
    row = {"modelKey":vram.INCIDENT_MODEL, "identifier":vram.INCIDENT_MODEL,
           "status":"idle", "queued":0, "ttlMs":None, "engineConfigFileEnabled":False,
           "contextLength":vram.INCIDENT_CONTEXT, "parallel":vram.INCIDENT_PARALLEL,
           "selectedVariant":vram.INCIDENT_MODEL+"@mxfp4"}
    live, events = [row.copy()], []
    path = tmp_path / media_lane.GPU_STATE
    def run(*args):
        if args == ("ps","--json"):
            return json.dumps(live)
        if args[0] == "unload":
            events.append(tuple(args))
            assert path.is_file()
            live.remove(next(r for r in live if r["identifier"] == args[1]))
            return ""
        if args[0] == "load":
            assert not live
            assert args[1:] == (vram.INCIDENT_MODEL, "-c","8192","--parallel","4","-y")
            events.append("restore")
            live.append(row.copy())
            return ""
        pytest.fail("unexpected lms operation")

    monkeypatch.setattr(big_model, "port_open", lambda port: True)
    monkeypatch.setattr(vram,"_run_lms",run)
    monkeypatch.setattr(vram,"tenant_lock",nullcontext)
    monkeypatch.setattr(vram,"_check_priority",lambda:None)
    monkeypatch.setattr(vram,"_check_lanes",lambda:None)
    monkeypatch.setattr(vram,"_wait_for_free",lambda need:{"free_mib":15000})
    monkeypatch.setattr(vram, "sample_vram_mib", lambda: {"total_mib": 16303, "free_mib": 15000})
    monkeypatch.setattr(big_model, "available_commit", lambda: 36 << 30)
    monkeypatch.setattr(big_model,"_complete",lambda *a:events.append("answered") or {"message":{"content":"ok"}})
    monkeypatch.setattr(media_lane,"_data_dir",lambda:tmp_path)
    return live, events, path


def test_empty_reply_retains_recovery_until_desktop_answers(machine, monkeypatch):
    live, events, path = machine
    with monkeypatch.context() as m:
        m.setattr(big_model, "_complete", lambda *a: {"message": {}})
        with pytest.raises(Blocked):
            with gpu.lease(IMAGE, lambda: False):
                pass
    assert path.is_file() and vram.restorable(live)
    gpu.recover(path, json.loads(path.read_bytes()))
    assert not path.exists()
    assert events == [("unload", vram.INCIDENT_MODEL), "restore", "answered"]


def test_free_card_stays_free(machine):
    live, events, path=machine
    live.clear()
    with gpu.lease(IMAGE,lambda:False) as token:
        state=json.loads(path.read_bytes())
        assert token==state["owner"] and not state["restore"] and state["alias"] is None
    assert not live and not events and not path.exists()


@pytest.mark.parametrize("change",[
    {"identifier":"another"}, {"modelKey":"another"}, {"status":"busy"}, {"queued":1},
    {"contextLength":16384}, {"parallel":2}, {"ttlMs":120}, {"engineConfigFileEnabled":True},
    {"selectedVariant":"alt"},
])
def test_busy_or_modified_tenant_never_unloaded(machine,change):
    live,events,path=machine
    live[0].update(change)
    with pytest.raises(Blocked):
        with gpu.lease(IMAGE,lambda:False):
            pytest.fail("card granted")
    assert len(live)==1 and events==[] and not path.exists()


def test_stop_after_unload_restores_without_launch(machine):
    live, events,path=machine
    with pytest.raises(InterruptedError):
        with gpu.lease(IMAGE,lambda:not live):
            pytest.fail("ran after stop")
    assert events==[("unload",vram.INCIDENT_MODEL),"restore","answered"] and not path.exists()


def test_stop_before_unload_keeps_tenant(machine):
    live, events, path=machine
    with pytest.raises(InterruptedError):
        with gpu.lease(IMAGE,path.exists):
            pytest.fail("ran after stop")
    assert len(live)==1 and not events and not path.exists()


def test_existing_state_refused(machine):
    live, events, path=machine
    path.write_text("occupied")
    with pytest.raises(Blocked):
        with gpu.lease(IMAGE,lambda:False):
            pytest.fail("overwrote another claim")
    assert len(live)==1 and not events and path.read_text()=="occupied"


def test_different_model_during_restore_is_left_alone(machine):
    live,events,path=machine
    with pytest.raises(Blocked,match="release"):
        with gpu.lease(IMAGE,lambda:False):
            live.append({"identifier":"outside","modelKey":"other"})
    assert path.exists() and live[0]["identifier"]=="outside"
    assert events==[("unload",vram.INCIDENT_MODEL)]
    live.clear()
    media_lane.stop(IMAGE)
    assert not path.exists() and events[-2:]==["restore","answered"]


def test_force_killed_vision_worker_recovers_only_its_alias(machine):
    live,events,path=machine
    with pytest.raises(InterruptedError):
        with gpu.lease(VISION,lambda:False) as token:
            alias="hive-job-"+token[8:]
            live.append({"identifier":alias,"modelKey":VISION})
            raise InterruptedError
    assert not path.exists() and events==[("unload",vram.INCIDENT_MODEL),("unload",alias),"restore","answered"]


def test_inconsistent_alias_never_unloaded_or_restored(machine):
    live,events,path=machine
    with pytest.raises(Blocked,match="release"):
        with gpu.lease(VISION,lambda:False) as token:
            live.append({"identifier":"hive-job-"+token[8:],"modelKey":"other"})
    assert path.exists() and events==[("unload",vram.INCIDENT_MODEL)]
    live.clear()
    media_lane.stop(VISION)
    assert not path.exists() and events[-2:]==["restore","answered"]


def test_unrestorable_card_after_stop_keeps_recovery_record(machine,monkeypatch):
    _,events,path=machine
    with pytest.raises(Blocked,match="release"):
        with gpu.lease(IMAGE,lambda:False):
            monkeypatch.setattr(vram,"_wait_for_free",lambda need:{"free_mib":1000})
    assert path.exists() and events==[("unload",vram.INCIDENT_MODEL)]


def test_no_card_when_priority_changes_before_unload(machine,monkeypatch):
    live,events,path=machine
    def guard():
        if path.exists():
            raise vram.GpuBusy("priority changed")
    monkeypatch.setattr(vram,"_check_priority",guard)
    with pytest.raises(Blocked):
        with gpu.lease(IMAGE,lambda:False):
            pytest.fail("unexpected grant")
    assert live and not path.exists() and not events


@pytest.mark.skipif(os.name!="nt",reason="Windows creator worker")
def test_parent_closes_worker_before_restore(machine,monkeypatch,tmp_path):
    live,events,path=machine
    signal=[]
    @contextmanager
    def fake(root,env):
        class Child:
            def poll(self):
                return None
            def wait(self,timeout):
                assert (root/"grant").is_file()
                signal.append(True)
                raise subprocess.TimeoutExpired("simulated",timeout)
        (root/"need-card").touch()
        try:
            yield Child()
        finally:
            assert not live and path.exists()
            events.append("reaped")
    monkeypatch.setattr(creator,"worker",fake)
    with pytest.raises(InterruptedError):
        creator.invoke(IMAGE,{},tmp_path,stop=lambda:bool(signal))
    assert events[-3:]==["reaped","restore","answered"]
    assert not list(tmp_path.iterdir())


def test_inductor_cache_is_per_job(tmp_path):
    env=creator.private_env(tmp_path)
    assert all(Path(env[key]).parent==tmp_path for key in
               ("TORCHINDUCTOR_CACHE_DIR","TRITON_CACHE_DIR","TORCH_EXTENSIONS_DIR"))
    assert "HIVE_SWAP_OWNER" not in env


@pytest.mark.parametrize("engine", [VISION, "ltx-2.5-22b-dev-int8", "ace-step-1.5-turbo", IMAGE])
def test_pending_status_is_visible_and_not_mistaken_for_a_server(machine, engine):
    live, events, path = machine
    state = gpu._identity(engine, "1" * 32, False)
    gpu._write(path, state)
    live.clear()
    if state["alias"]:
        live.append({"identifier": state["alias"], "modelKey": engine})
    for ask in (engine, None):
        report = media_lane.status(ask)
        assert report["healthy"] is False and report["lane"] == "creator" and report["started"]
        assert report["alias"] == state["alias"] and report["loaded"] == bool(state["alias"])
        assert report["owner"] == state["owner"] and not report["restore"] and report["problems"]
    assert media_lane.main(["status"]) == 1
    assert not events
    with pytest.raises(big_model.Refused):
        media_lane.stop("gemma-4-e4b-it-qat")
    assert not events and path.exists()
    media_lane.stop()
    assert not path.exists()
    assert events == ([("unload", state["alias"])] if state["alias"] else [])


@pytest.mark.parametrize("data", [
    "broken", "[]", "{}", "null", '{"model":"triposr","creator_lease":true,"owner":"bad"}',
])
def test_broken_state_has_no_automatic_repair(machine, data):
    _, events, path = machine
    path.write_text(data, encoding="utf-8")
    assert media_lane.status()["healthy"] is False
    assert media_lane.main(["stop"]) == 1
    assert not events and path.read_text(encoding="utf-8") == data


def test_vision_stop_chooses_lane_under_lock(machine, monkeypatch):
    _, events, path = machine
    inside = []
    state = gpu._identity(VISION, "2" * 32, False)

    @contextmanager
    def locked():
        assert not inside
        inside.append(True)
        gpu._write(path, state)
        try:
            yield
        finally:
            inside.pop()

    old = media_lane._read
    def read(p):
        assert inside
        return old(p)

    monkeypatch.setattr(vram, "tenant_lock", locked)
    monkeypatch.setattr(media_lane, "_read", read)
    media_lane.stop(VISION)
    assert not events and not path.exists() and not inside


@pytest.mark.parametrize("engine", sorted(creator.CARD_MIB))
def test_card_and_commit_rejected_before_displacing_desktop(machine, monkeypatch, engine):
    live, events, path = machine
    need = creator.CARD_MIB[engine] + 2048
    with monkeypatch.context() as m:
        m.setattr(vram, "sample_vram_mib", lambda: {"total_mib": need - 1, "free_mib": need - 1})
        with pytest.raises(Blocked):
            with gpu.lease(engine, lambda: False):
                pytest.fail("watermark lost")
    monkeypatch.setattr(big_model, "available_commit", lambda: (creator.COMMIT_GIB[engine] << 30) - 1)
    with pytest.raises(Blocked):
        with gpu.lease(engine, lambda: False):
            pytest.fail("low commit")
    assert not events and not path.exists() and vram.restorable(live)


def test_all_model_sizes_accounted_for():
    assert set(creator.ENGINES) == set(creator.COMMIT_GIB)
    for name, (kind, _, _) in creator.ENGINES.items():
        assert (name in creator.CARD_MIB) == media_lane._engine(name)[1]
        if kind == "vision":
            weight, projection = sorted((p["size_bytes"] for p in media_lane._pins(name)), reverse=True)
            assert (creator.COMMIT_GIB[name] << 30) >= weight + projection + gpu.lms_lane.COMMIT_FLOOR
            fraction = float(creator.OFFLOAD.get(name, 1))
            assert (creator.CARD_MIB[name] << 20) >= weight * fraction + projection + (1 << 30)


def test_large_vision_uses_explicit_split_and_checks_reserve(machine, monkeypatch):
    engine = "gemma-4-26b-a4b-it-qat"
    calls = []
    monkeypatch.setattr(big_model, "port_open", lambda p: True)
    monkeypatch.setattr(gpu.lms_lane, "_check_commit", lambda x: None)
    live = {}
    def run(*args):
        if args[0] == "load":
            calls.append(args)
            live[args[3]] = {"modelKey": engine}
        else:
            assert args[0] == "unload"
            del live[args[1]]
    monkeypatch.setattr(vram, "_run_lms", run)
    monkeypatch.setattr(gpu.lms_lane, "_loaded", lambda: dict(live))
    monkeypatch.setattr(vram, "sample_vram_mib", lambda: {"free_mib": 2047})
    with pytest.raises(worker.Refusal, match="memory"):
        with worker.local_model(engine, owner="creator-" + "a"*32):
            pytest.fail("insufficient headroom")
    assert calls[0][-2:] == ("--gpu", "0.4") and not live


def test_private_child_profiles_are_in_scratch(tmp_path, monkeypatch):
    root = tmp_path / "job"
    monkeypatch.setattr(media_lane, "PRIVATE_ROOT", root)
    monkeypatch.setattr(media_lane, "OUT_ROOT", root / "local")
    original = media_lane.VOICEBOX
    monkeypatch.setenv("APPDATA", "other")
    monkeypatch.setenv("CUDA_CACHE_PATH", "other")
    env = media_lane._child_env()
    for key in ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "XDG_CACHE_HOME", "CUDA_CACHE_PATH",
                "HF_HOME", "HF_TOKEN_PATH", "TORCH_HOME", "TEMP", "TMP"):
        assert Path(env[key]).is_relative_to(root)
    assert media_lane.VOICEBOX == original and env["HF_HUB_OFFLINE"] == "1"


@pytest.mark.skipif(os.name != "nt", reason="Windows creator worker")
def test_pre_grant_stop_never_waits_for_a_vision_alias(tmp_path, monkeypatch):
    from io import BytesIO
    from PIL import Image
    image = BytesIO()
    Image.new("RGB", (48, 48)).save(image, "PNG")
    stopping = []

    @contextmanager
    def pending(root, env):
        stopping.append(True)
        class Child:
            def poll(self):
                return None
            def wait(self, timeout):
                pytest.fail("waiting for an alias that was never granted")
        yield Child()

    monkeypatch.setattr(creator, "worker", pending)
    with pytest.raises(InterruptedError):
        creator.invoke(VISION, {}, tmp_path, image=image.getvalue(), stop=lambda: bool(stopping))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("problem,reason", [
    (gpu.lms_lane.ModelMissing("not installed"), "unavailable"),
    (gpu.lms_lane.LowCommit("low commit"), "memory"),
    (RuntimeError("inventory timed out"), "service"),
    (ValueError("malformed inventory"), "service"),
])
def test_vision_controller_reports_inventory_failures(machine, monkeypatch, problem, reason):
    monkeypatch.setattr(big_model, "port_open", lambda p: True)
    def refuse(model):
        raise problem
    monkeypatch.setattr(gpu.lms_lane, "_check_commit", refuse)
    with pytest.raises(worker.Refusal, match=reason):
        worker._admit_model(VISION)
    with pytest.raises(worker.Refusal, match=reason):
        with worker.local_model(VISION):
            pytest.fail("load without preflight")


def test_metadata_cleanup_uses_the_private_profile(tmp_path, monkeypatch):
    from scaffold.adapters_factory import media_paths
    monkeypatch.setattr(media_paths, "find_ffmpeg_binary", lambda *a: "offline-test")
    private = {"USERPROFILE":str(tmp_path), "APPDATA":str(tmp_path)}
    monkeypatch.setattr(media_lane, "_child_env", lambda: private)
    def examine(command, **kwargs):
        assert kwargs["env"] == private
        raise InterruptedError
    monkeypatch.setattr(subprocess, "run", examine)
    with pytest.raises(InterruptedError):
        worker._media(tmp_path/"test.wav", "music", {}, tmp_path)


def _stopped(monkeypatch, checks):
    def run(*args):
        assert args == ("daemon", "status", "--json")
        checks.append("stopped")
        return '{"status":"not-running"}'
    monkeypatch.setattr(big_model, "port_open", lambda port: False)
    monkeypatch.setattr(vram, "_run_lms", run)
    monkeypatch.setattr(gpu, "_desktop_absent", lambda: True)


@pytest.mark.parametrize("engine", sorted(gpu._INDEPENDENT))
def test_closed_desktop_requires_confirmation_at_every_grant(machine, monkeypatch, tmp_path, engine):
    from types import SimpleNamespace
    checks = []
    live, events, path = machine
    live.clear()
    _stopped(monkeypatch, checks)
    monkeypatch.setattr(big_model, "available_commit", lambda: 52 << 30)
    with gpu.lease(engine, lambda: False) as key:
        assert json.loads(path.read_bytes())["restore"] is False
        (tmp_path / "grant").write_text(key, "ascii")
        other = SimpleNamespace(running=lambda: False, lanes_held=lambda: False)
        assert worker.card(tmp_path, engine, other, creator.CARD_MIB[engine]) == key
    assert checks == ["stopped"] * 3
    assert not events and not path.exists()


@pytest.mark.parametrize("count", [1, 2, 3])
def test_ambiguous_or_changed_desktop_refuses_even_for_an_empty_card(machine, monkeypatch, tmp_path, count):
    from types import SimpleNamespace
    checks = []
    live, events, path = machine
    live.clear()
    _stopped(monkeypatch, checks)
    monkeypatch.setattr(gpu, "_desktop_absent", lambda: len(checks) < count)
    with pytest.raises(Blocked if count < 3 else worker.Refusal):
        with gpu.lease(IMAGE, lambda: False) as key:
            assert count == 3
            (tmp_path / "grant").write_text(key, "ascii")
            worker.card(tmp_path, IMAGE, SimpleNamespace(running=lambda: False, lanes_held=lambda: False),
                        creator.CARD_MIB[IMAGE])
    assert len(checks) == count and not events and not path.exists()


@pytest.mark.parametrize("status", [None, "", "{}", "not-running", '{"status":"unknown"}',
                                    '{"status":"not-running","error":true}', '{"status":"running"}'])
def test_no_closed_shortcut_from_unknown_status(machine, monkeypatch, status):
    calls = []
    def run(*args):
        calls.append(args)
        if not status or args[0] == "ps":
            raise RuntimeError("unavailable")
        return status
    monkeypatch.setattr(vram, "_run_lms", run)
    monkeypatch.setattr(big_model, "port_open", lambda port: False)
    monkeypatch.setattr(gpu, "_desktop_absent", lambda: pytest.fail("unproven status"))
    with pytest.raises(Blocked):
        with gpu.lease(IMAGE, lambda: False):
            pytest.fail("no inventory")
    assert calls[-1] == ("ps", "--json")
    assert not machine[2].exists()


def test_desktop_port_opens_during_stopped_check(machine, monkeypatch):
    checks = []
    _stopped(monkeypatch, checks)
    monkeypatch.setattr(big_model, "port_open", lambda port: bool(checks))
    with pytest.raises(Blocked):
        with gpu.lease(IMAGE, lambda: False):
            pytest.fail("newly occupied")
    assert not machine[1] and not machine[2].exists()


def test_stopped_shortcut_never_used_for_vision(machine, monkeypatch):
    monkeypatch.setattr(big_model, "port_open", lambda port: False)
    monkeypatch.setattr(gpu, "_desktop_absent", lambda: pytest.fail("not standalone"))
    assert gpu.inventory(VISION) == machine[0]


@pytest.mark.parametrize("case", ["ok", "lm studio.exe", "LLMSTER.EXE", "llama-server.exe", "lms.exe",
                                  "empty", "malformed", "no-self", "timeout", "error"])
def test_tasklist_corroborates_the_closed_desktop(monkeypatch, tmp_path, case):
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    def run(command, **kw):
        assert Path(command[0]) == tmp_path / "System32" / "tasklist.exe"
        assert command[1:] == ["/fo", "csv", "/nh"]
        assert kw["timeout"] <= 6 and kw["creationflags"] == vram.OWN_CONSOLE
        assert kw["stdin"] == kw["stderr"] == subprocess.DEVNULL
        if case == "timeout":
            raise subprocess.TimeoutExpired("test", 6)
        row = f'"python.exe","{os.getpid()}","Console","1","24,816 K"\r\n'.encode("ascii")
        if case == "empty":
            row = b""
        elif case == "malformed":
            row += b'"not csv'
        elif case == "no-self":
            row = b'"explorer.exe","99999999","Console","1","1 K"\r\n'
        elif case.endswith((".exe", ".EXE")):
            row += f'"{case}","7736","Console","1","18 K"\r\n'.encode("ascii")
        return subprocess.CompletedProcess(command, 1 if case == "error" else 0, row)
    monkeypatch.setattr(subprocess, "run", run)
    assert gpu._desktop_absent() is (case == "ok")


def test_video_commit_budget_includes_weights_and_reserve():
    engine = "ltx-2.5-22b-dev-int8"
    total = sum(row["size_bytes"] for row in media_lane._pins(engine))
    assert creator.COMMIT_GIB[engine] << 30 >= total + ((2 + media_lane.COMMIT_FLOOR_GIB) << 30)


def test_video_memory_loss_after_grant_reports_memory(monkeypatch, tmp_path):
    from types import SimpleNamespace
    engine = "ltx-2.5-22b-dev-int8"
    swap = SimpleNamespace(running=lambda: False, lanes_held=lambda: False)
    monkeypatch.setattr(worker, "_roster", lambda _: swap)
    monkeypatch.setattr(worker, "card", lambda *args: "owner")
    monkeypatch.setattr(media_lane, "_verify", lambda name: None)
    probes = iter((52, 42))
    monkeypatch.setattr(media_lane, "_commit_free_gib", lambda: next(probes))
    for key in ("PRIVATE_ROOT", "OUT_ROOT", "INPUT_ROOT", "COMFY_PORT"):
        monkeypatch.setattr(media_lane, key, getattr(media_lane, key))
    with pytest.raises(worker.Refusal, match="^memory$"):
        worker._work(tmp_path, engine, {"prompt": "roses"})
    assert not (tmp_path/"local"/"wan-config").exists()
