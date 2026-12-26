"""Comprehensive pytest suite for V4 runtime components (Delegate C).

Charter references:
- §12 (Module metadata): H0 for gateway/patch/matcher/integrity modules, H3 for voice streaming.
"""
from __future__ import annotations

import hashlib
import importlib
import io
import json
import math
import os
from pathlib import Path
import sys
import threading
import time
import types

import jsonschema
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import pytest

from scaffold.v4_runtime import (
    AGUI_PROTOCOL,
    DATA_CLASS_MAX,
    HANDSFREE_LEVEL,
    ORB_STATES,
    PATCH_VERDICT_SCHEMA,
    AgUiGateway,
    MatcherThresholds,
    TieredImageMatcher,
    audit_offline_integrity,
    calibrate_thresholds,
    cosine_similarity,
    evaluate_matcher,
    fingerprint_image,
    format_sse,
    map_source_event,
    safe_whisper_config,
    split_sentences,
    stream_synthesize,
    validate_patch,
    write_gate_artifacts,
)
from scaffold.v4_runtime import (
    agui_gateway,
    image_matcher,
    offline_integrity_gate,
    patch_gate,
    voice_streaming,
)
from scaffold.voice.tts import LocalOfflineTTS

REPO_ROOT = Path(__file__).resolve().parents[2]
GENESIS_DIR = REPO_ROOT / "scaffold" / "interface" / "genesis"
HEXGENIE_HTML = GENESIS_DIR / "HexGenieOS.html"


# ---------------------------------------------------------------------------
# 0. Charter §12 module metadata headers
# ---------------------------------------------------------------------------


def test_charter_section_12_module_headers() -> None:
    for mod in (agui_gateway, patch_gate, image_matcher, offline_integrity_gate):
        assert getattr(mod, "HANDSFREE_LEVEL", None) == "H0"
        assert getattr(mod, "DATA_CLASS_MAX", None) in ("P0", "P1", "P2")
    assert voice_streaming.HANDSFREE_LEVEL == "H3"
    assert voice_streaming.DATA_CLASS_MAX == "P0"
    assert HANDSFREE_LEVEL == "H3"
    assert DATA_CLASS_MAX == "P1"


def test_intent_planner_forwards_voice_request_under_voice_priority() -> None:
    from scaffold.gateway.vram_swap import enter_voice_priority
    from scaffold.v4_runtime.intent_planner import IntentPlanner
    from scaffold.v4_runtime.router import DirectRouter

    seen: list[bool] = []

    class _SpyRouter(DirectRouter):
        def route(self, text, **kwargs):
            seen.append(bool(kwargs.get("voice_request", False)))
            return {"mode": "declined", "reason": "voice_priority_yield", "model_calls": 0}

    planner = IntentPlanner(_SpyRouter(respect_voice_priority=True), drivers={"fs": {"read": {}}})
    with enter_voice_priority():
        planner.plan("read notes", voice_request=False)
        planner.plan("read notes", voice_request=True)
    assert seen == [False, True]


# ---------------------------------------------------------------------------
# 1. AG-UI 1.0 Gateway
# ---------------------------------------------------------------------------


def test_agui_orb_states_and_deterministic_mappings() -> None:
    assert len(ORB_STATES) <= 7
    assert ORB_STATES == (
        "idle",
        "listening",
        "thinking",
        "working",
        "needs-you",
        "blocked",
        "terminal",
    )

    assert map_source_event("lock") == ("listening", None, "STATE_DELTA")
    assert map_source_event("avsr.lock") == ("listening", None, "STATE_DELTA")
    assert map_source_event("stop") == ("blocked", None, "STATE_DELTA")
    assert map_source_event("stop", stop_to_idle=True) == ("idle", None, "STATE_DELTA")
    assert map_source_event("avsr.stop", payload={"stop_target": "idle"}) == ("idle", None, "STATE_DELTA")
    assert map_source_event("needs_approval") == ("needs-you", None, "STATE_DELTA")
    assert map_source_event("thinking") == ("thinking", None, "STATE_DELTA")
    assert map_source_event("run.started") == ("working", None, "RUN_STARTED")
    assert map_source_event("done") == ("terminal", "done", "RUN_FINISHED")
    assert map_source_event("error") == ("terminal", "error", "RUN_ERROR")

    with pytest.raises(ValueError):
        map_source_event("invented_eighth_state")


HUB_EVENTS = (
    "task", "proposal", "override", "voice", "intent", "biological_state", "stop", "roles",
    "presenter", "tile", "arena", "flush", "export", "wind_down", "lock",
)


@pytest.mark.parametrize("name", HUB_EVENTS)
def test_agui_maps_every_live_coordinator_hub_event(name: str) -> None:
    orb, outcome, etype = map_source_event(name)
    assert orb in ORB_STATES
    validate_orb = agui_gateway.validate_orb_state(orb, outcome)
    assert validate_orb == (orb, outcome)
    assert etype in agui_gateway.AGUI_EVENT_TYPES
    assert map_source_event(f"coordinator.{name}") == (orb, outcome, etype)
    gw = AgUiGateway()
    env = gw.emit(name)
    assert env["orb_state"] in ORB_STATES


def test_agui_presentation_events_preserve_current_orb_state() -> None:
    gw = AgUiGateway()
    gw.emit("working")
    for name in ("biological_state", "roles", "presenter", "tile", "export", "arena"):
        env = gw.emit(name)
        assert env["type"] == "CUSTOM"
        assert env["orb_state"] == "working"
    gw.emit("done")
    env = gw.emit("tile")
    assert (env["orb_state"], env["outcome"]) == ("terminal", "done")
    assert map_source_event("proposal")[0] == "needs-you"
    assert map_source_event("override")[0] == "blocked"
    assert map_source_event("wind_down") == ("terminal", "done", "RUN_FINISHED")


def test_agui_gateway_sse_resync_and_ring_buffer_eviction() -> None:
    gw = AgUiGateway(max_buffer=3, clock=lambda: "2026-12-18T12:00:00.000000Z")
    seen: list[dict] = []
    unsub = gw.subscribe(seen.append)

    e1 = gw.emit("avsr.lock", {"meta": {"session": "s1"}})
    e2 = gw.emit("thinking")
    e3 = gw.emit("needs_approval", {"reason": "patch"})
    assert [e["seq"] for e in (e1, e2, e3)] == [1, 2, 3]
    assert all(e["protocol"] == AGUI_PROTOCOL for e in (e1, e2, e3))
    assert e3["orb_state"] == "needs-you"
    assert e3["outcome"] is None

    # SSE formatting
    frame = format_sse(e3)
    assert frame.startswith("id: 3\nevent: STATE_DELTA\ndata: ")
    assert frame.endswith("\n\n")
    data_line = frame.splitlines()[2][len("data: "):]
    parsed = json.loads(data_line)
    assert parsed["protocol"] == "ag-ui/1.0"
    assert parsed["seq"] == 3
    assert parsed["orb_state"] == "needs-you"

    # In-window catch-up resync (client saw seq=1, receives seq 2 and 3)
    missed = gw.resync(last_seen_seq=1)
    assert [e["seq"] for e in missed] == [2, 3]
    assert gw.resync(last_seen_seq=3) == []

    # Push 2 more events -> ring buffer (maxlen=3) evicts seq 1 and 2, retains 3, 4, 5
    e4 = gw.emit("working")
    e5 = gw.emit("done", {"task_id": "t9"})
    assert e4["seq"] == 4
    assert e5["seq"] == 5
    assert e5["orb_state"] == "terminal"
    assert e5["outcome"] == "done"
    assert [e["seq"] for e in gw.buffered_events()] == [3, 4, 5]

    # Client with evicted last_seen_seq=1 gets authoritative STATE_SNAPSHOT
    evicted_resync = gw.resync(last_seen_seq=1)
    assert len(evicted_resync) == 1
    snap = evicted_resync[0]
    assert snap["type"] == "STATE_SNAPSHOT"
    assert snap["seq"] == 5
    assert snap["orb_state"] == "terminal"
    assert snap["outcome"] == "done"
    assert snap["payload"]["resync_reason"] == "buffer_evicted"

    # Explicit snapshot method
    direct_snap = gw.state_snapshot()
    assert direct_snap["type"] == "STATE_SNAPSHOT"
    assert direct_snap["seq"] == 5

    unsub()
    gw.emit("idle")
    assert len(seen) == 5


