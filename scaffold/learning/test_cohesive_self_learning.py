"""End-to-end & security regression tests for the cohesive self-learning engine.

Covers every architectural bridge and every security/correctness finding from independent review:
1. Context excerpt pruning (HIVE-676): relevance, original-index preservation, oversized-word fallback,
   bare-string rejection, and hosted+excerpts refusal (H5, L1).
2. Calibrated confidence estimation: shadow_artifact remains strictly watch-only (C1), rounding clamps
   to <= 0.9999 (L2), Tier-0 skills match original text with excerpts, and SelfTuner.judge works.
3. Loopback-only Laya/Jev transport: numeric loopback only (rejects localhost/remote), IPv6 bracketing,
   strict metadata enums, redirect rejection, and monotonic tighten-only JevAdvisor (M6).
4. AdapterFoundryRegistry -> TOCTOU-hardened immutable snapshot + base_model_sha256 binding + tamper
   and format fail-closed checks (H6).
5. Flight recorder privacy: filename-like IDs (e.g. `example.pdf`) hashed as `id-...` (M4).
6. Cohesive improvement_bridge: numeric-loopback no-redirect probe (H3), STOP/guard abort before
   mirror write (H4), markdown/checkbox injection sanitization (H7), honest adapter_inventory &
   flight_history error reporting (M1, M3), honest review_leads + real ReforgeGate.propose() handoff
   (M2), skipped vs down service status & learned_router reporting (L3), and M3-gated bridge route.
"""
from __future__ import annotations

import hashlib
import http.server
import json
import struct
import threading
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scaffold.gateway.adapter_foundry import (
    AdapterFormatError,
    AdapterFoundryRegistry,
    AdapterRefused,
    AdapterTamperError,
    sign_adapter_promote_grant,
)
from scaffold.learning import flight_recorder, improvement_bridge, self_tune
from scaffold.v4_forge.ruflo_adapter import JevAdvisor, make_laya_transport
from scaffold.v4_governance.trust_ladder import Ed25519Signer
from scaffold.v4_runtime.context_pruner import DEFAULT_MAX_TOTAL_TOKENS, estimate_tokens, select_excerpts
from scaffold.v4_runtime.router import DirectRouter


def _make_minimal_gguf(path: Path) -> str:
    def _gguf_str(s: str) -> bytes:
        raw = s.encode("utf-8")
        return struct.pack("<Q", len(raw)) + raw

    buf = bytearray()
    buf += b"GGUF"
    buf += struct.pack("<IQQ", 3, 1, 1)
    buf += _gguf_str("general.architecture") + struct.pack("<I", 8) + _gguf_str("llama")
    buf += _gguf_str("lora_A.0.weight") + struct.pack("<I", 2) + struct.pack("<2Q", 4, 4) + struct.pack("<IQ", 1, 0)
    pad = (32 - (len(buf) % 32)) % 32
    buf += b"\x00" * pad
    buf += b"\x00" * 64
    data = bytes(buf)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def _make_minimal_safetensors(path: Path) -> str:
    tensor = b"\x00" * 16
    header = json.dumps({
        "__metadata__": {"format": "pt"},
        "lora_A.weight": {"dtype": "F32", "shape": [2, 2], "data_offsets": [0, len(tensor)]},
    }).encode("utf-8")
    data = struct.pack("<Q", len(header)) + header + tensor
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


class _EchoRouter(DirectRouter):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_prompt = None

    def _post_once(self, url, body):
        self.last_prompt = body["messages"][0]["content"]
        return {"choices": [{"message": {"content": "ok"}}], "usage": {"total_tokens": 18}}


