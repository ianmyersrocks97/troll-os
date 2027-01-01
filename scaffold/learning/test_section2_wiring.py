"""Tests for Section 2 wiring: M4 router privacy, secret_scan line cap, verified LoRA launch, and UniRig staging."""
from __future__ import annotations

import hashlib
import struct
import time
from pathlib import Path
from unittest import mock

import pytest

from scaffold.creative.unirig_adapter import build_unirig_trial_plan, stage_relative_mesh
from scaffold.gateway.adapter_foundry import AdapterFoundryRegistry, AdapterTamperError
from scaffold.gateway.qwen4_profile import build_llama_server_cmd
from scaffold.harmonia.secret_scan import scan_text_bounded
from scaffold.learning.test_cohesive_self_learning import _make_minimal_gguf
from scaffold.local_models import service as lm_service
from scaffold.transport.lan_drop import LanDropReceiver
from scaffold.v4_runtime.router import DirectRouter


def _write_minimal_gguf(path: Path, body: bytes = b"test-lora-payload") -> tuple[str, int]:
    # Valid GGUF v3 header (magic "GGUF", version=3, tensor_count=1, kv_count=0) + payload
    raw = b"GGUF" + struct.pack("<IQQ", 3, 1, 0) + body
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest(), len(raw)


def test_router_m4_opaque_override_id_and_category_only_schema_error():
    """M4: why_log never leaks raw override key text or P1/P2 schema exception details."""
    secret_phrase = "client_ssn_12345_secret_override"
    router = DirectRouter(
        model="test-local",
        endpoint="http://127.0.0.1:8080/v1",
        confidence_threshold=0.5,
        user_overrides={secret_phrase: "decline"},
    )
    out = router.route(secret_phrase, action_id="act-1", confidence=0.9, payload_class="P1")
    assert out["override_applied"] is True
    assert "override_key" not in out
    assert out["override_id"].startswith("ovr_")
    assert secret_phrase not in str(out)
    assert secret_phrase not in str(router.why_log)

    # P1 schema failure must also log ONLY the exception category (never model output / error details)
    class _FakeResp:
        status_code = 200
        is_redirect = False

        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": '{"bad": "leaked_p1_secret_value_xyz"}'}}]}

    schema = {
        "type": "object",
        "properties": {"answer": {"type": "string"}},
        "required": ["answer"],
        "additionalProperties": False,
    }
    with mock.patch.object(router, "_post_once", return_value=_FakeResp().json()):
        res_p1 = router.route(
            "summarize this",
            action_id="act-2",
            confidence=0.9,
            payload_class="P1",
            response_schema=schema,
        )
    assert res_p1["mode"] == "declined"
    assert res_p1["reason"] == "schema_validation_failed"
    assert ":" not in res_p1["schema_error"]
    assert "leaked_p1_secret_value_xyz" not in str(res_p1)
    assert "leaked_p1_secret_value_xyz" not in str(router.why_log)

    # Retry-exhausted P1 schema failure (1st call transient fail, 2nd call bad JSON) must ALSO be category-only!
    calls = {"n": 0}

    def _flaky_post(_url, _body):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("transient")
        return {"choices": [{"message": {"content": '{"bad": "retry_exhausted_secret_999"}'}}]}

    with mock.patch.object(router, "_post_once", side_effect=_flaky_post):
        res_retry = router.route(
            "summarize again",
            action_id="act-3",
            confidence=0.9,
            payload_class="P1",
            response_schema=schema,
        )
    assert res_retry["mode"] == "declined"
    assert res_retry["reason"] == "schema_validation_failed"
    assert ":" not in res_retry["schema_error"]
    assert "retry_exhausted_secret_999" not in str(res_retry)
    assert "retry_exhausted_secret_999" not in str(router.why_log)


