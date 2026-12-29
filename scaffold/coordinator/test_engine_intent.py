"""Creator selection via typed and dictated requests, without starting model processes."""
from __future__ import annotations

import base64
import io
import os

import pytest
from PIL import Image

from scaffold.coordinator import engine_intent as route, genie_actions as studio
from scaffold.coordinator.test_intent_jobs import client, USER
from scaffold.creative.design import ActionError
from scaffold.gateway import creator


def picture():
    stream = io.BytesIO()
    Image.new("RGB", (20, 20), "blue").save(stream, format="PNG")
    return {"input_files": [{"name": "private-test-X89.png",
                              "b64": base64.b64encode(stream.getvalue()).decode("ascii")}]}


CASES = {
    "sdxl-base-1.0": "TEE, could you please use SDXL 512 by 512 12 steps seed 32: A private-test-X89 rose",
    "juggernaut-xl": "Juggernaut XL 512 by 512 12 steps seed 10: Ceramic vase private-test-X89",
    "ltx-2.5-22b-dev-int8": "LTX 2.5 512 by 320 17 frames 10 steps: A private-test-X89 opening rose",
    "ace-step-1.5-turbo": "ACE-Step ten seconds: Original instrumental, gentle strings, private-test-X89",
    "triposr": "TEE, turn this photo into a 3D model with TripoSR",
    "tesseract-5.4-eng": "Trollie, extract the text from this picture",
    "qwen3.5-4b": "Qwen 3.5 4B: Read the sign including private-test-X89",
    "gemma-4-e4b-it-qat": "Gemma 4 E4B: What does the sign say? Include private-test-X89",
    "gemma-4-26b-a4b-it-qat": "Gemma 4 26B: What colors are in private-test-X89?",
    "qwen3-reranker-0.6b": "Reranker: Rose colors | Arrival time | A private-test-X89 garden",
    "voicebox-kokoro-82m": "Read aloud with Kokoro: A new rose opens at sunrise. private-test-X89",
}
WORKSTATION = pytest.mark.skipif(os.name != "nt", reason="admitted workstation engines")


def body(engine):
    return picture() if creator.ENGINES[engine][0] in ("mesh", "vision", "ocr") else {}


def test_complete_engine_roster():
    assert set(CASES) == set(creator.ENGINES) == set(route._KEYWORDS)


@pytest.mark.parametrize("engine", CASES)
def test_all_creator_requests_require_approval_and_mask_content(engine, client, monkeypatch):
    def no_inference(*a, **kw):
        pytest.fail("a planner contacted a model before user approval")

    from scaffold.v4_runtime.router import DirectRouter
    monkeypatch.setattr(creator, "invoke", no_inference)
    monkeypatch.setattr(DirectRouter, "_post_once", no_inference)
    args = body(engine)
    path = "/api/comp/intent/" + ("compose" if args else "plan")
    response = client.post(path, headers=USER, json={**args, "text": CASES[engine], "data_class": "speech"})
    if why := creator.blocked_reason(engine):
        assert response.status_code == 200 and response.json()["status"] == "needs_input"
        assert response.json()["why_line"] == why and not response.json().get("t2_proposal")
        assert "private-test-X89" not in response.text
        return
    assert response.status_code == 200, response.text[:240]
    assert "private-test-X89" not in response.text
    assert all(b"private-test-X89" not in p.read_bytes() for p in client.state_dir.rglob("plans/*.json"))
    plan = response.json()
    assert plan["t2_proposal"]["id"] and plan["model_calls"] == 0
    [step] = plan["graph"]["nodes"]
    assert step["layer3_execution"]["tool_name"] == "engine"
    summary = step["layer1_plain_english"]
    kind, label, _ = creator.ENGINES[engine]
    assert label in summary
    assert (creator.CARD_NOTICE in summary) == (engine in creator.CARD_MIB)
    assert (creator.VISION_NOTICE in summary) == (kind == "vision")
    params = route.prepare(CASES[engine], args)["params"]
    assert params["engine"] == engine
    settings = params["settings"]
    if kind == "video":
        assert (settings["frames"], settings["steps"], settings["width"], settings["height"]) == (17,10,512,320)
        assert "17 frames, silent" in summary
    if kind == "music":
        assert settings["seconds"] == 10 and settings["lyrics"] == "[Instrumental]"
    if kind == "comfy":
        assert settings["steps"] == 12 and "12 steps" in summary
        assert settings["seed"] == (32 if engine.startswith("sdxl") else 10)
    if kind == "rerank":
        assert settings["query"] == "Rose colors" and len(settings["documents"]) == 2


@WORKSTATION
@pytest.mark.parametrize("text,engine", [
    ("Trollie, draw a painted meadow", "sdxl-base-1.0"),
    ("make a silent video of a steamship", "ltx-2.5-22b-dev-int8"),
    ("TEE could you please turn this photo into a three D model", "triposr"),
    ("What is the color of this car?", "qwen3.5-4b"),
    ("Read the label", "tesseract-5.4-eng"),
    ("Paint a kettle with Juggernaut XL", "juggernaut-xl"),
])
def test_natural_descriptions(text, engine):
    assert route.prepare(text, body(engine), generic=True)["params"]["engine"] == engine


@WORKSTATION
@pytest.mark.parametrize("text,expected", [
    ("Trollie, use Kokoro to read Come to the Rose Garden.", "Come to the Rose Garden."),
    ("Kokoro, say “The light is on.”", "The light is on."),
    ('Say "The train is at Platform 4" with Voicebox', "The train is at Platform 4"),
    ("Kokoro: Use the first repeat, and keep the last.", "Use the first repeat, and keep the last."),
])
def test_read_what_was_said_including_case(text, expected):
    settings = route.prepare(text, {})["params"]["settings"]
    assert settings["text"] == expected


@WORKSTATION
def test_quoted_data_do_not_change_engine_or_settings():
    job = route.prepare('Draw "SDXL 600 by 600" with Juggernaut XL', {})["params"]
    assert job["engine"] == "juggernaut-xl"
    assert job["settings"]["width"] == 1024 and "600 by 600" in job["settings"]["prompt"]
    assert route.prepare("Please use SDXL to draw windmills at 512 by 512", {})["params"]["settings"]["prompt"] == "draw windmills"


@pytest.mark.parametrize("request_text", [
    "Use SDXL and Juggernaut XL to draw a boat", "Run ACE-Step with LTX",
    "SDXL", "Use SDXL", "SDXL 512 by 512", "SDXL 101 by 512: boat",
    "LTX 34 frames: boat", "LTX 10 seconds: boat", "SDXL seed 1 seed 2: boat",
    "Kokoro", "Reranker: question | one document", "TripoSR: a house", "SDXL: paint a bridge then publish it",
])
def test_invalid_settings_decline_before_approval(request_text):
    with pytest.raises(ActionError):
        route.prepare(request_text, {})


@pytest.mark.parametrize("request_text", [
    "Don't create an image with SDXL", "Do not draw a blue rose",
    "What is a 3D rose?", "Tell me about a rose game", "Explain SDXL", "Why is music popular?",
])
def test_no_accidental_creator_job(request_text):
    assert route.prepare(request_text, {}, generic=True) is None
    assert studio.recognize(request_text) is None