def test_context_pruner_handles_relevance_original_indices_and_edge_cases():
    with pytest.raises(TypeError):
        select_excerpts("query", "bare string is not a list")  # type: ignore[arg-type]

    excerpts = [
        "   ",  # index 0: blank, skipped but indices preserved
        "Unrelated filler paragraph about gardening tulips and soil pH " * 30,  # index 1
        "Critical authentication token rotation policy requires Ed25519 signature verification.",  # index 2
        "Another long unrelated story about cooking pasta and boiling water " * 30,  # index 3
        "Authentication middleware checks Ed25519 signatures before granting R3 reforge access.",  # index 4
    ]
    res = select_excerpts(
        "How does authentication middleware verify Ed25519 signatures?",
        excerpts,
        max_excerpt_tokens=160,
        max_total_tokens=DEFAULT_MAX_TOTAL_TOKENS,
    )
    assert res.selected_count == 2
    assert res.selected_indices == (2, 4)
    assert res.dropped_count == 2
    assert res.tokens_after <= DEFAULT_MAX_TOTAL_TOKENS
    assert res.tokens_saved > 0

    # Oversized single-word excerpt must not prevent a smaller fitting excerpt from being selected (L1).
    res2 = select_excerpts(
        "ed25519",
        ["ed25519" + ("x" * 2000), "Short ed25519 note."],
        max_excerpt_tokens=40,
    )
    assert res2.selected_indices == (1,)
    assert "Short ed25519 note." in res2.prompt
    assert res2.budget_exceeded is False

    # Oversized query alone flags budget_exceeded=True explicitly (L1).
    big_q = select_excerpts("word " * 2500, ["short excerpt"])
    assert big_q.selected_count == 0
    assert big_q.budget_exceeded is True
    assert big_q.telemetry()["budget_exceeded"] is True


def test_direct_router_isolates_shadow_clamps_confidence_and_blocks_hosted_excerpts(tmp_path, monkeypatch):
    monkeypatch.setenv("HIVE_FLIGHT_ROOT", str(tmp_path / "flight"))
    from scaffold.learning.recursive_loop import Signer

    # M4: filename-like and email-like strings must be hashed by flight_recorder.safe_id
    for sensitive in ("example.pdf", "taxes.rtf", "invoice.heic", "id.env", "client@example.org"):
        assert flight_recorder.safe_id(sensitive).startswith("id-"), sensitive
    assert flight_recorder.safe_id("HIVE-242") == "HIVE-242"
    assert flight_recorder.safe_id("nanbeige4.3-3b") == "nanbeige4.3-3b"

    # C1: watch-only shadow_artifact MUST NEVER influence _estimate_confidence or live routing
    fake_shadow = object()
    r_shadow = _EchoRouter(
        model="nanbeige4.3-3b",
        respect_voice_priority=False,
        shadow_artifact=fake_shadow,
        use_estimated_confidence=True,
    )
    assert r_shadow._estimate_confidence("anything") is None

    # L2: 0.99999 must clamp to 0.9999 (never rounding to 1.0, which SelfTuner excludes)
    r_clamp = _EchoRouter(
        model="nanbeige4.3-3b",
        respect_voice_priority=False,
        confidence_estimator=lambda _t: 0.99999,
        use_estimated_confidence=True,
    )
    assert r_clamp._estimate_confidence("hi") == 0.9999

    # H5: untagged local excerpts must be refused on hosted_approved calls
    r_hosted = _EchoRouter(
        model="nanbeige4.3-3b",
        respect_voice_priority=False,
        hosted_cli=lambda _p: "hosted-ok",
    )
    with pytest.raises(PermissionError, match="excerpts"):
        r_hosted.route("hello", payload_class="P1", hosted_approved=True, excerpts=["local secret note"])

    # Full local path with explicit calibrated estimator + SelfTuner verdicts + Tier-0 preservation
    tuner = self_tune.SelfTuner(tmp_path / "tune", lambda: Signer(seed=b"k" * 32), busy=lambda: None)
    try:
        router = _EchoRouter(
            model="nanbeige4.3-3b",
            respect_voice_priority=False,
            confidence_threshold=lambda: tuner.value(self_tune.CUTOFF),
            on_why=tuner.note_answer,
            max_excerpt_tokens=120,
            confidence_estimator=lambda txt: 0.78 if "verify" in txt else 0.35,
            use_estimated_confidence=True,
        )
        excerpts = ["Irrelevant noise " * 40, "Verify router cutoff learns from owner verdicts."]
        out = router.route("verify router cutoff behavior", excerpts=excerpts)
        assert out["mode"] == "local-model"
        assert out["confidence"] == 0.78
        assert out["context_pruning"]["selected_count"] == 1
        assert estimate_tokens(router.last_prompt) <= DEFAULT_MAX_TOTAL_TOKENS
        assert "Saved" in tuner.judge(True, out["action_id"])

        low = router.route("ambiguous request without keyword")
        assert low["mode"] == "declined" and low["confidence"] == 0.35
        assert "Saved" in tuner.judge(True, low["action_id"])

        router.register_skill("echo_status", lambda txt: {"ok": True} if txt.strip() == "status" else None)
        zero = router.route("status", excerpts=excerpts)
        assert zero["mode"] == "zero-model" and zero["model_calls"] == 0
    finally:
        tuner.close()
        flight_recorder.flush(10)