def test_secret_scan_blank_line_skip_and_bounded_truncation(tmp_path: Path):
    """Blank lines are skipped fast and max_lines caps non-empty scanning honestly."""
    t0 = time.monotonic()
    blanks = "\n" * 500_000 + "ghp_1234567890abcdef1234567890abcdef1234\n"
    hits, truncated = scan_text_bounded(blanks, honor_ignore_markers=False, max_lines=100)
    elapsed = time.monotonic() - t0
    assert elapsed < 2.0
    assert truncated is False
    assert len(hits) == 1
    assert hits[0].rule_id == "GITHUB_PAT"

    # Non-empty line cap triggers truncated=True
    many_lines = "\n".join(f"line {i}" for i in range(50))
    hits2, truncated2 = scan_text_bounded(many_lines, max_lines=10)
    assert hits2 == []
    assert truncated2 is True

    # LanDropReceiver surfaces secret_scan_truncated honestly
    rec = LanDropReceiver(tmp_path / "inbox", pairing_token="token-1234567890abcdef")
    payload = b"hello world\n"
    sha = hashlib.sha256(payload).hexdigest()
    with mock.patch(
        "scaffold.transport.lan_drop.scan_text_bounded",
        return_value=([], True),
    ):
        res = rec.receive_file(
            peer_ip="127.0.0.1",
            token="token-1234567890abcdef",
            filename="huge.txt",
            payload=payload,
            expected_sha256=sha,
        )
    assert res["ok"] is True
    assert res["secret_scanned"] is False
    assert res["secret_scan_truncated"] is True

    # scan_directory propagates per-file max_lines truncation into truncated=True and ok=False
    from scaffold.harmonia.secret_scan import scan_directory

    scan_dir = tmp_path / "dir_trunc"
    scan_dir.mkdir()
    (scan_dir / "big.txt").write_text("\n".join(f"row {i}" for i in range(40)), encoding="utf-8")
    dir_res = scan_directory(scan_dir, max_lines_per_file=10)
    assert dir_res["truncated"] is True
    assert dir_res["truncated_files"] == 1
    assert dir_res["ok"] is False


