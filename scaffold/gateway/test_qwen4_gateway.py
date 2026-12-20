"""Tests for Qwen 4 / Strata gateway integration, Step 0 hardware profile, and D23 storage guards."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path
from unittest import mock

import pytest
import yaml

_GATEWAY = Path(__file__).resolve().parent
_SCAFFOLD = _GATEWAY.parent
_REPO_ROOT = _SCAFFOLD.parent
for _p in (str(_REPO_ROOT), str(_SCAFFOLD), str(_GATEWAY)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import cli_bridge  # noqa: E402
import g1_live_llm  # noqa: E402
import qwen4_profile as q4  # noqa: E402
import vram_swap  # noqa: E402

CFG_DIR = _SCAFFOLD / "config"
HARDWARE_PROFILE = CFG_DIR / "hardware_profile.json"
LLAMA_SWAP_YAML = CFG_DIR / "llama-swap.yaml"
LITELLM_YAML = CFG_DIR / "litellm.config.yaml"
REAL_LLAMA_SWAP_EXE = Path("D:/Plans/hexGenieOS/runtime/tools/llama-swap/282/llama-swap.exe")
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _smi(used: int, total: int, free: int) -> dict[str, int]:
    return {"used_mib": used, "total_mib": total, "free_mib": free}


@pytest.fixture()
def d_drive_tmp_dir():
    """Temporary directory on D: (never C:) so D23 storage guards can be exercised end-to-end."""
    base = _REPO_ROOT / "runtime" / "gateway" / "tmp"
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(base), prefix="qwen4-test-") as td:
        yield Path(td)


# --------------------------------------------------------------------------- hardware_profile.json


def test_hardware_profile_schema_and_measured_workstation_facts():
    data = q4.load_hardware_profile(HARDWARE_PROFILE)
    assert data["schema"] == "hive/hardware-profile-v1"
    ws = data["workstation"]

    assert ws["gpu"]["name"] == "NVIDIA GeForce RTX 5070 Ti"
    assert ws["gpu"]["vram_mib"] == 16303
    assert ws["gpu"]["arch"] == "sm_120"

    assert ws["system_ram"]["gib"] == pytest.approx(63.91, abs=0.05)
    assert ws["system_ram"]["strata_64gb_gate_satisfied"] is True

    assert "Ryzen 7 5800" in ws["cpu"]["name"]
    assert ws["disks"]["C"]["model_storage_allowed"] is False
    assert ws["disks"]["C"]["d23_floor_gb"] == 50
    assert ws["disks"]["D"]["model_storage_allowed"] is True
    assert ws["disks"]["D"]["canonical_qwen4_root"] == r"D:\Models\qwen4"

    runtimes = data["runtimes"]
    assert runtimes["llama_cpp"]["build"] == "b12977"
    assert "qwen4" in runtimes["llama_cpp"]["architectures_verified_in_llama_dll"]
    assert runtimes["llama_cpp"]["ple_support_verified"] is True
    assert runtimes["strata"]["commit"] == "d5ea713"
    assert runtimes["strata"]["version"] == "v0.1.40.3"
    assert runtimes["strata"]["hive_assigned_port"] == 8081

    assert data["ports"] == {
        "lm_studio": 1234,
        "litellm": None,
        "litellm_retired_3_1": True,
        "llama_swap": 8080,
        "strata": 8081,
        "ollama": 11434,
    }

    goal = data["qwen4_goal"]
    assert goal["model_id"] == "Qwen/Qwen4-35B-A3B"
    assert goal["license"] == "Apache-2.0"
    assert goal["storage_root"] == r"D:\Models\qwen4"
    # Honest state: weights are not downloaded yet
    assert goal["weights_present"] is False
    assert goal["sha256_verified"] is False


# --------------------------------------------------------------------------- gateway YAML configs


def test_llama_swap_yaml_preserves_existing_routes_and_adds_qwen4():
    cfg = yaml.safe_load(LLAMA_SWAP_YAML.read_text(encoding="utf-8"))
    models = cfg["models"]
    assert "nanbeige4.3-3b" in models
    assert "local-second" in models["nanbeige4.3-3b"]["aliases"]
    assert "qwen3.8-27b-vl" in models
    assert "local-vlm" in models["qwen3.8-27b-vl"]["aliases"]

    assert "qwen4-35b-a3b" in models
    q4_entry = models["qwen4-35b-a3b"]
    assert "local-qwen4" in q4_entry["aliases"]
    cmd = q4_entry["cmd"]
    assert "--host 127.0.0.1" in cmd
    assert "D:/Models/qwen4/" in cmd
    assert "C:/" not in cmd and "C:\\" not in cmd
    assert "--n-cpu-moe" in cmd
    assert "--fit on" in cmd

    if REAL_LLAMA_SWAP_EXE.is_file():
        proc = subprocess.run(
            [str(REAL_LLAMA_SWAP_EXE), "-config", str(LLAMA_SWAP_YAML), "-validate"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, proc.stderr or proc.stdout


def test_litellm_config_yaml_preserves_routes_and_enforces_loopback_and_zero_keys():
    cfg = yaml.safe_load(LITELLM_YAML.read_text(encoding="utf-8"))
    by_name = {entry["model_name"]: entry["litellm_params"] for entry in cfg["model_list"]}

    # Existing routes untouched
    assert by_name["incumbent"]["api_base"] == "http://127.0.0.1:1234/v1"
    assert by_name["local-second"]["api_base"] == "http://127.0.0.1:8080/v1"
    assert by_name["local-vlm"]["api_base"] == "http://127.0.0.1:8080/v1"
    assert by_name["hive-default"]["api_base"] == "http://127.0.0.1:1234/v1"

    # New Qwen4 and Strata routes
    assert by_name["local-qwen4"]["model"] == "openai/qwen4-35b-a3b"
    assert by_name["local-qwen4"]["api_base"] == "http://127.0.0.1:8080/v1"
    assert by_name["strata-heavy"]["api_base"] == "http://127.0.0.1:8081/v1"

    # Every route is strictly loopback HTTP with no real paid key
    for name, params in by_name.items():
        parsed = urllib.parse.urlparse(params["api_base"])
        assert parsed.scheme == "http", name
        assert (parsed.hostname or "").lower() in LOOPBACK_HOSTS, name
        assert params["api_key"] in ("none", "lm-studio"), name

    assert cfg["litellm_settings"]["telemetry"] is False
    assert cfg["general_settings"]["master_key"] == "os.environ/LITELLM_MASTER_KEY"


# --------------------------------------------------------------------------- qwen4_profile.py


@pytest.mark.parametrize(
    "bad_path",
    [
        r"C:\Models\qwen4",
        "c:/Models/qwen4/Qwen4-35B-A3B-Q4_K_M.gguf",
        r"C:\hexGenieOS\models\qwen4.gguf",
        "C:relative_model.gguf",
        "",
        "   ",
    ],
)
def test_validate_model_storage_path_refuses_c_drive_d23(bad_path):
    with pytest.raises(PermissionError, match="D23"):
        q4.validate_model_storage_path(bad_path)


def test_validate_model_storage_path_accepts_d_drive():
    out = q4.validate_model_storage_path(r"D:\Models\qwen4")
    assert out.drive.upper() == "D:"
    assert out.name == "qwen4"


def test_select_qwen4_quant_workstation_16gb_vram_64gb_ram(d_drive_tmp_dir):
    rec = q4.select_qwen4_quant(16303, 63.91, model_dir=d_drive_tmp_dir)
    assert rec["fits"] is True
    assert rec["fit_tier"] == "vram-16gb-ram-64gb-moe-offload"
    assert rec["quant"] == "Q4_K_M"
    assert rec["alternate_quant"] == "UD-IQ4_XS"
    assert rec["n_cpu_moe"] == 12
    assert rec["runtime_engine"] == "llama.cpp"
    assert rec["weights_present"] is False
    assert rec["sha256_verified"] is False
    assert rec["strata_heavy_tier"]["eligible"] is True
    assert rec["strata_heavy_tier"]["recommended_quant"] == "IQ2_XS"
    assert rec["strata_heavy_tier"]["quality_quant"] == "IQ3_S"
    assert rec["strata_heavy_tier"]["port"] == 8081


def test_select_qwen4_quant_other_hardware_tiers(d_drive_tmp_dir):
    big = q4.select_qwen4_quant(24576, 64.0, model_dir=d_drive_tmp_dir)
    assert big["fits"] is True and big["n_cpu_moe"] == 0

    mid = q4.select_qwen4_quant(12288, 32.0, model_dir=d_drive_tmp_dir)
    assert mid["fits"] is True and mid["quant"] == "IQ3_S"
    assert mid["strata_heavy_tier"]["recommended_quant"] == "Coder"

    small = q4.select_qwen4_quant(6144, 16.0, model_dir=d_drive_tmp_dir)
    assert small["fits"] is False and small["quant"] is None
    assert small["strata_heavy_tier"]["eligible"] is False


def test_verify_weights_manifest_fail_closed(d_drive_tmp_dir):
    weight = d_drive_tmp_dir / "Qwen4-35B-A3B-Q4_K_M.gguf"
    payload = b"mock-gguf-header-qwen4-test"
    weight.write_bytes(payload)
    good_sha = hashlib.sha256(payload).hexdigest()
    bad_sha = "0" * 64

    # Empty manifest refused
    with pytest.raises(ValueError):
        q4.verify_weights_manifest(d_drive_tmp_dir, {})

    # Malformed digest refused
    with pytest.raises(ValueError):
        q4.verify_weights_manifest(d_drive_tmp_dir, {weight.name: "not-a-sha256"})

    # Path traversal refused
    with pytest.raises(PermissionError):
        q4.verify_weights_manifest(d_drive_tmp_dir, {"../escape.gguf": good_sha})

    # Missing file refused
    with pytest.raises(FileNotFoundError):
        q4.verify_weights_manifest(d_drive_tmp_dir, {"missing.gguf": good_sha})

    # Wrong SHA-256 refused
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        q4.verify_weights_manifest(d_drive_tmp_dir, {weight.name: bad_sha})

    # Exact match passes
    verified = q4.verify_weights_manifest(d_drive_tmp_dir, {weight.name: good_sha})
    assert verified["verified"] is True
    assert verified["files"][weight.name]["sha256"] == good_sha
    assert verified["files"][weight.name]["size_bytes"] == len(payload)


def test_cmd_builders_enforce_loopback_d23_and_port_isolation():
    cmd = q4.build_llama_server_cmd(r"D:\Models\qwen4\Qwen4-35B-A3B-Q4_K_M.gguf")
    assert "--host" in cmd and cmd[cmd.index("--host") + 1] == "127.0.0.1"
    assert "--n-cpu-moe" in cmd
    assert "--alias" in cmd and cmd[cmd.index("--alias") + 1] == "qwen4-35b-a3b"

    for bad_host in ("0.0.0.0", "192.168.1.50", "example.com", ""):
        with pytest.raises(PermissionError):
            q4.build_llama_server_cmd(r"D:\Models\qwen4\m.gguf", host=bad_host)
        with pytest.raises(PermissionError):
            q4.build_strata_cmd(r"D:\External Tools\Strata\strata.json", host=bad_host)

    with pytest.raises(PermissionError, match="D23"):
        q4.build_llama_server_cmd(r"C:\Models\qwen4\m.gguf")

    strata_cmd = q4.build_strata_cmd(r"D:\External Tools\Strata\strata-iq2_xs.json")
    assert "--host" in strata_cmd and strata_cmd[strata_cmd.index("--host") + 1] == "127.0.0.1"
    assert "--port" in strata_cmd and strata_cmd[strata_cmd.index("--port") + 1] == "8081"
    assert "--engine" in strata_cmd and strata_cmd[strata_cmd.index("--engine") + 1] == "strata"

    # Port 8080 reserved for llama-swap
    with pytest.raises(ValueError, match="8080"):
        q4.build_strata_cmd(r"D:\External Tools\Strata\strata-iq2_xs.json", port=8080)


def test_admit_qwen4_fail_closed_and_success_on_d_drive(d_drive_tmp_dir):
    weight = d_drive_tmp_dir / "Qwen4-35B-A3B-Q4_K_M.gguf"
    payload = b"qwen4-admitted-test-bytes"
    weight.write_bytes(payload)
    good_sha = hashlib.sha256(payload).hexdigest()

    # C: refused before anything else
    with pytest.raises(PermissionError, match="D23"):
        q4.admit_qwen4(r"C:\Models\qwen4", {weight.name: good_sha})

    # Insufficient hardware refused
    with pytest.raises(RuntimeError, match="does not fit"):
        q4.admit_qwen4(d_drive_tmp_dir, {weight.name: good_sha}, vram_mib=4096, system_ram_gb=16.0)

    # Unverified SHA-256 refused and no manifest written
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        q4.admit_qwen4(d_drive_tmp_dir, {weight.name: "f" * 64})
    assert not (d_drive_tmp_dir / q4.MANIFEST_FILENAME).exists()

    # Valid D: admission succeeds and select_qwen4_quant now detects verified weights
    manifest = q4.admit_qwen4(d_drive_tmp_dir, {weight.name: good_sha})
    assert manifest["admitted"] is True
    assert manifest["model_id"] == "Qwen/Qwen4-35B-A3B"
    assert (d_drive_tmp_dir / q4.MANIFEST_FILENAME).is_file()

    probed = q4.select_qwen4_quant(16303, 63.91, model_dir=d_drive_tmp_dir)
    assert probed["weights_present"] is True
    assert probed["sha256_verified"] is True


# --------------------------------------------------------------------------- $0 pricing in g1 & cli_bridge


@pytest.mark.parametrize("model", ["local-qwen4", "qwen4-35b-a3b", "strata-heavy"])
def test_qwen4_and_strata_zero_cost_in_g1_and_cli_bridge(tmp_path, model):
    assert model in g1_live_llm.PRICING
    assert all(v == 0.0 for v in g1_live_llm.PRICING[model].values())

    assert model in cli_bridge.FREE_CLASS_A_MODELS
    assert model in cli_bridge.ZERO_COST_PRICING
    assert all(v == 0.0 for v in cli_bridge.ZERO_COST_PRICING[model].values())
    cli_bridge.zero_cost_guard(model)

    store_root = tmp_path / f"store-{model}"
    ledger_path = tmp_path / f"ledger-{model}.jsonl"
    fake_reply = {
        "model": model,
        "choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    with mock.patch.object(g1_live_llm, "chat_completion", return_value=fake_reply):
        res = g1_live_llm.run_live_llm(store_root, ledger_path, model, "ping")
    assert res["cost_usd"] == 0.0
    ledger = g1_live_llm.usage_ledger.UsageLedger(ledger_path, g1_live_llm.PRICING)
    assert ledger.verify_chain() is True
    assert ledger.totals()["usd_measured"] == 0.0


# --------------------------------------------------------------------------- vram_swap Strata exclusive tenancy


def test_validate_strata_base_and_unload_strata():
    assert not any(isinstance(h, vram_swap.urllib.request.ProxyHandler)
                   for h in vram_swap._NO_PROXY_OPENER.handlers)
    assert not any(isinstance(h, g1_live_llm.urllib.request.ProxyHandler)
                   for h in g1_live_llm._NO_PROXY_OPENER.handlers)

    for good in ("http://127.0.0.1:8081", "http://localhost:8081/", "http://[::1]:8081"):
        parsed = vram_swap.validate_strata_base(good)
        assert parsed.scheme == "http"
        assert parsed.port == 8081

    for bad in (
        "https://127.0.0.1:8081", "http://192.168.1.10:8081", "http://evil.example:8081",
        "file:///x", "http://127.0.0.1:8080", "http://localhost:8080", "http://127.0.0.1",
    ):
        with mock.patch.object(vram_swap._NO_PROXY_OPENER, "open") as opener:
            with pytest.raises(PermissionError):
                vram_swap.unload_strata(bad)
            opener.assert_not_called()

    resp = mock.MagicMock()
    resp.__enter__.return_value.read.return_value = b'{"status":"unloaded"}'
    with mock.patch.object(vram_swap._NO_PROXY_OPENER, "open", return_value=resp) as opener:
        out = vram_swap.unload_strata("http://127.0.0.1:8081")
    assert out == b'{"status":"unloaded"}'
    req = opener.call_args[0][0]
    assert req.full_url == "http://127.0.0.1:8081/unload"
    assert req.get_method() == "POST"
    assert req.headers.get("Content-type") == "application/json"
    assert req.data == b"{}"


def test_exclusive_strata_session_order_fail_closed_and_restore(tmp_path, monkeypatch):
    monkeypatch.setattr(vram_swap, "_foreground_busy", lambda: False)
    monkeypatch.setattr(vram_swap, "check_vram_watermark", lambda **kw: {"granted": True})
    calls: list[str] = []

    with mock.patch.object(vram_swap, "unload_lmstudio", side_effect=lambda: calls.append("lmstudio-unload") or ""), \
            mock.patch.object(vram_swap, "unload_llama_swap", side_effect=lambda base=vram_swap.SWAP_BASE: calls.append("llama-swap-unload") or b""), \
            mock.patch.object(vram_swap, "unload_strata", side_effect=lambda base=vram_swap.STRATA_BASE: calls.append("strata-unload") or b""), \
            mock.patch.object(vram_swap, "restore_lmstudio", side_effect=lambda *a, **k: calls.append("lmstudio-restore") or ""):

        # 1. Bad strata_base rejected before unloading anything
        with mock.patch.object(vram_swap, "sample_vram_mib") as sampler:
            with pytest.raises(PermissionError):
                with vram_swap.exclusive_strata_session("strata-heavy", strata_base="http://10.0.0.2:8081",
                                                        evidence_dir=tmp_path):
                    pytest.fail("must not enter body on non-loopback strata_base")
            sampler.assert_not_called()
        assert calls == []

        # 2. Normal exclusive session order
        samples = [_smi(14500, 16303, 1803), _smi(800, 16303, 15503), _smi(12000, 16303, 4303)]
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=samples):
            with vram_swap.exclusive_strata_session("local-qwen4", min_free_mib=10000,
                                                    evidence_dir=tmp_path) as session:
                assert session["engine"] == "strata"
                assert session["after_unload_mib"]["free_mib"] == 15503
        assert calls == [
            "lmstudio-unload",
            "llama-swap-unload",
            "strata-unload",
            "llama-swap-unload",
            "lmstudio-restore",
        ]

        # 3. Fail-closed when VRAM stays below min_free_mib
        calls.clear()
        low_samples = [_smi(15000, 16303, 1303), _smi(14000, 16303, 2303), _smi(14000, 16303, 2303)]
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=low_samples), \
                mock.patch.object(vram_swap, "POLL_TIMEOUT_S", 0.0):
            with pytest.raises(RuntimeError, match="10000"):
                with vram_swap.exclusive_strata_session("strata-heavy", min_free_mib=10000,
                                                        evidence_dir=tmp_path):
                    pytest.fail("must not enter body when VRAM is not free")
        assert calls == [
            "lmstudio-unload",
            "llama-swap-unload",
            "strata-unload",
            "llama-swap-unload",
            "lmstudio-restore",
        ]


# --------------------------------------------------------------------------- Owner Ruling 3.1 LiteLLM retirement


def test_launch_gateway_litellm_retired_and_llama_swap_kept():
    import launch_gateway

    with mock.patch.object(launch_gateway, "_spawn") as spawn:
        with pytest.raises(RuntimeError, match=r"Owner Ruling 3\.1.*:8080.*:8081.*v4_runtime/router\.py"):
            launch_gateway.start_gateway()
        spawn.assert_not_called()
    assert not hasattr(launch_gateway, "master_key")
    with mock.patch.object(launch_gateway, "_spawn", return_value=(mock.Mock(pid=1), Path("x.log"))) as spawn, \
            mock.patch.object(launch_gateway, "_wait", return_value=200):
        launch_gateway.start_swap()
    name, argv, _env = spawn.call_args[0]
    assert name == "llama-swap" and "127.0.0.1:8080" in argv


# --------------------------------------------------------------------------- Focus 14 Betelgeuse admission prep


def test_betelgeuse_argv_loopback_placeholder_and_guards(d_drive_tmp_dir: Path):
    model = d_drive_tmp_dir / "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf"
    ple = d_drive_tmp_dir / "Qwen4-35B-A3B-ngram-BF16.gguf"
    draft = d_drive_tmp_dir / "Qwen4-35B-A3B-DFlash2-MXFP4.gguf"
    for p in (model, ple, draft):
        p.write_bytes(b"GGUF")

    # Default llama-swap child mode uses ${PORT}, loopback 127.0.0.1, and 2048 MiB floor
    argv = q4.build_betelgeuse_argv(model, ple_path=ple)
    assert "--host" in argv and "127.0.0.1" in argv
    assert "--port" in argv and "${PORT}" in argv
    assert "--cuda-graph-min-free-mib" in argv
    assert argv[argv.index("--cuda-graph-min-free-mib") + 1] == "2048"
    assert "--ple" in argv and str(ple.resolve()) in argv
    assert "-ctk" not in argv and "--spec-type" not in argv

    # BasinKV opt-in emits NVFP4 KV flags
    argv_kv = q4.build_betelgeuse_argv(model, basin_kv=True, kv_host_mib=12288, kv_hot_mib=1024)
    assert "-ctk" in argv_kv and "nvfp4" in argv_kv
    assert "--kv-host-mib" in argv_kv and "12288" in argv_kv
    assert "--prefill-min-tokens" in argv_kv

    # Negative: standalone 8080 (llama-swap) and 4000 (retired LiteLLM) refused
    with pytest.raises(ValueError, match="8080"):
        q4.build_betelgeuse_argv(model, port=8080)
    with pytest.raises(ValueError, match="8080"):
        q4.build_betelgeuse_argv(model, port="8080")
    with pytest.raises(PermissionError, match="4000"):
        q4.build_betelgeuse_argv(model, port=4000)

    # Negative: non-loopback host refused
    with pytest.raises(PermissionError):
        q4.build_betelgeuse_argv(model, host="0.0.0.0")

    # Negative: C: drive, extended-length \\?\C:, UNC shares, and Volume GUID paths refused (D23 / B5a)
    for bad_storage in (
        "C:/Models/qwen4.gguf",
        r"\\?\C:\Models\qwen4.gguf",
        r"\\.\C:\Models\qwen4.gguf",
        r"\\localhost\C$\Models\qwen4.gguf",
        r"\\127.0.0.1\c$\Models\qwen4.gguf",
        r"\\?\UNC\localhost\C$\Models\qwen4.gguf",
        r"\\?\Volume{01234567-89ab-cdef-0123-456789abcdef}\qwen4.gguf",
    ):
        with pytest.raises(PermissionError, match="D23"):
            q4.build_betelgeuse_argv(bad_storage)
    with pytest.raises(PermissionError, match="D23"):
        q4.build_betelgeuse_argv(model, ple_path="C:/Models/ngram.gguf")
    with pytest.raises(PermissionError, match="D23"):
        q4.build_betelgeuse_argv(model, bel_server_exe=r"C:\evil.exe")
    with pytest.raises(PermissionError, match="untrusted Betelgeuse executable"):
        q4.build_betelgeuse_argv(model, bel_server_exe=str(d_drive_tmp_dir / "evil.bat"))
    with pytest.raises(ValueError, match="alias"):
        q4.build_betelgeuse_argv(model, alias="bad --host 0.0.0.0")
    with pytest.raises(ValueError, match="alias"):
        q4.build_betelgeuse_argv(model, alias="--injected")
    bad_py = d_drive_tmp_dir / "patch_mtp.py"
    bad_py.write_text("print('no')", encoding="utf-8")
    with pytest.raises(PermissionError, match="non-GGUF"):
        q4.build_betelgeuse_argv(bad_py)
    with pytest.raises(PermissionError, match="non-GGUF"):
        q4.build_betelgeuse_argv(model, ple_path=bad_py)

    # Negative: VRAM floor below 2048 MiB (e.g. 1280 MiB) refused (C11)
    with pytest.raises(ValueError, match="2048"):
        q4.build_betelgeuse_argv(model, min_free_vram_mib=1280)

    # Negative: DFlash2 refused while drafter_license_cleared=False (C4)
    with pytest.raises(PermissionError, match="drafter_license_cleared"):
        q4.build_betelgeuse_argv(model, spec_type="draft-dflash2", draft_model_path=draft)

    # Cleared drafter defaults to sequential; batched requires explicit allow_non_bitwise_batched=True
    argv_seq = q4.build_betelgeuse_argv(
        model,
        spec_type="draft-dflash2",
        draft_model_path=draft,
        drafter_license_cleared=True,
    )
    assert "--spec-type" in argv_seq and "draft-dflash2" in argv_seq
    assert "--spec-verify" in argv_seq and argv_seq[argv_seq.index("--spec-verify") + 1] == "sequential"

    with pytest.raises(ValueError, match="non-bitwise"):
        q4.build_betelgeuse_argv(
            model,
            spec_type="draft-dflash2",
            draft_model_path=draft,
            drafter_license_cleared=True,
            spec_verify="batched",
        )

    argv_batched = q4.build_betelgeuse_argv(
        model,
        spec_type="draft-dflash2",
        draft_model_path=draft,
        drafter_license_cleared=True,
        spec_verify="batched",
        allow_non_bitwise_batched=True,
    )
    assert argv_batched[argv_batched.index("--spec-verify") + 1] == "batched"

    # Unsupported spec_type refused
    with pytest.raises(ValueError, match="draft-dflash2"):
        q4.build_betelgeuse_argv(
            model,
            spec_type="draft-dspark",
            draft_model_path=draft,
            drafter_license_cleared=True,
        )

    # Provenance remains honest: not pinned in pins.yaml and not cleared yet
    assert q4.BETELGEUSE_PROVENANCE["license"] == "MIT"
    assert q4.BETELGEUSE_PROVENANCE["pins_yaml_status"] == "NOT_PINNED"
    assert q4.QWEN4_DERIVATIVE_PROVENANCE["sagittarius_a_dflash2"]["drafter_license_cleared"] is False
