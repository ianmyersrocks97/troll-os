"""The scout's six sentences through the real coordinator: approval card, job, output, guest and offline."""
from __future__ import annotations

import time

import pytest

from scaffold.coordinator.test_routes_comp import USER, client, isolated_model_choice  # noqa: F401
from scaffold.scout import scout
from scaffold.scout.test_scout import REV, Site, desk as _desk, punctuator  # noqa: F401

HANDSFREE_LEVEL = "H1"


@pytest.fixture
def site(client, monkeypatch, tmp_path):  # noqa: F811
    """The app's own desk, with only its door replaced by the pretend model site."""
    pretend = Site()
    pretend.add("maker/punct", punctuator())
    borrowed = _desk.__wrapped__(tmp_path, pretend, monkeypatch)
    pretend.desk = scout._DESKS[str((client.state_dir / "scout").resolve())]
    borrowed.root = pretend.desk.root
    monkeypatch.setattr(pretend.desk, "call_door", borrowed.call_door)
    return pretend


def say(c, text):
    r = c.post("/api/comp/intent/plan", headers=USER, json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def yes(c, plan, how="keyboard"):
    return c.post("/api/comp/intent/confirm", headers=USER, json={
        "proposal_id": plan["t2_proposal"]["id"], "plan_sha256": plan["plan_sha256"], "input_modality": how})


def approved(c, text):
    reply = yes(c, say(c, text))
    assert reply.status_code == 200, reply.text
    tid = reply.json()["task_id"]
    until = time.monotonic() + 300        # the first look loads the catalog and the run history
    while (data := c.get(f"/api/comp/intent/jobs/{tid}", headers=USER).json())["task"]["state"] in ("queued", "running"):
        assert time.monotonic() < until, data
        time.sleep(.1)
    return data, c.get(f"/api/comp/intent/jobs/{tid}/output", headers=USER).text


def test_from_looking_to_putting_it_back(client, site):
    assert "not looked yet" in say(client, "what models did you find")["why_line"]
    plan = say(client, "look for new models")
    assert plan["requires_approval"] and "No model is downloaded" in plan["why_line"] and site.requests == []
    assert yes(client, plan, "voice").status_code >= 400 and site.requests == []       # a voice cannot approve
    data, text = approved(client, "look for new models")
    assert data["ok"] and data["task"]["outputs"][0]["name"] == "model-scout-look.md" and "maker/punct" in text
    listed = say(client, "what models did you find")
    assert not listed["requires_approval"] and "1. maker/punct" in listed["why_line"] and "t2_proposal" not in listed
    plan = say(client, "try number 1")
    assert plan["requires_approval"] and REV in plan["why_line"] and "bytes" in plan["why_line"]
    assert not any("/resolve/" in r.full_url for r in site.requests)
    assert "PASS." in approved(client, "try number 1")[1] and site.desk.in_use("HIVE-664") is None
    assert "Kept" in approved(client, "keep it")[1] and site.desk.in_use("HIVE-664")["repo"] == "maker/punct"
    assert "Removed" in approved(client, "remove that model")[1] and site.desk.in_use("HIVE-664") is None


def test_the_offline_switch_stops_the_approved_search(client, site):
    r = client.post("/api/system/offline-switch", headers=USER, json={"enabled": True})
    assert r.status_code == 200, r.text
    data, _ = approved(client, "look for new models")
    assert data["task"]["state"] == "failed" and "set to offline" in data["message"] and site.requests == []


def test_a_guest_cannot_use_or_read_the_scout(client, site):
    assert client.post("/api/profiles/guest/enter", headers=USER).status_code == 200
    for text in ("look for new models", "what models did you find"):
        assert client.post("/api/comp/intent/plan", headers=USER, json={"text": text}).status_code == 403
    assert site.requests == []
