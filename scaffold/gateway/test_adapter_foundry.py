"""Unit and security tests for Focus 12 Wave 1 Lane 3 (W13 Adapter Foundry)."""
from __future__ import annotations

import ast
import hashlib
import json
import os
import sqlite3
import struct
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scaffold.gateway import adapter_foundry as af
from scaffold.gateway.adapter_foundry import (
    ALLOWED_ARTIFACT_EXTENSIONS,
    ALLOWED_SPDX_LICENSES,
    BASE_MODEL_ONLY,
    DATA_CLASS_MAX,
    DOMAIN_ADAPTER_PROMOTE,
    FORBIDDEN_ARTIFACT_EXTENSIONS,
    GGUF_MAGIC,
    HANDSFREE_LEVEL,
    HARDWARE_LIVE_TRAINED,
    HARDWARE_NOTE,
    MAX_GRANT_TTL_S,
    RTX_5070_TI_VRAM_MIB,
    AdapterAdmissionError,
    AdapterFormatError,
    AdapterFoundryRegistry,
    AdapterGrantError,
    AdapterLicenseError,
    AdapterRefused,
    AdapterTamperError,
    AdapterVramBudgetError,
    VramBudgetExceededError,
    build_promotion_grant_payload,
    check_adapter_vram_budget,
    check_seat_license_clearance,
    inspect_adapter_artifact,
    sign_adapter_promote_grant,
)
from scaffold.gateway.model_fit_trial import MIN_FREE_VRAM_MIB, MODEL_SEATS, SAFE_VRAM_CEILING_GIB
from scaffold.v4_governance.reforge_gate import DOMAIN_REFORGE_GRANT
from scaffold.v4_governance.trust_ladder import (
    DOMAIN_EPISODE,
    DOMAIN_STORE_WRITE,
    DOMAIN_USER_GRANT,
    Ed25519Signer,
    StoreWriteRejected,
)

BASE_SHA = "a" * 64
EVAL_SHA = "b" * 64


# -- Synthetic valid artifact builders (zero trained weights; contract fixtures only) ---------
def _write_safetensors(
    path: Path,
    *,
    tensors: dict[str, dict[str, Any]] | None = None,
    metadata: dict[str, str] | None = None,
    payload: bytes = b"\x00" * 32,
) -> Path:
    header: dict[str, Any] = {}
    if metadata is not None:
        header["__metadata__"] = metadata
    if tensors is None:
        if len(payload) % 2 == 0:
            header["lora_A.weight"] = {
                "dtype": "F16",
                "shape": [len(payload) // 2],
                "data_offsets": [0, len(payload)],
            }
        else:
            header["lora_A.weight"] = {
                "dtype": "U8",
                "shape": [len(payload)],
                "data_offsets": [0, len(payload)],
            }
    else:
        header.update(tensors)
    header_bytes = json.dumps(header, separators=(",", ":")).encode("utf-8")
    raw = struct.pack("<Q", len(header_bytes)) + header_bytes + payload
    path.write_bytes(raw)
    return path


def _gguf_str(text: str) -> bytes:
    raw = text.encode("utf-8")
    return struct.pack("<Q", len(raw)) + raw


def _write_gguf(
    path: Path,
    *,
    version: int = 3,
    tensor_count: int = 2,
    kv_count: int | None = None,
    kv_entries: list[tuple[str, int, bytes]] | None = None,
    tensors: list[tuple[str, tuple[int, ...], int, int]] | None = None,
    alignment: int = 32,
    trailing: bytes | None = None,
) -> Path:
    """Write a genuine minimal GGUF v2/v3 file (header + KV metadata + tensor table + aligned data)."""
    if kv_entries is None:
        n_kv = 1 if kv_count is None else kv_count
        kv_list: list[tuple[str, int, bytes]] = []
        for idx in range(n_kv):
            if idx == 0:
                kv_list.append(("general.architecture", 8, _gguf_str("llama")))
            elif idx == 1:
                kv_list.append(("general.alignment", 4, struct.pack("<I", alignment)))
            else:
                kv_list.append((f"general.meta_{idx}", 4, struct.pack("<I", idx)))
    else:
        kv_list = list(kv_entries)

    if tensors is None:
        tensor_list: list[tuple[str, tuple[int, ...], int, int]] = [
            (f"lora_A.{i}.weight", (4, 4), 1, i * 32) for i in range(tensor_count)
        ]
    else:
        tensor_list = list(tensors)

    buf = bytearray()
    buf += GGUF_MAGIC
    buf += struct.pack("<IQQ", version, len(tensor_list), len(kv_list))
    for k, vtype, vbytes in kv_list:
        buf += _gguf_str(k)
        buf += struct.pack("<I", vtype)
        buf += vbytes
    for t_name, dims, ggml_type, offset in tensor_list:
        buf += _gguf_str(t_name)
        buf += struct.pack("<I", len(dims))
        buf += struct.pack(f"<{len(dims)}Q", *dims)
        buf += struct.pack("<IQ", ggml_type, offset)

    pad = (alignment - (len(buf) % alignment)) % alignment
    buf += b"\x00" * pad

    min_data = max(32, max((off for _, _, _, off in tensor_list), default=0) + 32)
    if trailing is None:
        data_bytes = b"\x00" * min_data
    elif len(trailing) < min_data:
        data_bytes = trailing + b"\x00" * (min_data - len(trailing))
    else:
        data_bytes = trailing
    buf += data_bytes
    path.write_bytes(bytes(buf))
    return path


def _grant_for(
    signer: Ed25519Signer,
    rec: dict[str, Any],
    *,
    issued_at: float | None = None,
    expires_at: float | None = None,
    ttl_s: float = 3600.0,
    **overrides: Any,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "adapter_id": rec["adapter_id"],
        "adapter_sha256": rec["adapter_sha256"],
        "base_seat_id": rec["base_seat_id"],
        "base_model_id": rec["base_model_id"],
        "base_model_sha256": rec["base_model_sha256"],
        "eval_receipt_sha256": rec["eval_receipt_sha256"],
        "issued_at": issued_at,
        "expires_at": expires_at,
        "ttl_s": ttl_s,
    }
    kwargs.update(overrides)
    return sign_adapter_promote_grant(signer, **kwargs)


def _make_signers() -> tuple[Ed25519Signer, Ed25519Signer, Ed25519Signer]:
    user_signer = Ed25519Signer(Ed25519PrivateKey.generate())
    store_signer = Ed25519Signer(Ed25519PrivateKey.generate())
    other_signer = Ed25519Signer(Ed25519PrivateKey.generate())
    return user_signer, store_signer, other_signer


class _FakeClock:
    def __init__(self, start: float = 1_750_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def foundry_env(tmp_path: Path):
    user_signer, store_signer, other_signer = _make_signers()
    clock = _FakeClock()
    db_path = tmp_path / "v4_adapter_foundry.sqlite"
    reg = AdapterFoundryRegistry(
        db_path,
        user_verifier=user_signer.verifier,
        store_verifier=store_signer.verifier,
        clock=clock,
    )
    return reg, user_signer, store_signer, other_signer, clock, tmp_path


# -- 1. Constants, Strict Honesty & Static Hygiene -------------------------------------------
def test_constants_honesty_and_domain_separation() -> None:
    assert HANDSFREE_LEVEL == "H0"
    assert DATA_CLASS_MAX == "P1"
    assert HARDWARE_LIVE_TRAINED is False
    assert "live LoRA weight training deferred" in HARDWARE_NOTE
    assert DOMAIN_ADAPTER_PROMOTE == b"hive.v4.adapter-promote\x00"
    assert DOMAIN_ADAPTER_PROMOTE not in (
        DOMAIN_STORE_WRITE,
        DOMAIN_USER_GRANT,
        DOMAIN_EPISODE,
        DOMAIN_REFORGE_GRANT,
    )
    assert ALLOWED_ARTIFACT_EXTENSIONS == frozenset({".safetensors", ".gguf"})
    assert {".pt", ".pth", ".bin", ".pkl", ".pickle", ".ckpt", ".onnx"} <= FORBIDDEN_ARTIFACT_EXTENSIONS


def test_static_hygiene_no_banned_imports_or_autosign() -> None:
    src_path = Path(af.__file__)
    source = src_path.read_text(encoding="utf-8")
    low = source.lower()
    assert "litellm" not in low
    assert "mellow" not in low

    tree = ast.parse(source)
    banned_imports = {
        "pickle",
        "cpickle",
        "_pickle",
        "dill",
        "shelve",
        "marshal",
        "litellm",
        "mellow",
        "requests",
        "httpx",
        "urllib",
        "http",
        "socket",
        "aiohttp",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0].lower() not in banned_imports
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0].lower() not in banned_imports

    # AdapterFoundryRegistry must NEVER auto-sign grants
    reg_cls = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "AdapterFoundryRegistry"
    )
    for node in ast.walk(reg_cls):
        if isinstance(node, ast.Name):
            assert node.id not in ("sign_adapter_promote_grant", "Ed25519Signer")
        if isinstance(node, ast.Attribute):
            assert node.attr != "sign"