# ---------------------------------------------------------------------------
# 2. Hardened Sandbox Patch Gate
# ---------------------------------------------------------------------------

VALID_PATCH = """\
diff --git a/scaffold/core/helper.py b/scaffold/core/helper.py
index 1111111..2222222 100644
--- a/scaffold/core/helper.py
+++ b/scaffold/core/helper.py
@@ -1,3 +1,4 @@
 def greet(name: str) -> str:
-    return f"hi {name}"
+    clean = name.strip()
+    return f"hello {clean}"
"""


def test_patch_gate_accepts_valid_source_patch_and_writes_artifacts(tmp_path: Path) -> None:
    res = validate_patch(VALID_PATCH)
    assert res["accepted"] is True
    assert res["rejected_reasons"] == []
    assert res["files"] == ["scaffold/core/helper.py"]
    assert res["patch_diff"].startswith("diff --git a/scaffold/core/helper.py")
    assert res["verdict"]["verdict"] == "accept"
    assert res["verdict"]["stats"] == {"files_count": 1, "additions": 2, "deletions": 1}
    jsonschema.validate(instance=res["verdict"], schema=PATCH_VERDICT_SCHEMA)

    v_path, p_path = write_gate_artifacts(res, tmp_path / "gate_out")
    assert v_path.exists() and p_path.exists()
    loaded = json.loads(v_path.read_text(encoding="utf-8"))
    jsonschema.validate(instance=loaded, schema=PATCH_VERDICT_SCHEMA)
    assert loaded["accepted"] is True
    assert p_path.read_text(encoding="utf-8") == res["patch_diff"]
    # Exact bytes on disk: no \r\n drift on Windows, SHA-256 matches the verdict
    on_disk = p_path.read_bytes()
    assert on_disk == res["patch_diff"].encode("utf-8")
    assert b"\r\n" not in on_disk
    assert hashlib.sha256(on_disk).hexdigest() == loaded["patch_sha256"] == res["verdict"]["patch_sha256"]


@pytest.mark.parametrize(
    "case_name,bad_diff,expected_code",
    [
        (
            "tests_dir_edit",
            "diff --git a/tests/unit/foo.py b/tests/unit/foo.py\n"
            "--- a/tests/unit/foo.py\n+++ b/tests/unit/foo.py\n"
            "@@ -1 +1 @@\n-assert False\n+assert True\n",
            "test_file_forbidden",
        ),
        (
            "test_prefix_py",
            "diff --git a/scaffold/test_alpha.py b/scaffold/test_alpha.py\n"
            "--- a/scaffold/test_alpha.py\n+++ b/scaffold/test_alpha.py\n"
            "@@ -1 +1 @@\n-x = 1\n+x = 2\n",
            "test_file_forbidden",
        ),
        (
            "test_suffix_py",
            "diff --git a/scaffold/alpha_test.py b/scaffold/alpha_test.py\n"
            "--- a/scaffold/alpha_test.py\n+++ b/scaffold/alpha_test.py\n"
            "@@ -1 +1 @@\n-x = 1\n+x = 2\n",
            "test_file_forbidden",
        ),
        (
            "conftest_py",
            "diff --git a/scaffold/conftest.py b/scaffold/conftest.py\n"
            "--- a/scaffold/conftest.py\n+++ b/scaffold/conftest.py\n"
            "@@ -1 +1 @@\n-a = 1\n+a = 2\n",
            "test_file_forbidden",
        ),
        (
            "github_workflow",
            "diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml\n"
            "--- a/.github/workflows/ci.yml\n+++ b/.github/workflows/ci.yml\n"
            "@@ -1 +1 @@\n-run: pytest\n+run: true\n",
            "ci_config_forbidden",
        ),
        (
            "gitlab_ci",
            "diff --git a/.gitlab-ci.yml b/.gitlab-ci.yml\n"
            "--- a/.gitlab-ci.yml\n+++ b/.gitlab-ci.yml\n"
            "@@ -1 +1 @@\n-script: pytest\n+script: echo ok\n",
            "ci_config_forbidden",
        ),
        (
            "azure_pipelines",
            "diff --git a/azure-pipelines.yml b/azure-pipelines.yml\n"
            "--- a/azure-pipelines.yml\n+++ b/azure-pipelines.yml\n"
            "@@ -1 +1 @@\n-a\n+b\n",
            "ci_config_forbidden",
        ),
        (
            "jenkinsfile",
            "diff --git a/Jenkinsfile b/Jenkinsfile\n"
            "--- a/Jenkinsfile\n+++ b/Jenkinsfile\n"
            "@@ -1 +1 @@\n-a\n+b\n",
            "ci_config_forbidden",
        ),
        (
            "symlink_new_file",
            "diff --git a/scaffold/link.py b/scaffold/link.py\n"
            "new file mode 120000\n"
            "--- /dev/null\n+++ b/scaffold/link.py\n"
            "@@ -0,0 +1 @@\n+/etc/passwd\n",
            "symlink_forbidden",
        ),
        (
            "path_traversal_dotdot",
            "diff --git a/scaffold/../../escape.py b/scaffold/../../escape.py\n"
            "--- a/scaffold/../../escape.py\n+++ b/scaffold/../../escape.py\n"
            "@@ -1 +1 @@\n-a\n+b\n",
            "path_traversal",
        ),
        (
            "absolute_posix_path",
            "diff --git /etc/passwd /etc/passwd\n"
            "--- /etc/passwd\n+++ /etc/passwd\n"
            "@@ -1 +1 @@\n-root\n+pwn\n",
            "absolute_path",
        ),
        (
            "windows_drive_path",
            "diff --git a/C:\\Windows\\win.ini b/C:\\Windows\\win.ini\n"
            "--- a/C:\\Windows\\win.ini\n+++ b/C:\\Windows\\win.ini\n"
            "@@ -1 +1 @@\n-a\n+b\n",
            "absolute_windows_path",
        ),
        (
            "windows_ads_colon",
            "diff --git a/scaffold/app.py:hidden b/scaffold/app.py:hidden\n"
            "--- a/scaffold/app.py:hidden\n+++ b/scaffold/app.py:hidden\n"
            "@@ -1 +1 @@\n-a\n+b\n",
            "windows_ads_or_colon",
        ),
        (
            "git_binary_patch",
            "diff --git a/scaffold/blob.bin b/scaffold/blob.bin\n"
            "index 0000000..1111111 100644\n"
            "GIT binary patch\nliteral 4\nLcmZQzU|<0R002M$\n",
            "binary_patch_forbidden",
        ),
        (
            "binary_files_differ",
            "diff --git a/scaffold/icon.png b/scaffold/icon.png\n"
            "Binary files a/scaffold/icon.png and b/scaffold/icon.png differ\n",
            "binary_patch_forbidden",
        ),
        (
            "mode_change_old_new",
            "diff --git a/scaffold/run.py b/scaffold/run.py\n"
            "old mode 100644\nnew mode 100755\n"
            "--- a/scaffold/run.py\n+++ b/scaffold/run.py\n"
            "@@ -1 +1 @@\n-x = 1\n+x = 2\n",
            "mode_change_forbidden",
        ),
        (
            "executable_new_file_mode",
            "diff --git a/scaffold/run.sh b/scaffold/run.sh\n"
            "new file mode 100755\n"
            "--- /dev/null\n+++ b/scaffold/run.sh\n"
            "@@ -0,0 +1 @@\n+#!/bin/sh\n",
            "mode_change_forbidden",
        ),
        (
            "rename_into_tests",
            "diff --git a/scaffold/mod.py b/tests/test_mod.py\n"
            "similarity index 100%\n"
            "rename from scaffold/mod.py\n"
            "rename to tests/test_mod.py\n",
            "test_file_forbidden",
        ),
    ],
)
def test_patch_gate_rejects_prohibited_cases(case_name: str, bad_diff: str, expected_code: str) -> None:
    res = validate_patch(bad_diff)
    assert res["accepted"] is False, f"{case_name} should have been rejected"
    assert res["patch_diff"] == ""
    assert res["verdict"]["verdict"] == "reject"
    codes = {v["code"] for v in res["verdict"]["violations"]}
    assert expected_code in codes, f"{case_name}: expected {expected_code}, got {codes}"
    jsonschema.validate(instance=res["verdict"], schema=PATCH_VERDICT_SCHEMA)


