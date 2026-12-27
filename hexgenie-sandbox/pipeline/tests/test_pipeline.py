from __future__ import annotations

import hashlib
import json
import math
import os
import struct
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from effekseer.build_vfx import find_pinned_cli, validate_recipe, write_sidecars
from kimodo.batch_generate import HOLD_MESSAGE, KimodoHoldError, enforce_kimodo_hold, main as bake_main
from kimodo.gltf_bake import BONE_ORDER, bake_glb, clip_tracks_for, normalize_quat
from openfx.export_sprites import ICON_KEYS, SPARK_KEYS, export_sprites
from path_safety import PathSafetyError, reject_cli_path, validate_asset_url
from validate_manifest import inspect_atlas, inspect_glb, inspect_png, inspect_shader, validate_manifest
from vram_guard import VramBudgetError, VramGuard, build_arg_parser

PIPELINE_DIR = Path(__file__).resolve().parents[1]
SANDBOX_ROOT = PIPELINE_DIR.parent
PYTHON = sys.executable
GLB_MAGIC = 0x46546C67


class FakeNvml:
    def __init__(self, free_mib: int, used_mib: int = 1024, total_mib: int = 16384, fail_init: bool = False):
        self.free_mib = free_mib
        self.used_mib = used_mib
        self.total_mib = total_mib
        self.fail_init = fail_init
        self.inited = False

    def nvmlInit(self):
        if self.fail_init:
            raise RuntimeError("injected NVML init fault")
        self.inited = True

    def nvmlShutdown(self):
        self.inited = False

    def nvmlDeviceGetHandleByIndex(self, index):
        if not self.inited:
            raise RuntimeError("NVML not initialized")
        return SimpleNamespace(index=index)

    def nvmlDeviceGetMemoryInfo(self, handle):
        mib = 1024 * 1024
        return SimpleNamespace(
            free=self.free_mib * mib,
            used=self.used_mib * mib,
            total=self.total_mib * mib,
        )


def _parse_glb(data: bytes) -> dict:
    magic, version, length = struct.unpack_from("<III", data, 0)
    json_len, json_type = struct.unpack_from("<II", data, 12)
    json_bytes = data[20 : 20 + json_len]
    bin_header = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", data, bin_header)
    return {
        "magic": magic,
        "version": version,
        "length": length,
        "json_len": json_len,
        "json_type": json_type,
        "json_bytes": json_bytes,
        "bin_len": bin_len,
        "bin_type": bin_type,
        "gltf": json.loads(json_bytes.decode("utf-8")),
        "file_len": len(data),
    }


def test_asset_url_rejects_traversal_and_backslashes():
    with pytest.raises(PathSafetyError):
        validate_asset_url("/assets/../secret.glb")
    with pytest.raises(PathSafetyError):
        validate_asset_url("/assets/animations\\street.glb")
    with pytest.raises(PathSafetyError):
        validate_asset_url("C:/assets/animations/street.glb")
    with pytest.raises(PathSafetyError):
        validate_asset_url("/assets/animations/street.glb?x=1")
    assert validate_asset_url("/assets/animations/street_shockwave_slam.glb").endswith(".glb")


def test_cli_path_rejects_escape(tmp_path):
    with pytest.raises(PathSafetyError):
        reject_cli_path("../outside.txt", tmp_path)
    nested = tmp_path / "ok"
    nested.mkdir()
    target = nested / "file.txt"
    target.write_text("ok", encoding="utf-8")
    assert reject_cli_path(str(target), tmp_path, must_exist=True) == target.resolve()


def test_vram_snapshot_and_budget_with_mock():
    guard = VramGuard(safety_floor_mib=2048, nvml_module=FakeNvml(free_mib=8192))
    snap = guard.snapshot()
    assert snap.available is True
    assert snap.free_mib == 8192
    assert snap.used_mib == 1024
    assert snap.total_mib == 16384
    guard.require_budget(1024)
    guard.close()


def test_vram_budget_refusal_and_soft_unload():
    nvml = FakeNvml(free_mib=2500)
    guard = VramGuard(safety_floor_mib=2048, nvml_module=nvml)
    calls = []

    def unload():
        calls.append("unload")
        nvml.free_mib = 5000

    guard.register_unload_callback("mock", unload)
    snap = guard.require_budget(1024)
    assert calls == ["unload"]
    assert snap.free_mib == 5000
    nvml.free_mib = 2200

    def unload_noop():
        calls.append("unload-again")

    guard._callbacks = [("mock-noop", unload_noop)]
    with pytest.raises(VramBudgetError):
        guard.require_budget(1024)
    guard.close()


