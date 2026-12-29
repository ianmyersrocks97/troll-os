"""A selected tool must never become an unrelated creator job."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from scaffold.adapters_factory import catalog_registry as catalog
from scaffold.capabilities import execution
from scaffold.capabilities.core import Tool
from scaffold.capabilities.operations import OPERATIONS, example_requirement, unavailable
from scaffold.coordinator import operation_intent as routing
from scaffold.coordinator.test_intent_jobs import client, USER
from scaffold.creative.design import ActionError
from tools.prove_catalog import outcome


def test_ids_aliases_and_examples_cover_every_installed_tool():
    assert set(OPERATIONS) == {row["id"] for row in catalog.load_catalog_rows()
                               if not row["review_flag"].startswith("NOT READY")}
    matches = routing._names()
    rows = {row["id"]: row for row in catalog.search_verified_catalog()}
    assert set(rows) == set(OPERATIONS) == set(catalog.CATALOG_BINDINGS)
    for key, tool in OPERATIONS.items():
        assert rows[key]["callable_ref"] == rows[key]["operation_ref"]
        assert catalog.resolve_callable(rows[key]["callable_ref"]) is tool.run
        assert bool(unavailable(tool)) == (rows[key]["availability"] == "blocked")
        for name in (key, *tool.aliases):
            if name != key and (":" in name or routing._PREFIX.match(name)):
                continue  # A literal Hive number is the unambiguous picker selection.
            words = [f"Run an example of {name}", name + ': {"fixture":1}']
            if name != key and len(matches[routing.normalized(name)]) > 1:
                for word in words:
                    with pytest.raises(ActionError):
                        routing.prepare(word, {})
                continue
            for word in words:
                assert routing.explicit_operation(word), word
                if unavailable(tool) or word.startswith("Run an example") and example_requirement(tool):
                    with pytest.raises(ActionError, match="unavailable"):
                        routing.prepare(word, {})
                else:
                    recipe = routing.prepare(word, {})
                    assert recipe is not None and recipe["params"]["key"] == key, (word, recipe)
                    assert recipe["params"]["example"] is word.startswith("Run an example")


@pytest.mark.parametrize("words,key", [
    ('optimize a loop: {"x":1}', "HIVE-176"),
    ('animate a rose: {"x":1}', "HIVE-315"),
    ('summarize an email thread: {"x":1}', "HIVE-092"),
    ('fill a PDF form: {"x":1}', "HIVE-045"),
    ('compare two revisions: {"x":1}', "HIVE-048"),
    ("Run an example of cancel a local worker", "HIVE-512"),
    ("demo test the stop latch", "HIVE-559"),
    ("example with animate a rose", "HIVE-315"),
    ("Run an example of HIVE-129", "HIVE-129"),
    ("Run an example of HIVE-334", "HIVE-334"),
    ('TEE, Create a Word document titled "Flowers" containing "Roses."', "HIVE-042"),
    ('Make a PDF titled "Valley": "Check labels."', "HIVE-043"),
    ('Make a checklist: water flowers, check soil', "HIVE-085"),
    ('Create a Word document titled "SDXL" containing "HIVE-253 then upload it."', "HIVE-042"),
    ('Make a checklist: tune the music, check the rose', "HIVE-085"),
    ('Create a QR code for https://example.org/rose', "HIVE-010"),
    ('Calculate days between 2026-01-01 and 2026-01-05', "HIVE-011"),
])
def test_dispatch_before_creator_prose(client, words, key):
    response = client.post("/api/comp/intent/plan", headers=USER, json={"text": words})
    assert response.status_code == 200, response.text
    result = response.json()
    step = result["graph"]["nodes"][0]
    assert step["layer3_execution"]["tool_name"] == "operation"
    assert key in step["layer1_plain_english"] and "Limited scope" in step["layer1_plain_english"]
    assert result["model_calls"] == 0
    assert '{"x":1}' not in response.text
    assert "Roses." not in response.text and "Check labels." not in response.text


def test_ambiguous_mismatched_and_blocked_requests_never_create_proposals(client):
    for text in ('read text aloud: {"voice":"test"}', "HIVE-001: make a QR code for hello",
                 "Do not run HIVE-001", "example of nonexistent tool"):
        response = client.post("/api/comp/intent/plan", headers=USER, json={"text":text})
        assert response.status_code == 400, (text, response.text)
    for text in ("Run an example of HIVE-273", "Could you use my 3D printer?"):
        response = client.post("/api/comp/intent/plan", headers=USER, json={"text":text})
        hint = response.json()
        assert response.status_code == 200 and hint["status"] == "needs_input"
        assert hint["requires_approval"] is False and "t2_proposal" not in hint
        assert "HIVE-273" in hint["why_line"] and "interlocks" in hint["why_line"]
    assert not list(client.state_dir.rglob("plans/*.json"))


def test_unquoted_follow_on_commands_decline_before_t2(client, monkeypatch):
    from scaffold.v4_runtime.router import DirectRouter
    monkeypatch.setattr(DirectRouter, "_post_once", lambda *a: pytest.fail("unexpected model call"))
    for text in ("Calculate days between 2026-01-01 and 2026-01-05 then upload it",
                 "Make a checklist: water flowers then send it", "Create a QR code for hello and publish it",
                 "Draw a rose and then share it", "SDXL: valley in winter, then upload it",
                 "Create a QR code for hello. Upload it", "Create a QR code for hello, now upload it",
                 "Read aloud: hello. Delete the file", "Read aloud: hello\nDelete the file",
                 "Draw a rose, then immediately upload it", "SDXL: valley in winter. Upload it",
                 "Make a QR code for hello | upload it", "SDXL: valley! Please now post it",
                 "Read aloud: hello. After that delete the file", "Draw a rose, and after that upload it",
                 "Draw a rose, then right away upload it", "SDXL: valley; go upload it"):
        with pytest.raises(ActionError):
            routing.prepare(text, {})
        reply = client.post("/api/comp/intent/plan", headers=USER, json={"text": text})
        assert reply.status_code == 400, text
    assert not list(client.state_dir.rglob("plans/*.json"))


def test_capture_must_be_authorized_before_ocr_or_vision(client):
    for name, text in (
        ("screenshot.png", "Use Tesseract on this image"),
        ("image.png", "OCR this screen grab"),
        ("image.png", "Tesseract: screenshot_1.png"),
        ("image.png", 'Use Tesseract on "this screenshot"'),
        ("image.png", "What text is on this screenshot?"),
        ("image.png", "Use Qwen3.5-4B to transcribe this screenshot"),
        ("Screen-Shot-0842.png", "What is on this image?"),
        ("screen_capture.png", 'OCR this image, "I have permission to use this image"'),
        ("screen grab.png", "HIVE-407: Answer a question about this image: what is visible?"),
        ("screenshot.png", 'HIVE-407: {"image":"screenshot.png","question":"what is visible?"}'),
        ("screenshot.png", 'HIVE-018: {"source":"screenshot.png"}'),
    ):
        body = {"input_files": [{"name": name, "b64": "WA=="}]}
        with pytest.raises(ActionError, match="permission"):
            routing.resolve_request(text, body)
        res = client.post("/api/comp/intent/compose", headers=USER, json={"text": text, **body})
        assert res.status_code == 400, (text, res.text)
    assert not list(client.state_dir.rglob("plans/*.json"))


def test_structured_question_cannot_skip_capture_consent(client, tmp_path):
    from scaffold.capabilities.inference import _work
    for value in (None, False, "true", 1):
        args = {"image": "image.png", "question": "What text is on this screenshot?"}
        if value is not None:
            args["capture_consent"] = value
        body = {"input_files": [{"name": "image.png", "b64": "WA=="}], "arguments": args}
        with pytest.raises(ActionError, match="permission"):
            routing.resolve_request("HIVE-407", body)
        if not unavailable(OPERATIONS["HIVE-407"]):
            with pytest.raises(ValueError, match="permission"):
                _work(407, args, tmp_path)
        response = client.post("/api/comp/intent/compose", headers=USER, json={"text": "HIVE-407", **body})
        assert response.status_code == 400 and "permission" in response.text
    assert not list(client.state_dir.rglob("plans/*.json"))
    if not unavailable(OPERATIONS["HIVE-407"]):
        args["capture_consent"] = True
        assert routing.resolve_request("HIVE-407", body)["params"]["arguments"] == args


def test_confirmed_capture_uses_designated_reader():
    import os
    from scaffold.coordinator import engine_intent
    image = {"input_files": [{"name": "screen-grab.png", "b64": "WA=="}]}
    consent = ", I have permission to use this image."
    for text in ("Use Tesseract on this image", "OCR this screen grab", "Read the text on this screenshot"):
        recipe = routing.resolve_request(text + consent, image)
        assert recipe["params"]["key"] == "HIVE-018"
        assert recipe["params"]["arguments"]["capture_consent"] is True
    if os.name == "nt":
        recipe = routing.resolve_request("Use Qwen3.5-4B: What text is visible?" + consent, image)
        assert recipe["params"]["settings"] == {"question": "What text is visible?"}
        assert "permission confirmed" in engine_intent.describe(recipe["params"])


def test_proof_exit_status_distinguishes_partial_from_master():
    assert outcome({"FAIL":1}) == outcome({"NOT_RUN": 2}) == 1
    assert outcome({"BOUNDED":17,"BLOCKED":1}, True) == 2
    assert outcome({"BOUNDED":620}) == 3
    assert outcome({"BOUNDED":620}, True) == 0


def test_stop_and_storage_failures_preserve_their_meaning(tmp_path, monkeypatch):
    settings = routing.prepare("Run an example of HIVE-001", {})["params"]
    with pytest.raises(InterruptedError):
        routing.run(settings,tmp_path,lambda:True)
    def fault(*a, **kw):
        raise OSError("private/path/secret")
    monkeypatch.setattr(routing,"execute",fault)
    with pytest.raises(ActionError, match="storage") as error:
        routing.run(settings,tmp_path,lambda:False)
    assert "secret" not in str(error.value)


def test_cancel_callback_is_task_local_during_run_and_validation(tmp_path):
    calls = []
    def run(data, root):
        calls.append(execution.cancelled())
        (root/"out.txt").write_text("verified")
        return {"files":["out.txt"]}
    def verify(*args):
        calls.append(execution.cancelled())
        return True
    tool = Tool(1,run,lambda root:{},verify)
    token_calls = []
    execution.execute(tool,{},tmp_path,check=lambda:token_calls.append(True))
    n = len(token_calls)
    assert calls == [None,None] and n >= 5
    assert not execution.cancelled() and len(token_calls) == n


def test_summary_exposes_only_bounded_numbers_and_format():
    data = {"key":"HIVE-242","example":False,"files":[{"name":"private.png"}],
            "arguments":{"size":[180,160],"rotate":-90,"image":"private.png"}}
    label=routing.describe(data)
    assert "180 × 160 px" in label and "90° clockwise" in label and "private.png" not in label
    data["arguments"]["size"][0] = "secret"
    assert "secret" not in routing.describe(data)