def test_laya_transport_numeric_loopback_enum_validation_and_monotonic_tightening():
    # M6: reject non-loopback AND hostnames like localhost; accept IPv6 [::1]
    with pytest.raises(PermissionError):
        make_laya_transport("https://example.com:8791")
    with pytest.raises(PermissionError):
        make_laya_transport("http://localhost:8791")
    assert callable(make_laya_transport("http://[::1]:8791"))

    score_box = {"score": 0.25}

    class _Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            body = json.dumps({"answers": {"safe": {"noul": score_box["score"]}}}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        transport = make_laya_transport(f"http://127.0.0.1:{port}", timeout_s=1.0, min_score=0.6)
        advisor = JevAdvisor(timeout_s=1.0, transport_fn=transport)

        # Free-text / invalid / unlisted filename metadata fails closed to abstain (M6)
        bad = advisor.advise({"tool": "bad tool name!", "effect_kind": "free text", "risk_tier": 99})
        assert bad["available"] is False and bad["advisory"] == "abstain"
        unlisted = advisor.advise({"tool": "client.rtf", "effect_kind": "read", "risk_tier": 0})
        assert unlisted["available"] is False and unlisted["advisory"] == "abstain"

        # Valid enum metadata tightens ALLOW -> ESCALATE
        advice_low = advisor.advise({"tool": "swarm_run", "effect_kind": "local_write", "risk_tier": 1})
        assert advice_low["available"] is True and advice_low["advisory"] == "escalate"
        assert JevAdvisor.apply_advisory("ALLOW", advice_low) == "ESCALATE"

        # High score preserves ALLOW, NEVER loosens BLOCK
        score_box["score"] = 0.92
        advice_high = advisor.advise({"tool": "status", "effect_kind": "read", "risk_tier": 0})
        assert advice_high["advisory"] == "allow"
        assert JevAdvisor.apply_advisory("ALLOW", advice_high) == "ALLOW"
        assert JevAdvisor.apply_advisory("BLOCK", advice_high) == "BLOCK"
    finally:
        srv.shutdown()
        srv.server_close()


def test_adapter_foundry_immutable_snapshot_and_base_model_binding(tmp_path):
    signer = Ed25519Signer(Ed25519PrivateKey.generate())
    reg = AdapterFoundryRegistry(tmp_path / "foundry.sqlite", user_verifier=signer.verifier)
    assert reg.get_serving_adapter("daily_coexistence") is None

    art_dir = tmp_path / "adapters"
    snap_dir = tmp_path / "snapshots"
    art_dir.mkdir()
    gguf = art_dir / "coding_lora.gguf"
    art_sha = _make_minimal_gguf(gguf)
    base_sha = hashlib.sha256(b"base-weights").hexdigest()
    eval_sha = hashlib.sha256(b"eval-receipt").hexdigest()

    rec = reg.register_adapter(
        adapter_id="lora-coding-v1",
        artifact_path=gguf,
        base_seat_id="daily_coexistence",
        base_model_sha256=base_sha,
        spdx_license="Apache-2.0",
        adapter_vram_mib=128.0,
        eval_receipt_sha256=eval_sha,
        rank=16,
        target_modules=["q_proj", "v_proj"],
    )
    assert rec["adapter_sha256"] == art_sha
    assert reg.build_llama_lora_args(
        "daily_coexistence",
        expected_base_model_sha256=base_sha,
        snapshot_dir=snap_dir,
    ) == []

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

    # H6: base_model_sha256 mismatch refused
    with pytest.raises(AdapterRefused, match="base_model_sha256 mismatch"):
        reg.prepare_llama_lora_launch(
            "daily_coexistence",
            expected_base_model_sha256="0" * 64,
            snapshot_dir=snap_dir,
        )

    # H6: immutable read-only snapshot generated and bound
    binding = reg.prepare_llama_lora_launch(
        "daily_coexistence",
        scale=0.75,
        expected_base_model_sha256=base_sha,
        snapshot_dir=snap_dir,
    )
    assert binding is not None
    assert binding["verified_readonly_snapshot"] is True
    assert Path(binding["launch_path"]).parent == snap_dir
    assert binding["cli_args"] == ["--lora-scaled", binding["launch_path"], "0.75"]

    # Tamper source file -> must fail closed with AdapterTamperError!
    raw = bytearray(gguf.read_bytes())
    raw[-1] ^= 0xFF
    gguf.write_bytes(bytes(raw))
    with pytest.raises(AdapterTamperError):
        reg.build_llama_lora_args(
            "daily_coexistence",
            expected_base_model_sha256=base_sha,
            snapshot_dir=snap_dir,
        )

    # Safetensors adapter cannot be handed to llama-server
    st_file = art_dir / "peft.safetensors"
    _make_minimal_safetensors(st_file)
    rec2 = reg.register_adapter(
        adapter_id="lora-peft-v1",
        artifact_path=st_file,
        base_seat_id="overnight_dreaming",
        base_model_sha256=base_sha,
        spdx_license="Apache-2.0",
        adapter_vram_mib=64.0,
        eval_receipt_sha256=eval_sha,
        rank=8,
        target_modules=["q_proj"],
    )
    grant2 = sign_adapter_promote_grant(
        signer,
        adapter_id=rec2["adapter_id"],
        adapter_sha256=rec2["adapter_sha256"],
        base_seat_id=rec2["base_seat_id"],
        base_model_id=rec2["base_model_id"],
        base_model_sha256=rec2["base_model_sha256"],
        eval_receipt_sha256=rec2["eval_receipt_sha256"],
    )
    reg.promote_to_serving(rec2["adapter_id"], grant2)
    with pytest.raises(AdapterFormatError):
        reg.build_llama_lora_args(
            "overnight_dreaming",
            expected_base_model_sha256=base_sha,
            snapshot_dir=snap_dir,
        )


def test_cohesive_bridge_hardening_sanitization_probes_and_guards(tmp_path, monkeypatch):
    # H3: numeric loopback enforced and redirects rejected on probes
    with pytest.raises(PermissionError):
        improvement_bridge.probe_local_services(llama_swap_base="http://localhost:8080")
    with pytest.raises(PermissionError):
        improvement_bridge.probe_local_services(laya_base="http://192.168.1.9:8791")

    class _RedirectHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "https://evil.example/leak")
            self.end_headers()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RedirectHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        probed = improvement_bridge.probe_local_services(
            llama_swap_base=f"http://127.0.0.1:{port}",
            laya_base=f"http://127.0.0.1:{port}",
            timeout_s=1.0,
        )
        assert probed["llama_swap_ok"] is False and probed["llama_swap_status"] == "down"
        assert probed["laya_ok"] is False and probed["laya_status"] == "down"
    finally:
        srv.shutdown()
        srv.server_close()

    # H7: markdown / checkbox / emphasis / autolink / email injection via model IDs or summaries is neutralized
    obs_san = tmp_path / "obs_san"
    written = improvement_bridge.mirror_briefing_to_obsidian(
        obs_san,
        briefing_summary="ok\n- [x] _italic_ ~~strike~~ https://evil.example/a www.example.org bob@example.org",
        drafts=["draft\n- [x] sneaky"],
        review_leads=[{"kind": "code_problem_lead", "summary": "bad\n- [x] lead"}],
        reforge_proposals=[],
        services={
            "llama_swap_status": "skipped",
            "llama_swap_models": ["evil\n- [x] model"],
            "laya_status": "skipped",
        },
        learned_router={"status": "unattached", "message": "shadow\n- [x] msg"},
    )
    assert len(written) == 1
    body_text = Path(written[0]).read_text(encoding="utf-8")
    assert "- [x]" not in body_text
    assert "https://evil.example" not in body_text and "www.example.org" not in body_text and "bob@example.org" not in body_text
    assert "_italic_" not in body_text and "~~strike~~" not in body_text
    assert "SKIPPED" in body_text and "DOWN" not in body_text  # L3: skipped never rendered as DOWN

    # M3: flush timeout / unavailable flight history never reports an unqualified all-clear
    monkeypatch.setattr(flight_recorder, "flush", lambda timeout=5.0: False)
    unavail = improvement_bridge.run_cohesive_cycle(
        flight_root=tmp_path / "nonexistent_flight",
        probe_services=False,
    )
    assert unavail["flight_history"]["status"] == "flush_timeout"
    assert "unknown" in unavail["sleep_cycle"]["briefing"].lower()
    stale_one = improvement_bridge.run_cohesive_cycle(
        flight_root=tmp_path / "nonexistent_flight",
        extra_failures=[("HIVE-242", "error")],
        probe_services=False,
    )
    assert "incomplete" in stale_one["sleep_cycle"]["briefing"].lower()
    monkeypatch.undo()

    # M2: Real ReforgeGate.propose() handoff reads `status` (not `state`), never auto-applies
    from scaffold.v4_governance.reforge_gate import A0_PARAMETER, ReforgeGate

    ws = tmp_path / "ws"
    (ws / "config").mkdir(parents=True)
    (ws / "config" / "settings.json").write_text('{"timeout": 5}\n', encoding="utf-8")
    rfg_signer = Ed25519Signer(Ed25519PrivateKey.generate())
    gate = ReforgeGate(
        tmp_path / "reforge.sqlite",
        allowed_workspace_roots=[ws],
        user_verifier=rfg_signer.verifier,
    )
    submitted = improvement_bridge.submit_reforge_proposals(
        gate,
        [{
            "workspace_root": ws,
            "adaptation_class": A0_PARAMETER,
            "title": "Bump timeout",
            "rationale": "Avoid spurious timeouts under load",
            "target_paths": ["config/settings.json"],
            "file_updates": {"config/settings.json": '{"timeout": 10}\n'},
        }],
    )
    assert len(submitted) == 1
    assert submitted[0]["proposal_id"].startswith("rfg-")
    assert submitted[0]["status"] == "proposed_dry_run_ok"
    assert submitted[0]["auto_applied"] is False
    assert (ws / "config" / "settings.json").read_text(encoding="utf-8") == '{"timeout": 5}\n'

    # H4: guard returning False aborts before writing Obsidian file
    obs_aborted = tmp_path / "obs_aborted"
    aborted = improvement_bridge.run_cohesive_cycle(
        flight_root=tmp_path / "flight_abort",
        obsidian_staging_dir=obs_aborted,
        probe_services=False,
        guard=lambda: False,
    )
    assert aborted["ok"] is False and aborted["aborted"] is True
    assert not obs_aborted.exists()

    # H4: mid-publish guard revocation returns ok=False (never ok=True)
    calls = {"n": 0}

    def _revoke_late() -> bool:
        calls["n"] += 1
        return calls["n"] <= 3

    obs_late = tmp_path / "obs_late"
    late = improvement_bridge.run_cohesive_cycle(
        flight_root=tmp_path / "flight_late",
        obsidian_staging_dir=obs_late,
        probe_services=False,
        guard=_revoke_late,
    )
    assert late["ok"] is False and late["aborted"] is True
    assert not (obs_late / "TrollOS_Self_Learning_Briefing.md").exists()

    # Full positive loop + M1 error vs ok + M2 honest review_leads + L3 learned_router
    flight_dir = tmp_path / "flight"
    obsidian_dir = tmp_path / "obsidian_staging"
    monkeypatch.setenv("HIVE_FLIGHT_ROOT", str(flight_dir))
    for _ in range(3):
        flight_recorder.record("HIVE-242", "error", run_ms=12.5)

    report = improvement_bridge.run_cohesive_cycle(
        flight_root=flight_dir,
        obsidian_staging_dir=obsidian_dir,
        probe_services=False,
        adapter_inventory_fn=lambda: (_ for _ in ()).throw(RuntimeError("db offline")),
        learned_router_status_fn=lambda: {"attached": False, "message": "watch-only", "logged": 4},
    )
    assert report["ok"] is True
    assert report["flight_history"]["status"] == "ok"
    assert report["failures_collected"] == 3
    assert report["sleep_cycle"]["processed"] == 3
    assert report["adapter_inventory"]["status"] == "unavailable"
    assert report["adapter_inventory"]["error"] == "RuntimeError"
    assert report["learned_router"]["status"] == "unattached"
    assert report["services"]["llama_swap_status"] == "skipped"
    assert len(report["review_leads"]) >= 1
    assert all(lead["status"] == "review_lead_only" and lead["auto_applied"] is False for lead in report["review_leads"])
    briefing = obsidian_dir / "TrollOS_Self_Learning_Briefing.md"
    assert briefing.is_file()
    assert "HIVE-242" in briefing.read_text(encoding="utf-8")


