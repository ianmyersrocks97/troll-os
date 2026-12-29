"""Code maps answer last. Every request an installed tool knows keeps its tool, whatever is attached or saved."""
import base64
import io
import zipfile

import pytest

from scaffold.capabilities.operations import OPERATIONS, unavailable
from scaffold.coordinator import code_memory
from scaffold.coordinator.operation_intent import _rows, resolve_request
from scaffold.coordinator.tool_requests import REQUESTS
from scaffold.creative.design import ActionError


def archive(**files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name, text in files.items():
            z.writestr(name.replace("_", "."), text)
    return stream.getvalue()


def attach(name, data=b"X"):
    return {"input_files": [{"name": name, "b64": base64.b64encode(data).decode()}]}


SOURCE = attach("project.zip", archive(pay_py="def charge():\n    return checkout()\n"))


@pytest.fixture(autouse=True)
def engine(monkeypatch):
    monkeypatch.setattr(code_memory, "available", lambda: True)


def route(text, body=None):
    """The hardest case: a saved code map that claims to know every word."""
    try:
        recipe = resolve_request(text, body or {}, code_match=lambda term: True)
    except ActionError:
        return "refused"
    return recipe and (recipe["params"]["key"] if recipe["action"] == "operation" else recipe["action"])


def test_every_tool_request_keeps_its_tool():
    wrong = {}
    for key, (prompt, names) in REQUESTS.items():
        body = {"input_files": [{"name": name, "b64": "WA=="} for name in names]} if names else {}
        for text in (prompt, "Hey Trollie, " + prompt):
            got = route(text, body)
            if got != ("refused" if unavailable(OPERATIONS[key]) else key):
                wrong[text] = got
    assert not wrong


def test_no_tool_name_becomes_a_code_question():
    names = {name for key, tool in OPERATIONS.items() for name in (*tool.aliases, _rows()[key]["capability"])}
    assert len(names) > 1000
    # Route only the names whose words alone could be taken for a question about code.
    tempting = [(name, body) for name in names for body in ({}, SOURCE)
                if code_memory.prepare(name, body, code_match=lambda term: True)]
    assert tempting and not [name for name, body in tempting if route(name, body) == "code_memory"]


@pytest.mark.parametrize("words, body", [
    ("Find overlapping controls on this page", attach("menu.html", b"<nav id=controls>overlapping page</nav>")),
    ("Map this folder", attach("photos.zip", archive(beach_png="x"))),
    ("Explain this project", attach("plan.docx")),
    ("Map this codebase", attach("photo.png")),
    ("Find the overlapping buttons", attach("menu.html", b"<button>Go</button>")),
    ("Who are the callers for the radio show?", {}), ("What calls today?", {}),
    ("Where is my declared income?", {}), ("Find the function hall", {}),
    ("What methods does the doctor use?", {}),
])
def test_other_people_words_are_not_code(words, body):
    assert code_memory.prepare(words, body) is None


@pytest.mark.parametrize("words, body", [
    ("What calls charge?", {}), ("Where is checkout defined?", {}), ("Map this codebase", SOURCE),
    ("Find charge", SOURCE), ("What does checkout call?", SOURCE), ("Explain this project", SOURCE),
])
def test_code_words_still_reach_the_code_map(words, body):
    assert resolve_request(words, body)["action"] == "code_memory"


def test_settings_and_tool_names_survive_the_spoken_forms():
    assert resolve_request("make gentle music for ninety seconds", {})["params"]["seconds"] == 90
    if not unavailable(OPERATIONS["HIVE-334"]):
        words = "Narrate at one hundred and forty five words per minute: One hundred and forty five."
        assert resolve_request(words, {})["params"]["arguments"] == {
            "text": "One hundred and forty five.", "language": "en-us", "wpm": 145}
    for words in ("narrate this lesson", "narrate accessibility cues"):
        with pytest.raises(ActionError):   # The tool asks for its input. It never speaks its own name.
            resolve_request(words, {})
