"""Tests for COMP-07 Model Packs manifests and A15 discrepancy detection (zero network)."""
from __future__ import annotations

import ast
from pathlib import Path

from scaffold.gateway import model_packs as mp


def test_zero_network_or_fetch_imports():
    src = Path(mp.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden = {"urllib", "httpx", "requests", "socket", "http", "ftplib", "huggingface_hub"}
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [a.name.split(".")[0] for a in node.names if a.name.split(".")[0] in forbidden]
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in forbidden:
                found.append(node.module.split(".")[0])
    assert found == []


def test_a15_discrepancy_detected_for_ornith_on_live_manifests():
    res = mp.select_pack({"ram_gib": 64, "vram_gib": 16, "free_disk_gib": 120})
    assert res["recommended_pack"] == "creator_16gb_rtx"
    assert res["disk_live_probed"] is True
    disc_models = {d["model"].lower() for d in res["admission_discrepancies"]}
    assert "ornith-1.0-9b" in disc_models


def test_missing_hash_or_license_marks_seat_unavailable():
    out = mp.evaluate_model_availability(
        "unpinned-model-x",
        "daily_coexistence",
        pins_models={},
        hw_files=[],
    )
    assert out["available"] is False
    assert "missing_hash_pin" in out["reasons"]

    bad_lic = mp.evaluate_model_availability(
        "some-nc-model",
        "daily_coexistence",
        pins_models={"some-nc-model": {"sha256": "a" * 64, "license": "cc-by-nc-4.0", "status": "ADMITTED"}},
        hw_files=[],
    )
    assert bad_lic["available"] is False
    assert "license_not_cleared" in bad_lic["reasons"]


def test_select_pack_8gb_cpu_and_low_ram():
    light = mp.select_pack({"ram_gib": 8, "vram_gib": 0, "free_disk_gib": 10})
    assert light["recommended_pack"] == "light_8gb_cpu"

    tiny = mp.select_pack({"ram_gib": 4, "vram_gib": 0, "free_disk_gib": 1})
    assert tiny["recommended_pack"] is None

    # Live disk shortfall blocks creator pack even with 64 GB RAM + 16 GB VRAM.
    no_disk = mp.select_pack({"ram_gib": 64, "vram_gib": 16, "free_disk_gib": 5})
    assert no_disk["recommended_pack"] == "light_8gb_cpu"
    assert no_disk["packs"]["creator_16gb_rtx"]["fits_disk"] is False


def test_unpinned_model_version_not_matched_by_substring():
    import json

    pins_models = json.loads((mp.DEFAULT_PINS_PATH).read_text(encoding="utf-8")).get("models", {})
    old = mp.evaluate_model_availability("Nanbeige4.2-3B", "daily_coexistence", pins_models=pins_models, hw_files=[])
    assert old["available"] is False and "missing_hash_pin" in old["reasons"]

    pinned = mp.evaluate_model_availability("Nanbeige4.3-3B-Q4_K_M", "daily_coexistence", pins_models=pins_models, hw_files=[])
    assert pinned["available"] is True and pinned["pin_key"] == "nanbeige"


def test_bsd_isc_and_invalid_hash_refused_and_windows_paths_match_on_posix():
    for lic in ("bsd-3-clause", "bsd-2-clause", "isc"):
        out = mp.evaluate_model_availability(
            "m-bsd",
            "daily_coexistence",
            pins_models={"m-bsd": {"sha256": "a" * 64, "license": lic, "status": "ADMITTED"}},
            hw_files=[],
        )
        assert out["available"] is False and "license_not_cleared" in out["reasons"]

    for bad_hash in ("not-a-hash", "1234", "g" * 64):
        out = mp.evaluate_model_availability(
            "m-badhash",
            "daily_coexistence",
            pins_models={"m-badhash": {"sha256": bad_hash, "license": "apache-2.0", "status": "ADMITTED"}},
            hw_files=[],
        )
        assert out["available"] is False and "missing_hash_pin" in out["reasons"]

    # Windows backslash path from hardware_profile.json must match regardless of host OS path parser.
    assert mp._path_basename(r"D:\Models\lmstudio\Ornith-1.0-9B-Q4_K_M.gguf") == "Ornith-1.0-9B-Q4_K_M.gguf"
    hw_win = [{"path": r"D:\Models\Ornith-1.0-9B-Q4_K_M.gguf", "admitted": False}]
    hits = mp._match_hw_files("ornith-1.0-9b", hw_win)
    assert len(hits) == 1 and hits[0]["admitted"] is False
