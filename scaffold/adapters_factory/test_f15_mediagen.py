"""Pytest suite for Focus 15 Wave 1 — Lane 3 (Generative Image/Video Router & Bridge Spec)."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import threading
import time
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
import httpx
import pytest

from scaffold.adapters_factory import f15_mediagen as mg
from scaffold.adapters_factory.media_3d import ComfyUIConnector, ComfyUIOfflineError
from scaffold.coordinator.routes_f15_mediagen import build_router
from scaffold.gateway import vram_swap


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class _FakeComfyConnector:
    def __init__(self, *, reachable: bool = False, reason: str = "unreachable:ConnectionRefusedError"):
        self.reachable = reachable
        self.reason = reason
        self.base_url = "http://127.0.0.1:8188"
        self.calls: list[dict[str, Any]] = []

    def probe_health(self) -> dict[str, Any]:
        if not self.reachable:
            return {
                "reachable": False,
                "fail_closed": True,
                "reason": self.reason,
                "base_url": self.base_url,
                "repo_present": False,
                "license": "GPL-3.0",
            }
        return {
            "reachable": True,
            "fail_closed": False,
            "base_url": self.base_url,
            "repo_present": True,
            "license": "GPL-3.0",
            "system_stats": {"system": {"ram_free": 12345}},
        }

    def submit_prompt(self, workflow_graph: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(workflow_graph)
        return {
            "status": "completed",
            "completed": True,
            "response": {"prompt_id": "mock-prompt-001"},
            "license": "GPL-3.0",
        }

    def run_workflow(self, workflow_graph: dict[str, Any], **_kw: Any) -> dict[str, Any]:
        raise AssertionError("run_workflow must never be called inside an already-open exclusive_gpu_session")


def _make_test_app(
    tmp_path: Path,
    *,
    guest: bool = False,
    stopped: bool = False,
    offline: bool = False,
    comfy_connector: Any = None,
    platform_name: str | None = None,
    gpu_session_fn: Any = None,
) -> tuple[FastAPI, dict[str, Any]]:
    ws = tmp_path / "workspace"
    ws.mkdir(parents=True, exist_ok=True)
    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    state = {"guest": guest, "stopped": stopped, "offline": offline}

    def _check_origin(request: Request) -> None:
        origin = request.headers.get("origin")
        if origin and not origin.startswith("http://127.0.0.1"):
            raise HTTPException(status_code=403, detail="Origin refused")

    def _check_token(request: Request) -> None:
        tok = request.headers.get("x-hg-token")
        if tok == "user-token":
            request.state.actor = "user"
            return
        if tok == "hive-token":
            request.state.actor = "hive"
            return
        raise HTTPException(status_code=401, detail="Invalid or missing token")

    def _require_user_actor(request: Request, detail: str) -> None:
        if getattr(request.state, "actor", "hive") != "user":
            raise HTTPException(status_code=403, detail=detail)

    ctx: dict[str, Any] = {
        "check_origin": _check_origin,
        "check_token": _check_token,
        "require_user_actor": _require_user_actor,
        "is_guest": lambda: state["guest"],
        "is_stopped": lambda: state["stopped"],
        "offline_switch": lambda: state["offline"],
        "workspace_root": ws,
        "state_dir": state_dir,
        "comfy_connector": comfy_connector or _FakeComfyConnector(reachable=False),
        "platform_name": platform_name,
        "gpu_session_fn": gpu_session_fn,
    }
    app = FastAPI()
    app.include_router(build_router(ctx))
    return app, {"ws": ws, "state_dir": state_dir, "state": state}


# ---------------------------------------------------------------------------
# Metadata & B3 Bridge Spec
# ---------------------------------------------------------------------------

def test_module_metadata_constants():
    assert mg.HANDSFREE_LEVEL == "H1"
    assert mg.CHARTER_SECTION == "Focus15-MediaGen"
    assert mg.DATA_CLASS_MAX == "P1"
    assert mg.REGISTRY_ENTRY == "f15.mediagen"


def test_mediagen_bridge_spec_contract():
    spec = mg.mediagen_bridge_spec()
    assert spec["service_name"] == "hexgenie-mediagen-bridge"
    assert spec["coordinator_sockets_required"] == 0
    assert spec["listen"] == "unix:/run/hexgenie/mediagen-bridge.sock"
    assert spec["upstream_allowlist"] == ["127.0.0.1:8188"]
    assert spec["apparmor_transition"] == "Px -> /usr/libexec/hexgenie/hexgenie-mediagen-bridge"
    assert "Px" in spec["apparmor_profile"]
    assert spec["nftables_egress_default"] == "drop"
    assert spec["nftables_allow"] == ["127.0.0.1:8188"]
    assert spec["offline_switch_kills"] is True


# ---------------------------------------------------------------------------
# A6.7 Consent Store
# ---------------------------------------------------------------------------

def test_consent_store_lifecycle_and_fail_closed_checks(tmp_path: Path):
    now = [1_700_000_000.0]
    store = mg.A67ConsentStore(tmp_path / "state", clock=lambda: now[0])
    assert (tmp_path / "state" / mg.CONSENT_DB_NAME).is_file()

    h1 = _sha256("alice-consent-v1")
    h2 = _sha256("alice-consent-v2")

    # Register valid image_likeness consent
    reg = store.register_consent(
        "alice",
        h1,
        "Alice Owner",
        "image_likeness",
        expires_at=now[0] + 600.0,
    )
    assert reg["subject_id"] == "alice"
    assert reg["consent_sha256"] == h1
    assert reg["revoked"] is False
    assert reg["status"] == "active"

    # Idempotent re-register with identical hash & scope succeeds
    again = store.register_consent("alice", h1, "Alice Owner", "image_likeness", expires_at=now[0] + 600.0)
    assert again["consent_sha256"] == h1

    # Duplicate subject with conflicting hash refused
    with pytest.raises(mg.MediaGenError, match="conflicting consent_sha256"):
        store.register_consent("alice", h2, "Alice Owner", "image_likeness")

    # Duplicate subject with conflicting scope refused
    with pytest.raises(mg.MediaGenError, match="conflicting scope"):
        store.register_consent("alice", h1, "Alice Owner", "voice_likeness")

    # Invalid hash / scope / empty signer rejected
    with pytest.raises(mg.MediaGenError):
        store.register_consent("bob", "not-hex", "Bob", "image_likeness")
    with pytest.raises(mg.MediaGenError):
        store.register_consent("bob", h2, "Bob", "invalid_scope")
    with pytest.raises(mg.MediaGenError):
        store.register_consent("bob", h2, "   ", "image_likeness")

    # Verify happy path
    ok = store.verify_consent("alice", h1, "image_likeness")
    assert ok["valid"] is True

    # Tampered hash fails closed
    with pytest.raises(mg.ConsentRequiredError, match="mismatch"):
        store.verify_consent("alice", h2, "image_likeness")

    # Scope mismatch fails closed
    with pytest.raises(mg.ConsentRequiredError, match="scope mismatch"):
        store.verify_consent("alice", h1, "voice_likeness")

    # Expiry fails closed
    now[0] += 601.0
    with pytest.raises(mg.ConsentRequiredError, match="expired"):
        store.verify_consent("alice", h1, "image_likeness")

    # Register all_likeness consent for Bob and verify revocation
    store.register_consent("bob", h2, "Bob Signer", "all_likeness")
    assert store.verify_consent("bob", h2, "voice_likeness")["valid"] is True
    revoked = store.revoke_consent("bob", h2)
    assert revoked["revoked"] is True
    assert revoked["status"] == "revoked"
    with pytest.raises(mg.ConsentRequiredError, match="revoked"):
        store.verify_consent("bob", h2, "voice_likeness")

    # Duplicate register cannot silently un-revoke
    still_revoked = store.register_consent("bob", h2, "Bob Signer", "all_likeness", revoked=False)
    assert still_revoked["revoked"] is True

    # list_consents returns sanitized metadata only
    listed = store.list_consents()
    assert len(listed) == 2
    assert {r["subject_id"] for r in listed} == {"alice", "bob"}
    assert {r["status"] for r in listed} == {"expired", "revoked"}


# ---------------------------------------------------------------------------
# MediaGenRouter: Likeness Heuristic, Offline SVG, ComfyUI, VRAM Gate, Wan2GP
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "prompt",
    [
        "A cinematic portrait of Jane Doe",
        "Render the face of my coworker smiling",
        "Please clone voice from this recording",
        "Exact likeness of a public figure",
        "Create a deepfake reaction video",
        "Photo of a real person in a cafe",
    ],
)
def test_likeness_keyword_heuristic_triggers_consent_required(tmp_path: Path, prompt: str):
    router = mg.MediaGenRouter(
        state_dir=tmp_path / "state",
        comfy_connector=_FakeComfyConnector(reachable=False),
    )
    with pytest.raises(mg.ConsentRequiredError):
        router.generate({"prompt": prompt, "backend": "offline_svg"}, tmp_path / "ws")


def test_offline_svg_generates_real_pillow_and_svg_files(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    router = mg.MediaGenRouter(
        state_dir=tmp_path / "state",
        comfy_connector=_FakeComfyConnector(reachable=False),
    )
    res = router.generate(
        {
            "prompt": "Minimalist geometric sunrise over calm ocean waves",
            "backend": "offline_svg",
            "output_dir": "covers",
            "variations": 2,
            "size": [320, 200],
        },
        ws,
    )
    assert res["ok"] is True
    assert res["backend_used"] == "offline_svg"
    assert res["gpu_used"] is False
    assert res["paid_usd"] == 0.0
    assert len(res["assets"]) == 2
    for asset in res["assets"]:
        png_path = Path(asset["png_path"])
        svg_path = Path(asset["svg_path"])
        assert png_path.is_file() and png_path.stat().st_size > 0
        assert svg_path.is_file() and "<svg" in svg_path.read_text(encoding="utf-8")
        assert png_path.resolve().is_relative_to(ws.resolve())


def test_comfyui_unreachable_fallback_vs_fail_closed(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    router = mg.MediaGenRouter(
        state_dir=tmp_path / "state",
        comfy_connector=_FakeComfyConnector(reachable=False, reason="unreachable:ConnectionRefusedError"),
    )
    fb = router.generate(
        {"prompt": "Abstract synthwave skyline", "backend": "comfyui", "contains_person_or_voice": False},
        ws,
        allow_fallback=True,
    )
    assert fb["backend_used"] == "offline_svg_fallback"
    assert fb["fallback_reason"] == "unreachable:ConnectionRefusedError"
    assert fb["gpu_used"] is False
    assert fb["paid_usd"] == 0.0
    assert len(fb["assets"]) >= 1

    with pytest.raises(ComfyUIOfflineError):
        router.generate(
            {"prompt": "Abstract synthwave skyline", "backend": "comfyui", "contains_person_or_voice": False},
            ws,
            allow_fallback=False,
        )


def test_comfyui_reachable_enters_exclusive_gpu_session(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    comfy = _FakeComfyConnector(reachable=True)
    router = mg.MediaGenRouter(state_dir=tmp_path / "state", comfy_connector=comfy)

    events: list[tuple[str, str]] = []

    @contextlib.contextmanager
    def _fake_gpu_session(target_model: str, **_kw: Any):
        events.append(("enter", target_model))
        try:
            yield {"target_model": target_model, "voice_slice_preserved": True}
        finally:
            events.append(("exit", target_model))

    res = router.generate(
        {
            "prompt": "Neon botanical conservatory",
            "backend": "comfyui",
            "contains_person_or_voice": False,
            "workflow_graph": {"1": {"class_type": "CLIPTextEncode"}},
        },
        ws,
        gpu_session_fn=_fake_gpu_session,
    )
    assert res["ok"] is True
    assert res["backend_used"] == "comfyui"
    assert res["gpu_used"] is True
    assert res["paid_usd"] == 0.0
    assert res["vram_session_entered"] is True
    assert res["voice_slice_preserved"] is True
    assert events == [("enter", "comfyui-mediagen"), ("exit", "comfyui-mediagen")]
    assert len(comfy.calls) == 1


def test_wan2gp_refused_on_linux_guest_and_confined_on_win32(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    conn = mg.Wan2GPConnector(repo_path=tmp_path / "missing_wan2gp")

    lin_info = conn.inspect_installation(platform_name="linux")
    assert lin_info["license"] == "WanGP Community License 2.0"
    assert lin_info["pinned_commit"] == "f76ef2b"
    assert lin_info["host_only"] is True
    assert lin_info["never_in_os_image"] is True
    assert lin_info["allowed_on_platform"] is False

    with pytest.raises(mg.GuestLicenseRefusedError):
        conn.build_job_plan("ocean waves", "out", ws, platform_name="linux")

    # Protected directory refused on win32
    with pytest.raises(PermissionError):
        conn.build_job_plan("ocean waves", "b2/private", ws, platform_name="win32")

    # Router refuses wan2gp on non-win32 even with allow_fallback=True
    router = mg.MediaGenRouter(state_dir=tmp_path / "state", wan2gp_connector=conn, platform_name="linux")
    with pytest.raises(mg.GuestLicenseRefusedError):
        router.generate(
            {"prompt": "ocean waves", "backend": "wan2gp", "contains_person_or_voice": False},
            ws,
            allow_fallback=True,
        )

    # On win32 with confined output, dry-run plan succeeds
    plan = conn.build_job_plan("ocean waves", "wan_out", ws, platform_name="win32")
    assert plan["dry_run"] is True
    assert plan["executed"] is False
    assert plan["host_only"] is True
    assert plan["paid_usd"] == 0.0
    assert Path(plan["output_dir"]).resolve().is_relative_to(ws.resolve())


# ---------------------------------------------------------------------------
# FastAPI TestClient: All 6 Routes + Security Gates
# ---------------------------------------------------------------------------

def test_router_all_6_routes_and_security_gates(tmp_path: Path):
    comfy = _FakeComfyConnector(reachable=False)
    app, env = _make_test_app(tmp_path, comfy_connector=comfy, offline=False)
    state = env["state"]
    client = TestClient(app)

    user_hdrs = {"x-hg-token": "user-token", "origin": "http://127.0.0.1:8765"}
    hive_hdrs = {"x-hg-token": "hive-token", "origin": "http://127.0.0.1:8765"}
    bad_origin = {"x-hg-token": "user-token", "origin": "https://evil.example"}

    # Auth gates
    assert client.get("/api/f15/mediagen/status").status_code == 401
    assert client.get("/api/f15/mediagen/status", headers=bad_origin).status_code == 403
    assert client.get("/api/f15/mediagen/bridge-spec").status_code == 401

    # 1. GET /status
    r_status = client.get("/api/f15/mediagen/status", headers=user_hdrs)
    assert r_status.status_code == 200
    assert r_status.json()["handsfree_level"] == "H1"
    assert r_status.json()["charter_section"] == "Focus15-MediaGen"
    assert r_status.json()["registry_entry"] == "f15.mediagen"

    # 2. GET /bridge-spec
    r_bridge = client.get("/api/f15/mediagen/bridge-spec", headers=user_hdrs)
    assert r_bridge.status_code == 200
    assert r_bridge.json()["coordinator_sockets_required"] == 0
    assert r_bridge.json()["service_name"] == "hexgenie-mediagen-bridge"

    consent_hash = _sha256("signed-consent-alice")

    # 3. POST /consent/register
    r_reg = client.post(
        "/api/f15/mediagen/consent/register",
        json={
            "subject_id": "alice",
            "consent_sha256": consent_hash,
            "signer_label": "Alice",
            "scope": "image_likeness",
        },
        headers=user_hdrs,
    )
    assert r_reg.status_code == 200
    assert r_reg.json()["consent"]["status"] == "active"

    # 4. GET /consents
    r_list = client.get("/api/f15/mediagen/consents", headers=user_hdrs)
    assert r_list.status_code == 200
    assert r_list.json()["count"] == 1

    # 5. POST /generate missing consent for likeness -> 403
    r_no_consent = client.post(
        "/api/f15/mediagen/generate",
        json={"prompt": "Portrait of Alice in studio light", "backend": "offline_svg"},
        headers=user_hdrs,
    )
    assert r_no_consent.status_code == 403

    # POST /generate with valid consent -> 200
    r_with_consent = client.post(
        "/api/f15/mediagen/generate",
        json={
            "prompt": "Portrait of Alice in studio light",
            "backend": "offline_svg",
            "output_dir": "portraits",
            "subject_id": "alice",
            "consent_sha256": consent_hash,
            "consent_scope": "image_likeness",
            "variations": 1,
        },
        headers=user_hdrs,
    )
    assert r_with_consent.status_code == 200
    assert r_with_consent.json()["consent_verified"] is True
    assert r_with_consent.json()["paid_usd"] == 0.0

    # ComfyUI offline with allow_fallback=False -> 503
    r_503 = client.post(
        "/api/f15/mediagen/generate",
        json={
            "prompt": "Abstract marble sculpture",
            "backend": "comfyui",
            "contains_person_or_voice": False,
            "allow_fallback": False,
        },
        headers=user_hdrs,
    )
    assert r_503.status_code == 503

    # 6. POST /consent/revoke -> 200, subsequent likeness generate -> 403
    r_rev = client.post(
        "/api/f15/mediagen/consent/revoke",
        json={"subject_id": "alice", "consent_sha256": consent_hash},
        headers=user_hdrs,
    )
    assert r_rev.status_code == 200
    assert r_rev.json()["consent"]["revoked"] is True

    r_after_rev = client.post(
        "/api/f15/mediagen/generate",
        json={
            "prompt": "Portrait of Alice in studio light",
            "backend": "offline_svg",
            "subject_id": "alice",
            "consent_sha256": consent_hash,
            "consent_scope": "image_likeness",
        },
        headers=user_hdrs,
    )
    assert r_after_rev.status_code == 403

    # Security gates: M3 actor (403), Guest seal (403), STOP latch (423)
    mutating_reqs = [
        (
            "/api/f15/mediagen/consent/register",
            {"subject_id": "carol", "consent_sha256": _sha256("carol"), "signer_label": "Carol", "scope": "image_likeness"},
        ),
        ("/api/f15/mediagen/consent/revoke", {"subject_id": "alice", "consent_sha256": consent_hash}),
        ("/api/f15/mediagen/generate", {"prompt": "Geometric poster", "backend": "offline_svg"}),
    ]

    # M3 actor refused (403)
    assert client.get("/api/f15/mediagen/consents", headers=hive_hdrs).status_code == 403
    for url, payload in mutating_reqs:
        assert client.post(url, json=payload, headers=hive_hdrs).status_code == 403

    # Guest mode refused (403)
    state["guest"] = True
    assert client.get("/api/f15/mediagen/consents", headers=user_hdrs).status_code == 403
    for url, payload in mutating_reqs:
        assert client.post(url, json=payload, headers=user_hdrs).status_code == 403
    state["guest"] = False

    # STOP latch refused (423)
    state["stopped"] = True
    for url, payload in mutating_reqs:
        assert client.post(url, json=payload, headers=user_hdrs).status_code == 423
    state["stopped"] = False


def test_router_wan2gp_linux_guest_returns_403(tmp_path: Path):
    app, _env = _make_test_app(tmp_path, platform_name="linux", offline=False)
    client = TestClient(app)
    hdrs = {"x-hg-token": "user-token", "origin": "http://127.0.0.1:8765"}
    res = client.post(
        "/api/f15/mediagen/generate",
        json={"prompt": "Coastal cliffs at dusk", "backend": "wan2gp", "contains_person_or_voice": False},
        headers=hdrs,
    )
    assert res.status_code == 403


# ---------------------------------------------------------------------------
# Wave 3 Adversarial Security & Hardening Tests (B1, B2, B3, I3, I4, I5, I6, I7)
# ---------------------------------------------------------------------------

def test_b1_prevent_consent_scope_lowering(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    store = mg.A67ConsentStore(tmp_path / "state")
    h_img = _sha256("jane-image-only")
    h_voice = _sha256("jane-voice-only")
    h_all = _sha256("jane-all-likeness")
    store.register_consent("jane_img", h_img, "Jane", "image_likeness")
    store.register_consent("jane_voice", h_voice, "Jane", "voice_likeness")
    store.register_consent("jane_all", h_all, "Jane", "all_likeness")

    router = mg.MediaGenRouter(consent_store=store, comfy_connector=_FakeComfyConnector(reachable=False))

    # Voice prompt with weaker consent_scope="image_likeness" must fail closed (even with image or all consent)
    with pytest.raises(mg.ConsentRequiredError, match="cannot lower"):
        router.generate(
            {
                "prompt": "Clone the voice of Jane for a podcast intro",
                "backend": "offline_svg",
                "subject_id": "jane_img",
                "consent_sha256": h_img,
                "consent_scope": "image_likeness",
            },
            ws,
        )
    with pytest.raises(mg.ConsentRequiredError, match="cannot lower"):
        router.generate(
            {
                "prompt": "Clone the voice of Jane for a podcast intro",
                "backend": "offline_svg",
                "subject_id": "jane_all",
                "consent_sha256": h_all,
                "consent_scope": "image_likeness",
            },
            ws,
        )

    # media_type="audio" with consent_scope="image_likeness" must fail closed
    with pytest.raises(mg.ConsentRequiredError, match="cannot lower"):
        router.generate(
            {
                "prompt": "Warm narration track",
                "backend": "offline_svg",
                "media_type": "audio",
                "contains_person_or_voice": True,
                "subject_id": "jane_img",
                "consent_sha256": h_img,
                "consent_scope": "image_likeness",
            },
            ws,
        )

    # Multi-modality (portrait + voice clone) requires all_likeness; single-modality scopes rejected
    for weaker in ("image_likeness", "voice_likeness", "video_likeness"):
        with pytest.raises(mg.ConsentRequiredError, match="cannot lower"):
            router.generate(
                {
                    "prompt": "Portrait of Jane and clone her voice",
                    "backend": "offline_svg",
                    "subject_id": "jane_all",
                    "consent_sha256": h_all,
                    "consent_scope": weaker,
                },
                ws,
            )

    # Matching scope (voice_likeness) and stricter scope (all_likeness) succeed
    ok_voice = router.generate(
        {
            "prompt": "Clone the voice of Jane",
            "backend": "offline_svg",
            "subject_id": "jane_voice",
            "consent_sha256": h_voice,
            "consent_scope": "voice_likeness",
            "variations": 1,
        },
        ws,
    )
    assert ok_voice["consent_verified"] is True

    ok_stricter = router.generate(
        {
            "prompt": "Portrait of Jane in neon light",
            "backend": "offline_svg",
            "subject_id": "jane_all",
            "consent_sha256": h_all,
            "consent_scope": "all_likeness",
            "variations": 1,
        },
        ws,
    )
    assert ok_stricter["consent_verified"] is True

    # HTTP route: voice prompt with consent_scope="image_likeness" returns 403
    app, _env = _make_test_app(tmp_path / "http", offline=False)
    client = TestClient(app)
    hdrs = {"x-hg-token": "user-token", "origin": "http://127.0.0.1:8765"}
    assert client.post(
        "/api/f15/mediagen/consent/register",
        json={"subject_id": "jane", "consent_sha256": h_img, "signer_label": "Jane", "scope": "image_likeness"},
        headers=hdrs,
    ).status_code == 200
    r_403 = client.post(
        "/api/f15/mediagen/generate",
        json={
            "prompt": "Clone the voice of Jane",
            "backend": "offline_svg",
            "subject_id": "jane",
            "consent_sha256": h_img,
            "consent_scope": "image_likeness",
        },
        headers=hdrs,
    )
    assert r_403.status_code == 403


@pytest.mark.parametrize(
    "node_class,expected_scope",
    [
        ("ReActorFaceSwap", "image_likeness"),
        ("CustomFaceSwap", "image_likeness"),
        ("IPAdapterFaceID", "image_likeness"),
        ("InstantIDModelLoader", "image_likeness"),
        ("PuLID_Apply", "image_likeness"),
        ("InsightFaceLoader", "image_likeness"),
        ("FaceRestoreCFWithModel", "image_likeness"),
        ("ComfyUI_Roop", "image_likeness"),
        ("FaceID_Encoder", "image_likeness"),
        ("PhotoMakerEncode", "image_likeness"),
        ("VoiceCloneNode", "voice_likeness"),
        ("RVCVoiceConvert", "voice_likeness"),
        ("OpenVoiceV2", "voice_likeness"),
        ("XTTS_v2_Synth", "voice_likeness"),
    ],
)
def test_b2_workflow_graph_identity_nodes_force_consent(tmp_path: Path, node_class: str, expected_scope: str):
    ws = tmp_path / "ws"
    ws.mkdir()
    comfy = _FakeComfyConnector(reachable=True)
    store = mg.A67ConsentStore(tmp_path / "state")
    router = mg.MediaGenRouter(consent_store=store, comfy_connector=comfy)

    graph = {"1": {"class_type": node_class, "inputs": {"strength": 0.9}}}
    # Even with benign prompt and contains_person_or_voice=False, identity node forces consent
    with pytest.raises(mg.ConsentRequiredError):
        router.generate(
            {
                "prompt": "Abstract geometric sunrise",
                "backend": "comfyui",
                "contains_person_or_voice": False,
                "workflow_graph": graph,
            },
            ws,
        )
    assert len(comfy.calls) == 0

    # Verify scope inferred matches node modality (voice nodes refuse image_likeness!)
    if expected_scope == "voice_likeness":
        h_img = _sha256(f"img-{node_class}")
        store.register_consent("subj_img", h_img, "Owner", "image_likeness")
        with pytest.raises(mg.ConsentRequiredError, match="cannot lower"):
            router.generate(
                {
                    "prompt": "Abstract geometric sunrise",
                    "backend": "comfyui",
                    "contains_person_or_voice": False,
                    "workflow_graph": graph,
                    "subject_id": "subj_img",
                    "consent_sha256": h_img,
                    "consent_scope": "image_likeness",
                },
                ws,
            )


def test_b2_workflow_graph_recursive_prompt_scan_and_bounds(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    router = mg.MediaGenRouter(state_dir=tmp_path / "state", comfy_connector=_FakeComfyConnector(reachable=True))

    # Nested obfuscated likeness prompt inside CLIPTextEncode node forces consent
    nested_graph = {
        "1": {
            "class_type": "CLIPTextEncode",
            "inputs": {"nested": [{"prompt_fragment": "p\u043ertrait\u200bof Alice in neon light"}]},
        }
    }
    with pytest.raises(mg.ConsentRequiredError):
        router.generate(
            {
                "prompt": "Abstract geometric lines",
                "backend": "comfyui",
                "contains_person_or_voice": False,
                "workflow_graph": nested_graph,
            },
            ws,
        )

    # Excess depth (> 32) fails closed
    deep: dict[str, Any] = {"leaf": "ok"}
    for _ in range(35):
        deep = {"child": deep}
    with pytest.raises(mg.MediaGenError, match="maximum nesting depth"):
        mg.scan_workflow_graph_likeness(deep)

    # Excess elements (> 5000) fails closed
    huge = {f"n{i}": "val" for i in range(3000)}
    with pytest.raises(mg.MediaGenError, match="maximum scanned elements"):
        mg.scan_workflow_graph_likeness(huge)


@pytest.mark.parametrize(
    "obfuscated_prompt",
    [
        "A p\u043ertrait of Jane Doe",  # Cyrillic 'о'
        "\uff50\uff4f\uff52\uff54\uff52\uff41\uff49\uff54 of Jane Doe",  # Fullwidth 'ｐｏｒｔｒａｉｔ'
        "portrait\u200bof Jane Doe",  # Zero-width space (Cf)
        "portrait\u034fof Jane Doe",  # Combining grapheme joiner
        "portrait\u2800of Jane Doe",  # Braille pattern blank
        "po\u0301rtrait of Jane Doe",  # Combining acute mark (Mn)
        "portrait-of Jane Doe",
        "portrait_of Jane Doe",
        "deep-fake reaction clip",
        "deep_fake reaction clip",
        "d-e-e-p-f-a-k-e clip",
        "d\u0435\u0435pf\u0430ke clip",  # Cyrillic 'е' + 'а'
        "\u03c1\u03bfrtr\u03b1it \u03bff Alice",  # Greek 'ροrtrαit οf'
        "\u03bd\u03bfice \u03bff Bob",  # Greek 'νoice οf'
        "photo of Sarah at the beach",
        "picture of my neighbor",
        "image of Taylor onstage",
        "clone Jane's voice for narration",
        "make this sound like Morgan",
        "make this sound exactly like Morgan",
        "put Alice's face on an astronaut",
        "put Alice\u2019s face on an astronaut",
        "put Alice's f-a-c-e on a poster",
        "f-a-c-e-o-f Jane",
        "v-o-i-c-e-o-f Jane",
        "i-m-a-g-e-o-f Jane",
        "faceswap with Bob",
        "headshot of our founder",
        "famous celebrity on a magazine",
    ],
)
def test_b3_unicode_confusable_and_separator_normalization(tmp_path: Path, obfuscated_prompt: str):
    hits = mg.detect_likeness_triggers(obfuscated_prompt)
    assert hits, f"Expected likeness trigger for {obfuscated_prompt!r}"
    router = mg.MediaGenRouter(state_dir=tmp_path / "state", comfy_connector=_FakeComfyConnector(reachable=False))
    with pytest.raises(mg.ConsentRequiredError):
        router.generate({"prompt": obfuscated_prompt, "backend": "offline_svg"}, tmp_path / "ws")


def test_b3_benign_prompts_not_false_positive_and_explicit_attestation_required(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    for benign in (
        "Surface of the moon at dusk",
        "Invoice of lumber supplies",
        "Minimalist geometric sunrise over calm ocean waves",
    ):
        assert mg.detect_likeness_triggers(benign) == []

    router = mg.MediaGenRouter(state_dir=tmp_path / "state", comfy_connector=_FakeComfyConnector(reachable=False))

    # Generative backends (comfyui, wan2gp, auto) and workflow_graph requests require explicit contains_person_or_voice
    expected_msg = "explicit contains_person_or_voice declaration required for generative backends/workflow graphs"
    for req in (
        {"prompt": "Abstract synthwave skyline", "backend": "comfyui"},
        {"prompt": "Abstract synthwave skyline", "backend": "wan2gp"},
        {"prompt": "Abstract synthwave skyline", "backend": "auto"},
        {
            "prompt": "Abstract synthwave skyline",
            "backend": "offline_svg",
            "workflow_graph": {"1": {"class_type": "CLIPTextEncode"}},
        },
    ):
        with pytest.raises(mg.ConsentRequiredError, match=expected_msg):
            router.generate(req, ws)

    # HTTP route omits default False injection so missing attestation returns 403
    app, _env = _make_test_app(tmp_path / "http", offline=False)
    client = TestClient(app)
    hdrs = {"x-hg-token": "user-token", "origin": "http://127.0.0.1:8765"}
    r_403 = client.post(
        "/api/f15/mediagen/generate",
        json={"prompt": "Abstract synthwave skyline", "backend": "comfyui"},
        headers=hdrs,
    )
    assert r_403.status_code == 403
    assert expected_msg in r_403.json()["detail"]


def test_i3_async_routes_do_not_block_stop_during_gpu_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    entered_gpu = threading.Event()
    release_gpu = threading.Event()
    comfy = _FakeComfyConnector(reachable=True)

    @contextlib.contextmanager
    def _blocking_gpu_session(target_model: str, **_kw: Any):
        entered_gpu.set()
        release_gpu.wait(timeout=3.0)
        yield {"target_model": target_model, "voice_slice_preserved": True}

    app, env = _make_test_app(tmp_path, comfy_connector=comfy, gpu_session_fn=_blocking_gpu_session)

    @app.post("/api/stop")
    async def _stop_route() -> dict[str, Any]:
        env["state"]["stopped"] = True
        release_gpu.set()
        return {"ok": True, "stopped": True}

    hdrs = {"x-hg-token": "user-token", "origin": "http://127.0.0.1:8765"}
    to_thread_calls: list[str] = []
    real_to_thread = asyncio.to_thread

    async def _spy_to_thread(func: Any, *args: Any, **kwargs: Any) -> Any:
        to_thread_calls.append(getattr(func, "__name__", repr(func)))
        return await real_to_thread(func, *args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", _spy_to_thread)

    async def _run_concurrent() -> tuple[httpx.Response, httpx.Response, float]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as ac:
            # Verify status and consent endpoints offload via asyncio.to_thread
            r_st = await ac.get("/api/f15/mediagen/status", headers=hdrs)
            assert r_st.status_code == 200
            r_list = await ac.get("/api/f15/mediagen/consents", headers=hdrs)
            assert r_list.status_code == 200
            h = _sha256("async-consent")
            r_reg = await ac.post(
                "/api/f15/mediagen/consent/register",
                json={"subject_id": "u1", "consent_sha256": h, "signer_label": "U1", "scope": "image_likeness"},
                headers=hdrs,
            )
            assert r_reg.status_code == 200
            r_rev = await ac.post(
                "/api/f15/mediagen/consent/revoke",
                json={"subject_id": "u1", "consent_sha256": h},
                headers=hdrs,
            )
            assert r_rev.status_code == 200

            gen_task = asyncio.create_task(
                ac.post(
                    "/api/f15/mediagen/generate",
                    json={
                        "prompt": "Neon botanical conservatory",
                        "backend": "comfyui",
                        "contains_person_or_voice": False,
                    },
                    headers=hdrs,
                )
            )
            # Wait asynchronously until worker thread enters the blocking GPU session
            deadline = time.monotonic() + 3.0
            while not entered_gpu.is_set() and time.monotonic() < deadline:
                await asyncio.sleep(0.01)
            assert entered_gpu.is_set(), "generate did not enter GPU session"

            t0 = time.monotonic()
            stop_resp = await ac.post("/api/stop", headers=hdrs)
            stop_elapsed = time.monotonic() - t0
            gen_resp = await gen_task
            return stop_resp, gen_resp, stop_elapsed

    stop_resp, gen_resp, stop_elapsed = asyncio.run(_run_concurrent())
    assert stop_resp.status_code == 200 and stop_resp.json()["stopped"] is True
    assert gen_resp.status_code == 200 and gen_resp.json()["backend_used"] == "comfyui"
    assert stop_elapsed < 1.0
    assert len(to_thread_calls) >= 5


def test_i4_history_polling_stays_inside_exclusive_gpu_session(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    timeline: list[str] = []

    class _PollingConnector:
        base_url = "http://127.0.0.1:8188"
        history_poll_interval_sec = 0.005

        def __init__(self) -> None:
            self.poll_count = 0

        def probe_health(self) -> dict[str, Any]:
            return {"reachable": True, "fail_closed": False, "base_url": self.base_url}

        def submit_prompt(self, _graph: dict[str, Any]) -> dict[str, Any]:
            timeline.append("submit")
            return {"status": "submitted", "response": {"prompt_id": "pid-99"}, "license": "GPL-3.0"}

        def poll_history(self, prompt_id: str) -> dict[str, Any]:
            self.poll_count += 1
            timeline.append(f"poll:{self.poll_count}")
            if self.poll_count < 3:
                return {}
            return {prompt_id: {"status": {"completed": True, "status_str": "success"}, "outputs": {"9": {}}}}

    @contextlib.contextmanager
    def _gpu_session(target_model: str, **_kw: Any):
        timeline.append("gpu_enter")
        try:
            yield {"target_model": target_model, "voice_slice_preserved": True}
        finally:
            timeline.append("gpu_exit")

    router = mg.MediaGenRouter(state_dir=tmp_path / "state", comfy_connector=_PollingConnector())
    res = router.generate(
        {
            "prompt": "Neon botanical conservatory",
            "backend": "comfyui",
            "contains_person_or_voice": False,
        },
        ws,
        gpu_session_fn=_gpu_session,
    )
    assert res["ok"] is True
    assert res["result"]["completed"] is True
    assert res["result"]["history_polls"] == 3
    assert timeline == ["gpu_enter", "submit", "poll:1", "poll:2", "poll:3", "gpu_exit"]

    # Minimal test double returning no prompt_id exits cleanly without hanging
    class _MinimalNoPidConnector:
        def probe_health(self) -> dict[str, Any]:
            return {"reachable": True, "fail_closed": False}

        def submit_prompt(self, _graph: dict[str, Any]) -> dict[str, Any]:
            return {"status": "submitted", "response": {}}

    router_min = mg.MediaGenRouter(state_dir=tmp_path / "state2", comfy_connector=_MinimalNoPidConnector())
    res_min = router_min.generate(
        {"prompt": "Abstract cubes", "backend": "comfyui", "contains_person_or_voice": False},
        ws,
        gpu_session_fn=_gpu_session,
    )
    assert res_min["ok"] is True

    # Bounded timeout exits exclusive_gpu_session cleanly and raises ComfyUIOfflineError
    timeout_events: list[str] = []

    class _NeverCompletingConnector:
        history_poll_interval_sec = 0.01

        def probe_health(self) -> dict[str, Any]:
            return {"reachable": True, "fail_closed": False}

        def submit_prompt(self, _graph: dict[str, Any]) -> dict[str, Any]:
            return {"status": "submitted", "response": {"prompt_id": "stuck-job"}}

        def poll_history(self, _prompt_id: str) -> dict[str, Any]:
            return {}

    @contextlib.contextmanager
    def _timeout_gpu_session(target_model: str, **_kw: Any):
        timeout_events.append("enter")
        try:
            yield {"target_model": target_model, "voice_slice_preserved": True}
        finally:
            timeout_events.append("exit")

    router_to = mg.MediaGenRouter(state_dir=tmp_path / "state3", comfy_connector=_NeverCompletingConnector())
    with pytest.raises(ComfyUIOfflineError, match="did not complete"):
        router_to.generate(
            {
                "prompt": "Abstract cubes",
                "backend": "comfyui",
                "contains_person_or_voice": False,
                "history_timeout_sec": 0.05,
                "history_poll_interval_sec": 0.01,
            },
            ws,
            gpu_session_fn=_timeout_gpu_session,
        )
    assert timeout_events == ["enter", "exit"]


def test_i4_and_i5_comfyui_subclass_real_loopback_single_gpu_session_and_history_poll(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    ws = tmp_path / "ws"
    ws.mkdir()
    timeline: list[str] = []
    history_hits = {"count": 0}

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            if self.path == "/system_stats":
                body = json.dumps({"system": {"ram_free": 4096}}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/history/sub-pid-77":
                history_hits["count"] += 1
                timeline.append(f"http_history:{history_hits['count']}")
                payload = (
                    {}
                    if history_hits["count"] < 2
                    else {"sub-pid-77": {"status": {"completed": True, "status_str": "success"}, "outputs": {}}}
                )
                body = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            if self.path == "/prompt":
                timeline.append("http_prompt")
                body = json.dumps({"prompt_id": "sub-pid-77"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        # Subclass of ComfyUIConnector WITHOUT submit_prompt; run_workflow MUST NOT be called!
        class _ComfySubclass(ComfyUIConnector):
            def run_workflow(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
                raise AssertionError("run_workflow must NEVER be invoked inside exclusive_gpu_session")

        def _forbid_nested_vram_swap(*_a: Any, **_kw: Any):
            raise AssertionError("vram_swap.exclusive_gpu_session must NOT be re-entered")

        monkeypatch.setattr(vram_swap, "exclusive_gpu_session", _forbid_nested_vram_swap)

        gpu_entries = {"count": 0}

        @contextlib.contextmanager
        def _single_gpu_session(target_model: str, **_kw: Any):
            gpu_entries["count"] += 1
            timeline.append("gpu_enter")
            try:
                yield {"target_model": target_model, "voice_slice_preserved": True}
            finally:
                timeline.append("gpu_exit")

        sub_conn = _ComfySubclass(repo_path=tmp_path / "comfy", base_url=f"http://127.0.0.1:{port}", timeout_sec=2.0)
        router = mg.MediaGenRouter(state_dir=tmp_path / "state", comfy_connector=sub_conn)
        res = router.generate(
            {
                "prompt": "Minimalist glass greenhouse",
                "backend": "comfyui",
                "contains_person_or_voice": False,
                "history_poll_interval_sec": 0.01,
                "history_timeout_sec": 2.0,
            },
            ws,
            gpu_session_fn=_single_gpu_session,
        )
        assert res["ok"] is True
        assert res["result"]["completed"] is True
        assert res["result"]["history_polls"] == 2
        assert gpu_entries["count"] == 1
        assert timeline == ["gpu_enter", "http_prompt", "http_history:1", "http_history:2", "gpu_exit"]
    finally:
        server.shutdown()
        server.server_close()


def test_i6_uid_scoped_nftables_policy_and_honest_probe_disclosure(tmp_path: Path):
    spec = mg.mediagen_bridge_spec()
    assert spec["spec_status"] == "declarative_target_spec"
    assert spec["coordinator_sockets_required"] == 0
    assert spec["host_probe_uses_loopback_when_online"] is True

    ruleset = spec["nftables_policy"]["ruleset"]
    assert "policy drop" not in ruleset
    assert "policy accept;" in ruleset
    assert "ct state established,related accept" in ruleset
    assert 'meta skuid "hexgenie-mediagen-bridge" oifname "lo" tcp dport 8188 accept' in ruleset
    assert 'meta skuid "hexgenie-mediagen-bridge" drop' in ruleset
    assert spec["nftables_policy"]["service_user"] == "hexgenie-mediagen-bridge"

    # When offline_switch=True, mediagen_status makes ZERO socket/probe calls
    class _ExplodingProbeConnector:
        base_url = "http://127.0.0.1:8188"
        repo_path = tmp_path / "comfy"
        LICENSE = "GPL-3.0"

        def probe_health(self) -> dict[str, Any]:
            raise AssertionError("probe_health must NOT be called when offline_switch=True")

    status = mg.mediagen_status(
        tmp_path,
        comfy_connector=_ExplodingProbeConnector(),
        offline_switch=True,
    )
    assert status["spec_status"] == "declarative_target_spec"
    assert status["coordinator_sockets_required"] == 0
    assert status["host_probe_uses_loopback_when_online"] is True
    assert status["bridge"]["spec_status"] == "declarative_target_spec"
    assert status["bridge"]["host_probe_uses_loopback_when_online"] is True
    assert status["comfyui"]["reachable"] is False
    assert status["comfyui"]["reason"] == "offline_switch_enabled"


@pytest.mark.parametrize(
    "bad_size",
    [
        [200000, 200000],
        [4097, 512],
        [512, 4097],
        [63, 128],
        [128, 63],
        [0, 128],
        [-64, 128],
        [True, 128],
        [128, False],
        [256.0, 256],
        ["256", "256"],
        [256],
    ],
)
def test_i7_size_bounds_and_exact_int_rejected(tmp_path: Path, bad_size: Any):
    ws = tmp_path / "ws"
    ws.mkdir()
    router = mg.MediaGenRouter(state_dir=tmp_path / "state", comfy_connector=_FakeComfyConnector(reachable=False))
    with pytest.raises(mg.MediaGenError):
        router.generate(
            {"prompt": "Abstract landscape", "backend": "offline_svg", "size": bad_size},
            ws,
        )

    # HTTP route returns 400 on oversized size [200000, 200000]
    if bad_size == [200000, 200000]:
        app, _env = _make_test_app(tmp_path / "http", offline=False)
        client = TestClient(app)
        hdrs = {"x-hg-token": "user-token", "origin": "http://127.0.0.1:8765"}
        r_400 = client.post(
            "/api/f15/mediagen/generate",
            json={"prompt": "Abstract landscape", "backend": "offline_svg", "size": bad_size},
            headers=hdrs,
        )
        assert r_400.status_code == 400

    # Valid boundary dimensions accepted
    assert mg._validate_size([64, 64]) == (64, 64)
    assert mg._validate_size([4096, 4096]) == (4096, 4096)


@pytest.mark.parametrize(
    "node_class,expected_scope",
    [
        ("F5TTS_Generate", "voice_likeness"),
        ("CosyVoice2Node", "voice_likeness"),
        ("FishSpeechInfer", "voice_likeness"),
        ("GPT_SoVITS_TTS", "voice_likeness"),
        ("SeedVCConvert", "voice_likeness"),
        ("ChatterboxVC", "voice_likeness"),
        ("LivePortraitNode", "video_likeness"),
        ("HalloTalkingHead", "video_likeness"),
        ("EchoMimicV2", "video_likeness"),
        ("SadTalkerNode", "video_likeness"),
        ("MimicMotionPipe", "video_likeness"),
        ("ACE_FaceTransfer", "image_likeness"),
    ],
)
def test_r2_extended_voice_clone_and_talking_head_nodes_require_consent(
    tmp_path: Path, node_class: str, expected_scope: str
):
    ws = tmp_path / "ws"
    ws.mkdir()
    graph = {"1": {"class_type": node_class, "inputs": {"text": "neutral script"}}}
    hits, scopes = mg.scan_workflow_graph_likeness(graph)
    assert hits and expected_scope in scopes
    router = mg.MediaGenRouter(state_dir=tmp_path / "state", comfy_connector=_FakeComfyConnector(reachable=True))
    with pytest.raises(mg.ConsentRequiredError):
        router.generate(
            {"prompt": "Abstract geometric lines", "backend": "comfyui", "contains_person_or_voice": False, "workflow_graph": graph},
            ws,
        )


def test_r2_ref_audio_input_key_and_extra_confusables_require_consent(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()
    graph = {"1": {"class_type": "GenericTTSNode", "inputs": {"ref_audio": "sample.wav", "text": "hello"}}}
    hits, scopes = mg.scan_workflow_graph_likeness(graph)
    assert any("ref_audio" in h for h in hits) and "voice_likeness" in scopes
    router = mg.MediaGenRouter(state_dir=tmp_path / "state", comfy_connector=_FakeComfyConnector(reachable=True))
    with pytest.raises(mg.ConsentRequiredError):
        router.generate(
            {"prompt": "Abstract waves", "backend": "comfyui", "contains_person_or_voice": False, "workflow_graph": graph},
            ws,
        )
    # Extra confusables: Latin alpha ɑ (U+0251), small-cap ᴘ (U+1D18), Armenian օ (U+0585)
    assert mg.detect_likeness_triggers("\u1d18\u0585rtr\u0251it of Alice")
