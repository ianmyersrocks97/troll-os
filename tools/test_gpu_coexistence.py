"""The coexistence census cannot ask the running local stack to unload, restore or infer."""
from unittest.mock import Mock

import pytest

from tools import gpu_coexistence as check


@pytest.fixture
def sample(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(check.swap, "_GPU_RESOURCE", "HX-trial-" + tmp_path.name)
    monkeypatch.setattr(check.fit, "resident_models", lambda url: ["openai/gpt-oss-20b"] if ":1234" in url else None)
    monkeypatch.setattr(check, "sample_device_vram", lambda: {"free_mib": 3805, "total_mib": 16303, "used_mib": 12193})
    for name in ("unload_lmstudio", "restore_lmstudio", "unload_llama_swap", "unload_strata", "exclusive_gpu_session"):
        monkeypatch.setattr(check.swap, name, lambda *a, **kw: pytest.fail("eviction during census"))
    monkeypatch.setattr(check.fit, "_post_stream", lambda *a: pytest.fail("inference during census"))
    monkeypatch.setattr(check.ComfyUIConnector, "probe_health", lambda self: {"reachable": False})
    monkeypatch.setattr(check.Wan2GPConnector, "inspect_installation", lambda self: {"present": True, "allowed_on_platform": True})
    monkeypatch.setattr(check.TripoSRConnector, "inspect_installation", lambda self: {"available": False, "weights_present": False})
    gate = Mock(return_value={"granted": False, "reason": "would_cross_watermark", "watermark_mib": 2048})
    monkeypatch.setattr(check.swap, "check_vram_watermark", gate)
    return gate


def test_resident_model_preserved_and_no_weight_admission(sample):
    result = check.probe()
    assert result["same_reported_seats"] is True
    assert result["residents_before"]["lm_studio"] == {"count": 1, "seats": ["evicted_on_demand"]}
    assert result["tools"]["fast_sam_3d_body"]["weights_cleared"] is False
    assert result["tools"]["wan2gp"]["headroom"] == "NOT_RUN"
    assert result["tools"]["triposr"]["headroom"] == "BLOCKED"
    assert result["tools"]["comfyui"]["headroom"] == "BLOCKED"
    assert result["voice_policy"]["device"] == "cpu" and result["swap"] == "NOT_RUN"
    assert [c.kwargs["need_mib"] for c in sample.call_args_list] == [8000, 10000]


def test_a_grant_does_not_imply_generation(sample):
    sample.return_value = {"granted": True, "reason": "ok", "watermark_mib": 2048}
    result = check.probe()
    assert result["tools"]["triposr"]["headroom"] == "PASS"
    assert all(row["generation"] == "NOT_RUN" for row in result["tools"].values())


def test_no_telemetry_is_not_coexistence(sample, monkeypatch):
    monkeypatch.setattr(check.fit, "resident_models", lambda _: None)
    monkeypatch.setattr(check, "sample_device_vram", lambda: None)
    result = check.probe()
    assert result["same_reported_seats"] is None
    assert all(row["headroom"] == "NOT_RUN" for row in result["tools"].values())
    sample.assert_not_called()


def test_gpu_report_does_not_overwrite_or_log_the_path(sample, tmp_path, capsys):
    path = tmp_path / "do-not-print.json"
    assert check.main(["--out", str(path)]) == 0
    original = path.read_bytes()
    capsys.readouterr()
    assert check.main(["--out", str(path)]) == 2
    io = capsys.readouterr()
    assert io.err == "GPU check blocked (FileExistsError)\n" and io.out == ""
    assert path.read_bytes() == original
