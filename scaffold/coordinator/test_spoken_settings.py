"""End-to-end planning of spoken quantities. No engine loading, file use or approval."""
import os

import pytest

from scaffold.capabilities.media_language import spoken_integer
from scaffold.capabilities.operations import OPERATIONS
from scaffold.coordinator.genie_actions import recognize
from scaffold.coordinator.operation_intent import resolve_request
from scaffold.creative.design import ActionError, COLORS


def _say(n):
    ones = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
            "fifteen sixteen seventeen eighteen nineteen").split()
    if n < len(ones):
        return ones[n]
    if n < 100:
        return ("zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()[n // 10]
                + (" " + ones[n % 10] if n % 10 else ""))
    return ones[n // 100] + " hundred" + (" and " + _say(n % 100) if n % 100 else "")


@pytest.mark.parametrize("digits", [False, True], ids=["whole-number", "three-digits"])
def test_every_spoken_number_selects_the_matching_example_or_the_same_refusal(digits):
    for n in sorted(int(key[5:]) for key in OPERATIONS):
        number = _say(n)
        identifier = f"HIVE-{n:03d}"
        assert spoken_integer(number) == n
        ending = "digits " + " ".join(_say(int(c)) for c in identifier[-3:]) if digits else "number " + number
        text = "Run an example of tool " + ending
        try:
            expected = resolve_request(f"Run an example of {identifier}", {})
        except ActionError as refusal:
            with pytest.raises(ActionError) as error:
                resolve_request(text, {})
            assert str(error.value) == str(refusal) and identifier in str(refusal)
        else:
            actual = resolve_request(text, {})
            assert actual == expected
            assert actual["params"] == {"key": identifier, "example": True, "files": [], "arguments": None}


@pytest.mark.parametrize("ending", [
    "zero", "negative one", "minus ten", "one and two", "seven hundred twenty one", "seven hundred twenty", "two hundred one hundred",
    "two then upload it", "two and delete it", "one: {\"x\": 2}", "002 and three", "2.5", "one million",
])
def test_invalid_example_never_picks_a_different_tool(ending):
    with pytest.raises(ActionError):
        resolve_request("Run an example of tool number " + ending, {})


@pytest.mark.parametrize("words", [
    "zero zero zero", "seven two one", "seven two zero", "one", "one two", "two three four five", "zero 4 zero", "12",
    "zero forty", "negative one two", "zero zero one then upload it", 'zero zero one: {"n": 3}',
])
def test_digit_phrases_require_one_complete_installed_example(words):
    with pytest.raises(ActionError):
        resolve_request("Show a demo of tool digits " + words, {})


@pytest.mark.parametrize("body", [
    {"input_files": [{"name": "private.txt", "b64": "eA=="}]}, {"arguments": {"x": "owner"}},
])
def test_spoken_examples_never_bind_owner_inputs(body):
    with pytest.raises(ActionError, match="isolated sample"):
        resolve_request("Show a demo of tool number forty two", body)
    with pytest.raises(ActionError, match="isolated sample"):
        resolve_request("Show a demo of tool digits zero four two", body)


@pytest.mark.parametrize(("request_text", "action", "count", "color"), [
    ("Create a two dimensional pink rose", "illustration", 14, "pink"),
    ("Draw a three-dimensional violet rose with twenty-nine petals", "rose", 29, "violet"),
    ("Make a game about a blue rose with thirty six petals", "game", 36, "blue"),
    ("Make a movie of a three dimensional gold rose with fifteen petals", "film", 15, "gold"),
])
def test_spoken_forms_and_settings(request_text, action, count, color):
    item = resolve_request(request_text, {})
    assert item["action"] == action
    assert item["params"]["petal_count"] == count and item["params"]["petal_color"] == COLORS[color]


def test_duration_tempo_edit_and_unchanged_document_text():
    item = resolve_request("Make some dark music at one hundred and five beats per minute for twenty seconds", {})
    assert item["action"] == "music"
    assert item["params"] == {"mood": "dark", "bpm": 105, "seconds": 20}
    child = recognize("Change the tempo to eighty", item)
    assert child["params"] == {"mood": "dark", "bpm": 80, "seconds": 20} and item["params"]["bpm"] == 105
    copy = "Two dimensional, with thirty petals and eighty beats per minute."
    assert recognize("Brief: " + copy)["params"]["text"] == copy


@pytest.mark.parametrize("setting", [
    "negative eighty", "one and two", "zero", "-80", "88.5", "124,5", "forty four", "two hundred one",
    "one thousand", "1234567",
])
def test_invalid_tempo_never_becomes_a_default(setting):
    with pytest.raises(ActionError):
        resolve_request(f"Make gentle music at {setting} beats per minute", {})


@pytest.mark.parametrize(("phrase", "bpm", "length"), [
    ("create an instrumental at two hundred beats per minute", 200, 12),
    ("make gentle music for ninety seconds", 96, 90),
    ("please create a dark soundtrack for seventy seconds", 96, 70),
    ("make gentle music at a hundred beats per minute", 100, 12),
    ("make a beat with tempo of a hundred and two", 102, 12),
    ("make music at two hundred beats per minute for ninety seconds", 200, 90),
    ("make an instrumental for sixty one seconds at one hundred and eighty one bpm", 181, 61),
])
def test_ordinary_studio_music_has_consistent_limits(phrase, bpm, length):
    p = resolve_request(phrase, {})
    assert p["action"] == "music" and p["params"]["bpm"] == bpm and p["params"]["seconds"] == length


@pytest.mark.parametrize("phrase", [
    "HIVE-335: make music at two hundred beats per minute",
    "Make original music for ninety seconds",
    "Make a beat with tempo of -80", "Make a beat with tempo of 88.5", "Make a beat for -5 secs",
    "Make a beat for 2.5 s", "Make a beat for 1.5 sec", "Make a beat for five point five seconds",
    "Make a beat with tempo to two point five", "Make music for negative two seconds",
    "Make a beat for .5 s", "Make a beat for .5 sec", "Make a beat for -.5 secs",
    "Make a beat at .96 bpm", "Make a beat at -.96 bpm", "Make original music for .5 seconds",
    "Make a beat for .5\tseconds", "Make a beat for 1/5 s", "Make a beat with tempo of 90/2",
    "Make music at 90 bpm at 120 bpm", "Make music for 5 s for 7 s",
    "Create a .5 second movie of a red rose", "Draw a rose with .15 petals",
    "Draw a rose with petal count 15.5",
])
def test_bad_or_out_of_adapter_range_settings_refused(phrase):
    with pytest.raises(ActionError):
        resolve_request(phrase, {})


def test_speech_numbers_can_describe_measurements_or_ordinary_words():
    from scaffold.coordinator.genie_actions import spoken_settings
    assert spoken_settings("outline the project point by point") == "outline the project point by point"
    assert recognize("Outline the project point by point") is None
    assert spoken_settings("a temple with a hundred steps") == "a temple with a hundred steps"
    assert spoken_settings("a hundred steps by the sea") == "a hundred steps by the sea"
    plate = resolve_request("make a plate a hundred by sixty mm", {})
    assert plate["action"] == "sculta"
    assert plate["params"]["width"] == 100 and plate["params"]["depth"] == 60
    tray = resolve_request("make a box with two point five mm walls", {})
    assert tray["action"] == "sculta" and tray["params"]["shape"] == "tray" and tray["params"]["wall"] == 2.5
    changed = recognize("add walls two point five millimeters thick", recognize("make a box 60 by 50 by 25 mm"))
    assert changed["params"]["wall"] == 2.5 and changed["params"]["width"] == 60
    with pytest.raises(ActionError, match="open box"):
        recognize("Make a sealed box with two point five mm walls")


@pytest.mark.skipif(os.name != "nt", reason="SDXL is a workstation route")
@pytest.mark.parametrize(("phrase", "wanted"), [
    ("Draw a portrait of a lighthouse at the point by the sea", "point by the sea"),
    ("Make a painting of a temple with a hundred steps", "a hundred steps"),
    ("Use SDXL to paint a cliff at the point by the harbor", "point by the harbor"),
])
def test_engine_prompt_stays_literal(phrase, wanted):
    p = resolve_request(phrase, {})
    assert p["action"] == "engine" and p["params"]["engine"] == "sdxl-base-1.0"
    assert wanted in p["params"]["settings"]["prompt"]
