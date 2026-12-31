"""Tests for Trollie's unified layman's-terms clarifier and zero-unwanted-action gate."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scaffold.coordinator import layman_clarifier as lc
from scaffold.coordinator.server import create_app

USER = {"X-HG-Token": "layman-user-token-000000"}
HIVE = {"X-HG-Token": "layman-hive-token-000000"}

KIOSK_DIR = Path(__file__).resolve().parents[2] / "os-image/debian13_desktop/rootfs_overlay/usr/libexec/hexgenie"


@pytest.fixture
def client(tmp_path: Path):
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>layman</title>", encoding="utf-8")
    app = create_app(
        tmp_path / "state",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        html_path=html,
        use_dbos=False,
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        c.state_dir = tmp_path / "state"
        yield c


def test_unified_catalog_covers_tools_studios_and_desktop():
    catalog = lc.unified_catalog()
    ids = {item["id"] for item in catalog}
    assert len(catalog) >= 720
    assert "HIVE-001" in ids
    assert "HIVE-242" in ids
    assert "desktop:gesture-lab" in ids
    assert "desktop:controller-settings" in ids
    assert "studio:music" in ids


@pytest.mark.parametrize("prompt", [
    "clean up my files",
    "delete old stuff",
    "fix the audio",
    "make it look better",
    "uninstall app",
    "publish my video",
])
def test_ambiguous_or_destructive_requests_always_clarify_without_executing(client, prompt):
    resp = client.post("/api/comp/intent/plan", headers=USER, json={"text": prompt, "data_class": "P0"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "needs_input"
    assert body["requires_approval"] is False
    assert body["model_calls"] == 0
    clar = body["clarification"]
    assert isinstance(clar, dict) and clar["candidates"]
    assert clar["can_answer_by_voice"] is True
    assert "Nothing will run until you clarify and approve" in body["why_line"]
    # Zero T2 proposals or saved plans were created.
    assert not list(client.state_dir.rglob("plans/*.json"))
    assert not list(client.state_dir.rglob("plans/*.enc"))


@pytest.mark.parametrize("prompt", [
    "wait",
    "never mind",
    "don't do that",
    "cancel",
    "hold on",
    "actually no",
])
def test_abort_phrases_do_nothing(client, prompt):
    resp = client.post("/api/comp/intent/plan", headers=USER, json={"text": prompt})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "needs_input"
    assert body["requires_approval"] is False
    assert body["clarification"] is None
    assert "did nothing" in body["why_line"].lower()


def test_multi_turn_clarification_then_a9_gate(client):
    # Turn 1: vague layman phrase triggers clarification.
    r1 = client.post("/api/comp/intent/plan", headers=USER, json={"text": "make some audio"})
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["status"] == "needs_input" and b1["clarification"]
    clar_ctx = {
        "draft_id": b1["clarification"]["draft_id"],
        "original_hint": b1["clarification"]["original_hint"],
        "round": b1["clarification"]["round"],
        "candidates": [
            {k: c[k] for k in ("index", "id", "label", "category", "summary", "canonical_prompt")}
            for c in b1["clarification"]["candidates"]
        ],
    }

    # Turn 2: aborting clears cleanly with zero proposals.
    rabort = client.post(
        "/api/comp/intent/plan",
        headers=USER,
        json={"text": "never mind", "clarification_context": clar_ctx},
    )
    assert rabort.status_code == 200 and rabort.json()["clarification"] is None
    assert not list(client.state_dir.rglob("plans/*.json"))

    # Turn 3: select music studio option via spoken ordinal ("1") -> gets a T2 plan, still blocked for voice!
    music_idx = next(c["index"] for c in clar_ctx["candidates"] if c["id"] == "studio:music")
    r2 = client.post(
        "/api/comp/intent/plan",
        headers=USER,
        json={"text": str(music_idx), "clarification_context": clar_ctx},
    )
    assert r2.status_code == 200, r2.text
    b2 = r2.json()
    assert b2["status"] == "planned" and b2["requires_approval"] is True
    prop_id = b2["t2_proposal"]["id"]
    plan_sha = b2["plan_sha256"]

    # Charter A9: voice cannot confirm even after voice clarification.
    refused = client.post(
        "/api/comp/intent/confirm",
        headers=USER,
        json={"proposal_id": prop_id, "input_modality": "voice", "plan_sha256": plan_sha},
    )
    assert refused.status_code == 403 and "A9" in refused.json()["detail"]

    # Gesture cannot confirm either.
    refused_g = client.post(
        "/api/comp/intent/confirm",
        headers=USER,
        json={"proposal_id": prop_id, "input_modality": "gesture", "plan_sha256": plan_sha},
    )
    assert refused_g.status_code == 403

    # Tactile keyboard confirmation succeeds.
    ok = client.post(
        "/api/comp/intent/confirm",
        headers=USER,
        json={"proposal_id": prop_id, "input_modality": "keyboard", "plan_sha256": plan_sha},
    )
    assert ok.status_code == 200 and ok.json()["ok"] is True


def test_malformed_clarification_context_rejected(client):
    bad_cases = [
        "not-a-dict",
        {"draft_id": "bad", "candidates": []},
        {"draft_id": "0" * 24, "extra": "nope", "candidates": [{"index": 1, "id": "a", "label": "b", "canonical_prompt": "c"}]},
        {"draft_id": "0" * 24, "candidates": [{"index": 1, "id": "a", "label": "b\x00c", "canonical_prompt": "d"}]},
        {"draft_id": "0" * 24, "candidates": [{"index": 2, "id": "a", "label": "b", "canonical_prompt": "d"}]},
    ]
    for bad in bad_cases:
        resp = client.post(
            "/api/comp/intent/plan",
            headers=USER,
            json={"text": "1", "clarification_context": bad},
        )
        assert resp.status_code == 400, bad


def test_kiosk_intent_preserves_safe_clarification():
    sys.path.insert(0, str(KIOSK_DIR))
    import kiosk_intent

    clar = {
        "draft_id": "a" * 24,
        "original_hint": "fix audio",
        "round": 1,
        "candidates": [
            {"index": 1, "id": "studio:music", "label": "Compose music", "category": "audio",
             "summary": "Generate a loop", "canonical_prompt": "Create a dreamy instrumental loop at 88 BPM for 12 seconds"}
        ],
    }
    outcome = kiosk_intent._plan_result(
        {"status": "needs_input", "requires_approval": False, "why_line": "Which one?", "clarification": clar},
        "owner",
    )
    assert outcome.review is None
    assert outcome.message == "Which one?"
    assert outcome.clarification == clar

    # Unsafe control chars in clarification are dropped fail-closed.
    bad_outcome = kiosk_intent._plan_result(
        {"status": "needs_input", "requires_approval": False, "why_line": "Which one?",
         "clarification": {**clar, "candidates": [{**clar["candidates"][0], "label": "bad\u202elabel"}]}},
        "owner",
    )
    assert bad_outcome.clarification is None
