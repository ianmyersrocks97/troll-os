"""One routing contract for desktop, speech drafts and native file selection."""
import base64
import json
import os
from pathlib import PurePath
import re

import pytest

from scaffold.capabilities.operations import OPERATIONS, unavailable
from scaffold.capabilities import test_development_language as dev, test_web_language as web
from scaffold.gateway import creator
from scaffold.creative.design import ActionError
from .creator_catalog import creator_engines
from .genie_actions import describe, recognize
from .operation_intent import prepare, resolve_request
from .tool_requests import REQUESTS
from .test_intent_jobs import client, USER
from .test_operation_intent import job


def selection(names):
    # Only plan requests in the routing matrix. Actual outputs are separately
    # checked with the relevant real input formats.
    return {"input_files": [{"name": name, "b64": "WA=="} for name in names]} if names else {}


def test_neutral_examples_follow_the_live_route():
    assert not (set(REQUESTS) - set(OPERATIONS))
    for key, (phrase, names) in REQUESTS.items():
        assert not re.search(r"\b(?:I (?:consent|authori[zs]e|own|approve|agree|grant)|with (?:my )?(?:permission|consent))\b",
                             phrase, re.I), key
        assert "\n" not in phrase and len(phrase) <= 700
        assert all(PurePath(name).name == name and "\\" not in name for name in names)
        if unavailable(OPERATIONS[key]):
            continue
        body = selection(names)
        expected = prepare(phrase, body)
        assert expected and expected["params"]["key"] == key, key
        assert resolve_request(phrase, body) == expected, key
        assert resolve_request(f"{key}: {phrase}", body) == expected, key


def test_engine_listing_only_proposes_supported_routes(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("Browsing or parsing launched a model")
    monkeypatch.setattr(creator, "invoke", fail)
    choices = creator_engines()
    assert {row["id"] for row in choices} == set(creator.ENGINES)
    for row in choices:
        engine = row["id"]
        kind = creator.ENGINES[engine][0]
        files = ["example.png"] if kind in ("vision", "mesh", "ocr") else []
        if os.name != "nt" and kind != "ocr":
            assert row["availability"] == "blocked" and not row["prompt"] and row["blocked_reason"]
        else:
            assert row["availability"] == "check_on_run"
            plan = resolve_request(row["prompt"], selection(files))
            assert plan["action"] == "engine" and plan["params"]["engine"] == engine
            if files:
                with pytest.raises(ActionError):
                    resolve_request(row["prompt"], {})


@pytest.mark.parametrize("phrase,action", [
    ("Make a blue rose with twenty one pedals", "rose"),
    ("Make a blue 3D rose with twenty-one petals", "rose"),
    ("Draw a blue rose with 21 pedals", "illustration"),
    ("Make a game about a rose with twenty one petals", "game"),
    ("Make a movie of a rose with twenty one petals", "film"),
    ("Make a 120 by 80 by 8 mm blue mounting plate with four holes", "sculta"),
    ("Create a dreamy instrumental loop at 88 BPM for 12 seconds", "music"),
    ("Compare documents: one line versus two lines", "compare_docs"),
])
def test_existing_creator_and_dictation_routes(phrase, action):
    recipe = resolve_request(phrase, {})
    assert recipe["action"] == action
    if action in ("rose", "film", "game", "illustration"):
        assert recipe["params"]["petal_count"] == 21 and "21 petals" in describe(recipe)


def test_dictation_preserves_document_copy():
    phrase = "Make a blue rose with twenty one pedals"
    assert recognize(f"Make a PDF titled Cycling: {phrase}")["params"]["text"] == phrase
    assert recognize("Make an electric bicycle with twenty one pedals") is None


@pytest.mark.parametrize("phrase", [
    "Make a blue rose was twenty one else", "Make a blue rose with 7.5 petals",
    "Make a rose with 6 and 8 petals and 11 petals", "Make a rose with -6 petals",
    "Make a rose with one hundred petals", "Make a rose with forty pedals",
])
def test_unclear_or_invalid_rose_count_is_never_a_default(phrase):
    with pytest.raises(ActionError, match="petal"):
        resolve_request(phrase, {})


@pytest.mark.parametrize("number", [161, 162, 166, 173, 177, 180, 181, 184, 191, 197, 200])
def test_private_development_and_web_job(client, tmp_path, number):
    suite = dev if number < 181 else web
    folder = tmp_path / "selected"
    folder.mkdir()
    names = suite.selections(number, folder)
    originals = {name: (folder / name).read_bytes() for name in names}
    body = {}
    if names:
        body["input_files"] = [{"name": k, "b64": base64.b64encode(v).decode("ascii")} for k, v in originals.items()]
    task, raw = job(client, suite.PROMPTS[number], hidden=tuple(names), **body)
    assert raw and task["summary"]["engine"] == f"HIVE-{number}"
    assert all((folder / name).read_bytes() == data for name, data in originals.items())
    if number == 184:
        assert json.loads(raw)["status"] == 200
    if number == 200:
        assert json.loads(raw)["rollback"] is True


def test_editable_rose_dictation_must_be_confirmed(client):
    phrase = "make a blue rose with twenty one pedals"
    route = "/api/comp/intent/plan"
    reply = client.post(route, headers=USER, json={"text": phrase, "data_class": "P0"})
    assert reply.status_code == 200
    plan = reply.json()
    assert "21 petals" in " ".join(plan["steps"]) and phrase not in reply.text
    reply = client.post("/api/comp/intent/confirm", headers=USER, json={
        "proposal_id": plan["t2_proposal"]["id"], "plan_sha256": plan["plan_sha256"], "input_modality": "voice",
    })
    assert reply.status_code == 403
    assert not any(t["kind"] == "intent" for t in client.get("/api/tasks", headers=USER).json()["tasks"])
