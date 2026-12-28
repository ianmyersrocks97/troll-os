"""Language variants must bind the same reviewed action and private arguments."""
import pytest

from scaffold.capabilities.operations import OPERATIONS, unavailable
from scaffold.coordinator.operation_intent import resolve_request
from scaffold.coordinator.tool_requests import REQUESTS
from scaffold.creative.design import ActionError


@pytest.mark.parametrize("direct, variation", [
    ("Calculate 7 * 13", "Yo Trollie, what's seven times thirteen real quick?"),
    ("Calculate 2.5 * 8", "Multiply two point five by eight"),
    ("Calculate 23 - 8", "Could you please subtract eight from twenty-three?"),
    ("Convert -11 Celsius to Fahrenheit", "How cold is negative eleven degrees Celsius in Fahrenheit?"),
    ("Convert 33 Fahrenheit to Celsius", "Hey, thirty three F, what's that in C?"),
    ("Make a QR for Green", "Could you turn Green into a QR code?"),
    ("Make a QR for WILD", "Put the word WILD in a QR code"),
    ("Make a QR for Blue", "Whip up a QR for Blue"),
    ("Give me 12 random numbers between 4 and 8", "Gimme a dozen numbers from four to eight at random"),
    ("Pick 1 random number from 7 to 12", "Give me a random number between seven and twelve"),
    ("Days between 2028-02-29 and 2028-05-04", "How long from February twenty-ninth to May fourth 2028?"),
    ("Days between 2025-12-25 and 2026-01-01", "Yo, how many days from Dec 25 2025 to Jan 1 in 2026?"),
    ("Run an example of HIVE-001", "Yo, show an example of tool digits zero zero one real quick"),
    ("Set a timer for 17 seconds", "Can you set a timer for seventeen seconds please?"),
    ("Draw a purple rose with 16 petals", "Yo Trollie, sketch me a purple rose with sixteen petals"),
    ("Build a game about a gold rose", "Yo, make me a game with a gold rose"),
    ("Summarize this note: One. Two. Three.", "Give me the gist of this: One. Two. Three."),
    ("Make a PDF called Weather: No rain.", "Whip up a PDF called Weather: No rain."),
])
def test_same_action_and_settings(direct, variation):
    expected = resolve_request(direct, {})
    assert expected and resolve_request(variation, {}) == expected


@pytest.mark.parametrize("prompt", [
    "Yo, can you not draw a rose?",
    "Please don't make a QR code for this",
    "Yo Trollie, run an example of tool digits zero one real quick",
    "Could you please make a QR code for blue and then send it?",
    "How long from February 30 to March 10 2026?",
    "Give me a dozen numbers from twelve to five at random",
    "Yo, set a timer for sixty seconds real quick",
])
def test_refusal_survives_friendly_language(prompt):
    with pytest.raises(ActionError):
        resolve_request(prompt, {})


def test_intro_does_not_change_literal_copy():
    content = "Could you please multiply two by five real quick?"
    for prefix, key in [("Yo, make a QR for ", "payload"), ("Hey, make me a PDF titled Demo: ", "text"),
                        ("Gimme the gist of this: ", "text")]:
        params = resolve_request(prefix + content, {})["params"]
        assert params.get("arguments", params)[key] == content


def test_narration_uses_existing_language_and_rate_checks():
    if unavailable(OPERATIONS["HIVE-334"]):
        pytest.skip("Local narration unavailable")
    expected = resolve_request("Read aloud: Hello there", {})
    assert expected == resolve_request("Yo, read aloud Hello there", {})
    settings = resolve_request("Narrate in English at 145 wpm: Two plus one.", {})["params"]["arguments"]
    assert settings == {"text": "Two plus one.", "language": "en-us", "wpm": 145}


def test_all_available_tool_templates_preserve_tool_identity():
    # Attachment contents are never opened during planning. No execution or microphone claim.
    for key, (prompt, names) in REQUESTS.items():
        if unavailable(OPERATIONS[key]):
            continue
        body = {"input_files": [{"name": file, "b64": "WA=="} for file in names]} if names else {}
        for request in ("Could you please " + prompt + "?", "Yo Trollie, " + prompt + " real quick"):
            plan = resolve_request(request, body)
            assert plan and plan["action"] == "operation" and plan["params"]["key"] == key, key
            assert not plan["params"]["example"]