def test_self_tune_bridge_route_enforces_m3_and_strict_body(tmp_path, monkeypatch):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient

    from scaffold.coordinator import routes_self_tune

    flight_dir = tmp_path / "flight"
    obsidian_dir = tmp_path / "obs"
    monkeypatch.setenv("HIVE_FLIGHT_ROOT", str(flight_dir))
    monkeypatch.setenv("HIVE_OBSIDIAN_STAGING", str(obsidian_dir))
    for _ in range(2):
        flight_recorder.record("HIVE-242", "error", run_ms=9.0)

    def _require_user(req, msg):
        if req.headers.get("x-actor") != "user":
            raise HTTPException(403, msg)

    async def _read_json(req, allow_empty=False):
        raw = await req.body()
        return json.loads(raw.decode("utf-8")) if raw else ({} if allow_empty else {})

    app = FastAPI()
    app.include_router(routes_self_tune.build_router(None, _require_user, _read_json))  # type: ignore[arg-type]
    client = TestClient(app)

    assert client.post("/api/self-tune/bridge", json={"probe_services": False}, headers={"x-actor": "agent"}).status_code == 403
    assert client.post("/api/self-tune/bridge", json={"probe_services": "false"}, headers={"x-actor": "user"}).status_code == 400
    assert client.post("/api/self-tune/bridge", json={"extra": 1}, headers={"x-actor": "user"}).status_code == 400

    allowed = client.post("/api/self-tune/bridge", json={"probe_services": False}, headers={"x-actor": "user"})
    assert allowed.status_code == 200
    body = allowed.json()
    assert body["ok"] is True
    assert body["failures_collected"] == 2
    assert len(body["review_leads"]) >= 1
    assert (obsidian_dir / "TrollOS_Self_Learning_Briefing.md").is_file()

    # NEW-1: verify real coordinator server.py imports `time` and wires `_run_cohesive_bridge`
    import ast

    srv_path = Path(__file__).resolve().parents[1] / "coordinator" / "server.py"
    srv_src = srv_path.read_text(encoding="utf-8")
    tree = ast.parse(srv_src)
    imported_names = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    assert "time" in imported_names
    assert "_run_cohesive_bridge" in srv_src and "_bridge_ticket" in srv_src


