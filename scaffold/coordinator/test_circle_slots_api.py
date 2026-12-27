"""One installed, authenticated coordinator and real jobs for every local file slot."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import time

from PIL import Image
import pytest

from scaffold.capabilities.productivity_docs import _pdf, _simple
from scaffold.capabilities.productivity_xlsx import read_book
from scaffold.coordinator.circle_slots import input_slot
from scaffold.coordinator.test_circle_slots import CSV, PDF, WEBP, attach, picture, slot
from scaffold.coordinator.test_routes_comp import HIVE, USER, client

COMPOSE = "/api/comp/intent/compose"
CONFIRM = "/api/comp/intent/confirm"
CIRCLES = "/api/circles"
RESIZE = slot(242, size=[40, 32])


def _view(client):
    page = client.get(CIRCLES, headers=USER)
    assert page.status_code == 200 and "no-store" in page.headers["cache-control"]
    return page.json()


def _command(client, action, *, status=200, **request):
    page = _view(client)
    headers = {key: page[key] for key in ("profile", "profile_generation")}
    reply = client.post(CIRCLES, headers=USER, json={**headers, "action": action, **request})
    assert reply.status_code == status, reply.text
    return reply.json()


def _files(manifest, tmp_path, member):
    tag = "confidential" if member else "restricted"
    if manifest == CSV:
        return [attach(tag + ".csv", b"SKU,Qty\n00721,2\n" if member else b"SKU,Qty\n00011,4\n")]
    if manifest == PDF:
        inputs = []
        for title in ("West lab", "East hall") if member else ("Red studio", "Green field"):
            filename = tag + title + ".pdf"
            _simple(tmp_path, filename, "", [title], 1)
            inputs.append(attach(filename, (tmp_path / filename).read_bytes()))
        return inputs
    return [attach(tag + ".png", picture("red" if member else "green"))]


def _plan(client, content, hidden):
    response = client.post(COMPOSE, headers=USER, json=content)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["model_calls"] == 0 and body["graph"]["intent"]["raw_dialogue"] == ""
    assert all(value not in response.text for value in hidden)
    return {"proposal_id": body["t2_proposal"]["id"], "plan_sha256": body["plan_sha256"],
            "input_modality": "keyboard"}


def _run(client, content, hidden):
    fields = _plan(client, content, hidden)
    assert client.post(CONFIRM, headers=USER, json={**fields, "input_modality": "voice"}).status_code == 403
    approval = client.post(CONFIRM, headers=USER, json=fields)
    assert approval.status_code == 200, approval.text
    assert all(value not in approval.text for value in hidden)
    url = "/api/comp/intent/jobs/" + approval.json()["task_id"]
    end = time.monotonic() + 180
    while True:
        response = client.get(url, headers=USER)
        assert response.status_code == 200 and all(value not in response.text for value in hidden)
        task = response.json()["task"]
        if task["state"] not in ("queued", "running"):
            break
        assert time.monotonic() < end, task
        time.sleep(.15)
    assert task["state"] == "done" and "recipe" not in task, task
    artifact = client.get(url + "/output", headers=USER)
    assert artifact.status_code == 200 and sha256(artifact.content).hexdigest() == task["outputs"][0]["sha256"]
    return task, artifact.content


@pytest.mark.parametrize(("text", "manifest"), [
    ("TEE, convert this CSV to Excel.", CSV),
    ("Resize this photo to 40 by 32", RESIZE),
    ("Convert these images to WebP", WEBP),
    ("TEE, merge these PDFs into one PDF.", PDF),
], ids=["HIVE-070", "HIVE-242", "HIVE-243", "HIVE-044"])
def test_original_share_revoke_reapprove_member_files(client, tmp_path, text, manifest):
    owner, member = (_files(manifest, tmp_path, value) for value in (False, True))
    hidden = tuple(value for item in [*owner, *member] for value in item.values())
    task, source = _run(client, {"text": text, "input_files": owner}, hidden)
    assert task["circle_recipe"] == manifest
    cid = _command(client, "create", name="Workroom")["circle_id"]
    assert _view(client)["shareable"][0]["input_slot"] == input_slot(manifest)
    iid = _command(client, "share", task_id=task["id"], circle_id=cid)["item_id"]
    code = _command(client, "invite", circle_id=cid)["code"]
    profile = client.post("/api/profiles", headers=USER, json={"name": "Member"}).json()["profile"]["id"]
    assert client.post("/api/profiles/switch", headers=USER, json={"profile_id": profile}).is_success
    _command(client, "join", code=code)
    directory = _view(client)
    assert directory["items"][0]["input_slot"] == input_slot(manifest) and not directory["shareable"]
    assert all(value not in json.dumps(directory) for value in (*hidden, task["id"], code))

    def prepared():
        grant = _command(client, "prepare", item_id=iid, circle_id=cid)
        assert grant["recipe"] == manifest and all(value not in json.dumps(grant) for value in hidden)
        return {"recipe": grant["recipe"], "circle_use_id": grant["use_id"], "input_files": member}

    first = prepared()
    assert client.post(COMPOSE, headers=HIVE, json=first).status_code == 403
    earlier = _plan(client, first, hidden)
    _command(client, "flag", item_id=iid)
    assert client.post(COMPOSE, headers=USER, json=first).status_code == 400
    denied = client.post(CONFIRM, headers=USER, json=earlier)
    assert denied.status_code == 409, denied.text
    _command(client, "unflag", item_id=iid)
    assert client.post(COMPOSE, headers=USER, json=first).status_code == 400
    current = prepared()
    replay, result = _run(client, current, hidden)
    assert result != source and replay["circle_recipe"] == manifest
    assert replay["circle_use_id"] == current["circle_use_id"]
    assert client.post(COMPOSE, headers=USER, json=current).status_code == 400
    assert not _view(client)["shareable"]
    _command(client, "share", task_id=replay["id"], circle_id=cid, status=400)
    if manifest == CSV:
        (tmp_path / "returned.xlsx").write_bytes(result)
        cells, formulas = read_book(tmp_path, "returned.xlsx")
        assert not formulas and cells["Data!A2"] == "00721"
    elif manifest == PDF:
        (tmp_path / "returned.pdf").write_bytes(result)
        assert _pdf(tmp_path, "returned.pdf") == ["West lab", "East hall"]
    else:
        with Image.open(BytesIO(result)) as image:
            assert image.size == ((40, 32) if manifest == RESIZE else (128, 64))
            assert image.format == ("PNG" if manifest == RESIZE else "WEBP")
            r, g, b = image.getpixel((10, 10))[:3]
            assert r > 240 and g < 10 and b < 10
    for saved in client.state_dir.rglob("plans/*.json"):
        assert all(value not in saved.read_text("utf-8") for value in hidden)


def test_private_slot_discard_before_approval_then_new_solo_badge_and_trial(client, tmp_path):
    own = attach("private.csv", b"SKU,Qty\n00011,3\n")
    fresh = attach("new.csv", b"SKU,Qty\n00235,4\n")
    hidden = (*own.values(), *fresh.values())
    original, _ = _run(client, {"text": "Convert my CSV to Excel", "input_files": [own]}, hidden)
    _command(client, "keep", status=400, task_id=original["id"], circle_id="any")
    _command(client, "keep_badge", status=400, glyph="flower", accent="#f09911", author="other")

    def private_plan():
        draft = _command(client, "keep", task_id=original["id"])["draft_id"]
        grant = _command(client, "prepare", item_id=draft, circle_id="")
        assert grant["recipe"] == CSV and all(raw not in json.dumps(grant) for raw in hidden)
        return draft, {"recipe": grant["recipe"], "circle_use_id": grant["use_id"], "input_files": [fresh]}

    previous, plan = private_plan()
    pending = _plan(client, plan, hidden)
    _command(client, "discard", item_id=previous)
    assert client.post(CONFIRM, headers=USER, json=pending).status_code == 409
    assert client.post(COMPOSE, headers=USER, json=plan).status_code == 400
    assert not any(_view(client)["progress"].values())
    badge = _command(client, "keep_badge", glyph="flower", accent="#f09911")["draft_id"]
    _command(client, "equip", item_id=badge, circle_id="")
    draft, next_plan = private_plan()
    assert draft != previous
    replay, result = _run(client, next_plan, hidden)
    assert replay["circle_use_id"] == next_plan["circle_use_id"]
    _command(client, "keep", task_id=replay["id"], status=400)
    (tmp_path / "private.xlsx").write_bytes(result)
    cells, formulas = read_book(tmp_path, "private.xlsx")
    assert not formulas and cells["Data!A2"] == "00235"
    page = _view(client)
    assert page["items"] == page["circles"] == []
    assert page["progress"] == {"tool": 1, "cosmetic": 1}
    assert all(value not in json.dumps(page) for value in hidden)
    other = client.post("/api/profiles", headers=USER, json={"name": "Peer"}).json()["profile"]["id"]
    assert client.post("/api/profiles/switch", headers=USER, json={"profile_id": other}).is_success
    peer = _view(client)
    assert peer["drafts"] == peer["private_badges"] == [] and not any(peer["progress"].values())
    assert all(value not in json.dumps(peer) for value in (badge, draft, original["id"]))
    _command(client, "prepare", status=403, item_id=draft, circle_id="")
    _command(client, "equip", status=403, item_id=badge, circle_id="")
    _command(client, "discard", status=403, item_id=draft)
    _command(client, "keep", status=400, task_id=original["id"])
