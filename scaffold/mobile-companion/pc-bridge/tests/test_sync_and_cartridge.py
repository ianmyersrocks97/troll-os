from __future__ import annotations

from pathlib import Path
import sys
import tempfile

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cartridge import validate_cartridge_manifest
from server import create_app


def _sample_cartridge(**overrides):
    base = {
        "schema_version": "1.0",
        "id": "pantheon-zeus-lora",
        "name": "Zeus Pantheon Persona LoRA",
        "version": "1.2.0",
        "slot_type": "lora_persona",
        "min_ram_gb": 8,
        "estimated_vram_mb": 120,
        "recommended_ctx": 4096,
        "engine": "llama_cpp",
        "base_model_sha256": "b" * 64,
        "weights_url": "https://100.77.10.2:8843/cartridges/zeus.lora.gguf",
        "system_prompt": "You speak with crisp architectural clarity.",
        "tool_definitions": [{"name": "emit_visual_cue", "description": "Morph Trollie"}],
        "ui_skin_ref": "pantheon:gold_temple",
        "thermal_fallback_mode": "drop_3d",
        "license": "Apache-2.0",
    }
    base.update(overrides)
    return base


def test_python_cartridge_validation_and_license_isolation() -> None:
    ok, errs = validate_cartridge_manifest(_sample_cartridge())
    assert ok, errs

    ok_no_sha, _ = validate_cartridge_manifest(_sample_cartridge(base_model_sha256=None))
    assert not ok_no_sha

    # R4-6 / R5 High: All GPL/AGPL variants and missing license refused in-process
    for bad_lic in (
        "GPL-3.0",
        "GPLv3",
        "AGPLv3",
        "GPL3",
        "GNU General Public License v3",
        "GNU GPL, version 2",
        "GPL/MIT",
        "(GPL)",
        "GPL+",
        "General Public License v3",
        "General Public Licence v3",
        " ",
        "",
    ):
        ok_bad, _ = validate_cartridge_manifest(_sample_cartridge(license=bad_lic, license_isolation="in_process"))
        assert not ok_bad, bad_lic

    ok_gpl_good, errs2 = validate_cartridge_manifest(_sample_cartridge(license="GPLv3", license_isolation="cli"))
    assert ok_gpl_good, errs2

    # Unknown fields and 0.0.0.0 refused
    assert not validate_cartridge_manifest(_sample_cartridge(extra_field=1))[0]
    assert not validate_cartridge_manifest(_sample_cartridge(weights_url="https://0.0.0.0:8843/m.gguf"))[0]


def test_sovereign_sync_downstream_and_upstream_routes(monkeypatch) -> None:
    monkeypatch.setenv("TROLLIE_DISABLE_MDNS", "1")
    with tempfile.TemporaryDirectory() as td:
        async def _exec(job: dict) -> str:
            return f"Done offload: {job['text']}"

        app = create_app(Path(td) / "sync.sqlite", bearer_token="sync-tok", executor=_exec)
        client = TestClient(app)
        auth = {"Authorization": "Bearer sync-tok", "X-HG-Device-Id": "pixel-sync"}
        pc_local = {**auth, "X-HG-PC-Local": "1"}

        # Publishing cartridge requires local PC header
        assert client.post("/api/v4/sync/cartridges", headers=auth, json=_sample_cartridge()).status_code == 403
        pub = client.post("/api/v4/sync/cartridges", headers=pc_local, json=_sample_cartridge())
        assert pub.status_code == 200

        # Version downgrade refused with 422
        assert client.post("/api/v4/sync/cartridges", headers=pc_local, json=_sample_cartridge(version="1.0.0")).status_code == 422

        # Invalid cartridge rejected with 422
        bad = client.post("/api/v4/sync/cartridges", headers=pc_local, json=_sample_cartridge(base_model_sha256=None))
        assert bad.status_code == 422

        # Malformed types (dict preferred_cartridge_id, huge ts, NaN) return 422 (never 500)
        assert client.post("/api/v4/sync/upstream", headers=auth, json={"conversation_logs": 5}).status_code == 422
        assert client.post("/api/v4/sync/upstream", headers=auth, json={"conversation_logs": [{"ts": "yesterday", "text": "hi"}]}).status_code == 422
        assert client.post("/api/v4/sync/upstream", headers=auth, json={"conversation_logs": [{"ts": 10**30, "text": "hi"}]}).status_code == 422
        assert client.post("/api/v4/sync/upstream", headers=auth, json={"conversation_logs": [{"ts": 10**400, "text": "hi"}]}).status_code == 422
        assert client.post(
            "/api/v4/sync/upstream",
            headers=auth,
            json={"offload_queue": [{"idempotency_key": "bad-pref", "prompt": "hi", "preferred_cartridge_id": {"x": 1}}]},
        ).status_code == 422

        # Downstream catalog & direct cartridge lookup
        cat = client.get("/api/v4/sync/catalog", headers=auth)
        assert cat.status_code == 200
        body = cat.json()
        assert body["mdns_service"] == "_trollos._tcp.local."
        assert len(body["cartridges"]) == 1
        assert body["ui_skins"] == ["pantheon:gold_temple"]

        one = client.get("/api/v4/sync/cartridges/pantheon-zeus-lora", headers=auth)
        assert one.status_code == 200 and one.json()["version"] == "1.2.0"

        # Upstream sync of logs, memories, and offload queue (idempotent & auto-dispatched into DurableJobManager!)
        up_payload = {
            "device_id": "pixel-sync",
            "conversation_logs": [{"ts": 1700000000, "role": "user", "text": "Queue a heavy video render"}],
            "local_memories": [{"id": "m1", "key": "pref_style", "value": "origami_folder", "updated_at": 1700000001}],
            "offload_queue": [
                {
                    "idempotency_key": "off-1",
                    "task_kind": "video_gen",
                    "prompt": "Render 5s Trollie morph loop",
                    "created_at": 1700000002,
                }
            ],
        }
        r1 = client.post("/api/v4/sync/upstream", headers=auth, json=up_payload)
        assert r1.status_code == 200
        assert r1.json()["ingested_logs"] == 1
        assert r1.json()["queued_offload_jobs"] == 1
        assert r1.json()["dispatched_offload_jobs"] == 1

        # Replaying same payload duplicates neither logs nor offload jobs
        r2 = client.post("/api/v4/sync/upstream", headers=auth, json=up_payload)
        assert r2.status_code == 200 and r2.json()["ingested_logs"] == 0 and r2.json()["queued_offload_jobs"] == 0
        q_rows = app.state.sync.list_offload_queue()
        assert len(q_rows) == 1 and q_rows[0]["state"] == "dispatched"

        # R4-9: Offload queue rejected with 409 when STOP is latched
        client.post("/api/v4/phone/stop", headers=auth)
        r3 = client.post(
            "/api/v4/sync/upstream",
            headers=auth,
            json={"offload_queue": [{"idempotency_key": "off-2", "task_kind": "research", "prompt": "blocked"}]},
        )
        assert r3.status_code == 409