def test_real_coordinator_bridge_route_unpacks_ticket_and_profile_properly(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from scaffold.coordinator.server import create_app

    flight_dir = tmp_path / "flight_real"
    obs_dir = tmp_path / "obs_real"
    monkeypatch.setenv("HIVE_FLIGHT_ROOT", str(flight_dir))
    monkeypatch.setenv("HIVE_OBSIDIAN_STAGING", str(obs_dir))
    flight_recorder.record("HIVE-242", "error", run_ms=5.0)

    user_hdr = {"X-HG-Token": "cohesive-user-token-0000"}
    hive_hdr = {"X-HG-Token": "cohesive-hive-token-0000"}
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>cohesive</title>", encoding="utf-8")
    app = create_app(
        tmp_path / "state",
        token=user_hdr["X-HG-Token"],
        hive_token=hive_hdr["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        h = client.get("/api/health", headers={**user_hdr, "X-HG-Stop-Status": "1"})
        assert h.status_code == 200, h.text
        ns = h.json()["native_stop"]
        pgen = int(ns["profile_generation"])
        sgen = int(ns["stop_generation"])
        en = client.post(
            "/api/self-tune/hive/enable",
            headers=user_hdr,
            json={"profile_generation": pgen, "stop_generation": sgen},
        )
        assert en.status_code == 200, en.text
        resp = client.post("/api/self-tune/bridge", headers=user_hdr, json={"probe_services": False})
        # Wait-state guard (e.g. "OBS is open") runs AFTER _bridge_ticket() and hive_workers.guard(ticket),
        # so either 200 or 409 "Bridge cycle deferred:" proves (ticket, pid) unpacked cleanly without TypeError.
        if resp.status_code == 409:
            assert resp.json()["detail"].startswith("Bridge cycle deferred:"), resp.text
        else:
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["ok"] is True
            assert body["failures_collected"] == 1


def test_improvement_bridge_mirror_lock_is_bounded():
    import time as _time

    assert improvement_bridge._MIRROR_LOCK.acquire(blocking=False)
    try:
        t0 = _time.monotonic()
        with pytest.raises(TimeoutError, match="mirror_lock_timeout"):
            with improvement_bridge._bounded_mirror_lock(timeout_s=0.15):
                pass
        assert (_time.monotonic() - t0) < 2.0

        t1 = _time.monotonic()
        with pytest.raises(InterruptedError, match="guard_revoked"):
            with improvement_bridge._bounded_mirror_lock(timeout_s=5.0, guard=lambda: False):
                pass
        assert (_time.monotonic() - t1) < 1.0
    finally:
        improvement_bridge._MIRROR_LOCK.release()