def test_nvml_fault_injection_refuses_nonzero_budget():
    guard = VramGuard(nvml_module=FakeNvml(free_mib=0, fail_init=True))
    snap = guard.snapshot()
    assert snap.available is False
    assert snap.source == "unavailable"
    assert "injected NVML init fault" in snap.detail
    with pytest.raises(VramBudgetError):
        guard.require_budget(999999)
    res = guard.check(1024)
    assert res["ok"] is False
    assert "NVML unavailable" in res["error"]
    # Zero-MiB inspection-only check still succeeds without fabricating VRAM
    assert guard.check(0)["ok"] is True
    guard.close()


def test_vram_cli_json_and_owned_popen_only_policy():
    # CLI must NOT expose arbitrary PID kill arguments
    parser = build_arg_parser()
    option_strings = {opt for action in parser._actions for opt in action.option_strings}
    assert "--kill-pid" not in option_strings
    assert "--managed-pid" not in option_strings
    assert "--allow-kill-managed" not in option_strings

    proc = subprocess.run(
        [PYTHON, str(PIPELINE_DIR / "vram_guard.py"), "--check", "--required-mib", "1024", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    payload = json.loads(proc.stdout)
    assert "snapshot" in payload
    assert payload["required_mib"] == 1024
    assert payload["kill_policy"] == "owned_popen_only"

    guard = VramGuard(nvml_module=FakeNvml(free_mib=8192))
    # Unrelated host PID (including current process) is strictly refused
    denied = guard.terminate_owned(os.getpid())
    assert denied["terminated"] is False
    assert denied["reason"] == "pid_not_owned_by_guard"

    # A child Popen spawned directly by this guard CAN be cleanly terminated
    guard.allow_terminate_managed = True
    child = guard.spawn_managed([PYTHON, "-c", "import time; time.sleep(10)"])
    try:
        term = guard.terminate_owned(child.pid)
        assert term["terminated"] is True
        assert child.poll() is not None
    finally:
        guard.close()


def test_effekseer_cli_sha256_pin_verification(tmp_path, monkeypatch):
    fake_cli = tmp_path / "effekseer_cli.exe"
    fake_cli.write_bytes(b"fake-effekseer-binary")
    good_digest = hashlib.sha256(fake_cli.read_bytes()).hexdigest()

    # Env path without SHA-256 must be BLOCKED
    monkeypatch.setenv("HEXGENIE_EFFEKSEER_CLI", str(fake_cli))
    monkeypatch.delenv("HEXGENIE_EFFEKSEER_CLI_SHA256", raising=False)
    blocked = find_pinned_cli()
    assert blocked["compile"] == "BLOCKED"

    # Wrong SHA-256 must be BLOCKED
    monkeypatch.setenv("HEXGENIE_EFFEKSEER_CLI_SHA256", "0" * 64)
    mismatch = find_pinned_cli()
    assert mismatch["compile"] == "BLOCKED"
    assert "mismatch" in mismatch["reason"]

    # Matching SHA-256 is verified
    monkeypatch.setenv("HEXGENIE_EFFEKSEER_CLI_SHA256", good_digest)
    ok = find_pinned_cli()
    assert ok["status"] == "PINNED_VERIFIED"
    assert ok["sha256"] == good_digest


def test_path_safety_rejects_junction_or_symlink_escape(tmp_path):
    root = tmp_path / "sandbox"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    secret = outside / "secret.txt"
    secret.write_text("top-secret", encoding="utf-8")
    link = root / "escape_link"
    created = False
    try:
        link.symlink_to(outside, target_is_directory=True)
        created = True
    except OSError:
        # Windows without Developer Mode may forbid symlinks; use NTFS directory junction
        if os.name == "nt":
            res = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], capture_output=True)
            created = res.returncode == 0
    if not created:
        pytest.skip("Platform did not allow creating symlink or NTFS junction")
    with pytest.raises(PathSafetyError):
        reject_cli_path(str(link / "secret.txt"), root, must_exist=True)