def test_verified_lora_launch_wired_into_service_and_qwen4_profile(tmp_path: Path):
    """Both Service._start and build_llama_server_cmd consume verified AdapterFoundry LoRA snapshots."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from scaffold.gateway.adapter_foundry import sign_adapter_promote_grant
    from scaffold.v4_governance.trust_ladder import Ed25519Signer

    signer = Ed25519Signer(Ed25519PrivateKey.generate())
    reg = AdapterFoundryRegistry(tmp_path / "foundry.sqlite", user_verifier=signer.verifier)
    lora_file = tmp_path / "my-seat-lora.gguf"
    _make_minimal_gguf(lora_file)
    base_sha = hashlib.sha256(b"base-weights").hexdigest()
    eval_sha = hashlib.sha256(b"eval-receipt").hexdigest()
    seat_id = "daily_coexistence"

    rec = reg.register_adapter(
        adapter_id="adp-001",
        artifact_path=lora_file,
        base_seat_id=seat_id,
        base_model_sha256=base_sha,
        spdx_license="Apache-2.0",
        adapter_vram_mib=128.0,
        eval_receipt_sha256=eval_sha,
        rank=16,
        target_modules=["q_proj", "v_proj"],
    )
    grant = sign_adapter_promote_grant(
        signer,
        adapter_id=rec["adapter_id"],
        adapter_sha256=rec["adapter_sha256"],
        base_seat_id=rec["base_seat_id"],
        base_model_id=rec["base_model_id"],
        base_model_sha256=rec["base_model_sha256"],
        eval_receipt_sha256=rec["eval_receipt_sha256"],
    )
    reg.promote_to_serving(rec["adapter_id"], grant)
    snap_dir = tmp_path / "lora_snaps"

    # 1. qwen4_profile.build_llama_server_cmd requires binding args and appends --lora <readonly snapshot>
    with pytest.raises(ValueError):
        build_llama_server_cmd(r"D:\Models\qwen4\model.gguf", adapter_registry=reg)

    argv = build_llama_server_cmd(
        r"D:\Models\qwen4\model.gguf",
        adapter_registry=reg,
        seat_id=seat_id,
        expected_base_model_sha256=base_sha,
        lora_snapshot_dir=snap_dir,
    )
    assert "--lora" in argv
    snap_path = Path(argv[argv.index("--lora") + 1])
    assert snap_path.parent == snap_dir
    assert snap_path.is_file()

    # 2. local_models.service.make_foundry_lora_provider + Service._start verifies on-disk base file & injects --lora
    provider = lm_service.make_foundry_lora_provider(reg, snapshot_dir=snap_dir)
    base_file = tmp_path / f"{base_sha[:24]}.gguf"
    base_file.write_bytes(b"base-weights")
    row = {"id": seat_id, "kind": "chat", "file": str(base_file), "sha256": base_sha}
    assert provider(row) == ["--lora", str(snap_path)]

    # Missing on-disk base file must fail closed EVEN when metadata supplies sha256!
    missing_row = {"id": seat_id, "kind": "chat", "file": str(tmp_path / "missing.gguf"), "sha256": base_sha}
    with pytest.raises(ValueError, match="missing or invalid base model file"):
        provider(missing_row)

    # 2b. Production-shaped 24-hex digest prefix row from `models()` (no seat_id/sha256 fields) resolves named seat!
    prod_row = {"id": base_sha[:24], "kind": "chat", "file": str(base_file)}
    assert provider(prod_row) == ["--lora", str(snap_path)]

    # Tampering the source adapter file fails closed (never launches unverified adapter!)
    lora_file.write_bytes(b"TAMPERED")
    with pytest.raises(AdapterTamperError):
        provider(row)

    (tmp_path / "home").mkdir()
    (tmp_path / "run").mkdir()
    svc = lm_service.Service(
        tmp_path / "home",
        tmp_path / "run",
        core_uid=1000,
        lora_args_provider=provider,
    )
    with pytest.raises(lm_service.No) as exc_info:
        svc._start(row, "processor", "none", svc.ends, caller=None)
    assert exc_info.value.args[0] == 503

    # 3. Production env factory build_lora_provider_from_env fails closed on partial env and wires valid env
    assert lm_service.build_lora_provider_from_env({}) is None
    with pytest.raises(ValueError, match="HX_ADAPTER_USER_PUBKEY_HEX"):
        lm_service.build_lora_provider_from_env({"HX_ADAPTER_FOUNDRY_DB": str(tmp_path / "foundry.sqlite")})
    env_provider = lm_service.build_lora_provider_from_env({
        "HX_ADAPTER_FOUNDRY_DB": str(tmp_path / "foundry.sqlite"),
        "HX_ADAPTER_USER_PUBKEY_HEX": signer.verifier.public_bytes.hex(),
        "HX_ADAPTER_SNAPSHOT_DIR": str(snap_dir),
    })
    assert callable(env_provider)

    # 4. Production admit_qwen4 forwards verified primary_sha256 + adapter_registry to build_llama_server_cmd
    from scaffold.gateway import qwen4_profile as q4

    with mock.patch.object(q4, "validate_model_storage_path", side_effect=lambda p: Path(p)), \
         mock.patch.object(q4, "build_llama_server_cmd", wraps=q4.build_llama_server_cmd) as spy_cmd:
        model_dir = tmp_path / "qwen4_dir"
        model_dir.mkdir()
        weight = model_dir / "Qwen4-35B-A3B-Q4_K_M.gguf"
        weight.write_bytes(b"base-weights")
        # Restore valid lora_file so admit_qwen4 produces verified --lora args
        _make_minimal_gguf(lora_file)
        manifest = q4.admit_qwen4(
            model_dir,
            {weight.name: base_sha},
            write_manifest=False,
            adapter_registry=reg,
            seat_id=seat_id,
            lora_snapshot_dir=snap_dir,
        )
    assert spy_cmd.called
    assert "--lora" in manifest["llama_server_argv"]


def test_unirig_trial_plan_stage_input_copies_relative_mesh(tmp_path: Path):
    """build_unirig_trial_plan(stage_input=True) isolates the mesh inside output_dir."""
    src_dir = tmp_path / "source_meshes"
    src_dir.mkdir()
    src_mesh = src_dir / "hero.glb"
    src_mesh.write_bytes(b"glTF-dummy-bytes")
    out_dir = tmp_path / "trial_out"

    plan = build_unirig_trial_plan(
        input_mesh=src_mesh,
        output_dir=out_dir,
        unirig_root=tmp_path / "no_unirig",
        stage_input=True,
    )
    staged = Path(plan["staged_input_mesh"])
    assert staged.is_file()
    assert staged.parent == out_dir.resolve()
    assert plan["relative_input_name"] == "hero.glb"
    # Extract step points to the isolated copy inside output_dir, NOT src_dir
    assert f"--input={staged}" in plan["steps"][0]["argv"]
    assert f"--target={staged}" in plan["steps"][-1]["argv"]

    # Legacy scan_text remains unbounded by default (never silently drops findings beyond line 200k)
    from scaffold.harmonia.secret_scan import scan_text

    assert len(scan_text("safe\n" * 5 + "ghp_1234567890abcdef1234567890abcdef1234\n")) == 1