def test_registry_init_guards(tmp_path: Path) -> None:
    user_signer, _, _ = _make_signers()
    with pytest.raises(TypeError):
        AdapterFoundryRegistry(tmp_path / "a.sqlite", user_verifier="not-a-verifier")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="distinct key"):
        AdapterFoundryRegistry(
            tmp_path / "b.sqlite",
            user_verifier=user_signer.verifier,
            store_verifier=user_signer.verifier,
        )
    # Container/UNC path refused by assert_local_sqlite_path
    with pytest.raises(Exception):
        AdapterFoundryRegistry(
            r"\\wsl$\Ubuntu\tmp\v4_adapter_foundry.sqlite",
            user_verifier=user_signer.verifier,
        )


def test_sqlite_wal_mode_enabled(foundry_env) -> None:
    reg, *_ = foundry_env
    conn = sqlite3.connect(str(reg.path))
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        conn.close()
    assert str(mode).lower() == "wal"


# -- 2. Format Allowlist, Magic/Header Validation & Symlink Refusal ---------------------------
def test_valid_safetensors_and_gguf_registration(foundry_env) -> None:
    reg, _, _, _, _, tmp_path = foundry_env

    st_file = _write_safetensors(
        tmp_path / "lora_v1.safetensors",
        metadata={"format": "pt", "adapter_type": "lora"},
        payload=b"\x11" * 64,
    )
    gguf_file = _write_gguf(tmp_path / "lora_v2.gguf", version=3, tensor_count=4, kv_count=2)

    r1 = reg.register_adapter(
        adapter_id="lora-dream-v1",
        base_seat_id="overnight_dreaming",
        base_model_sha256=BASE_SHA,
        artifact_path=st_file,
        spdx_license="Apache-2.0",
        adapter_vram_mib=256,
        rank=16,
        target_modules=["q_proj", "v_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    assert r1["ok"] is True
    assert r1["state"] == "REGISTERED"
    assert r1["artifact_format"] == "safetensors"
    assert r1["adapter_sha256"] == hashlib.sha256(st_file.read_bytes()).hexdigest()
    assert r1["base_model_id"] == MODEL_SEATS["overnight_dreaming"]["model"]
    assert r1["hardware_live_trained"] is False
    assert r1["hardware_note"] == HARDWARE_NOTE

    r2 = reg.register_adapter(
        adapter_id="lora-daily-v1",
        base_seat_id="daily_coexistence",
        base_model_sha256=BASE_SHA,
        artifact_path=gguf_file,
        spdx_license="MIT",
        adapter_vram_mib=192.5,
        rank=8,
        target_modules=("q_proj", "k_proj", "v_proj"),
        eval_receipt_sha256=EVAL_SHA,
    )
    assert r2["ok"] is True
    assert r2["state"] == "REGISTERED"
    assert r2["artifact_format"] == "gguf"
    assert r2["adapter_sha256"] == hashlib.sha256(gguf_file.read_bytes()).hexdigest()

    listing = reg.list_adapters()
    assert listing["ok"] is True
    assert len(listing["adapters"]) == 2
    assert listing["active_serving"] == {}
    assert listing["hardware_live_trained"] is False
    assert listing["hardware_note"] == HARDWARE_NOTE


@pytest.mark.parametrize("ext", [".pt", ".pth", ".bin", ".pkl", ".pickle", ".ckpt", ".onnx", ".zip", ".py"])
def test_forbidden_extensions_unconditionally_refused(foundry_env, ext: str) -> None:
    reg, _, _, _, _, tmp_path = foundry_env
    bad = tmp_path / f"evil_adapter{ext}"
    bad.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 1, 0) + b"payload")
    with pytest.raises(AdapterFormatError):
        reg.register_adapter(
            adapter_id=f"bad-{ext.strip('.')}",
            base_seat_id="overnight_dreaming",
            base_model_sha256=BASE_SHA,
            artifact_path=bad,
            spdx_license="Apache-2.0",
            adapter_vram_mib=128,
            rank=8,
            target_modules=["q_proj"],
            eval_receipt_sha256=EVAL_SHA,
        )


def test_corrupt_and_spoofed_headers_refused(foundry_env) -> None:
    reg, _, _, _, _, tmp_path = foundry_env

    # 1. Pickle protocol bytes renamed to .safetensors
    spoof_pkl = tmp_path / "spoof_pkl.safetensors"
    spoof_pkl.write_bytes(b"\x80\x04\x95\x10\x00\x00\x00\x00" + b"payload" * 4)
    with pytest.raises(AdapterFormatError, match="spoofed"):
        inspect_adapter_artifact(spoof_pkl)

    # 2. ZIP / PyTorch archive renamed to .safetensors
    spoof_zip = tmp_path / "spoof_zip.safetensors"
    spoof_zip.write_bytes(b"PK\x03\x04" + b"\x00" * 64)
    with pytest.raises(AdapterFormatError, match="ZIP"):
        inspect_adapter_artifact(spoof_zip)

    # 3. Corrupt JSON header in .safetensors
    bad_json = tmp_path / "bad_json.safetensors"
    hdr = b"{not-valid-json"
    bad_json.write_bytes(struct.pack("<Q", len(hdr)) + hdr + b"\x00" * 16)
    with pytest.raises(AdapterFormatError, match="JSON"):
        inspect_adapter_artifact(bad_json)

    # 4. Safetensors header length exceeds file size
    trunc_st = tmp_path / "trunc.safetensors"
    trunc_st.write_bytes(struct.pack("<Q", 9999) + b"{}")
    with pytest.raises(AdapterFormatError, match="exceeds file size"):
        inspect_adapter_artifact(trunc_st)

    # 5. Safetensors tensor data_offsets out of bounds
    oob_st = tmp_path / "oob.safetensors"
    _write_safetensors(
        oob_st,
        tensors={"w": {"dtype": "F16", "shape": [2, 2], "data_offsets": [0, 999]}},
        payload=b"\x00" * 8,
    )
    with pytest.raises(AdapterFormatError, match="exceed payload size"):
        inspect_adapter_artifact(oob_st)

    # 6. Safetensors empty header (no tensors)
    empty_tensors = tmp_path / "no_tensors.safetensors"
    _write_safetensors(empty_tensors, tensors={}, metadata={"author": "x"}, payload=b"")
    with pytest.raises(AdapterFormatError, match="at least one tensor"):
        inspect_adapter_artifact(empty_tensors)

    # 7. Safetensors __metadata__ containing trust_remote_code=true or code-exec marker
    trc_meta = tmp_path / "trc_meta.safetensors"
    _write_safetensors(trc_meta, metadata={"trust_remote_code": "true"})
    with pytest.raises(AdapterFormatError, match="trust_remote_code"):
        inspect_adapter_artifact(trc_meta)

    reduce_meta = tmp_path / "reduce_meta.safetensors"
    _write_safetensors(reduce_meta, metadata={"note": "__reduce__ payload"})
    with pytest.raises(AdapterFormatError, match="unsafe code-execution"):
        inspect_adapter_artifact(reduce_meta)

    # 8. Bad GGUF magic bytes
    bad_gguf = tmp_path / "bad_magic.gguf"
    bad_gguf.write_bytes(b"NOPE" + struct.pack("<IQQ", 3, 1, 0))
    with pytest.raises(AdapterFormatError, match="magic"):
        inspect_adapter_artifact(bad_gguf)

    # 9. Unsupported GGUF version (v1 / v99)
    bad_ver = tmp_path / "bad_ver.gguf"
    _write_gguf(bad_ver, version=99)
    with pytest.raises(AdapterFormatError, match="version"):
        inspect_adapter_artifact(bad_ver)

    # 10. Truncated GGUF (<24 bytes)
    short_gguf = tmp_path / "short.gguf"
    short_gguf.write_bytes(b"GGUF\x03\x00\x00\x00")
    with pytest.raises(AdapterFormatError, match="truncated"):
        inspect_adapter_artifact(short_gguf)

    # 11. Explicit trust_remote_code=True parameter refused on register_adapter
    good_st = _write_safetensors(tmp_path / "good_trc.safetensors")
    with pytest.raises(AdapterFormatError, match="trust_remote_code"):
        reg.register_adapter(
            adapter_id="trc-refused",
            base_seat_id="overnight_dreaming",
            base_model_sha256=BASE_SHA,
            artifact_path=good_st,
            spdx_license="Apache-2.0",
            adapter_vram_mib=128,
            rank=8,
            target_modules=["q_proj"],
            eval_receipt_sha256=EVAL_SHA,
            trust_remote_code=True,
        )


def test_symlink_artifact_refused(foundry_env, monkeypatch: pytest.MonkeyPatch) -> None:
    reg, _, _, _, _, tmp_path = foundry_env
    real_art = _write_safetensors(tmp_path / "real.safetensors")
    link_art = tmp_path / "link.safetensors"
    try:
        os.symlink(real_art, link_art)
        target = link_art
    except OSError:
        # Windows without Developer Mode/admin cannot create real symlinks; verify _is_link guard directly.
        target = real_art
        monkeypatch.setattr(af, "_is_link", lambda p: p == real_art)

    with pytest.raises(AdapterRefused, match="symlink/junction"):
        reg.register_adapter(
            adapter_id="sym-refused",
            base_seat_id="overnight_dreaming",
            base_model_sha256=BASE_SHA,
            artifact_path=target,
            spdx_license="Apache-2.0",
            adapter_vram_mib=128,
            rank=8,
            target_modules=["q_proj"],
            eval_receipt_sha256=EVAL_SHA,
        )