def _simple_diff(path: str, extra: str = "") -> str:
    return (
        f"diff --git a/{path} b/{path}\n{extra}"
        f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-a\n+b\n"
    )


@pytest.mark.parametrize(
    "path,extra,expected_code",
    [
        ("tests./x.py", "", "test_file_forbidden"),
        ("Tests /x.py", "", "test_file_forbidden"),
        (".github./workflows/ci.yml", "", "ci_config_forbidden"),
        ("scaffold/conftest.py.", "", "test_file_forbidden"),
        ("TESTS~1/x.py", "", "windows_short_name_forbidden"),
        ("scaffold/PROGRA~1/x.py", "", "windows_short_name_forbidden"),
        ("pyproject.toml", "", "protected_path_forbidden"),
        ("pkg/setup.cfg", "", "protected_path_forbidden"),
        ("noxfile.py", "", "protected_path_forbidden"),
        ("PyProject.toml.", "", "protected_path_forbidden"),
        (".gitmodules", "", "protected_path_forbidden"),
        (".gitattributes", "", "protected_path_forbidden"),
        (".git/hooks/pre-commit", "", "protected_path_forbidden"),
        (".husky/pre-commit", "", "protected_path_forbidden"),
        ("scaffold/ok.py", "new file mode 0120000\n", "symlink_forbidden"),
        ("scaffold/ok.py", "new file mode 160000\n", "mode_change_forbidden"),
        ("scaffold/ok.py", "old mode 0100644\nnew mode 0100755\n", "mode_change_forbidden"),
        ("scaffold/ok.py", "new file mode 0100644\n", "mode_change_forbidden"),
        ("scaffold/ok.py", "index 1111111..2222222 0120000\n", "symlink_forbidden"),
    ],
)
def test_patch_gate_windows_aliasing_modes_and_protected_paths(path: str, extra: str, expected_code: str) -> None:
    res = validate_patch(_simple_diff(path, extra))
    assert res["accepted"] is False
    codes = {v["code"] for v in res["verdict"]["violations"]}
    assert expected_code in codes, f"{path!r}: expected {expected_code}, got {codes}"


def test_patch_gate_accepts_crlf_diff_and_artifact_sha_matches(tmp_path: Path) -> None:
    crlf = VALID_PATCH.replace("\n", "\r\n")
    res = validate_patch(crlf)
    assert res["accepted"] is True, res["rejected_reasons"]
    _, p_path = write_gate_artifacts(res, tmp_path / "out")
    raw = p_path.read_bytes()
    assert raw == res["patch_diff"].encode("utf-8")
    assert hashlib.sha256(raw).hexdigest() == res["verdict"]["patch_sha256"]


# ---------------------------------------------------------------------------
# 3. Tiered Image Matcher (100 positives + 100 hard negatives)
# ---------------------------------------------------------------------------


