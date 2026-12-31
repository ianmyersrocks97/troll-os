"""Tests for Wan2GP host-only 16 GB preflight & D23 disk gate (#28)."""
from __future__ import annotations

from pathlib import Path

from scaffold.creative.wan2gp_preflight import OS_IMAGE_ALLOWED, build_wan2gp_benchmark_plan, probe_wan2gp_host


def test_wan2gp_enforces_host_only_and_d23_disk_floors(tmp_path: Path):
    assert OS_IMAGE_ALLOWED is False
    wroot = tmp_path / "Wan2GP"
    wroot.mkdir()
    (wroot / "wgp.py").write_text("# stub\n", encoding="utf-8")

    # Below D23 C: floor + no weights -> blocked cleanly
    rep = probe_wan2gp_host(wan2gp_root=wroot, c_free_gib=35.4, d_free_gib=28.4, vram_total_gb=16.0)
    assert rep["ok"] is False
    assert rep["os_image_allowed"] is False
    assert rep["recommended_profile"] == 4
    assert rep["can_download_weights"] is False
    assert any("D23 floor" in b for b in rep["blockers"])
    assert any("no Wan2GP model weights" in b for b in rep["blockers"])

    # With weights + healthy disk -> passes preflight
    (wroot / "ckpts").mkdir()
    (wroot / "ckpts" / "wan22_int8.safetensors").write_bytes(b"stub")
    plan = build_wan2gp_benchmark_plan(
        prompt="Slow sunrise over misty forest",
        output_dir=tmp_path / "out",
        wan2gp_root=wroot,
        c_free_gib=80.0,
        d_free_gib=120.0,
        vram_total_gb=16.0,
    )
    assert plan["ok"] is True
    assert plan["dry_run"] is False
    assert "--profile" in plan["argv"]
    assert "--server-name" in plan["argv"]
    assert "--listen" not in plan["argv"]
    assert "127.0.0.1" in plan["argv"]
