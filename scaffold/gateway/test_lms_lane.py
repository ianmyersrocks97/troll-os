"""lms_lane with a fake `lms`: STUBBED, no model is loaded and no GPU is touched."""
import json

import pytest

from scaffold.gateway import big_model, lms_lane, vram_swap

GPT, SMALL, EMB = vram_swap.INCIDENT_MODEL, "ornith-1.0-9b", "text-embedding-x"


@pytest.fixture
def lms(tmp_path, monkeypatch):
    rows = {GPT: {"identifier": GPT, "type": "llm"}}
    fail = set()

    def run(*args):
        if args[0] == "ls":
            return json.dumps([{"modelKey": m, "sizeBytes": 6 * 2**30} for m in (SMALL, "qwen35-9b-antidoom")])
        if args[0] == "load":
            if args[1] in fail:
                raise RuntimeError("load failed")
            rows[args[1]] = {"identifier": args[1], "type": "llm"}
        elif args[0] == "unload":
            rows.pop(args[1])
        return ""

    def unload_everyday():
        if set(rows) - {GPT}:
            raise vram_swap.GpuBusy("LM Studio has a different tenant or configuration")
        rows.pop(GPT, None)

    monkeypatch.setattr(vram_swap, "_run_lms", run)
    monkeypatch.setattr(vram_swap, "unload_lmstudio", unload_everyday)
    monkeypatch.setattr(vram_swap, "_check_priority", lambda: None)
    monkeypatch.setattr(vram_swap, "tenant_lock", __import__("contextlib").nullcontext)
    monkeypatch.setattr(big_model, "available_commit", lambda: 11 * 2**30)
    monkeypatch.setattr(big_model, "lms_loaded", lambda: list(rows.values()))
    monkeypatch.setattr(big_model, "restore_everyday", lambda: rows.setdefault(GPT, {"identifier": GPT, "type": "llm"}))
    monkeypatch.setattr(big_model, "_complete", lambda *a, **k: {"message": {"content": "ready"}})
    monkeypatch.setattr(big_model, "_state_path", lambda tool: tmp_path / "big.json")
    monkeypatch.setattr(lms_lane, "_state_path", lambda: tmp_path / "lms.json")
    monkeypatch.setenv("HIVE_SWAP_OWNER", "token")
    return rows, fail


def test_start_swaps_and_stop_restores(lms):
    rows, _ = lms
    lms_lane.start(SMALL, "4096")
    assert set(rows) == {SMALL} and lms_lane.status(SMALL)["owner"] == "token" and lms_lane.status(SMALL)["healthy"] is True
    lms_lane.stop()
    assert set(rows) == {GPT} and lms_lane.status()["started"] is False


def test_status_for_another_member_is_not_healthy(lms):
    lms_lane.start(SMALL, "4096")
    other = lms_lane.status("qwen35-9b-antidoom")
    assert other["started"] and other["loaded"] is False and other["healthy"] is False and lms_lane.status()["healthy"] is True


def test_failed_load_restores_the_everyday_model(lms):
    rows, fail = lms
    fail.add(SMALL)
    with pytest.raises(RuntimeError, match="load failed"):
        lms_lane.start(SMALL, "4096")
    assert set(rows) == {GPT} and not lms_lane._state_path().exists()


@pytest.mark.parametrize("model,free,why", [(SMALL, 11 * 2**30 - 1, "commit free"), ("not-here", 2**40, "does not have")])
def test_too_little_memory_or_an_unknown_model_is_refused_and_the_everyday_model_returns(lms, monkeypatch, model, free, why):
    rows, _ = lms
    monkeypatch.setattr(big_model, "available_commit", lambda: free)
    with pytest.raises(big_model.Refused, match=why):
        lms_lane.start(model, "4096")
    assert set(rows) == {GPT} and not lms_lane._state_path().exists()