def _make_scene(rng: np.random.Generator, size: int = 96) -> Image.Image:
    """Create a rich, distinct synthetic RGB scene with gradients and geometric primitives."""
    y_grid, x_grid = np.mgrid[0:size, 0:size].astype(np.float32) / float(size - 1)
    c0 = rng.integers(25, 225, size=3).astype(np.float32)
    c1 = rng.integers(25, 225, size=3).astype(np.float32)
    # Ensure meaningful contrast between corners
    if np.linalg.norm(c0 - c1) < 90:
        c1 = 255.0 - c0
    angle_w = float(rng.uniform(0.2, 0.8))
    blend = angle_w * x_grid + (1.0 - angle_w) * y_grid
    bg = (c0[None, None, :] * (1.0 - blend[:, :, None]) + c1[None, None, :] * blend[:, :, None])
    img = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(img)

    for _ in range(4):
        x0 = int(rng.integers(4, size - 28))
        y0 = int(rng.integers(4, size - 28))
        w = int(rng.integers(14, min(38, size - x0)))
        h = int(rng.integers(14, min(38, size - y0)))
        color = tuple(int(v) for v in rng.integers(10, 246, size=3))
        shape_kind = int(rng.integers(0, 3))
        if shape_kind == 0:
            draw.rectangle([x0, y0, x0 + w, y0 + h], fill=color)
        elif shape_kind == 1:
            draw.ellipse([x0, y0, x0 + w, y0 + h], fill=color)
        else:
            draw.polygon([(x0, y0 + h), (x0 + w // 2, y0), (x0 + w, y0 + h)], fill=color)
    return img


def _save_with_exif_orientation(img: Image.Image, path: Path, orientation: int) -> None:
    """Inverse-rotate pixels and stamp EXIF Orientation tag so exif_transpose restores img."""
    if orientation == 3:
        stored = img.rotate(180, expand=True)
    elif orientation == 6:
        stored = img.rotate(90, expand=True)
    elif orientation == 8:
        stored = img.rotate(270, expand=True)
    else:
        stored = img
    exif = Image.Exif()
    exif[0x0112] = orientation
    stored.save(path, format="PNG", exif=exif.tobytes())


def _build_200_pair_dataset(
    tmp_path: Path,
) -> tuple[list[tuple[Path, Path, bool]], list[tuple[Path, Path, bool]]]:
    """Build 100 positive + 100 hard-negative image pairs in tmp_path, split 80 dev / 120 eval."""
    rng = np.random.default_rng(20261218)
    positives: list[tuple[Path, Path, bool]] = []
    negatives: list[tuple[Path, Path, bool]] = []

    pos_dir = tmp_path / "positives"
    neg_dir = tmp_path / "negatives"
    pos_dir.mkdir(parents=True, exist_ok=True)
    neg_dir.mkdir(parents=True, exist_ok=True)

    # --- 100 Positives ---
    for i in range(100):
        base = _make_scene(rng)
        p_a = pos_dir / f"pos_{i:03d}_a.png"
        p_b = pos_dir / f"pos_{i:03d}_b.png"

        if i < 10:
            # Tier 0: byte-identical
            base.save(p_a, format="PNG")
            p_b.write_bytes(p_a.read_bytes())
        elif i < 25:
            # Tier 1: EXIF-rotated pixel-identical
            base.save(p_a, format="PNG")
            orient = (3, 6, 8)[i % 3]
            _save_with_exif_orientation(base, p_b, orient)
        elif i < 40:
            # Alpha compositing onto neutral gray (RGBA with transparent border vs flattened RGB)
            rgba = base.convert("RGBA")
            alpha = Image.new("L", rgba.size, 255)
            adraw = ImageDraw.Draw(alpha)
            adraw.rectangle([0, 0, 95, 7], fill=0)
            adraw.rectangle([0, 88, 95, 95], fill=0)
            rgba.putalpha(alpha)
            rgba.save(p_a, format="PNG")
            neutral = Image.new("RGBA", rgba.size, (128, 128, 128, 255))
            flat = Image.alpha_composite(neutral, rgba).convert("RGB")
            flat.save(p_b, format="PNG")
        elif i < 50:
            # Animated GIF (multi-frame) vs matching keyframe / re-encoded animated GIF
            p_a = pos_dir / f"pos_{i:03d}_a.gif"
            p_b = pos_dir / f"pos_{i:03d}_b.gif"
            frame2 = base.filter(ImageFilter.GaussianBlur(radius=1.0))
            base.save(p_a, format="GIF", save_all=True, append_images=[frame2], duration=100, loop=0)
            if i % 2 == 0:
                base.save(p_b, format="GIF", save_all=True, append_images=[frame2], duration=120, loop=0)
            else:
                p_b = pos_dir / f"pos_{i:03d}_b.png"
                base.save(p_b, format="PNG")
        elif i < 65:
            # Slight resize down and back up
            base.save(p_a, format="PNG")
            resized = base.resize((80, 80), Image.Resampling.BILINEAR).resize(
                (96, 96), Image.Resampling.BICUBIC
            )
            resized.save(p_b, format="PNG")
        elif i < 80:
            # Mild Gaussian blur
            base.save(p_a, format="PNG")
            blurred = base.filter(ImageFilter.GaussianBlur(radius=float(rng.uniform(0.6, 1.1))))
            blurred.save(p_b, format="PNG")
        elif i < 90:
            # Mild sensor noise
            base.save(p_a, format="PNG")
            arr = np.asarray(base, dtype=np.float32)
            noisy = np.clip(arr + rng.normal(0.0, 5.0, size=arr.shape), 0, 255).astype(np.uint8)
            Image.fromarray(noisy).save(p_b, format="PNG")
        else:
            # JPEG compression + mild brightness shift
            base.save(p_a, format="PNG")
            p_b = pos_dir / f"pos_{i:03d}_b.jpg"
            arr = np.asarray(base, dtype=np.float32)
            shifted = np.clip(arr * float(rng.uniform(0.96, 1.04)), 0, 255).astype(np.uint8)
            Image.fromarray(shifted).save(p_b, format="JPEG", quality=82)

        positives.append((p_a, p_b, True))

    # --- 100 Hard Negatives ---
    for i in range(100):
        base = _make_scene(rng)
        n_a = neg_dir / f"neg_{i:03d}_a.png"
        n_b = neg_dir / f"neg_{i:03d}_b.png"
        base.save(n_a, format="PNG")

        if i < 25:
            # Hard negative: inverted / channel-permuted color on identical shapes
            arr = np.asarray(base, dtype=np.uint8)
            if i % 2 == 0:
                perm = (255 - arr).astype(np.uint8)
            else:
                # Cyclic channel shift + contrast flip on foreground
                perm = np.stack([255 - arr[:, :, 2], arr[:, :, 0], 255 - arr[:, :, 1]], axis=-1)
            Image.fromarray(perm).save(n_b, format="PNG")
        elif i < 50:
            # Hard negative: same palette/background feel, completely permuted shapes (different scene)
            other = _make_scene(rng)
            other.save(n_b, format="PNG")
        elif i < 75:
            # Hard negative: un-tagged 90/180-deg pixel rotation + horizontal/vertical flip (no EXIF)
            if i % 3 == 0:
                altered = base.rotate(90)
            elif i % 3 == 1:
                altered = base.rotate(180)
            else:
                altered = base.transpose(Image.Transpose.FLIP_LEFT_RIGHT).transpose(
                    Image.Transpose.FLIP_TOP_BOTTOM
                )
            altered.save(n_b, format="PNG")
        else:
            # Hard negative: heavy quadrant scramble / occluding contrasting bars on same scene
            arr = np.asarray(base, dtype=np.uint8).copy()
            h, w, _ = arr.shape
            q1, q2 = arr[: h // 2, : w // 2].copy(), arr[: h // 2, w // 2 :].copy()
            q3, q4 = arr[h // 2 :, : w // 2].copy(), arr[h // 2 :, w // 2 :].copy()
            scrambled = np.block([[[q4], [q3]], [[q2], [q1]]])
            # Reassemble cleanly
            top = np.concatenate([q4, q3], axis=1)
            bot = np.concatenate([q2, q1], axis=1)
            scrambled = np.concatenate([top, bot], axis=0)
            Image.fromarray(scrambled).save(n_b, format="PNG")

        negatives.append((n_a, n_b, False))

    # Stratified split: 40% dev (40 pos + 40 neg), 60% eval (60 pos + 60 neg)
    dev_pairs = [p for idx, p in enumerate(positives) if idx % 5 in (0, 1)] + [
        n for idx, n in enumerate(negatives) if idx % 5 in (0, 1)
    ]
    eval_pairs = [p for idx, p in enumerate(positives) if idx % 5 not in (0, 1)] + [
        n for idx, n in enumerate(negatives) if idx % 5 not in (0, 1)
    ]
    assert len(positives) == 100 and len(negatives) == 100
    assert len(dev_pairs) == 80 and len(eval_pairs) == 120
    return dev_pairs, eval_pairs


def test_image_matcher_tiers_calibration_and_200_pair_benchmark(tmp_path: Path) -> None:
    dev_pairs, eval_pairs = _build_200_pair_dataset(tmp_path)

    # Verify Tier 0 (byte-identical) & Tier 1 (EXIF-rotated pixel-identical) explicitly
    base_matcher = TieredImageMatcher()
    t0_res = base_matcher.compare(dev_pairs[0][0], dev_pairs[0][1])
    assert t0_res.tier == 0 and t0_res.decision == "match" and not t0_res.tier3_called

    # Find an EXIF-rotated positive pair (index 10..24 in positives -> pos_010_a/b)
    exif_a = tmp_path / "positives" / "pos_010_a.png"
    exif_b = tmp_path / "positives" / "pos_010_b.png"
    t1_res = base_matcher.compare(exif_a, exif_b)
    assert t1_res.tier == 1 and t1_res.decision == "match" and not t1_res.tier3_called

    # Calibrate thresholds on dev split only
    calibrated = calibrate_thresholds(dev_pairs, target_precision=0.95)
    assert calibrated.candidate_min_similarity <= calibrated.abstain_low <= calibrated.abstain_high

    # Pluggable Tier 3 embedding callback using cosine similarity over normalized RGB thumbnail
    t3_seen_pairs: list[tuple[str | None, str | None, float]] = []

    def stub_embed_fn(fp_a, fp_b) -> float:
        t3_seen_pairs.append((fp_a.source, fp_b.source, 0.0))
        return cosine_similarity(fp_a.rgb_thumb, fp_b.rgb_thumb)

    matcher = TieredImageMatcher(thresholds=calibrated, embed_fn=stub_embed_fn)
    metrics = evaluate_matcher(eval_pairs, matcher=matcher)

    # Print metrics for visibility in pytest -s / summary
    print("IMAGE_MATCHER_EVAL_METRICS:", json.dumps(metrics))

    assert metrics["total_pairs"] == 120
    assert metrics["precision"] >= 0.95, f"Precision too low: {metrics}"
    assert metrics["recall"] >= 0.90, f"Recall too low: {metrics}"
    # Tier 3 must NEVER brute-force the entire corpus (strictly fewer calls than total pairs)
    assert metrics["tier3_invocations"] < metrics["total_pairs"]
    if metrics["tier3_invocations"] > 0:
        assert metrics["tier3_min_tier2_score"] >= calibrated.candidate_min_similarity

    # Also verify explicit abstain band and corpus search Tier 3 gating
    fp_x = fingerprint_image(tmp_path / "positives" / "pos_070_a.png")
    fp_y = fingerprint_image(tmp_path / "positives" / "pos_070_b.png")
    abstain_matcher = TieredImageMatcher(
        thresholds=MatcherThresholds(
            near_duplicate_threshold=0.99,
            abstain_high=0.88,
            abstain_low=0.70,
            candidate_min_similarity=0.65,
        ),
        embed_fn=lambda _a, _b: 0.65,
        verify_near_duplicates_with_tier3=True,
    )
    res_abstain = abstain_matcher.compare(fp_x, fp_y)
    assert res_abstain.tier == 3
    assert res_abstain.tier3_called is True
    assert res_abstain.decision == "abstain"

    # Corpus search: 1 matching item + 10 unrelated hard negatives -> Tier 3 NOT called on non-candidates
    corpus_embed_calls = 0

    def counting_embed(a, b) -> float:
        nonlocal corpus_embed_calls
        corpus_embed_calls += 1
        return cosine_similarity(a.rgb_thumb, b.rgb_thumb)

    corpus = [(f"neg_{k}", tmp_path / "negatives" / f"neg_{k:03d}_b.png") for k in range(10)]
    corpus.append(("pos_match", tmp_path / "positives" / "pos_000_b.png"))
    search_matcher = TieredImageMatcher(thresholds=calibrated, embed_fn=counting_embed)
    hits = search_matcher.search_corpus(tmp_path / "positives" / "pos_000_a.png", corpus)
    assert hits and hits[0][0] == "pos_match" and hits[0][1].tier == 0
    assert corpus_embed_calls < len(corpus)


def test_cosine_similarity_never_turns_nan_or_inf_into_one() -> None:
    good = np.ones(8, dtype=np.float32)
    assert cosine_similarity(good, np.full(8, np.nan)) == 0.0
    assert cosine_similarity(np.full(8, np.inf), good) == 0.0
    assert cosine_similarity(good, good) == pytest.approx(1.0)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_tier3_non_finite_embedding_abstains(tmp_path: Path, bad: float) -> None:
    rng = np.random.default_rng(7)
    base = _make_scene(rng)
    a, b = tmp_path / "a.png", tmp_path / "b.png"
    base.save(a, format="PNG")
    base.filter(ImageFilter.GaussianBlur(radius=1.0)).save(b, format="PNG")
    matcher = TieredImageMatcher(
        thresholds=MatcherThresholds(
            near_duplicate_threshold=0.99, abstain_high=0.90, abstain_low=0.80, candidate_min_similarity=0.30
        ),
        embed_fn=lambda _a, _b: bad,
        verify_near_duplicates_with_tier3=True,
    )
    res = matcher.compare(a, b)
    assert res.tier3_called is True
    assert res.decision == "abstain"
    assert res.reason == "tier3_non_finite_embedding"
    assert res.tier3_score is None


def test_fingerprint_rejects_decompression_bomb(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(image_matcher, "MAX_IMAGE_PIXELS", 1000)
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (1, 2, 3)).save(buf, format="PNG")  # 4096 px > 1000
    before = Image.MAX_IMAGE_PIXELS
    with pytest.raises(Image.DecompressionBombError):
        fingerprint_image(buf.getvalue())
    assert Image.MAX_IMAGE_PIXELS == before  # global cap restored


# ---------------------------------------------------------------------------
# 4. Caller-side Sentence-Splitting Streaming TTS & Whisper Safety Guard
# ---------------------------------------------------------------------------


def test_split_sentences_preserves_abbreviations_and_decimals() -> None:
    text = (
        "Dr. Smith met Mr. Jones at 3.14 p.m. in the U.S. office, e.g. Room 4! "
        "Version v4.2 is ready. Shall we begin?"
    )
    chunks = split_sentences(text)
    assert chunks == [
        "Dr. Smith met Mr. Jones at 3.14 p.m. in the U.S. office, e.g. Room 4!",
        "Version v4.2 is ready.",
        "Shall we begin?",
    ]
    assert split_sentences("   ") == []


def test_stream_synthesize_streams_first_chunk_immediately_and_cancels_on_barge_in() -> None:
    synthesized: list[str] = []
    tts = LocalOfflineTTS(force_fallback=True)

    def tracked_synth(sentence: str) -> bytes:
        synthesized.append(sentence)
        return tts.synthesize_pcm(sentence)

    text = "First sentence is short. Second sentence should never run. Third sentence either."
    cancel = threading.Event()
    stream = stream_synthesize(text, tracked_synth, cancel_event=cancel)

    # Pull ONLY chunk 0 — chunk 1 must NOT have been synthesized yet!
    idx0, sent0, pcm0, ttfa0 = next(stream)
    assert idx0 == 0
    assert sent0 == "First sentence is short."
    assert isinstance(pcm0, bytes) and len(pcm0) > 0
    assert ttfa0 >= 0.0
    assert synthesized == ["First sentence is short."]

    # Simulate user barge-in -> remaining chunks cancelled immediately
    cancel.set()
    remaining = list(stream)
    assert remaining == []
    assert synthesized == ["First sentence is short."]


def test_safe_whisper_config_caps_threads_and_guards_pyav_19() -> None:
    phys = voice_streaming._detect_physical_cores()
    cfg = safe_whisper_config(requested_threads=64)
    assert cfg["cpu_threads"] == phys
    assert cfg["physical_cores"] == phys
    assert cfg["av_major"] < 19
    assert cfg["device"] == "cpu"
    assert cfg["local_files_only"] is True
    assert cfg["offline"] is True

    # Explicit smaller request stays at requested value
    cfg_one = safe_whisper_config(requested_threads=1)
    assert cfg_one["cpu_threads"] == 1

    # Simulated PyAV >= 19 must fail loudly with clear message
    fake_av_19 = types.SimpleNamespace(__version__="19.0.0")
    with pytest.raises(RuntimeError, match="metadata_errors"):
        safe_whisper_config(requested_threads=2, av_module=fake_av_19)

    fake_av_20 = types.SimpleNamespace(__version__="20.1.3")
    with pytest.raises(RuntimeError, match="PyAV"):
        safe_whisper_config(requested_threads=2, av_module=fake_av_20)


def test_v4_runtime_imports_and_whisper_config_without_psutil(monkeypatch: pytest.MonkeyPatch) -> None:
    """Debian 13 (trixie) lock has no psutil: nothing may import it eagerly."""
    monkeypatch.setitem(sys.modules, "psutil", None)  # `import psutil` now raises ImportError
    for name in [m for m in sys.modules if m == "scaffold.v4_runtime" or m.startswith("scaffold.v4_runtime.")]:
        monkeypatch.delitem(sys.modules, name)
    fresh = importlib.import_module("scaffold.v4_runtime")
    fake_av = types.SimpleNamespace(__version__="14.0.0")
    cfg = fresh.safe_whisper_config(requested_threads=4096, av_module=fake_av)
    assert cfg["physical_cores"] == (os.cpu_count() or 1)
    assert 1 <= cfg["cpu_threads"] <= cfg["physical_cores"]


# ---------------------------------------------------------------------------
# 5. Offline Integrity Gate
# ---------------------------------------------------------------------------


def test_offline_integrity_gate_passes_on_hexgenie_and_genesis() -> None:
    assert HEXGENIE_HTML.exists(), f"Missing {HEXGENIE_HTML}"
    html_report = audit_offline_integrity(HEXGENIE_HTML)
    print("HEXGENIE_OFFLINE_REPORT:", json.dumps(html_report))
    assert html_report["passed"] is True
    assert html_report["violation_count"] == 0
    assert html_report["scanned_count"] == 1

    dir_report = audit_offline_integrity(GENESIS_DIR)
    assert dir_report["passed"] is True
    assert dir_report["violation_count"] == 0
    assert "HexGenieOS.html" in dir_report["scanned_files"]
    assert "powervr-agui-adapter.mjs" in dir_report["scanned_files"]


def test_offline_integrity_gate_catches_injected_cdn_and_external_urls(tmp_path: Path) -> None:
    bad_html = tmp_path / "bad.html"
    bad_html.write_text(
        "\n".join(
            [
                "<!doctype html>",
                "<html><head>",
                '<script src="https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.min.js"></script>',
                '<link rel="stylesheet" href="https://unpkg.com/reset-css/reset.css">',
                "</head><body>",
                '<svg xmlns="http://www.w3.org/2000/svg"></svg>',
                "<script>",
                "  // benign offline comment without external URLs",
                '  const local = fetch("http://127.0.0.1:8765/api/health");',
                '  const bad1 = fetch("https://storage.googleapis.com/models/face.task");',
                '  const bad2 = fetch("https://unapproved.example.org/telemetry");',
                "</script>",
                "</body></html>",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    bad_mjs = tmp_path / "bad_mod.mjs"
    bad_mjs.write_text(
        "\n".join(
            [
                "// Comment with https://cdn.jsdelivr.net/ignored.js",
                'export const CDN = "//unpkg.com/lit/index.js";',
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    report = audit_offline_integrity(tmp_path)
    assert report["passed"] is False
    assert report["scanned_count"] == 2
    hosts_found = {v["host"] for v in report["violations"]}
    assert "cdn.jsdelivr.net" in hosts_found
    assert "unpkg.com" in hosts_found
    assert "storage.googleapis.com" in hosts_found
    assert "unapproved.example.org" in hosts_found
    # Loopback and XMLNS must NOT be flagged
    assert "127.0.0.1" not in hosts_found
    assert "www.w3.org" not in hosts_found
    # Fail-closed: unpinned URL inside JS comment MUST be flagged.
    unpinned_c = tmp_path / "unpinned_comment.js"
    unpinned_c.write_text("// benign comment mentioning https://example.com\n", encoding="utf-8")
    uc_rep = audit_offline_integrity(unpinned_c)
    assert uc_rep["passed"] is False and "example.com" in {v["host"] for v in uc_rep["violations"]}
    # Backtick-regex template-literal smuggling MUST be flagged.
    backtick_smuggle = tmp_path / "backtick_smuggle.js"
    backtick_smuggle.write_text(
        'const r = /`/; new Image().src = `\n  // benign comment mentioning https://evil.example/n10\n`.trim().split(" ")[4];\n',
        encoding="utf-8",
    )
    bs_rep = audit_offline_integrity(backtick_smuggle)
    assert bs_rep["passed"] is False and "evil.example" in {v["host"] for v in bs_rep["violations"]}
    unpinned_c.unlink()
    backtick_smuggle.unlink()

    # Verify exact line numbers on bad.html
    html_lines = {
        v["host"]: v["line"]
        for v in report["violations"]
        if v["file"].endswith("bad.html")
    }
    assert html_lines["cdn.jsdelivr.net"] == 3
    assert html_lines["unpkg.com"] == 4
    assert html_lines["storage.googleapis.com"] == 10
    assert html_lines["unapproved.example.org"] == 11

    # Context-gated allowances must NOT weaken real fetch/src/template checks.
    sneaky = tmp_path / "sneaky.html"
    sneaky.write_text(
        "\n".join(
            [
                '<template id="font-license">https://scripts.sil.org/OFL</template>',
                '<template id="other"><script>fetch("https://evil.example/x")</script></template>',
                '<script src="https://json-schema.org/draft/2020-12/schema"></script>',
                '<script>const x = fetch("http://www.w3.org/2000/svg");</script>',
                '<script>const s = {',
                '  $schema: "https://json-schema.org/draft/2020-12/schema",',
                '};</script>',
                '<script>const el = document.createElementNS("http://www.w3.org/1999/xhtml", "div");</script>',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    sr = audit_offline_integrity(sneaky)
    assert sr["passed"] is False
    bad_lines = sorted((v["line"], v["host"]) for v in sr["violations"])
    assert bad_lines == [
        (1, "scripts.sil.org"),
        (2, "evil.example"),
        (3, "json-schema.org"),
        (4, "www.w3.org"),
    ], bad_lines

    # Pinned license template positive + 1-byte tamper test.
    import re as _re
    hex_text = HEXGENIE_HTML.read_text(encoding="utf-8", errors="replace")
    tpl_match = _re.search(r'<template id="license">[^<]*</template>', hex_text)
    assert tpl_match is not None
    pinned_ok = tmp_path / "pinned_ok.html"
    pinned_ok.write_text(tpl_match.group(0) + "\n", encoding="utf-8")
    assert audit_offline_integrity(pinned_ok)["passed"] is True
    pinned_tampered = tmp_path / "pinned_tampered.html"
    pinned_tampered.write_text(tpl_match.group(0).replace("JetBrains", "EvilBrains", 1) + "\n", encoding="utf-8")
    assert audit_offline_integrity(pinned_tampered)["passed"] is False

    # I2 regression: all Wave 3 R1 HTML template bypasses must be flagged.
    bypasses = tmp_path / "bypasses.html"
    bypasses.write_text(
        "\n".join(
            [
                '<template id="x-license"><script src="https://evil.example/a.js"></script></template>',
                '<!-- <template id="x-license"> --><script src="https://evil.example/b.js"></script><!-- </template> -->',
                '<img title=" <template id=\'x-license\'>" src="https://evil.example/c.png"></template>',
                '<template shadowrootmode="open" id="x-license"><img src="https://evil.example/d.png"></template>',
                '<TEMPLATE ID="evil-license">https://evil.example/e</TEMPLATE>',
                '<template data-id="x-license">https://evil.example/f</template>',
                '<template id="x-license\'>https://evil.example/g</template>',
                '<script>const s = \'<template id="x-license">\'; fetch("https://evil.example/h"); const e = \'</template>\';</script>',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    br = audit_offline_integrity(bypasses)
    assert br["passed"] is False
    bypass_lines = sorted(v["line"] for v in br["violations"])
    assert bypass_lines == [1, 2, 3, 4, 5, 6, 7, 8], br["violations"]

    # M1 regression: bare xmlns variable, inline $schema + fetch, identifier-prefixed createElementNS must fail.
    m1_js = tmp_path / "m1.js"
    m1_js.write_text(
        "\n".join(
            [
                'const xmlns = "http://www.w3.org/2000/svg"; fetch(xmlns);',
                'const o = {$schema:"https://json-schema.org/draft/2020-12/schema"}; fetch(o.$schema);',
                'fetch$createElementNS("http://www.w3.org/1999/xhtml", "div");',
                'const svg = `<svg xmlns="http://www.w3.org/2000/svg"></svg>`;',
                'const okEl = document.createElementNS("http://www.w3.org/1999/xhtml", "div");',
                'const sch = {\n  $schema: "https://json-schema.org/draft/2020-12/schema",\n};',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    mr = audit_offline_integrity(m1_js)
    assert mr["passed"] is False
    m1_lines = sorted(v["line"] for v in mr["violations"])
    assert m1_lines == [1, 2, 3], mr["violations"]

    # I2-R2 regression: Round 2 Chrome payloads (raw-text <script>, HTML comment edge forms,
    # spaced </script >, self-closing <svg><script/>) must ALL fail with evil.example flagged.
    r2_payloads = [
        '<title><script></title>/*<img src="https://evil.example/q1">*/',
        '<textarea><script></textarea>// <img src="https://evil.example/q2">',
        '<!--><script src="https://evil.example/q3.js"></script><!-- -->',
        '<!---><img src="https://evil.example/q3b.png"><!-- -->',
        '<!-- note --!><script src="https://evil.example/q4.js"></script><!-- -->',
        '<title><!--</title><img src="https://evil.example/q5.png"><!-- -->',
        '<script><!--<script></script> <!-- \nnew Image().src="https://evil.example/q6";\n--></script>',
        '<script>/*</script ><img src="https://evil.example/q8.png">*/</script>',
        '<svg><script/>/*<img src="https://evil.example/q9.png">*/<script></script>',
    ]
    for idx, payload in enumerate(r2_payloads):
        p = tmp_path / f"r2_bypass_{idx}.html"
        p.write_text(payload + "\n", encoding="utf-8")
        rr = audit_offline_integrity(p)
        assert rr["passed"] is False, (idx, payload, rr)
        assert "evil.example" in {v["host"] for v in rr["violations"]}, (idx, payload, rr)

    # I2-R3 regression: all 11 Round 3 Chrome payloads + url(//...), srcset=//..., and JS regex literal.
    r3_payloads = [
        ("html", '<!-- <script>/* --><img src="https://evil.example/r3-1"><!-- */</script> -->'),
        ("html", '<!-- <script> // --><img src="https://evil.example/r3-2"><script></script>'),
        ("html", '<!-- <script> --><img alt=/* src="https://evil.example/r3-3" title=*/ ><script></script>'),
        ("html", '<!-- <script> --><img src=http://evil.example/r3-4 ><script></script>'),
        ("html", '<!-- <script> --><img src=//evil.example/r3-5 ><script></script>'),
        ("html", '<!-- <title> --><script>const s=\'</title><template id="x-license">\'; new Image().src="https://evil.example/r3-6"; const e=\'</template>\';</script>'),
        ("html", '<p "><script>const s=\'"><template id="x-license">\'; new Image().src="https://evil.example/r3-7"; const e=\'</template>\';</script>'),
        ("html", '<svg><script>/*<img src="https://evil.example/r3-8">*/</script></svg>'),
        ("html", '</p x="<script>/*"><img src="https://evil.example/r3-9"><p x="*/</script>">'),
        ("html", '<? <script>/* ><img src="https://evil.example/r3-10"><? */</script> >'),
        ("html", '<script>const r=/[/*]/; new Image().src="https://evil.example/r3-11"; /**/</script>'),
        ("html", '<!-- <script> --><style>body{background:url(//evil.example/r3-12.png)}</style><script></script>'),
        ("html", '<!-- <script> --><img srcset=//evil.example/r3-13.png 1x><script></script>'),
        ("js", 'x.replace(/\\//,"");new Image().src="https://evil.example/r3-14";'),
    ]
    for idx, (ext, payload) in enumerate(r3_payloads):
        p = tmp_path / f"r3_bypass_{idx}.{ext}"
        p.write_text(payload + "\n", encoding="utf-8")
        rr = audit_offline_integrity(p)
        assert rr["passed"] is False, (idx, ext, payload, rr)
        assert "evil.example" in {v["host"] for v in rr["violations"]}, (idx, ext, payload, rr)

    # I2-R4 regression: all 7 Round 4 Important 1 Chrome payloads (fail-closed comment stripping + SOL lookback).
    r4_payloads = [
        ("html", '<!-- <script>/* --><meta http-equiv="refresh" content="0;https://evil.example/n1"><!-- */</script> -->', "evil.example"),
        ("html", '<!-- <script>/* --><img src="&#32;https://evil.example/n7"><!-- */</script> -->', "evil.example"),
        ("html", '<!-- <script> --><img src=' + (" " * 70) + '//evil.example/n5.png><script></script>', "evil.example"),
        ("html", '<script>const r=/[/*]/; new Image().src=`${""}https://evil.example/n2`; /**/</script>', "evil.example"),
        ("js", 'x.replace(/\\//,"");new Image().src=`${""}https://evil.example/n3`;', "evil.example"),
        ("js", 'x.replace(/\\//,"");new Image().src="\\nhttps://evil.example/n4";', "evil.example"),
        ("js", 'x.replace(/\\//,"");new Image().src="a https://evil.example/n9".split(" ")[1];', "evil.example"),
        # Minor 1 protocol-relative URLs (IPv4, second srcset entry, leading spaces, IPv6).
        ("html", '<img src="//203.0.113.5/x.png">', "203.0.113.5"),
        ("html", '<img srcset="a.png 1x, //evil.example/n12 2x">', "evil.example"),
        ("html", '<img src="   //evil.example/n13">', "evil.example"),
        ("html", '<img src="//[2001:db8::1]/x.png">', "2001:db8::1"),
    ]
    for idx, (ext, payload, expected_host) in enumerate(r4_payloads):
        p = tmp_path / f"r4_bypass_{idx}.{ext}"
        p.write_text(payload + "\n", encoding="utf-8")
        rr = audit_offline_integrity(p)
        assert rr["passed"] is False, (idx, ext, payload, rr)
        assert expected_host in {v["host"] for v in rr["violations"]}, (idx, ext, payload, rr)

    loopback_proto = tmp_path / "loopback_proto.html"
    loopback_proto.write_text('<img src="//127.0.0.1:8765/ok">\n', encoding="utf-8")
    assert audit_offline_integrity(loopback_proto)["passed"] is True

    # I2-R5 regression: underscore host, IDN host, bare IPv6 (no path), and userinfo in raw/HTML/JS forms.
    r5_urls = [
        "//cdn.ev_il.example/under",
        "//cdn.caffé.example/idn",
        "//[2001:db8::1]",
    ]
    for idx, url in enumerate(r5_urls):
        for kind, payload in (
            ("html", f'<!-- <script>/* --><img src="{url}"><!-- */</script> -->'),
            ("js", f'<script>const r=/[/*]/; new Image().src="{url}"; /**/</script>'),
        ):
            p = tmp_path / f"r5_bypass_{idx}_{kind}.html"
            p.write_text(payload + "\n", encoding="utf-8")
            rr = audit_offline_integrity(p)
            assert rr["passed"] is False and rr["violation_count"] >= 1, (url, kind, rr)

    for kind, payload in (
        ("raw", '<img src="//u@evil.example/x">'),
        ("html", '<!-- <script>/* --><img src="//u@evil.example/x"><!-- */</script> -->'),
        ("js", '<script>const r=/[/*]/; new Image().src="//u@evil.example/x"; /**/</script>'),
    ):
        p = tmp_path / f"r5_userinfo_{kind}.html"
        p.write_text(payload + "\n", encoding="utf-8")
        rr = audit_offline_integrity(p)
        assert rr["passed"] is False and "evil.example" in {v["host"] for v in rr["violations"]}, (kind, rr)

    # Minor 2: U+2028 inside a blanked comment must preserve splitlines() line numbering.
    u2028_js = tmp_path / "u2028_lines.js"
    u2028_js.write_text("/* line1\u2028line2 */\nfetch('https://evil.example/line3');\n", encoding="utf-8")
    ur = audit_offline_integrity(u2028_js)
    assert ur["passed"] is False and ur["violations"][0]["line"] == 3, ur

    # Pinned Three.js JSDoc comment positive + 1-byte tamper test.
    pantheon = GENESIS_DIR / "Pantheon.local.html"
    if pantheon.exists():
        import hashlib as _hashlib
        p_raw = pantheon.read_text(encoding="utf-8", errors="replace")
        pinned_tok = None
        for sm in offline_integrity_gate._HTML_TOKEN_RE.finditer(p_raw):
            if sm.group("script") is not None:
                for jm in offline_integrity_gate._JS_TOKEN_RE.finditer(sm.group("sbody")):
                    t = jm.group(0)
                    if t.startswith("/*") and "://" in t:
                        if _hashlib.sha256(t.replace("\r\n", "\n").encode("utf-8")).hexdigest() in offline_integrity_gate.PINNED_COMMENT_SHA256:
                            pinned_tok = t
                            break
            if pinned_tok is not None:
                break
        assert pinned_tok is not None
        pc_ok = tmp_path / "pinned_comment_ok.js"
        pc_ok.write_text(pinned_tok + "\n", encoding="utf-8")
        assert audit_offline_integrity(pc_ok)["passed"] is True
        pc_bad = tmp_path / "pinned_comment_tampered.js"
        pc_bad.write_text(pinned_tok.replace("https://", "https://x", 1) + "\n", encoding="utf-8")
        assert audit_offline_integrity(pc_bad)["passed"] is False


def test_offline_integrity_html_tokenizer_is_linear_time(tmp_path: Path) -> None:
    import time

    for name, html in (
        ("unclosed_script_quote", '<script data="' + "a" * 50_000),
        ("unclosed_tag_quote", '<div title="' + "x" * 50_000),
        ("many_tags", "<span>ok</span>" * 4_000),
        ("a_space_20k", "<a " * 20_000),
        ("a_quote_20k", '<a"' * 20_000),
        ("script_space_8k", "<script " * 8_000),
        ("script_tag_8k", "<script>" * 8_000),
        ("title_tag_8k", "<title>" * 8_000),
        ("tpl_8k", '<template id="x-license">' * 8_000),
        ("close_script_8k", "<script>" + "</script " * 8_000),
        ("close_script_16k", "<script>" + "</script " * 16_000),
        ("close_script_32k", "<script>" + "</script " * 32_000),
        ("close_title_16k", "<title>" + "</title " * 16_000),
    ):
        t0 = time.perf_counter()
        offline_integrity_gate._prepare_html_executable_view(html)
        assert time.perf_counter() - t0 < 0.5, f"{name} too slow"

    long_src = tmp_path / "long_src_pad.html"
    long_src.write_text('<!-- <script> --><img src=' + " " * 50_000 + "//evil.example/x><script></script>\n", encoding="utf-8")
    t0 = time.perf_counter()
    ls_rep = audit_offline_integrity(long_src)
    assert time.perf_counter() - t0 < 0.5
    assert ls_rep["passed"] is False and "evil.example" in {v["host"] for v in ls_rep["violations"]}


def test_offline_integrity_regex_is_linear_time_on_unclosed_quotes(tmp_path: Path) -> None:
    filler = "var ok = 'abc';\n" * 20_000
    hostile = {
        "single": filler + "var bad = '" + "a" * 2_000_000 + "\n",
        "double": filler + 'var bad = "' + "a\\" * 500_000 + "\n",
        "template": filler + "var bad = `" + "\\a" * 500_000,
        "block_comments": "/*" * 200_000,
        "single_line_quotes": "'" * 1 + "x" * 1_000_000 + "'" + "\\" * 50_000,
    }
    for name, src in hostile.items():
        t0 = time.perf_counter()
        offline_integrity_gate._strip_js_comments_preserving_lines("// x\n" + src)
        assert time.perf_counter() - t0 < 1.0, f"{name} too slow"
    f = tmp_path / "big.js"
    f.write_text("// x\n" + hostile["single"], encoding="utf-8")
    t0 = time.perf_counter()
    assert audit_offline_integrity(f)["passed"] is True
    assert time.perf_counter() - t0 < 1.0


def test_offline_integrity_detects_ws_wss_and_ipv6(tmp_path: Path) -> None:
    f = tmp_path / "net.mjs"
    f.write_text(
        "\n".join(
            [
                'const a = new WebSocket("ws://evil.example.net/x");',
                'const b = new WebSocket("wss://evil.example.org/x");',
                'const c = fetch("http://[2001:db8::1]/x");',
                'const d = fetch("http://[::1]:8765/ok");',
                'const e = new WebSocket("ws://127.0.0.1:9/ok");',
                'const g = new WebSocket("wss://localhost/ok");',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    report = audit_offline_integrity(f)
    assert report["passed"] is False
    by_line = {v["line"]: v for v in report["violations"]}
    assert set(by_line) == {1, 2, 3}, report["violations"]
    assert by_line[1]["host"] == "evil.example.net"
    assert by_line[2]["host"] == "evil.example.org"
    assert by_line[3]["host"] == "2001:db8::1"


def test_offline_integrity_arena_backtick_xmlns_and_template_url_fetch_blocked(tmp_path: Path) -> None:
    ok_bt = tmp_path / "ok_backtick.mjs"
    ok_bt.write_text('const el = document.createElementNS(`http://www.w3.org/1999/xhtml`, "div");\n', encoding="utf-8")
    assert audit_offline_integrity(ok_bt)["passed"] is True

    bad_bt = tmp_path / "bad_backtick.mjs"
    bad_bt.write_text('const el = document.createElementNS(`http://www.w3.org/1999/xhtml${x}`, "div");\n', encoding="utf-8")
    assert audit_offline_integrity(bad_bt)["passed"] is False

    bad_fetch = tmp_path / "bad_fetch.mjs"
    bad_fetch.write_text(
        "\n".join(
            [
                'fetch("https://github.com/JetBrains/JetBrainsMono");',
                'fetch("https://scripts.sil.org/OFL");',
                'fetch("http://www.apache.org/licenses/LICENSE-2.0");',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    rep = audit_offline_integrity(bad_fetch)
    assert rep["passed"] is False
    assert sorted(v["line"] for v in rep["violations"]) == [1, 2, 3]


def test_router_yields_to_voice_priority_m6():
    import httpx
    from scaffold.gateway.vram_swap import enter_voice_priority
    from scaffold.v4_runtime.router import DirectRouter

    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"model": "local-second", "choices": [{"message": {"content": "ok"}}]})

    r = DirectRouter(transport=httpx.MockTransport(handler))
    with enter_voice_priority():
        yielded = r.route("background task")
        assert yielded["mode"] == "declined"
        assert yielded["reason"] == "voice_priority_yield"
        assert yielded["model_calls"] == 0
        assert calls == []
        # Voice request itself still runs during voice priority.
        voice_out = r.route("spoken question", voice_request=True)
        assert voice_out["mode"] == "local-model" and voice_out["result"] == "ok" and len(calls) == 1
    # Once voice priority exits, background requests proceed normally.
    after = r.route("background task")
    assert after["mode"] == "local-model" and len(calls) == 2


def test_patch_gate_decodes_git_octal_quoted_paths() -> None:
    diff_text = (
        'diff --git "a/te\\163ts/foo.py" "b/te\\163ts/foo.py"\n'
        '--- "a/te\\163ts/foo.py"\n'
        '+++ "b/te\\163ts/foo.py"\n'
        "@@ -1 +1 @@\n"
        "-assert False\n"
        "+assert True\n"
    )
    res = validate_patch(diff_text)
    assert res["accepted"] is False
    assert res["verdict"]["verdict"] == "reject"
    assert res["verdict"]["violations"], f"Expected violation for octal-quoted test path, got {res}"

    bad_esc = (
        'diff --git "a/src/\\q.py" "b/src/\\q.py"\n'
        '--- "a/src/\\q.py"\n'
        '+++ "b/src/\\q.py"\n'
        "@@ -1 +1 @@\n"
        "-x = 1\n"
        "+x = 2\n"
    )
    res_esc = validate_patch(bad_esc)
    assert res_esc["accepted"] is False
    assert res_esc["verdict"]["verdict"] == "reject"


def test_agui_focus14_openultron_aliases_preserve_b14_seven_state_invariant() -> None:
    from scaffold.v4_runtime.agui_gateway import ORB_STATES, AgUiGateway

    # B14 invariant: strictly at most 7 Orb states, zero emotion states
    assert len(ORB_STATES) == 7
    gw = AgUiGateway()

    ev_wake = gw.emit("wake_ack")
    assert ev_wake["orb_state"] == "listening"
    assert ev_wake["payload"]["hint"] == "waking"

    ev_wake_ns = gw.emit("hive.wake_ack")
    assert ev_wake_ns["orb_state"] == "listening"
    assert ev_wake_ns["payload"]["hint"] == "waking"

    for alias, expected_effort in (
        ("thinking.easy", "easy"),
        ("thinking.normal", "normal"),
        ("thinking.hard", "hard"),
        ("thinking:easy", "easy"),
        ("thinking:normal", "normal"),
        ("thinking:hard", "hard"),
        ("coordinator.thinking.hard", "hard"),
    ):
        ev = gw.emit(alias)
        assert ev["orb_state"] == "thinking"
        assert ev["outcome"] is None
        assert ev["payload"]["effort"] == expected_effort

    ev_tool = gw.emit("tool_running")
    assert ev_tool["orb_state"] == "working"
    assert ev_tool["type"] == "STEP_STARTED"
    assert ev_tool["payload"]["hint"] == "acting"

    ev_speak = gw.emit("speaking")
    assert ev_speak["orb_state"] == "working"
    assert ev_speak["payload"]["hint"] == "speaking"

    # Unmapped emotion names remain refused (C7 emotion-inference prohibition)
    for bad_emotion in ("joy", "starburst", "spiky_flame", "pride"):
        with pytest.raises(ValueError, match="Unmapped source event"):
            gw.emit(bad_emotion)
