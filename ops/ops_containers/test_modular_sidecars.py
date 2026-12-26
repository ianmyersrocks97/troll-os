"""Tests for Wave 2 modular sidecar pins, 25 GB C: floor, and Actual Budget proof bundle."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from ops.ops_containers import modular_sidecars as ms
from ops.ops_containers import podman_ops_factory as ops_factory


def test_modular_pins_and_all_three_sidecar_bundles_validate(tmp_path: Path):
    pins = ms.load_modular_pins()
    assert pins["owner_c_free_floor_gb"] == 25
    assert pins["containers_pulled"] is False and pins["d13_counsel_cleared"] is False
    assert set(pins["images"]) == {"localai", "open_webui", "khoj"}
    assert pins["images"]["localai"]["loopback_port"] == 18710
    assert pins["images"]["open_webui"]["loopback_port"] == 18720
    assert pins["images"]["khoj"]["loopback_port"] == 18730

    for mod_id in ms.SUPPORTED_MODULES:
        out = tmp_path / mod_id
        bundle = ms.generate_sidecar_bundle(mod_id, out)
        assert bundle["manifest"]["containers_pulled"] is False
        assert ms.validate_sidecar_bundle(out) == []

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


def test_actual_budget_proof_bundle_and_25gb_floor():
    # Prove existing Podman ops factory Actual Budget profile cleanly validates with 0 errors.
    actual_bundle = ops_factory.generate_ops_bundle(profile="actual")
    report = ops_factory.audit_ops_bundle(actual_bundle)
    assert report["ok"] is True and report["errors"] == [], report

    # Verify Ian's 25 GB C: floor check live and with mocked low disk.
    live = ms.check_c_drive_floor()
    assert live["floor_gb"] == 25.0 and live["ok"] is True and live["free_gb"] >= 25.0
    low = ms.check_c_drive_floor(free_bytes=20 * (1024 ** 3))
    assert low["ok"] is False and low["headroom_gb"] < 0
