"""Language variants must bind the same reviewed action and private arguments."""
import pytest

from scaffold.capabilities.operations import OPERATIONS, unavailable
from scaffold.coordinator.operation_intent import example_help, resolve_request
from scaffold.coordinator.test_intent_jobs import USER, client
from scaffold.coordinator.tool_requests import REQUESTS
from scaffold.creative.design import ActionError


@pytest.mark.parametrize("direct, variation", [
    ("Calculate 7 * 13", "Yo Trollie, what's seven times thirteen real quick?"),
    ("Calculate 2.5 * 8", "Multiply two point five by eight"),
    ("Calculate 23 - 8", "Could you please subtract eight from twenty-three?"),
    ("Calculate 2 + 3", "Add two and three"),
    ("Calculate 105 + 22", "Add one hundred and five and twenty two"),
    ("Calculate 103 + 1", "Add a hundred and three and one"),
    ("Convert -11 Celsius to Fahrenheit", "How cold is negative eleven degrees Celsius in Fahrenheit?"),
    ("Convert 33 Fahrenheit to Celsius", "Hey, thirty three F, what's that in C?"),
    ("Make a QR for Green", "Could you turn Green into a QR code?"),
    ("Make a QR for WILD", "Put the word WILD in a QR code"),
    ("Make a QR for Blue", "Whip up a QR for Blue"),
    ("Make a QR for hello", "Make me one of those scannable square things for hello"),
    ("Make a QR for Green", "Make a Q R code for Green"),
    ("Make a QR for Green", 'Make a QR code with "Green"'),
    ("Make a QR for https://example.com", "Make a QR code from https://example.com"),
    ("Give me 12 random numbers between 4 and 8", "Gimme a dozen numbers from four to eight at random"),
    ("Pick 1 random number from 7 to 12", "Give me a random number between seven and twelve"),
    ("Days between 2028-02-29 and 2028-05-04", "How long from February twenty-ninth to May fourth 2028?"),
    ("Days between 2025-12-25 and 2026-01-01", "Yo, how many days from Dec 25 2025 to Jan 1 in 2026?"),
    ("Days between 2027-09-20 and 2027-10-21", "How long from Sept 20 to October 21 2027?"),
    ("Run an example of HIVE-001", "Yo, show an example of tool digits zero zero one real quick"),
    ("Run an example of HIVE-001", "Show me how the calculator works"),
    ("Run an example of HIVE-002", "Could you show me a demo of convert measurements?"),
    ("Set a timer for 17 seconds", "Can you set a timer for seventeen seconds please?"),
    ("Set a timer for 6 seconds", "Gimme a timer for six seconds"),
    ("Draw a purple rose with 16 petals", "Yo Trollie, sketch me a purple rose with sixteen petals"),
    ("Build a game about a gold rose", "Yo, make me a game with a gold rose"),
    ("Summarize this note: One. Two. Three.", "Give me the gist of this: One. Two. Three."),
    ("Summarize this note: One. Two.", "I don't understand this, summarize this: One. Two."),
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
    "How many days from Dec 31 to Jan 1 2026?",
    "Turn this into a QR",
    "Put my wifi password in a QR code",
    "I don't want you to summarize this: One. Two.",
    "Give me a dozen numbers from twelve to five at random",
    "Yo, set a timer for sixty seconds real quick",
])
def test_refusal_survives_friendly_language(prompt):
    with pytest.raises(ActionError):
        resolve_request(prompt, {})


def test_intro_does_not_change_literal_copy():
    assert resolve_request('Turn "this" into a QR', {})["params"]["arguments"]["payload"] == "this"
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
    for prompt in ("Read aloud: Please make time for the rose garden", "Say: Never give up",
                   "Make me a voiceover: Please make time for the rose garden",
                   "Generate spoken narration: Please make time for the rose garden",
                   "Read text aloud: Please make time for the rose garden",
                   "Narrate in English at 145 wpm: Please make time for the rose garden",
                   "Read aloud: The report is ready."):
        plan = resolve_request(prompt, {})
        assert plan["params"]["key"] == "HIVE-334"
        assert plan["params"]["arguments"]["text"] == prompt.split(": ", 1)[1]
    plan = resolve_request("Say: First line.\nSecond line.", {})
    assert plan["params"]["arguments"]["text"] == "First line. Second line."


@pytest.mark.parametrize("words", ["Make a QR code from this link", "Make a QR code with my wifi password",
                                   "Can you make a QR code please?", "Make a QR code", "Make a QR using my file"])
def test_qr_needs_the_actual_payload(words):
    with pytest.raises(ActionError):
        resolve_request(words, {})
    assert resolve_request('Make a QR for "from this link"', {})["params"]["arguments"]["payload"] == "from this link"


