"""Plain-language image requests use the attached picture, including on the offline desktop."""
import pytest

from scaffold.coordinator import engine_intent, operation_intent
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
