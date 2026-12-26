"""Tests for Wave 2 modular sidecar pins, 25 GB C: floor enforcement, strict validator, and Actual Budget proof."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import yaml

from ops.ops_containers import modular_sidecars as ms
from ops.ops_containers import podman_ops_factory as ops_factory

_OK_FREE = 40 * (1024 ** 3)
_LOW_FREE = 20 * (1024 ** 3)


def test_modular_pins_and_all_three_sidecar_bundles_validate(tmp_path: Path):
    pins = ms.load_modular_pins()
    assert pins["owner_c_free_floor_gb"] == 25
    assert pins["containers_pulled"] is False and pins["d13_counsel_cleared"] is False
    assert set(pins["images"]) == {"localai", "open_webui", "khoj", "khoj_pgvector"}
    assert pins["images"]["localai"]["loopback_port"] == 18710
    assert pins["images"]["open_webui"]["loopback_port"] == 18720
    assert pins["images"]["khoj"]["loopback_port"] == 18730
    assert pins["images"]["khoj_pgvector"]["loopback_port"] is None

    for mod_id in ms.SUPPORTED_MODULES:
        out = tmp_path / mod_id
        bundle = ms.generate_sidecar_bundle(mod_id, out, free_bytes=_OK_FREE)
        assert bundle["manifest"]["containers_pulled"] is False
        assert ms.validate_sidecar_bundle(out) == []

    # I1, I2, I6, I7 checks on generated compose docs.
    lai = yaml.safe_load((tmp_path / "localai" / "podman-compose.yml").read_text(encoding="utf-8"))
    assert lai["services"]["localai"]["environment"]["ADDRESS"] == ":8080"
    assert lai["services"]["localai"]["environment"]["LOCALAI_DISABLE_METRICS_ENDPOINT"] == "true"

    ow = yaml.safe_load((tmp_path / "open_webui" / "podman-compose.yml").read_text(encoding="utf-8"))
    assert ow["services"]["open-webui"]["environment"]["OPENAI_API_BASE_URL"] == "http://localai:8080/v1"
    assert ow["services"]["open-webui"]["environment"]["ENABLE_SIGNUP"] == "false"
    assert "ENABLE_TELEMETRY" not in ow["services"]["open-webui"]["environment"]
    assert ow["services"]["open-webui"]["volumes"] == ["open_webui_data:/app/backend/data"]

    kj = yaml.safe_load((tmp_path / "khoj" / "podman-compose.yml").read_text(encoding="utf-8"))
    assert "khoj-db" in kj["services"] and "ports" not in kj["services"]["khoj-db"]
    assert kj["services"]["khoj"]["command"][:2] == ["python3", "src/khoj/main.py"]
    assert kj["services"]["khoj"]["environment"]["KHOJ_NO_HTTPS"] == "True"
    assert "POSTHOG_DISABLED" not in kj["services"]["khoj"]["environment"]
    entry_sh = tmp_path / "khoj" / "khoj" / "entrypoint-secrets.sh"
    assert entry_sh.is_file()
    # N6: CRLF line endings must fail byte-for-byte validation.
    entry_sh.write_bytes(entry_sh.read_bytes().replace(b"\n", b"\r\n"))
    assert any("canonical byte mismatch" in e for e in ms.validate_sidecar_bundle(tmp_path / "khoj"))

    # I5: generate_sidecar_bundle refuses below 25 GB floor.
    with pytest.raises(RuntimeError, match="25"):
        ms.generate_sidecar_bundle("localai", tmp_path / "low", free_bytes=_LOW_FREE)

    # Reject young release (< 7d) and C: model volume.
    raw = json.loads(ms.DEFAULT_MODULAR_PINS_PATH.read_text(encoding="utf-8"))
    young = copy.deepcopy(raw)
    young["images"]["localai"]["published_at"] = "2026-12-23T00:00:00Z"
    p_y = tmp_path / "young.json"
    p_y.write_text(json.dumps(young), encoding="utf-8")
    with pytest.raises(ValueError, match="7-day"):
        ms.load_modular_pins(p_y)

    c_vol = copy.deepcopy(raw)
    c_vol["images"]["localai"]["models_volume_host"] = r"C:\Models\localai"
    p_c = tmp_path / "cvol.json"
    p_c.write_text(json.dumps(c_vol), encoding="utf-8")
    with pytest.raises(ValueError, match="D:"):
        ms.load_modular_pins(p_c)


def test_validator_rejects_tampered_bundle_and_extra_files(tmp_path: Path):
    out = tmp_path / "tampered"
    ms.generate_sidecar_bundle("localai", out, free_bytes=_OK_FREE)
    compose_path = out / "podman-compose.yml"
    doc = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    doc["services"]["localai"].update({
        "privileged": True,
        "network_mode": "host",
        "cap_add": ["ALL"],
        "user": "0",
        "image": "evil:latest",
        "volumes": ["/:/host"],
    })
    tampered_text = yaml.safe_dump(doc, sort_keys=False)
    compose_path.write_text(tampered_text, encoding="utf-8")
    mpath = out / "manifest.json"
    m = json.loads(mpath.read_text(encoding="utf-8"))
    m["files_sha256"]["podman-compose.yml"] = ops_factory._sha256_text(tampered_text)
    mpath.write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    errs = "\n".join(ms.validate_sidecar_bundle(out))
    for needle in ("privileged", "network_mode: host", "cap_add", "root user", "evil:latest", "volume mount", "canonical byte mismatch"):
        assert needle in errs, f"missing {needle!r} in:\n{errs}"

    clean = tmp_path / "extra"
    ms.generate_sidecar_bundle("localai", clean, free_bytes=_OK_FREE)
    (clean / "surprise.sh").write_text("echo hi\n", encoding="utf-8")
    assert any("file set mismatch" in e for e in ms.validate_sidecar_bundle(clean))


def test_actual_budget_proof_bundle_and_25gb_floor():
    actual_bundle = ops_factory.generate_ops_bundle(profile="actual")
    report = ops_factory.audit_ops_bundle(actual_bundle)
    assert report["ok"] is True and report["errors"] == [], report

    # M7: deterministic floor checks independent of host disk.
    ok = ms.check_c_drive_floor(free_bytes=_OK_FREE)
    assert ok["floor_gb"] == 25.0 and ok["ok"] is True and ok["headroom_gb"] == 15.0
    low = ms.check_c_drive_floor(free_bytes=_LOW_FREE)
    assert low["ok"] is False and low["headroom_gb"] == -5.0
