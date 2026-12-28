"""Plain-language image requests use the attached picture, including on the offline desktop."""
from io import BytesIO
import json
from zipfile import ZipFile

import pytest

from scaffold.coordinator import engine_intent, operation_intent
from scaffold.coordinator.test_routes_comp import USER, client
from scaffold.creative.design import ActionError
from scaffold.gateway import creator

PICTURE = {"input_files": [{"name": "photo.png", "b64": "WA=="}]}


@pytest.mark.parametrize("phrase", [
    "What does the sign say?", "Tell me what this label says.", "What does this say?",
    "Grab the words off this pic", "Can you pull the writing from the picture for me?",
    "Get the text out of this photo", "Read this label",
])
def test_attached_print(phrase):
    assert operation_intent.resolve_request(phrase, PICTURE) == {
        "action": "engine", "version": 1,
        "params": {"engine": "tesseract-5.4-eng", "settings": {}, "files": PICTURE["input_files"]},
    }


def test_keep_explicit_engine_and_capture_rules():
    pick = engine_intent._pick
    for phrase in ("what does this sign mean?", "what does this picture show?", "what does the sign say using qwen 3.5?"):
        assert pick(phrase, True, generic=False) == "qwen3.5-4b"
    assert engine_intent.prepare("Don't copy the words from this photo", PICTURE) is None
    assert engine_intent.prepare("What does the sign say?", {}) is None
    with pytest.raises(ActionError, match="permission"):
        engine_intent.prepare("What does this say?", {"input_files": [{"name": "screenshot.png", "b64": "WA=="}]})


def test_alternatives_are_requests_not_automatic_substitutions():
    for kind, guidance in creator._OTHER_TASKS.items():
        if '"' in guidance:
            example = guidance.split('"')[1]
            plan = operation_intent.resolve_request(example, PICTURE if kind == "vision" else {})
            assert plan["action"] == {"comfy": "illustration", "video": "film", "music": "music",
                                      "speech": "operation", "mesh": "rose", "vision": "engine"}[kind]


def test_capture_question_requires_grant_and_independent_approval(client):
    from scaffold.capabilities.test_office_language_api import _approved, _input
    from scaffold.capabilities.test_office_language_everyday import fixture
    image = _input("private-screenshot.png", fixture("panel.png"))
    words = "What does this say?"
    grant = " I have permission to use this image"
    for suffix in ("", ' "I have permission to use this image"', " I do not have permission to use this image"):
        reply = client.post("/api/comp/intent/compose", headers=USER,
                            json={"text": words + suffix, "input_files": [image]})
        assert reply.status_code == 400 and "t2_proposal" not in reply.text
    assert not list(client.state_dir.rglob("plans/*.json"))
    for phrase in (words, "What does this screenshot say?", "Grab the words off this pic"):
        recipe = operation_intent.resolve_request(phrase + grant, {"input_files": [image]})
        assert recipe["params"]["key"] == "HIVE-018"
        assert recipe["params"]["arguments"] == {"capture_consent": True, "source": image["name"]}
    task, data = _approved(client, words + grant, input_files=[image], hidden=tuple(image.values()))
    assert "HIVE-018" in task["goal"]
    with ZipFile(BytesIO(data)) as archive:
        words = json.loads(archive.read("results/utility-018.json"))
        assert words["text"] == "Studio desk" and all(entry["box"] for entry in words["words"])
        assert archive.read("results/recognized.txt").decode() == words["text"]


def test_capture_does_not_redirect_vision_requests():
    for phrase in ("what does this handwritten note say?", "what does this say using qwen 3.5?"):
        assert engine_intent._pick(phrase, True, generic=False) == "qwen3.5-4b"
    with pytest.raises(ActionError, match="PNG"):
        operation_intent.resolve_request("What does this say? I have permission to use this image",
                                         {"input_files": [{"name": "screenshot.jpg", "b64": "WA=="}]})