def test_a_model_loaded_by_hand_is_never_unloaded(lms):
    rows, _ = lms
    rows.clear()
    rows[SMALL] = {"identifier": SMALL, "type": "llm"}
    assert lms_lane.status(SMALL)["port_open"] is True and lms_lane.status()["port_open"] is True
    lms_lane.stop()
    with pytest.raises(vram_swap.GpuBusy):
        lms_lane.start("qwen35-9b-antidoom", "4096")
    assert set(rows) == {SMALL} and not lms_lane._state_path().exists()


def test_drop_only_unloads_the_named_member(lms):
    rows, _ = lms
    rows[EMB] = {"identifier": EMB, "type": "embedding"}
    lms_lane.drop(EMB)
    assert set(rows) == {GPT}
    with pytest.raises(big_model.Refused):
        lms_lane.drop(GPT)


@pytest.mark.parametrize("failure", ["card", "commit", "reserve", "post_commit", None])
def test_direct_vision_cannot_skip_card_or_commit_checks(lms, monkeypatch, failure):
    model = "gemma-4-26b-a4b-it-qat"
    rows, _ = lms
    calls = []
    def run(*args):
        calls.append(args)
        if args[0] == "ls":
            # Even an inventory excluding the mmproj cannot reduce the floor.
            return json.dumps([{"modelKey":model, "sizeBytes": 12 << 30}])
        if args[0] == "load":
            rows[model] = {"identifier":model}
        elif args[0] == "unload":
            del rows[args[1]]
        return ""
    def commit():
        return (21 if failure == "commit" or (failure == "post_commit" and GPT not in rows) else 22) << 30
    def capacity():
        return {"total_mib": 14847 if failure == "card" else 16384,
                "free_mib": 2047 if failure == "reserve" and model in rows else 8192}
    monkeypatch.setattr(big_model, "available_commit", commit)
    monkeypatch.setattr(vram_swap, "_run_lms", run)
    monkeypatch.setattr(vram_swap, "sample_vram_mib", capacity)
    monkeypatch.setattr(vram_swap, "_wait_for_free", lambda n: {"free_mib": n})
    original = rows[GPT]
    if failure:
        with pytest.raises(big_model.Refused):
            lms_lane.start(model, 4096)
        assert set(rows) == {GPT} and not lms_lane._state_path().exists()
        if failure in ("commit", "card"):
            assert rows[GPT] is original
        if failure != "reserve":
            assert not any(c[0] == "load" for c in calls)
    else:
        lms_lane.start(model, 4096)
        assert set(rows) == {model}
        assert next(c for c in calls if c[0] == "load")[-2:] == ("--gpu", "0.4")
        lms_lane.stop()
        assert set(rows) == {GPT}


@pytest.mark.parametrize("freed,fits", [(12, True), (2, False)])
def test_the_everyday_models_own_memory_counts_before_it_is_unloaded_and_the_real_figure_after(lms, monkeypatch, freed, fits):
    """9 GiB free beside the everyday model of 12 GiB: enough once it is gone. When less comes back than promised, nothing is loaded and it returns."""
    rows, _ = lms
    model, calls = "gemma-4-e4b-it-qat", []
    rows[GPT]["sizeBytes"] = 12 << 30
    run = vram_swap._run_lms

    def lm(*args):
        calls.append(args[0])
        return json.dumps([{"modelKey": model, "sizeBytes": 5 << 30}]) if args[0] == "ls" else run(*args)
    monkeypatch.setattr(vram_swap, "_run_lms", lm)
    monkeypatch.setattr(big_model, "available_commit", lambda: (9 if GPT in rows else 9 + freed) << 30)
    monkeypatch.setattr(vram_swap, "sample_vram_mib", lambda: {"total_mib": 16384, "free_mib": 8192})
    monkeypatch.setattr(vram_swap, "_wait_for_free", lambda n: {"free_mib": n})
    if fits:
        lms_lane.start(model, 4096)
        return
    with pytest.raises(big_model.Refused, match="commit free"):
        lms_lane.start(model, 4096)
    assert set(rows) == {GPT} and "load" not in calls and not lms_lane._state_path().exists()
