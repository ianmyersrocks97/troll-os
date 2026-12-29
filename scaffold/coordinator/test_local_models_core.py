"""The AI core with a model service: a question is answered through the router, and STOP and clearing it reach the service."""
import json

import httpx
import pytest

from scaffold.coordinator.test_routes_comp import USER, client  # noqa: F401
from scaffold.local_models import desk


class Fake(desk.Models):
    def __init__(self):
        super().__init__("nowhere")
        self.did, self.asked, self.broken = [], [], False

    def transport(self):
        def answer(request):
            self.asked.append(json.loads(request.content))
            if self.did[-1:] == ["stop"]:
                return httpx.Response(423, json={"error": {"message": "Everything is stopped."}})
            return httpx.Response(200, json={"choices": [{"message": {"content": "Paris."}}], "usage": {"total_tokens": 9}})
        return httpx.MockTransport(answer)

    def _ask(self, path, body=None, timeout=10):
        return 200, {"running": False, "stopped": False, "data": []}

    def stop(self):
        if self.broken:
            raise OSError("no answer")
        self.did.append("stop")

    def clear(self):
        self.did.append("clear")


@pytest.fixture
def core(monkeypatch, request):
    fake = Fake()
    monkeypatch.setattr(desk, "from_environment", lambda: fake)   # before the core starts
    return request.getfixturevalue("client"), fake


def plan(client, text):
    got = client.post("/api/comp/intent/plan", headers=USER, json={"text": text, "data_class": "P0"})
    assert got.status_code == 200, got.text
    return got.json()


def test_a_question_is_answered_here(core):
    client, fake = core
    said = plan(client, "What is the capital of France?")
    assert (said["why_line"], said["model_calls"], said["requires_approval"]) == ("Paris.", 1, False)
    assert fake.asked[0]["max_tokens"] == 768 and fake.asked[0]["messages"][0]["content"] == "What is the capital of France?"
    assert "no local model yet" in plan(client, "which model are you using?")["why_line"]
    assert plan(client, "What is six times four?")["requires_approval"], "a tool that can do it still goes first"
    assert len(fake.asked) == 1


def test_stop_and_clear_reach_the_service(core):
    client, fake = core
    assert client.post("/api/stop", headers=USER, json={}).status_code == 200
    assert "stop" in fake.did and "clear" not in fake.did
    assert client.post("/api/system/clear-stop", headers=USER).status_code == 200
    assert fake.did[-1] == "clear"
    assert plan(client, "What is the capital of France?")["why_line"] == "Paris."
    fake.broken = True
    got = client.post("/api/stop", headers=USER, json={})
    assert got.status_code == 503 and "local_models" in got.text, "a STOP the service did not confirm is not called complete"