def test_discovery_does_not_submit_a_request(client):
    for prompt, answer in (("Make a QR code from this link", "exact text"),
                           ("How long from December 20 to January 5 2027?", "Give both years"),
                           ("What can you do?", "demos"), ("Show me demos for photos", "Demo of"),
                           ("How do I use tool number twelve?", "HIVE-012")):
        reply = client.post("/api/comp/intent/plan", headers=USER, json={"text": prompt}).json()
        assert reply["status"] == "needs_input" and reply["requires_approval"] is False
        assert answer in reply["why_line"] and "t2_proposal" not in reply
    assert not list(client.state_dir.rglob("plans/*.json"))


def test_readiness_is_a_question_and_never_an_action(monkeypatch):
    from scaffold.gateway import creator
    monkeypatch.setattr(creator, "blocked_reason", lambda name: "Add the matching pair in Models.")
    for topic, key in [("VR", "364"), ("my 3D printer", "273"), ("tool number one hundred and eighty nine", "189"),
                       ("pairing my phone", "612"), ("live streaming", "345"), ("tool 206", "206")]:
        assert "HIVE-" + key in example_help("What do I need for " + topic + "?")
    assert "matching pair" in example_help("Can I use Gemma 4 E4B here?")
    assert "matching pair" in example_help("Is SDXL installed on Troll OS?")
    assert example_help("Is this working?") is None
    assert example_help("Can I use VR and send my photo?") is None


def test_every_available_demo_advertises_a_round_tripping_name():
    from scaffold.capabilities.operations import example_requirement
    for key, tool in OPERATIONS.items():
        answer = example_help("How do I use " + key + "?")
        assert key in answer
        if not unavailable(tool) and not example_requirement(tool):
            demo = answer.split("“")[1].split("”")[0]
            assert resolve_request(demo, {}) == resolve_request("Demo of " + key, {}), key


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


@pytest.mark.parametrize("phrase, number, suggestion", [
    ("fire up a Podman container", 189, "Demo of tool 184"),
    ("launch my Android emulator", 206, "Demo of tool 188"),
    ("start WSL 2", 232, "Check Linux isolation"),
    ("use my 3D printer", 273, "Repair this mesh for 3D printing"),
    ("join my video call", 341, "Open Firefox"),
    ("go live on Twitch", 345, "Demo of tool 346"),
    ("play in VR", 364, "Demo of tool 363"),
    ("join an online game", 366, "Demo of tool 365"),
    ("hook up my phone", 612, "Demo of tool 611"),
    ("run an offline task on Android", 613, "Demo of tool 614"),
])
def test_device_guidance_is_an_explicit_choice(monkeypatch, phrase, number, suggestion):
    from scaffold.capabilities import platform_wsl
    from types import SimpleNamespace
    monkeypatch.setattr(platform_wsl, "os", SimpleNamespace(name="posix"))
    for prefix in ("Yo Trollie, ", "What do I need to ", "Could you please "):
        answer = example_help(prefix + phrase + "?")
        assert f"HIVE-{number}" in answer and suggestion in answer
    assert example_help(phrase + " and send my photo") is None
    assert example_help("Say: " + phrase) is None
    if suggestion.startswith("Demo"):
        assert resolve_request(suggestion, {})["params"]["key"] == "HIVE-" + suggestion[-3:]
    if number == 273:
        body = {"input_files": [{"name": "part.obj", "b64": "WA=="}]}
        assert resolve_request(suggestion, body)["params"]["key"] == "HIVE-271"


def test_unavailable_actions_show_a_hint_without_a_proposal(client, monkeypatch):
    from scaffold.coordinator import operation_intent
    monkeypatch.setattr(operation_intent, "unavailable", lambda tool: "Add the matching model in Models.")
    for key in ("HIVE-663", "HIVE-716", "HIVE-401", "HIVE-525", "HIVE-189"):
        response = client.post("/api/comp/intent/plan", headers=USER, json={"text": "Demo of " + key})
        assert response.status_code == 200
        reply = response.json()
        assert reply["status"] == "needs_input" and reply["requires_approval"] is False
        assert key in reply["why_line"] and "matching model" in reply["why_line"]
        assert "t2_proposal" not in reply
    assert not list(client.state_dir.rglob("plans/*.json"))


def test_linux_isolation_is_separate_from_wsl():
    from scaffold.coordinator.operation_intent import describe
    plan = resolve_request("Check Linux isolation", {})["params"]
    assert plan["key"] == "HIVE-231" and plan["arguments"] == {"check": "linux-isolation"}
    assert "Linux process isolation" in describe(plan)
    assert resolve_request("Check Python isolation", {})["params"]["arguments"] == {"check": "isolated-python"}