def test_kimodo_hold_refusal():
    with pytest.raises(KimodoHoldError) as exc:
        enforce_kimodo_hold(False, None)
    assert "HOLD" in str(exc.value)
    code = bake_main(["--backend", "kimodo"])
    assert code == 4
    proc = subprocess.run(
        [PYTHON, str(PIPELINE_DIR / "kimodo" / "batch_generate.py"), "--backend", "kimodo"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 4
    assert "HOLD" in proc.stderr
    assert "HOLD" in HOLD_MESSAGE


def test_procedural_glb_header_structure_and_quaternions(tmp_path):
    out = SANDBOX_ROOT / "assets" / "animations"
    written = []
    for stem, duration in (
        ("street_shockwave_slam", 1.2),
        ("elemental_fireball", 1.6),
        ("cosmic_flight_dash", 2.2),
        ("titan_beam_charge", 3.2),
    ):
        blob = bake_glb(stem, duration, clip_tracks_for(stem, duration))
        parsed = _parse_glb(blob)
        assert parsed["magic"] == GLB_MAGIC
        assert parsed["version"] == 2
        assert parsed["length"] == parsed["file_len"]
        assert parsed["json_type"] == 0x4E4F534A
        assert parsed["json_len"] % 4 == 0
        assert parsed["json_bytes"].endswith(b" ") or parsed["json_len"] == len(parsed["json_bytes"])
        assert parsed["bin_type"] == 0x004E4942
        assert parsed["bin_len"] % 4 == 0
        gltf = parsed["gltf"]
        names = [node["name"] for node in gltf["nodes"]]
        assert names == list(BONE_ORDER)
        skin, = gltf["skins"]
        assert skin["joints"] == list(range(7)) and skin["skeleton"] == 0
        bind = gltf["accessors"][skin["inverseBindMatrices"]]
        assert bind["type"] == "MAT4" and bind["count"] == 7
        assert blob == (out / f"{stem}.glb").read_bytes()
        assert 28 + parsed["json_len"] + parsed["bin_len"] == len(blob)
        assert gltf["scenes"] and gltf["animations"] and gltf["accessors"]
        paths = {ch["target"]["path"] for ch in gltf["animations"][0]["channels"]}
        assert "translation" in paths and "rotation" in paths
        for accessor in gltf["accessors"]:
            assert "min" in accessor and "max" in accessor
            if accessor["type"] == "VEC4":
                view = gltf["bufferViews"][accessor["bufferView"]]
                # Re-bake writes BIN after JSON; decode from blob using parsed offsets.
                bin_start = 20 + parsed["json_len"] + 8
                start = bin_start + view.get("byteOffset", 0)
                floats = struct.unpack_from("<" + "f" * (accessor["count"] * 4), blob, start)
                for i in range(accessor["count"]):
                    q = floats[i * 4 : i * 4 + 4]
                    length = math.sqrt(sum(c * c for c in q))
                    assert abs(length - 1.0) < 1e-5
        dest = tmp_path / f"{stem}.glb"
        dest.write_bytes(blob)
        written.append(dest)
        assert inspect_glb(dest) == []
    assert len({p.read_bytes() for p in written}) == 4


def test_normalize_quat_unit_length():
    q = normalize_quat((0.0, 0.0, 0.0, 2.0))
    assert q == (0.0, 0.0, 0.0, 1.0)
    q2 = normalize_quat((1.0, 1.0, 1.0, 1.0))
    assert abs(math.sqrt(sum(c * c for c in q2)) - 1.0) < 1e-9


def test_export_sprites_png_and_atlas(tmp_path):
    written = export_sprites(tmp_path)
    assert len(written) == 4
    icons = Image.open(tmp_path / "ability_icons.png")
    sparks = Image.open(tmp_path / "hit_sparks.png")
    assert icons.size == (256, 64)
    assert sparks.size == (256, 64)
    icon_atlas = json.loads((tmp_path / "ability_icons.json").read_text(encoding="utf-8"))
    spark_atlas = json.loads((tmp_path / "hit_sparks.json").read_text(encoding="utf-8"))
    assert icon_atlas["meta"]["generator"] == "hexgenie-openfx-local"
    for key in ICON_KEYS:
        assert key in icon_atlas["frames"]
    for key in SPARK_KEYS:
        assert key in spark_atlas["frames"]
    # Distinct tiles: first pixels of each icon differ.
    pixels = [icons.getpixel((i * 64 + 8, 8)) for i in range(4)]
    assert len(set(pixels)) == 4


def test_validate_manifest_positive_and_negative():
    manifest = json.loads((SANDBOX_ROOT / "assets" / "manifests" / "abilities.json").read_text(encoding="utf-8"))
    result = validate_manifest(manifest, SANDBOX_ROOT)
    assert result["valid"] is True, result["errors"]
    bad = json.loads(json.dumps(manifest))
    bad["abilities"][0]["id"] = "NO"
    bad["abilities"][0]["tier"] = 9
    bad["abilities"][0]["animation"]["clip"] = "/assets/../secret.glb"
    bad["abilities"][1]["id"] = bad["abilities"][0]["id"]
    failed = validate_manifest(bad, SANDBOX_ROOT)
    assert failed["valid"] is False
    assert any("tier" in err or "id invalid" in err or "traversal" in err or "unsafe" in err or "asset path" in err for err in failed["errors"])


def test_validate_manifest_malformed_and_missing_keys():
    failed = validate_manifest({"version": "1.0.0", "abilities": []}, SANDBOX_ROOT)
    assert failed["valid"] is False
    manifest = json.loads((SANDBOX_ROOT / "assets" / "manifests" / "abilities.json").read_text(encoding="utf-8"))
    manifest["abilities"][0]["hud"]["iconKey"] = "missing_icon_key"
    failed = validate_manifest(manifest, SANDBOX_ROOT)
    assert failed["valid"] is False
    assert any("missing_icon_key" in err for err in failed["errors"])


def test_effekseer_sidecars_honest_status():
    catalog = json.loads((SANDBOX_ROOT / "assets" / "vfx" / "catalog.json").read_text(encoding="utf-8"))
    assert catalog["binary_status"] == "awaiting_pinned_effekseer_cli"
    for ability_id in (
        "street_shockwave_slam",
        "elemental_fireball",
        "cosmic_flight_dash",
        "kaiju_atomic_beam",
    ):
        sidecar = json.loads(
            (SANDBOX_ROOT / "assets" / "vfx" / f"{ability_id}.efkefc.meta.json").read_text(encoding="utf-8")
        )
        assert sidecar["binary_status"] == "awaiting_pinned_effekseer_cli"
        assert sidecar["binary_present"] is False
        assert not (SANDBOX_ROOT / "assets" / "vfx" / f"{ability_id}.efkefc").exists()


def test_prompts_cover_four_starter_abilities():
    prompts = json.loads((PIPELINE_DIR / "kimodo" / "prompts.json").read_text(encoding="utf-8"))
    ids = [clip["ability_id"] for clip in prompts["clips"]]
    assert ids == [
        "street_shockwave_slam",
        "elemental_fireball",
        "cosmic_flight_dash",
        "kaiju_atomic_beam",
    ]
    assert prompts["kimodo_status"] == "HOLD"


@pytest.fixture
def starter_manifest():
    return json.loads((SANDBOX_ROOT / "assets/manifests/abilities.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(("field", "value"), [
    ("id", 123), ("tier", True), ("tier", 1.0), ("hotkey", 1), ("gesture", "SLAM\n"),
    ("hotkey", "2"), ("cooldownMs", 249), ("durationMs", 30001), ("name", " "),
    ("animation", {}), ("vfx", {}), ("hud", {}), ("ultimateShader", {}), ("combat", {}),
    ("combat.hitboxType", []), ("combat.tickIntervalMs", 49), ("combat.radius", float("inf")),
    ("vfx.attachBone", {}), ("vfx.scale", float("nan")), ("vfx.fallbackKind", 1),
    ("hud.iconAtlas", "/assets/sprites/hit_sparks.json"), ("hud.hitSparkKey", ["no"]),
    ("animation.loop", 0), ("animation.clip", "/assets/animations/missing.glb"),
    ("ultimateShader.shaderPath", "/assets/shaders/bad.glsl#x"), ("ultimateShader.enabled", 1),
])
def test_bad_manifest_entry(starter_manifest, field, value):
    obj = starter_manifest["abilities"][0]
    keys = field.split(".")
    for key in keys[:-1]:
        obj = obj[key]
    obj[keys[-1]] = value
    result = validate_manifest(starter_manifest, SANDBOX_ROOT)
    assert not result["valid"] and result["errors"]


@pytest.mark.parametrize("damage", [
    "magic", "version", "total", "json_alignment", "bin_length", "bin_type",
    "skin", "joints", "view", "accessor", "sampler", "node", "times", "quaternion",
])
def test_reject_broken_animation(tmp_path, damage):
    data = bytearray((SANDBOX_ROOT / "assets/animations/street_shockwave_slam.glb").read_bytes())
    parsed = _parse_glb(data)
    doc = parsed["gltf"]
    offset = 20 + parsed["json_len"]
    headers = {"magic": 0, "version": 4, "total": 8, "json_alignment": 12,
               "bin_length": offset, "bin_type": offset + 4}
    if damage in headers:
        data[headers[damage]] ^= 1
    elif damage in ("times", "quaternion"):
        accessor = doc["accessors"][0 if damage == "times" else 2]
        start = offset + 8 + doc["bufferViews"][accessor["bufferView"]]["byteOffset"]
        struct.pack_into("<f", data, start + 4, 0.0 if damage == "times" else 2.0)
    else:
        if damage == "skin":
            del doc["skins"]
        elif damage == "joints":
            doc["skins"][0]["joints"][1] = 99
        elif damage == "view":
            doc["bufferViews"][1]["byteOffset"] = 3
        elif damage == "accessor":
            doc["accessors"][0]["count"] = 123
        elif damage == "sampler":
            doc["animations"][0]["samplers"][0]["input"] = -1
        else:
            doc["animations"][0]["channels"][0]["target"]["node"] = 7
        encoded = json.dumps(doc).encode()
        encoded += b" " * (-len(encoded) % 4)
        data = bytearray(data[:20] + encoded + data[offset:])
        struct.pack_into("<II", data, 8, len(data), len(encoded))
    path = tmp_path / "broken.glb"
    path.write_bytes(data)
    assert inspect_glb(path)


def test_baker_refuses_unverified_gpu_budget(monkeypatch, tmp_path):
    from kimodo import batch_generate
    guard = VramGuard(nvml_module=FakeNvml(0, fail_init=True))
    monkeypatch.setattr(batch_generate, "VramGuard", lambda: guard)
    with pytest.raises(VramBudgetError):
        batch_generate.bake_procedural(tmp_path, 1)
    assert not list(tmp_path.iterdir())


def test_no_implicit_termination():
    guard = VramGuard(nvml_module=FakeNvml(0))
    child = guard.spawn_managed([PYTHON, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
    try:
        assert guard.terminate_owned(child.pid)["reason"] == "termination_disabled"
        guard.close()
        assert child.poll() is None
    finally:
        child.communicate(timeout=10)


def test_hold_cannot_be_bypassed(tmp_path):
    pin = tmp_path / "pin.json"
    pin.write_text(json.dumps({"kimodo_commit": "a"*40, "adapter_commit": "b"*40, "weights_sha256": "c"*64}))
    with pytest.raises(KimodoHoldError, match="D13"):
        enforce_kimodo_hold(True, pin)
    assert bake_main(["--backend", "kimodo", "--bake-procedural"]) == 4


def test_reject_invalid_shader_and_sprite_files(tmp_path):
    shader = tmp_path / "test.glsl"
    shader.write_text("uniform float uTime; void main() { /* uTime */ }")
    assert any("uTime" in problem for problem in inspect_shader(shader))
    image, atlas, *_ = export_sprites(tmp_path)
    image.write_bytes(image.read_bytes()[:32])
    assert inspect_png(image)
    doc = json.loads(atlas.read_text())
    doc["frames"][ICON_KEYS[0]]["frame"]["x"] = "bad"
    doc["meta"]["image"] = "/assets/../escape.png"
    atlas.write_text(json.dumps(doc))
    assert len(inspect_atlas(atlas, set(ICON_KEYS))) == 2


def test_vfx_recipe_and_fallback_binding(starter_manifest, tmp_path):
    from validate_manifest import inspect_vfx
    ability = starter_manifest["abilities"][0]
    recipe = json.loads((PIPELINE_DIR / "effekseer/recipes/street_shockwave_slam.json").read_text())
    binary = tmp_path / "street_shockwave_slam.efkefc"
    errors, warnings, status = [], [], {"vfx": []}
    write_sidecars(tmp_path, [recipe], {})
    inspect_vfx(binary, ability, errors, warnings, status)
    assert not errors and status["vfx"][0]["vfx_binary_status"] == "placeholder_fallback"
    ability["vfx"]["fallbackColor"] = "#123456"
    inspect_vfx(binary, ability, errors, warnings, status)
    assert errors
    recipe["emitter"]["count"] = -1
    assert validate_recipe(recipe)


@pytest.mark.parametrize("bad", ["D:relative", "dir\\name", "//share/file", "a:stream", "x/../y", "x#y"])
def test_reject_unsafe_cli_inputs(tmp_path, bad):
    with pytest.raises(PathSafetyError):
        reject_cli_path(bad, tmp_path)