# -- 3. License Gate & Qwen4 Unlicensed-Drafter Seat Block ------------------------------------
@pytest.mark.parametrize(
    "bad_license",
    ["AGPL-3.0", "AGPL-3.0-only", "GPL-3.0", "LGPL-2.1", "Proprietary", "UNKNOWN", "", "apache-2.0"],
)
def test_disallowed_spdx_licenses_refused(foundry_env, bad_license: str) -> None:
    reg, _, _, _, _, tmp_path = foundry_env
    st = _write_safetensors(tmp_path / "lic.safetensors")
    with pytest.raises(AdapterLicenseError):
        reg.register_adapter(
            adapter_id="bad-lic",
            base_seat_id="overnight_dreaming",
            base_model_sha256=BASE_SHA,
            artifact_path=st,
            spdx_license=bad_license,
            adapter_vram_mib=128,
            rank=8,
            target_modules=["q_proj"],
            eval_receipt_sha256=EVAL_SHA,
        )


def test_all_allowlisted_spdx_licenses_pass_check() -> None:
    for lic in sorted(ALLOWED_SPDX_LICENSES):
        res = check_seat_license_clearance("overnight_dreaming", lic)
        assert res["spdx_license"] == lic
        assert res["license_gate_status"] == "cleared"


def test_qwen4_long_context_video_unlicensed_drafter_seat_blocked(foundry_env) -> None:
    reg, _, _, _, _, tmp_path = foundry_env
    st = _write_safetensors(tmp_path / "qwen4_lora.safetensors")
    assert MODEL_SEATS["long_context_video"]["drafter_license_cleared"] is False
    with pytest.raises(AdapterLicenseError, match="license-blocked"):
        reg.register_adapter(
            adapter_id="qwen4-blocked",
            base_seat_id="long_context_video",
            base_model_sha256=BASE_SHA,
            artifact_path=st,
            spdx_license="Apache-2.0",
            adapter_vram_mib=256,
            rank=8,
            target_modules=["q_proj"],
            eval_receipt_sha256=EVAL_SHA,
        )


# -- 4. VRAM Budget, Ceiling & Headroom Enforcement (16 GB RTX 5070 Ti) -----------------------
def test_vram_ceiling_and_headroom_enforcement(foundry_env) -> None:
    reg, _, _, _, _, tmp_path = foundry_env
    st = _write_safetensors(tmp_path / "vram.safetensors")

    # 1. Breach SAFE_VRAM_CEILING_GIB (14.7 GiB): overnight_dreaming (3.5 GiB = 3584 MiB) + 12000 MiB = 15.22 GiB
    with pytest.raises(AdapterVramBudgetError, match="SAFE_VRAM_CEILING_GIB"):
        reg.register_adapter(
            adapter_id="vram-ceiling-breach",
            base_seat_id="overnight_dreaming",
            base_model_sha256=BASE_SHA,
            artifact_path=st,
            spdx_license="Apache-2.0",
            adapter_vram_mib=12000,
            rank=16,
            target_modules=["q_proj"],
            eval_receipt_sha256=EVAL_SHA,
        )

    # 2. Under 14.7 GiB ceiling but breaches MIN_FREE_VRAM_MIB (2048 MiB) on 16384 MiB GPU:
    #    3584 + 10900 = 14484 MiB (14.14 GiB <= 14.7 GiB), free = 1900 MiB < 2048 MiB
    with pytest.raises(AdapterVramBudgetError, match="MIN_FREE_VRAM_MIB"):
        reg.register_adapter(
            adapter_id="vram-headroom-breach",
            base_seat_id="overnight_dreaming",
            base_model_sha256=BASE_SHA,
            artifact_path=st,
            spdx_license="Apache-2.0",
            adapter_vram_mib=10900,
            rank=16,
            target_modules=["q_proj"],
            eval_receipt_sha256=EVAL_SHA,
        )

    # 3. evicted_on_demand seat (14.9 GiB > 14.7 GiB) cannot fit even a tiny adapter
    with pytest.raises(AdapterVramBudgetError):
        check_adapter_vram_budget("evicted_on_demand", 64)

    # 4. Non-finite / bool / non-positive adapter_vram_mib refused
    for bad_vram in (True, False, 0, -50, float("nan"), float("inf"), float("-inf")):
        with pytest.raises(AdapterVramBudgetError):
            check_adapter_vram_budget("overnight_dreaming", bad_vram)  # type: ignore[arg-type]

    # 5. Valid budget returns exact figures
    ok_budget = check_adapter_vram_budget("overnight_dreaming", 512)
    assert ok_budget["projected_vram_gib"] <= SAFE_VRAM_CEILING_GIB
    assert ok_budget["free_headroom_mib"] >= MIN_FREE_VRAM_MIB


