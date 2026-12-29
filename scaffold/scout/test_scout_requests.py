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


def test_all_missing_specialists_have_working_search_hints_in_the_live_coordinator(client, site):
    from scaffold.scout import connected, needs

    rows = client.get("/api/show/scout", headers=USER).json()["needs"]
    assert connected.CONNECTED <= {row["id"] for row in rows}
    for key in connected.CONNECTED:
        hint = say(client, "How do I use " + key + "?")
        prompt = needs.search_prompt(key)
        assert prompt in hint["why_line"] and not hint["requires_approval"]
        plan = say(client, prompt)
        assert plan["requires_approval"] and "No model is downloaded" in plan["why_line"]
    assert not site.requests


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


def test_marked_files_only_used_offline_after_approval(client, site, monkeypatch):
    import base64
    import io
    import json
    from dataclasses import asdict
    from PIL import Image
    from scaffold.capabilities.test_kept_specialists import fixture
    from scaffold.scout import needs, screen
    from scaffold.scout.door_service import DOWNLOAD

    need = next(n for n in needs.missing() if n.id == "HIVE-718")
    entry = site.add("maker/reader", fixture(718), pipeline_tag="image-to-text")
    assert approved(client, "look for new models")[0]["ok"]
    site.requests.clear()
    found = {"needs": [asdict(need)], "candidates": [screen.judge(entry, entry, need)]}
    monkeypatch.setattr(site.desk, "findings", lambda: found)
    files, marked = [], []
    for i in range(5):
        image = io.BytesIO()
        Image.new("RGB", (60+i, 20), "white").save(image, "PNG")
        name = f"private-sample-{i}.png"
        files.append({"name": name, "b64": base64.b64encode(image.getvalue()).decode()})
        marked.append({"image": name, "answer": "Hello"})

    def plan():
        manifest = base64.b64encode(json.dumps(marked).encode()).decode()
        r = client.post("/api/comp/intent/compose", headers=USER, json={
            "text": "Try number one with my examples", "input_files": files + [{"name": "cases.json", "b64": manifest}]})
        return r

    marked[0]["image"] = "../outside.png"
    assert plan().status_code == 400 and not site.requests
    marked[0]["image"] = files[0]["name"]
    proposal = plan().json()
    assert proposal["requires_approval"] and "5 selected examples" in proposal["why_line"]
    assert DOWNLOAD.fullmatch(proposal["why_line"]) and "private-sample" not in json.dumps(proposal)
    assert not site.requests and yes(client, proposal, "voice").status_code >= 400 and not site.requests
    approved_plan = plan().json()
    reply = yes(client, approved_plan)
    assert reply.status_code == 200, reply.text
    tid = reply.json()["task_id"]
    until = time.monotonic() + 120
    while (data := client.get(f"/api/comp/intent/jobs/{tid}", headers=USER).json())["task"]["state"] in ("queued", "running"):
        assert time.monotonic() < until
        time.sleep(.1)
    assert data["ok"] and site.desk.history()[-1]["passed"] and site.desk.in_use("HIVE-718") is None, data.get("message")
    assert not list(site.desk.root.glob("marked-*"))
    assert site.requests and all("private-sample" not in r.full_url and not r.data for r in site.requests)