# -- 5. M3 Actor, Guest Mode, Stop Latch & Input Hygiene --------------------------------------
def test_m3_actor_guest_mode_and_input_validation(foundry_env) -> None:
    reg, user_signer, _, _, clock, tmp_path = foundry_env
    st = _write_safetensors(tmp_path / "m3.safetensors")

    with pytest.raises(AdapterRefused, match="M3"):
        reg.register_adapter(
            adapter_id="agent-attempt",
            base_seat_id="overnight_dreaming",
            base_model_sha256=BASE_SHA,
            artifact_path=st,
            spdx_license="MIT",
            adapter_vram_mib=128,
            rank=8,
            target_modules=["q_proj"],
            eval_receipt_sha256=EVAL_SHA,
            actor="agent",
        )

    with pytest.raises(AdapterRefused, match="guest_mode"):
        reg.register_adapter(
            adapter_id="guest-attempt",
            base_seat_id="overnight_dreaming",
            base_model_sha256=BASE_SHA,
            artifact_path=st,
            spdx_license="MIT",
            adapter_vram_mib=128,
            rank=8,
            target_modules=["q_proj"],
            eval_receipt_sha256=EVAL_SHA,
            guest_mode=True,
        )

    # Bool rank / bad SHA-256 refused
    with pytest.raises(AdapterAdmissionError, match="rank"):
        reg.register_adapter(
            adapter_id="bool-rank",
            base_seat_id="overnight_dreaming",
            base_model_sha256=BASE_SHA,
            artifact_path=st,
            spdx_license="MIT",
            adapter_vram_mib=128,
            rank=True,  # type: ignore[arg-type]
            target_modules=["q_proj"],
            eval_receipt_sha256=EVAL_SHA,
        )

    with pytest.raises(AdapterAdmissionError, match="base_model_sha256"):
        reg.register_adapter(
            adapter_id="bad-sha",
            base_seat_id="overnight_dreaming",
            base_model_sha256="A" * 64,  # uppercase rejected
            artifact_path=st,
            spdx_license="MIT",
            adapter_vram_mib=128,
            rank=8,
            target_modules=["q_proj"],
            eval_receipt_sha256=EVAL_SHA,
        )

    # Register legitimately, then verify promote_to_serving refuses stop_latched / guest_mode / non-user
    rec = reg.register_adapter(
        adapter_id="guard-check",
        base_seat_id="overnight_dreaming",
        base_model_sha256=BASE_SHA,
        artifact_path=st,
        spdx_license="MIT",
        adapter_vram_mib=128,
        rank=8,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    grant = _grant_for(user_signer, rec, issued_at=clock.now)
    with pytest.raises(AdapterRefused, match="stop_latched"):
        reg.promote_to_serving(rec["adapter_id"], grant, stop_latched=True)
    with pytest.raises(AdapterRefused, match="guest_mode"):
        reg.promote_to_serving(rec["adapter_id"], grant, guest_mode=True)
    with pytest.raises(AdapterRefused, match="M3"):
        reg.promote_to_serving(rec["adapter_id"], grant, actor="worker")


# -- 6. Ed25519 Grant Verification (Forged, Store-Key, Wrong-Domain, Expired, Replay) ---------
def test_ed25519_grant_rejections(foundry_env) -> None:
    reg, user_signer, store_signer, other_signer, clock, tmp_path = foundry_env
    st = _write_safetensors(tmp_path / "grant_test.safetensors")
    rec = reg.register_adapter(
        adapter_id="grant-target",
        base_seat_id="overnight_dreaming",
        base_model_sha256=BASE_SHA,
        artifact_path=st,
        spdx_license="Apache-2.0",
        adapter_vram_mib=128,
        rank=8,
        target_modules=["q_proj", "v_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    base_payload = build_promotion_grant_payload(
        adapter_id=rec["adapter_id"],
        adapter_sha256=rec["adapter_sha256"],
        base_seat_id=rec["base_seat_id"],
        base_model_id=rec["base_model_id"],
        base_model_sha256=BASE_SHA,
        eval_receipt_sha256=EVAL_SHA,
        issued_at=clock.now,
        expires_at=clock.now + 3600.0,
    )

    # 1. Forged signature (random hex)
    forged = {**base_payload, "sig_hex": "0" * 128}
    with pytest.raises(AdapterGrantError):
        reg.promote_to_serving(rec["adapter_id"], forged)

    # 2. Signed by another unrelated key
    other_grant = _grant_for(other_signer, rec, issued_at=clock.now)
    with pytest.raises(AdapterGrantError):
        reg.promote_to_serving(rec["adapter_id"], other_grant)

    # 3. Signed by store_signer (must reject store key!)
    store_grant = _grant_for(store_signer, rec, issued_at=clock.now)
    with pytest.raises(AdapterGrantError):
        reg.promote_to_serving(rec["adapter_id"], store_grant)

    # 4. Wrong domain (DOMAIN_STORE_WRITE, DOMAIN_USER_GRANT, DOMAIN_REFORGE_GRANT)
    for wrong_domain in (DOMAIN_STORE_WRITE, DOMAIN_USER_GRANT, DOMAIN_REFORGE_GRANT):
        wrong_dom_grant = {**base_payload, "sig_hex": user_signer.sign(wrong_domain, base_payload)}
        with pytest.raises(AdapterGrantError):
            reg.promote_to_serving(rec["adapter_id"], wrong_dom_grant)

    # 5. Non-canonical uppercase sig_hex rejected
    valid_grant = _grant_for(user_signer, rec, issued_at=clock.now)
    upper_grant = {**valid_grant, "sig_hex": valid_grant["sig_hex"].upper()}
    with pytest.raises(AdapterGrantError, match="canonical 128-char lowercase"):
        reg.promote_to_serving(rec["adapter_id"], upper_grant)

    # 6. Expired grant rejected via injected clock (and now_ts kwarg removed!)
    expired_grant = _grant_for(
        user_signer,
        rec,
        issued_at=clock.now - 100.0,
        expires_at=clock.now - 1.0,
    )
    with pytest.raises(AdapterGrantError, match="expired"):
        reg.promote_to_serving(rec["adapter_id"], expired_grant)

    clock.now += 7200.0
    try:
        with pytest.raises(AdapterGrantError, match="expired"):
            reg.promote_to_serving(rec["adapter_id"], valid_grant)
    finally:
        clock.now -= 7200.0

    # Caller cannot pass now_ts override to bypass clock expiration
    with pytest.raises(TypeError):
        reg.promote_to_serving(rec["adapter_id"], expired_grant, now_ts=clock.now - 50.0)  # type: ignore[call-arg]

    # 7. Excessive TTL (> 86400s) rejected
    long_ttl_grant = _grant_for(
        user_signer,
        rec,
        issued_at=clock.now,
        expires_at=clock.now + MAX_GRANT_TTL_S + 1.0,
    )
    with pytest.raises(AdapterGrantError, match="TTL"):
        reg.promote_to_serving(rec["adapter_id"], long_ttl_grant)

    # 8. Bool / NaN timestamps rejected
    bool_ts_grant = {**valid_grant, "expires_at": True}
    with pytest.raises(AdapterGrantError):
        reg.promote_to_serving(rec["adapter_id"], bool_ts_grant)

    # 9. Mismatched adapter_sha256, base_seat_id, base_model_id, eval_receipt_sha256 rejected
    wrong_sha_grant = _grant_for(user_signer, rec, issued_at=clock.now, adapter_sha256="f" * 64)
    with pytest.raises(AdapterGrantError, match="adapter_sha256 mismatch"):
        reg.promote_to_serving(rec["adapter_id"], wrong_sha_grant)

    wrong_seat_grant = _grant_for(user_signer, rec, issued_at=clock.now, base_seat_id="daily_coexistence")
    with pytest.raises(AdapterGrantError, match="base_seat_id mismatch"):
        reg.promote_to_serving(rec["adapter_id"], wrong_seat_grant)

    wrong_model_grant = _grant_for(user_signer, rec, issued_at=clock.now, base_model_id="OtherModel-7B")
    with pytest.raises(AdapterGrantError, match="base_model_id mismatch"):
        reg.promote_to_serving(rec["adapter_id"], wrong_model_grant)

    wrong_eval_grant = _grant_for(user_signer, rec, issued_at=clock.now, eval_receipt_sha256="c" * 64)
    with pytest.raises(AdapterGrantError, match="eval_receipt_sha256 mismatch"):
        reg.promote_to_serving(rec["adapter_id"], wrong_eval_grant)

    # 10. AdapterGrantError is also a StoreWriteRejected
    assert issubclass(AdapterGrantError, StoreWriteRejected)

    # 11. Valid promotion succeeds, then replaying the same grant after demotion is refused
    promoted = reg.promote_to_serving(rec["adapter_id"], valid_grant)
    assert promoted["state"] == "SERVING"
    reg.demote_on_regression(rec["adapter_id"], reason="latency regression", regression_metric=1.85)
    with pytest.raises(AdapterGrantError, match="replay"):
        reg.promote_to_serving(rec["adapter_id"], valid_grant)


# -- 7. Pre-Promotion On-Disk Tamper Detection ------------------------------------------------
def test_on_disk_post_registration_tamper_refused(foundry_env) -> None:
    reg, user_signer, _, _, clock, tmp_path = foundry_env
    st = _write_safetensors(tmp_path / "tamper.safetensors", payload=b"\x01" * 32)
    rec = reg.register_adapter(
        adapter_id="tamper-target",
        base_seat_id="overnight_dreaming",
        base_model_sha256=BASE_SHA,
        artifact_path=st,
        spdx_license="Apache-2.0",
        adapter_vram_mib=128,
        rank=8,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    grant = _grant_for(user_signer, rec, issued_at=clock.now)

    # Mutate payload bytes on disk after registration (still valid safetensors, different SHA-256)
    _write_safetensors(st, payload=b"\x02" * 32)
    with pytest.raises(AdapterTamperError, match="tampered"):
        reg.promote_to_serving(rec["adapter_id"], grant)

    # State must remain REGISTERED (not SERVING)
    assert reg.get_adapter("tamper-target")["state"] == "REGISTERED"


# -- 8. Full Lifecycle: Promote -> Supersede -> Regression Rollback -> Permanent Revocation ---
def test_promote_regression_rollback_to_incumbent_and_base_fallback(foundry_env) -> None:
    reg, user_signer, _, _, clock, tmp_path = foundry_env
    art_v1 = _write_safetensors(tmp_path / "v1.safetensors", payload=b"\xaa" * 32)
    art_v2 = _write_gguf(tmp_path / "v2.gguf", trailing=b"v2-weights")
    art_v3 = _write_safetensors(tmp_path / "v3.safetensors", payload=b"\xcc" * 32)

    r1 = reg.register_adapter(
        adapter_id="dream-v1",
        base_seat_id="overnight_dreaming",
        base_model_sha256=BASE_SHA,
        artifact_path=art_v1,
        spdx_license="Apache-2.0",
        adapter_vram_mib=256,
        rank=16,
        target_modules=["q_proj", "v_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    r2 = reg.register_adapter(
        adapter_id="dream-v2",
        base_seat_id="overnight_dreaming",
        base_model_sha256=BASE_SHA,
        artifact_path=art_v2,
        spdx_license="MIT",
        adapter_vram_mib=256,
        rank=16,
        target_modules=["q_proj", "v_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    r3 = reg.register_adapter(
        adapter_id="dream-v3",
        base_seat_id="overnight_dreaming",
        base_model_sha256=BASE_SHA,
        artifact_path=art_v3,
        spdx_license="BSD-3-Clause",
        adapter_vram_mib=256,
        rank=16,
        target_modules=["q_proj", "v_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )

    # Promote v1 -> SERVING (previous_adapter_id is None)
    g1 = _grant_for(user_signer, r1, issued_at=clock.now)
    p1 = reg.promote_to_serving("dream-v1", g1)
    assert p1["state"] == "SERVING"
    assert p1["previous_adapter_id"] is None
    assert reg.list_adapters()["active_serving"]["overnight_dreaming"]["adapter_id"] == "dream-v1"

    # Promote v2 -> SERVING (records previous_adapter_id="dream-v1", supersedes v1)
    clock.now += 10.0
    g2 = _grant_for(user_signer, r2, issued_at=clock.now)
    p2 = reg.promote_to_serving("dream-v2", g2)
    assert p2["state"] == "SERVING"
    assert p2["previous_adapter_id"] == "dream-v1"
    assert reg.get_adapter("dream-v1")["state"] == "REGISTERED"
    assert reg.list_adapters()["active_serving"]["overnight_dreaming"]["adapter_id"] == "dream-v2"

    # Automatic B5 regression demotion on v2 -> restores untampered v1 to SERVING
    clock.now += 10.0
    d2 = reg.demote_on_regression(
        "dream-v2",
        reason="eval accuracy dropped below floor",
        regression_metric={"delta_acc": -0.09},
    )
    assert d2["ok"] is True
    assert d2["state"] == "DEMOTED"
    assert d2["restored_to"] == "dream-v1"
    assert d2["fallback_mode"] == "previous_adapter"
    assert reg.get_adapter("dream-v1")["state"] == "SERVING"
    assert reg.list_adapters()["active_serving"]["overnight_dreaming"]["adapter_id"] == "dream-v1"

    # Promote v3 (incumbent is v1), then tamper v1 on disk -> regression on v3 must fall back to base_model_only!
    clock.now += 10.0
    g3 = _grant_for(user_signer, r3, issued_at=clock.now)
    p3 = reg.promote_to_serving("dream-v3", g3)
    assert p3["previous_adapter_id"] == "dream-v1"

    _write_safetensors(art_v1, payload=b"\xff" * 32)  # tamper v1 on disk
    clock.now += 10.0
    d3 = reg.demote_on_regression("dream-v3", reason="hallucination spike", regression_metric=0.42)
    assert d3["state"] == "DEMOTED"
    assert d3["restored_to"] == BASE_MODEL_ONLY
    assert d3["fallback_mode"] == BASE_MODEL_ONLY
    assert d3["restore_skip_reason"] is not None
    assert reg.list_adapters()["active_serving"] == {}


def test_permanent_revocation_removes_from_serving_and_blocks_repromotion(foundry_env) -> None:
    reg, user_signer, _, _, clock, tmp_path = foundry_env
    art = _write_safetensors(tmp_path / "rev.safetensors", payload=b"\x55" * 32)
    rec = reg.register_adapter(
        adapter_id="rev-adapter",
        base_seat_id="daily_coexistence",
        base_model_sha256=BASE_SHA,
        artifact_path=art,
        spdx_license="ISC",
        adapter_vram_mib=128,
        rank=4,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    g1 = _grant_for(user_signer, rec, issued_at=clock.now)
    reg.promote_to_serving("rev-adapter", g1)
    assert "daily_coexistence" in reg.list_adapters()["active_serving"]

    # Non-user / guest revocation refused
    with pytest.raises(AdapterRefused, match="M3"):
        reg.revoke_adapter("rev-adapter", reason="compromised", actor="agent")
    with pytest.raises(AdapterRefused, match="guest_mode"):
        reg.revoke_adapter("rev-adapter", reason="compromised", guest_mode=True)

    # User revokes serving adapter -> removed from serving, permanently REVOKED
    rev = reg.revoke_adapter("rev-adapter", reason="supply-chain advisory")
    assert rev["ok"] is True
    assert rev["state"] == "REVOKED"
    assert rev["was_serving"] is True
    assert rev["hardware_live_trained"] is False
    assert reg.list_adapters()["active_serving"] == {}

    # Fresh valid Ed25519 grant CANNOT re-promote a REVOKED adapter
    clock.now += 5.0
    g2 = _grant_for(user_signer, rec, issued_at=clock.now)
    with pytest.raises(AdapterRefused, match="REVOKED"):
        reg.promote_to_serving("rev-adapter", g2)

    # Audit events recorded full lifecycle
    events = [e["event"] for e in reg.adapter_events("rev-adapter")]
    assert events == ["register", "promote", "revoke"]


def test_revoked_incumbent_skipped_on_regression_and_persistence_across_restart(foundry_env) -> None:
    reg, user_signer, store_signer, _, clock, tmp_path = foundry_env
    art1 = _write_safetensors(tmp_path / "p1.safetensors", payload=b"\x10" * 32)
    art2 = _write_gguf(tmp_path / "p2.gguf", trailing=b"p2-data")
    art_other = _write_safetensors(tmp_path / "other_seat.safetensors", payload=b"\x20" * 32)

    r1 = reg.register_adapter(
        adapter_id="seat1-a",
        base_seat_id="overnight_dreaming",
        base_model_sha256=BASE_SHA,
        artifact_path=art1,
        spdx_license="Apache-2.0",
        adapter_vram_mib=128,
        rank=8,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    r2 = reg.register_adapter(
        adapter_id="seat1-b",
        base_seat_id="overnight_dreaming",
        base_model_sha256=BASE_SHA,
        artifact_path=art2,
        spdx_license="CC-BY-4.0",
        adapter_vram_mib=128,
        rank=8,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    r_other = reg.register_adapter(
        adapter_id="seat2-a",
        base_seat_id="daily_coexistence",
        base_model_sha256=BASE_SHA,
        artifact_path=art_other,
        spdx_license="BSD-2-Clause",
        adapter_vram_mib=128,
        rank=8,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )

    # Duplicate adapter_id refused
    with pytest.raises(AdapterAdmissionError, match="already registered"):
        reg.register_adapter(
            adapter_id="seat1-a",
            base_seat_id="overnight_dreaming",
            base_model_sha256=BASE_SHA,
            artifact_path=art1,
            spdx_license="Apache-2.0",
            adapter_vram_mib=128,
            rank=8,
            target_modules=["q_proj"],
            eval_receipt_sha256=EVAL_SHA,
        )

    g1 = _grant_for(user_signer, r1, issued_at=clock.now)
    g2 = _grant_for(user_signer, r2, issued_at=clock.now)
    g_other = _grant_for(user_signer, r_other, issued_at=clock.now)
    reg.promote_to_serving("seat1-a", g1)
    reg.promote_to_serving("seat1-b", g2)
    reg.promote_to_serving("seat2-a", g_other)

    # Revoke superseded incumbent seat1-a; then regress seat1-b -> must fall back to base_model_only
    reg.revoke_adapter("seat1-a", reason="incumbent revoked")
    d = reg.demote_on_regression("seat1-b", reason="regression after incumbent revoke")
    assert d["restored_to"] == BASE_MODEL_ONLY
    assert d["restore_skip_reason"] == "previous_adapter_state:REVOKED"

    # Reopen registry from SQLite file: serving state and grant replay protection persist
    reopened = AdapterFoundryRegistry(
        reg.path,
        user_verifier=user_signer.verifier,
        store_verifier=store_signer.verifier,
        clock=clock,
    )
    listed = reopened.list_adapters()
    assert set(listed["active_serving"].keys()) == {"daily_coexistence"}
    assert listed["active_serving"]["daily_coexistence"]["adapter_id"] == "seat2-a"
    with pytest.raises(AdapterGrantError, match="replay"):
        reopened.promote_to_serving("seat1-b", g2)

    # Demoting a non-SERVING adapter is refused
    with pytest.raises(AdapterRefused, match="must be SERVING"):
        reopened.demote_on_regression("seat1-b", reason="already demoted")


def test_deleted_artifact_detected_as_tamper_at_promotion(foundry_env) -> None:
    reg, user_signer, _, _, clock, tmp_path = foundry_env
    art = _write_gguf(tmp_path / "vanish.gguf")
    rec = reg.register_adapter(
        adapter_id="vanish-adapter",
        base_seat_id="overnight_dreaming",
        base_model_sha256=BASE_SHA,
        artifact_path=art,
        spdx_license="MIT",
        adapter_vram_mib=128,
        rank=8,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    grant = _grant_for(user_signer, rec, issued_at=clock.now)
    art.unlink()
    with pytest.raises(AdapterTamperError, match="not found"):
        reg.promote_to_serving("vanish-adapter", grant)


# -- 9. Remediation Regression Tests (Items 1-7) ----------------------------------------------
def test_cumulative_multi_seat_vram_budget_refuses_overflow(foundry_env) -> None:
    """Item 1: heavy_reasoning (13.0 GiB) + daily_coexistence (3.2 GiB) > 16,384 MiB refused."""
    reg, user_signer, _, _, clock, tmp_path = foundry_env
    assert VramBudgetExceededError is AdapterVramBudgetError
    assert RTX_5070_TI_VRAM_MIB == 16_384.0

    heavy_art = _write_safetensors(tmp_path / "heavy.safetensors", payload=b"\x01" * 32)
    heavy_art_v2 = _write_safetensors(tmp_path / "heavy_v2.safetensors", payload=b"\x02" * 32)
    daily_art = _write_safetensors(tmp_path / "daily.safetensors", payload=b"\x03" * 32)
    embed_art = _write_safetensors(tmp_path / "embed.safetensors", payload=b"\x04" * 32)

    # All register cleanly under single-seat VRAM check:
    # heavy_reasoning: 13312 + 512 = 13824 MiB (free 2560 >= 2048)
    r_heavy = reg.register_adapter(
        adapter_id="heavy-v1",
        base_seat_id="heavy_reasoning",
        base_model_sha256=BASE_SHA,
        artifact_path=heavy_art,
        spdx_license="Apache-2.0",
        adapter_vram_mib=512,
        rank=16,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    r_heavy_v2 = reg.register_adapter(
        adapter_id="heavy-v2",
        base_seat_id="heavy_reasoning",
        base_model_sha256=BASE_SHA,
        artifact_path=heavy_art_v2,
        spdx_license="Apache-2.0",
        adapter_vram_mib=512,
        rank=16,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    # daily_coexistence: 3276.8 + 512 = 3788.8 MiB
    r_daily = reg.register_adapter(
        adapter_id="daily-v1",
        base_seat_id="daily_coexistence",
        base_model_sha256=BASE_SHA,
        artifact_path=daily_art,
        spdx_license="MIT",
        adapter_vram_mib=512,
        rank=8,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    # local_embeddings: 614.4 + 256 = 870.4 MiB -> combined with heavy (13824) = 14694.4 MiB -> free 1689.6 < 2048!
    r_embed = reg.register_adapter(
        adapter_id="embed-v1",
        base_seat_id="local_embeddings",
        base_model_sha256=BASE_SHA,
        artifact_path=embed_art,
        spdx_license="MIT",
        adapter_vram_mib=256,
        rank=4,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )

    # Promote heavy-v1 -> succeeds (13,824 MiB)
    p_heavy = reg.promote_to_serving("heavy-v1", _grant_for(user_signer, r_heavy, issued_at=clock.now))
    assert p_heavy["state"] == "SERVING"
    assert p_heavy["vram_budget"]["cumulative_vram_mib"] == 13_824.0

    # Attempt to promote daily-v1 simultaneously: 13312 + 3276.8 + 512 + 512 = 17,612.8 MiB > 16,384 MiB -> REFUSED!
    g_daily = _grant_for(user_signer, r_daily, issued_at=clock.now)
    with pytest.raises(VramBudgetExceededError, match="cumulative GPU VRAM budget exceeded"):
        reg.promote_to_serving("daily-v1", g_daily)
    assert reg.get_adapter("daily-v1")["state"] == "REGISTERED"

    # Attempt to promote embed-v1 simultaneously: 13312 + 614.4 + 512 + 256 = 14,694.4 MiB -> free 1689.6 < 2048 -> REFUSED!
    with pytest.raises(VramBudgetExceededError, match="MIN_FREE_VRAM_MIB"):
        reg.promote_to_serving("embed-v1", _grant_for(user_signer, r_embed, issued_at=clock.now))

    # Superseding heavy-v1 with heavy-v2 on the SAME seat succeeds (replaces incumbent, stays 13,824 MiB)
    clock.now += 5.0
    p_heavy_v2 = reg.promote_to_serving("heavy-v2", _grant_for(user_signer, r_heavy_v2, issued_at=clock.now))
    assert p_heavy_v2["state"] == "SERVING"
    assert p_heavy_v2["previous_adapter_id"] == "heavy-v1"

    # Once heavy-v2 is demoted/revoked, daily-v1 CAN now promote cleanly using its unconsumed grant!
    reg.revoke_adapter("heavy-v2", reason="freeing GPU seat")
    p_daily = reg.promote_to_serving("daily-v1", g_daily)
    assert p_daily["state"] == "SERVING"


def test_strict_gguf_binary_parser_rejects_malformed_and_admits_valid(tmp_path: Path) -> None:
    """Item 2: full bounded GGUF v2/v3 parser rejects 24-byte fake headers, bad KV/tensors/offsets."""
    # 1. 24-byte file claiming 999,999 tensors (exceeds 100,000 cap) -> REFUSED
    fake_999k = tmp_path / "fake_999k.gguf"
    fake_999k.write_bytes(GGUF_MAGIC + struct.pack("<IQQ", 3, 999_999, 0))
    with pytest.raises(AdapterFormatError, match="exceeds bound"):
        inspect_adapter_artifact(fake_999k)

    # 2. 24-byte file claiming 5 tensors (within cap, but truncated before tensor table) -> REFUSED
    fake_trunc = tmp_path / "fake_trunc.gguf"
    fake_trunc.write_bytes(GGUF_MAGIC + struct.pack("<IQQ", 3, 5, 0))
    with pytest.raises(AdapterFormatError, match="truncated"):
        inspect_adapter_artifact(fake_trunc)

    # 3. tensor_count == 0 -> REFUSED
    zero_tensors = tmp_path / "zero_tensors.gguf"
    zero_tensors.write_bytes(GGUF_MAGIC + struct.pack("<IQQ", 3, 0, 0) + b"\x00" * 64)
    with pytest.raises(AdapterFormatError, match="tensor_count must be >= 1"):
        inspect_adapter_artifact(zero_tensors)

    # 4. kv_count > 100,000 -> REFUSED
    huge_kv = tmp_path / "huge_kv.gguf"
    huge_kv.write_bytes(GGUF_MAGIC + struct.pack("<IQQ", 3, 1, 100_001) + b"\x00" * 64)
    with pytest.raises(AdapterFormatError, match="metadata_kv_count"):
        inspect_adapter_artifact(huge_kv)

    # 5. Forbidden KV keys (trust_remote_code, auto_map) -> REFUSED
    trc_gguf = _write_gguf(
        tmp_path / "trc.gguf",
        kv_entries=[("trust_remote_code", 7, b"\x01")],
    )
    with pytest.raises(AdapterFormatError, match="forbidden GGUF metadata key"):
        inspect_adapter_artifact(trc_gguf)

    am_gguf = _write_gguf(
        tmp_path / "auto_map.gguf",
        kv_entries=[("tokenizer.auto_map", 8, _gguf_str("evil.Model"))],
    )
    with pytest.raises(AdapterFormatError, match="forbidden GGUF metadata key"):
        inspect_adapter_artifact(am_gguf)

    # 6. Invalid gguf_value_type (outside 0..12) -> REFUSED
    bad_vtype = _write_gguf(
        tmp_path / "bad_vtype.gguf",
        kv_entries=[("general.bad", 99, b"\x00\x00\x00\x00")],
    )
    with pytest.raises(AdapterFormatError, match="invalid value type"):
        inspect_adapter_artifact(bad_vtype)

    # 7. Invalid general.alignment (non-power-of-2 or > 4096) -> REFUSED
    for bad_align in (0, 3, 8192):
        bad_al = _write_gguf(
            tmp_path / f"bad_align_{bad_align}.gguf",
            kv_entries=[("general.alignment", 4, struct.pack("<I", bad_align))],
        )
        with pytest.raises(AdapterFormatError, match="general.alignment"):
            inspect_adapter_artifact(bad_al)

    # 8. Duplicate tensor names -> REFUSED
    dup_tensor = _write_gguf(
        tmp_path / "dup_tensor.gguf",
        tensors=[
            ("lora_A.weight", (4, 4), 1, 0),
            ("lora_A.weight", (4, 4), 1, 32),
        ],
    )
    with pytest.raises(AdapterFormatError, match="duplicate GGUF tensor name"):
        inspect_adapter_artifact(dup_tensor)

    # 9. Invalid n_dims (0 or 9) -> REFUSED
    bad_dims = _write_gguf(
        tmp_path / "bad_dims.gguf",
        tensors=[("t0", (1, 1, 1, 1, 1, 1, 1, 1, 1), 1, 0)],
    )
    with pytest.raises(AdapterFormatError, match="n_dims"):
        inspect_adapter_artifact(bad_dims)

    # 10. Tensor offset out of bounds (>= file_size - data_start) -> REFUSED
    oob_gguf = tmp_path / "oob.gguf"
    buf = bytearray(GGUF_MAGIC + struct.pack("<IQQ", 3, 1, 0))
    buf += _gguf_str("lora_A.weight") + struct.pack("<IQQIQ", 2, 4, 4, 1, 4096)
    pad = (32 - (len(buf) % 32)) % 32
    buf += b"\x00" * pad + b"\x00" * 64  # data region is 64 bytes, offset 4096 is out of bounds!
    oob_gguf.write_bytes(bytes(buf))
    with pytest.raises(AdapterFormatError, match="out of bounds"):
        inspect_adapter_artifact(oob_gguf)

    # 11. Valid GGUF v2 with array KV metadata and custom power-of-2 alignment=64 -> ADMITTED
    arr_val = struct.pack("<IQ", 8, 2) + _gguf_str("q_proj") + _gguf_str("v_proj")
    valid_v2 = _write_gguf(
        tmp_path / "valid_v2.gguf",
        version=2,
        alignment=64,
        kv_entries=[
            ("general.architecture", 8, _gguf_str("qwen2")),
            ("general.alignment", 4, struct.pack("<I", 64)),
            ("adapter.target_modules", 9, arr_val),
        ],
        tensors=[
            ("lora_A.weight", (4, 4), 1, 0),
            ("lora_B.weight", (4, 4), 1, 64),
        ],
    )
    info = inspect_adapter_artifact(valid_v2)
    assert info["artifact_format"] == "gguf"
    assert info["header_info"]["gguf_version"] == 2
    assert info["header_info"]["alignment"] == 64
    assert info["header_info"]["tensor_count"] == 2


def test_safetensors_strict_validation_duplicates_overlaps_automap_and_size(tmp_path: Path) -> None:
    """Item 3: reject duplicate JSON keys, auto_map, overlapping offsets, and shape*dtype mismatch."""
    # 1. Duplicate JSON keys in header (raw hand-crafted JSON)
    dup_hdr = (
        b'{"w":{"dtype":"F16","shape":[2,2],"data_offsets":[0,8]},'
        b'"w":{"dtype":"F16","shape":[2,2],"data_offsets":[8,16]}}'
    )
    dup_st = tmp_path / "dup_keys.safetensors"
    dup_st.write_bytes(struct.pack("<Q", len(dup_hdr)) + dup_hdr + b"\x00" * 16)
    with pytest.raises(AdapterFormatError, match="duplicate JSON key"):
        inspect_adapter_artifact(dup_st)

    # 2. auto_map in __metadata__ -> REFUSED
    am_st = _write_safetensors(
        tmp_path / "auto_map.safetensors",
        metadata={"auto_map": "modeling_custom.CustomModel"},
    )
    with pytest.raises(AdapterFormatError, match="auto_map"):
        inspect_adapter_artifact(am_st)

    # 3. Overlapping tensor intervals -> REFUSED
    overlap_st = _write_safetensors(
        tmp_path / "overlap.safetensors",
        tensors={
            "t1": {"dtype": "F16", "shape": [4], "data_offsets": [0, 8]},
            "t2": {"dtype": "F16", "shape": [4], "data_offsets": [4, 12]},
        },
        payload=b"\x00" * 16,
    )
    with pytest.raises(AdapterFormatError, match="overlapping"):
        inspect_adapter_artifact(overlap_st)

    # 4. Byte length != prod(shape) * dtype_byte_size -> REFUSED
    mismatch_st = _write_safetensors(
        tmp_path / "mismatch.safetensors",
        tensors={
            "t1": {"dtype": "F32", "shape": [2, 2], "data_offsets": [0, 8]},  # needs 16 bytes, not 8!
        },
        payload=b"\x00" * 16,
    )
    with pytest.raises(AdapterFormatError, match="does not match"):
        inspect_adapter_artifact(mismatch_st)

    # 5. Valid multi-dtype non-overlapping safetensors -> ADMITTED
    multi_st = _write_safetensors(
        tmp_path / "multi_valid.safetensors",
        tensors={
            "a_f64": {"dtype": "F64", "shape": [1], "data_offsets": [0, 8]},
            "b_f32": {"dtype": "F32", "shape": [2], "data_offsets": [8, 16]},
            "c_bf16": {"dtype": "BF16", "shape": [2], "data_offsets": [16, 20]},
            "d_bool": {"dtype": "BOOL", "shape": [4], "data_offsets": [20, 24]},
        },
        payload=b"\x00" * 24,
    )
    info = inspect_adapter_artifact(multi_st)
    assert info["header_info"]["tensor_count"] == 4


def test_seat_swap_db_tamper_and_mid_txn_consistency_caught(foundry_env, monkeypatch: pytest.MonkeyPatch) -> None:
    """Item 5: seat-swap DB tamper caught by grant; concurrent mid-txn DB & disk tamper caught inside BEGIN IMMEDIATE."""
    reg, user_signer, _, _, clock, tmp_path = foundry_env
    art = _write_safetensors(tmp_path / "seat_swap.safetensors", payload=b"\x33" * 32)
    rec = reg.register_adapter(
        adapter_id="seat-swap-target",
        base_seat_id="overnight_dreaming",
        base_model_sha256=BASE_SHA,
        artifact_path=art,
        spdx_license="Apache-2.0",
        adapter_vram_mib=128,
        rank=8,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    grant = _grant_for(user_signer, rec, issued_at=clock.now)

    # Tamper DB row: swap seat & model to daily_coexistence after grant was signed for overnight_dreaming
    conn = sqlite3.connect(str(reg.path))
    try:
        conn.execute(
            "UPDATE adapters SET base_seat_id='daily_coexistence', base_model_id=? WHERE adapter_id=?",
            (MODEL_SEATS["daily_coexistence"]["model"], "seat-swap-target"),
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(AdapterGrantError, match="base_seat_id mismatch"):
        reg.promote_to_serving("seat-swap-target", grant)

    # Restore row so pre-tx checks pass, then simulate mid-transaction disk tamper right before BEGIN IMMEDIATE!
    conn = sqlite3.connect(str(reg.path))
    try:
        conn.execute(
            "UPDATE adapters SET base_seat_id='overnight_dreaming', base_model_id=? WHERE adapter_id=?",
            (MODEL_SEATS["overnight_dreaming"]["model"], "seat-swap-target"),
        )
        conn.commit()
    finally:
        conn.close()

    orig_verify = AdapterFoundryRegistry._verify_artifact_untampered
    calls = {"n": 0}

    def _tamper_between_checks(row: dict[str, Any]) -> dict[str, Any]:
        calls["n"] += 1
        res = orig_verify(row)
        if calls["n"] == 1:
            # Swap file bytes right after pre-tx verification, BEFORE BEGIN IMMEDIATE re-verification!
            _write_safetensors(art, payload=b"\x99" * 32)
        return res

    monkeypatch.setattr(AdapterFoundryRegistry, "_verify_artifact_untampered", staticmethod(_tamper_between_checks))
    with pytest.raises(AdapterTamperError, match="tampered"):
        reg.promote_to_serving("seat-swap-target", grant)
    assert calls["n"] == 2  # Verified both pre-tx and inside BEGIN IMMEDIATE!
    assert reg.get_adapter("seat-swap-target")["state"] == "REGISTERED"

    # Also test concurrent DB row mutation between pre-tx read and BEGIN IMMEDIATE commit!
    _write_safetensors(art, payload=b"\x33" * 32)  # restore original untampered bytes
    monkeypatch.setattr(AdapterFoundryRegistry, "_verify_artifact_untampered", staticmethod(orig_verify))
    orig_fetch = reg._fetch_adapter
    fetch_calls = {"n": 0}

    def _mutate_db_before_txn(conn: sqlite3.Connection, aid: str) -> dict[str, Any] | None:
        fetch_calls["n"] += 1
        if fetch_calls["n"] == 2:
            # Mutate eval_receipt_sha256 inside DB right as BEGIN IMMEDIATE reads cur_row
            conn.execute(
                "UPDATE adapters SET eval_receipt_sha256=? WHERE adapter_id=?",
                ("e" * 64, aid),
            )
        return orig_fetch(conn, aid)

    monkeypatch.setattr(reg, "_fetch_adapter", _mutate_db_before_txn)
    with pytest.raises(AdapterTamperError, match="bound field 'eval_receipt_sha256' changed"):
        reg.promote_to_serving("seat-swap-target", grant)
    assert reg.get_adapter("seat-swap-target")["state"] == "REGISTERED"


def test_durable_revocation_resists_sqlite_state_tamper_and_reregistration(foundry_env) -> None:
    """Item 6: flipping REVOKED->REGISTERED in SQLite (even wiping revoked_registry) STILL fails closed."""
    reg, user_signer, _, _, clock, tmp_path = foundry_env
    art = _write_safetensors(tmp_path / "durable_rev.safetensors", payload=b"\x77" * 32)
    rec = reg.register_adapter(
        adapter_id="durable-rev-1",
        base_seat_id="overnight_dreaming",
        base_model_sha256=BASE_SHA,
        artifact_path=art,
        spdx_license="Apache-2.0",
        adapter_vram_mib=128,
        rank=8,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    reg.revoke_adapter("durable-rev-1", reason="compromised weights")

    # 1. Re-registering same artifact bytes under a brand-new adapter_id is REFUSED
    with pytest.raises(AdapterRefused, match="durably REVOKED"):
        reg.register_adapter(
            adapter_id="durable-rev-alias",
            base_seat_id="overnight_dreaming",
            base_model_sha256=BASE_SHA,
            artifact_path=art,
            spdx_license="Apache-2.0",
            adapter_vram_mib=128,
            rank=8,
            target_modules=["q_proj"],
            eval_receipt_sha256=EVAL_SHA,
        )

    # 2. Manually tamper SQLite adapters.state from REVOKED back to REGISTERED -> promote STILL refused via revoked_registry!
    conn = sqlite3.connect(str(reg.path))
    try:
        conn.execute(
            "UPDATE adapters SET state='REGISTERED', revoked_utc=NULL WHERE adapter_id='durable-rev-1'"
        )
        conn.commit()
    finally:
        conn.close()

    g = _grant_for(user_signer, rec, issued_at=clock.now)
    with pytest.raises(AdapterRefused, match="revoked_registry"):
        reg.promote_to_serving("durable-rev-1", g)

    # 3. Even if attacker ALSO deletes from revoked_registry, adapter_events audit log STILL fails closed!
    conn = sqlite3.connect(str(reg.path))
    try:
        conn.execute("DELETE FROM revoked_registry")
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(AdapterRefused, match="durably REVOKED"):
        reg.promote_to_serving("durable-rev-1", g)


@pytest.mark.parametrize(
    "bad_path",
    [
        "adapter\x00.safetensors",
        "adapter\n.safetensors",
        r"\\server\share\lora.safetensors",
        "//server/share/lora.safetensors",
        r"\\?\C:\models\lora.safetensors",
        r"\\.\C:\models\lora.safetensors",
        r"\??\C:\models\lora.safetensors",
        r"\\?\GLOBALROOT\Device\HarddiskVolume1\lora.safetensors",
        r"C:\models\lora.safetensors:hidden",
        "a:b.safetensors",
        "../escape.safetensors",
        r"C:\models\..\escape.safetensors",
        "models/sub/../escape.gguf",
    ],
)
def test_strict_artifact_path_guard_refuses_unsafe_paths(bad_path: str) -> None:
    """Item 7: NUL/control chars, UNC, device/extended prefixes, GLOBALROOT, ADS colons, and '..' refused."""
    with pytest.raises(AdapterFormatError):
        inspect_adapter_artifact(bad_path)


# -- 10. Round-3 Micro-Remediation Regression Tests (I2, N2, N3, N5) -------------------------
def test_vram_lower_bound_and_rounding_guard(foundry_env) -> None:
    """I2 & N5: adapter_vram_mib >= max(0.01, artifact_size_mib) and rounding > 0 (never IntegrityError)."""
    reg, _, _, _, _, tmp_path = foundry_env
    tiny_st = _write_safetensors(tmp_path / "tiny.safetensors", payload=b"\x00" * 32)
    big_st = _write_safetensors(
        tmp_path / "four_mib.safetensors",
        payload=b"\x00" * (4 * 1024 * 1024),
    )

    # 1. Declaring 0.004 (which rounds to 0.00 at 2 decimals) must raise AdapterVramBudgetError, NOT sqlite3.IntegrityError.
    for sub_floor in (0.004, 0.0049, 0.009):
        with pytest.raises(AdapterVramBudgetError):
            check_adapter_vram_budget("overnight_dreaming", sub_floor)
        with pytest.raises(AdapterVramBudgetError):
            reg.register_adapter(
                adapter_id=f"sub-floor-{str(sub_floor).replace('.', '_')}",
                base_seat_id="overnight_dreaming",
                base_model_sha256=BASE_SHA,
                artifact_path=tiny_st,
                spdx_license="Apache-2.0",
                adapter_vram_mib=sub_floor,
                rank=8,
                target_modules=["q_proj"],
                eval_receipt_sha256=EVAL_SHA,
            )

    # 2. Declaring adapter_vram_mib=0.01 (or 3.99) for a 4 MiB artifact must raise AdapterVramBudgetError.
    for under_declared in (0.01, 3.99):
        with pytest.raises(AdapterVramBudgetError, match="below minimum required"):
            reg.register_adapter(
                adapter_id=f"under-decl-{str(under_declared).replace('.', '_')}",
                base_seat_id="overnight_dreaming",
                base_model_sha256=BASE_SHA,
                artifact_path=big_st,
                spdx_license="Apache-2.0",
                adapter_vram_mib=under_declared,
                rank=8,
                target_modules=["q_proj"],
                eval_receipt_sha256=EVAL_SHA,
            )

    # 3. Declaring >= actual artifact size (e.g. 4.5 MiB for ~4.0001 MiB file) succeeds cleanly.
    ok_rec = reg.register_adapter(
        adapter_id="four-mib-honest",
        base_seat_id="overnight_dreaming",
        base_model_sha256=BASE_SHA,
        artifact_path=big_st,
        spdx_license="Apache-2.0",
        adapter_vram_mib=4.5,
        rank=8,
        target_modules=["q_proj"],
        eval_receipt_sha256=EVAL_SHA,
    )
    assert ok_rec["state"] == "REGISTERED"
    assert ok_rec["adapter_vram_mib"] == 4.5
    assert ok_rec["artifact_size_bytes"] > 4 * 1024 * 1024


def test_gguf_parser_polish_ggml_type_alignment_unique_offsets_and_hyphenated_keys(tmp_path: Path) -> None:
    """N2: GGUF rejects invalid ggml_type, unaligned offsets, duplicate offsets, and hyphenated unsafe KV."""
    # 1. Invalid ggml_type (9999 and boundary 40) -> REFUSED
    for bad_type in (9999, 40):
        bad_type_gguf = _write_gguf(
            tmp_path / f"bad_ggml_type_{bad_type}.gguf",
            tensors=[("lora_A.weight", (4, 4), bad_type, 0)],
        )
        with pytest.raises(AdapterFormatError, match="invalid ggml_type"):
            inspect_adapter_artifact(bad_type_gguf)

    # Valid boundary ggml_types (0 and 39) -> ADMITTED
    ok_types_gguf = _write_gguf(
        tmp_path / "valid_ggml_types.gguf",
        tensors=[
            ("lora_A.weight", (4, 4), 0, 0),
            ("lora_B.weight", (4, 4), 39, 32),
        ],
    )
    assert inspect_adapter_artifact(ok_types_gguf)["header_info"]["tensor_count"] == 2

    # 2. Unaligned tensor offset (offset=16 with alignment=32; offset=32 with alignment=64) -> REFUSED
    unaligned_32 = _write_gguf(
        tmp_path / "unaligned_32.gguf",
        alignment=32,
        tensors=[
            ("lora_A.weight", (4, 4), 1, 0),
            ("lora_B.weight", (4, 4), 1, 16),
        ],
    )
    with pytest.raises(AdapterFormatError, match="not aligned"):
        inspect_adapter_artifact(unaligned_32)

    unaligned_64 = _write_gguf(
        tmp_path / "unaligned_64.gguf",
        alignment=64,
        kv_entries=[
            ("general.architecture", 8, _gguf_str("llama")),
            ("general.alignment", 4, struct.pack("<I", 64)),
        ],
        tensors=[
            ("lora_A.weight", (4, 4), 1, 0),
            ("lora_B.weight", (4, 4), 1, 32),
        ],
    )
    with pytest.raises(AdapterFormatError, match="not aligned"):
        inspect_adapter_artifact(unaligned_64)

    # 3. Duplicate / overlapping tensor offsets -> REFUSED
    dup_offset_gguf = _write_gguf(
        tmp_path / "dup_offset.gguf",
        tensors=[
            ("lora_A.weight", (4, 4), 1, 0),
            ("lora_B.weight", (4, 4), 1, 0),
        ],
    )
    with pytest.raises(AdapterFormatError, match="duplicate offset"):
        inspect_adapter_artifact(dup_offset_gguf)

    # 4. Hyphenated trust-remote-code & auto-map in KV keys and values -> REFUSED
    hyphen_trc_key = _write_gguf(
        tmp_path / "hyphen_trc_key.gguf",
        kv_entries=[("trust-remote-code", 7, b"\x01")],
    )
    with pytest.raises(AdapterFormatError, match="forbidden GGUF metadata key"):
        inspect_adapter_artifact(hyphen_trc_key)

    hyphen_am_key = _write_gguf(
        tmp_path / "hyphen_am_key.gguf",
        kv_entries=[("tokenizer.auto-map", 8, _gguf_str("evil.Model"))],
    )
    with pytest.raises(AdapterFormatError, match="forbidden GGUF metadata key"):
        inspect_adapter_artifact(hyphen_am_key)

    hyphen_trc_val = _write_gguf(
        tmp_path / "hyphen_trc_val.gguf",
        kv_entries=[("general.notes", 8, _gguf_str("enable trust-remote-code"))],
    )
    with pytest.raises(AdapterFormatError, match="forbidden metadata reference"):
        inspect_adapter_artifact(hyphen_trc_val)

    hyphen_am_val = _write_gguf(
        tmp_path / "hyphen_am_val.gguf",
        kv_entries=[("general.notes", 8, _gguf_str("uses auto-map loader"))],
    )
    with pytest.raises(AdapterFormatError, match="forbidden metadata reference"):
        inspect_adapter_artifact(hyphen_am_val)


def test_safetensors_packed_buffer_rejects_trailing_bytes_and_holes(tmp_path: Path) -> None:
    """N3: Safetensors must be a contiguous packed buffer over [0, payload_size] with zero holes or trailing bytes."""
    # 1. Single trailing byte after tensor end -> REFUSED
    trailing_st = _write_safetensors(
        tmp_path / "trailing_byte.safetensors",
        tensors={
            "t1": {"dtype": "F16", "shape": [8], "data_offsets": [0, 16]},
        },
        payload=b"\x00" * 17,  # 1 extra trailing byte!
    )
    with pytest.raises(AdapterFormatError, match="trailing bytes"):
        inspect_adapter_artifact(trailing_st)

    # 2. Hole between tensors ([0, 8] and [12, 20] leaves 4-byte hole [8, 12]) -> REFUSED
    hole_st = _write_safetensors(
        tmp_path / "hole.safetensors",
        tensors={
            "t1": {"dtype": "F16", "shape": [4], "data_offsets": [0, 8]},
            "t2": {"dtype": "F16", "shape": [4], "data_offsets": [12, 20]},
        },
        payload=b"\x00" * 20,
    )
    with pytest.raises(AdapterFormatError, match="hole"):
        inspect_adapter_artifact(hole_st)

    # 3. Leading hole (first tensor starts at offset 4 instead of 0) -> REFUSED
    leading_hole_st = _write_safetensors(
        tmp_path / "leading_hole.safetensors",
        tensors={
            "t1": {"dtype": "F16", "shape": [4], "data_offsets": [4, 12]},
        },
        payload=b"\x00" * 12,
    )
    with pytest.raises(AdapterFormatError, match="leading hole"):
        inspect_adapter_artifact(leading_hole_st)

    # 4. Contiguous packed buffer covering [0, 16] with zero holes and zero trailing bytes -> ADMITTED
    packed_st = _write_safetensors(
        tmp_path / "packed_ok.safetensors",
        tensors={
            "t1": {"dtype": "F16", "shape": [4], "data_offsets": [0, 8]},
            "t2": {"dtype": "F16", "shape": [4], "data_offsets": [8, 16]},
        },
        payload=b"\x00" * 16,
    )
    info = inspect_adapter_artifact(packed_st)
    assert info["header_info"]["tensor_count"] == 2


