"""The desktop router takes its local endpoint and model from the hive's choice (hive.gpu_swap.interactive) and never waits for a swap.
STUBBED throughout: no model server is called, no model is loaded. The server tests need HIVE_REPO_ROOT to point at a HIVE that has hive.gpu_swap."""
from __future__ import annotations

import contextlib
import json
import sys

import pytest
from fastapi.testclient import TestClient

from scaffold import hive_root
from scaffold.v4_runtime.router import LOCAL_JOB, DirectRouter, job_of

if str(hive_root.HIVE_SRC) not in sys.path:
    sys.path.insert(0, str(hive_root.HIVE_SRC))

USER, HIVE = "user-token-hive-picks-0000000000", "hive-token-hive-picks-0000000000"
GPT, BIG = "openai/gpt-oss-20b", "qwen4-35b-a3b-nvfp4"
REPLY = {"choices": [{"message": {"content": "hi"}}]}


@pytest.fixture
def sent(monkeypatch):
    calls = []
    monkeypatch.setattr(DirectRouter, "_post_once", lambda self, url, body: (calls.append((url, body)), REPLY)[1])
    return calls


def resolver(**choice):
    return lambda: contextlib.nullcontext(choice)


def test_router_calls_the_chosen_model_and_records_why(sent):
    r = DirectRouter(resolve_local=resolver(endpoint="http://127.0.0.1:10102/v1", model=BIG, reason="preferred_is_running", preferred=BIG,
                                            request_extra={"chat_template_kwargs": {"enable_thinking": False}}))
    out = r.route("tell me something")
    assert sent == [("http://127.0.0.1:10102/v1/chat/completions",
                     {"chat_template_kwargs": {"enable_thinking": False}, "model": BIG,
                      "messages": [{"role": "user", "content": "tell me something"}], "max_tokens": 768})]
    assert out["target"] == BIG and out["model_choice_reason"] == "preferred_is_running" and out["preferred_model"] == BIG
    assert BIG in r.last_why_spoken() and "hive's pick" in r.last_why_spoken()


def test_router_declines_without_a_call_when_no_local_model_is_free(sent):
    r = DirectRouter(resolve_local=resolver(endpoint=None, model=None, reason="swap_in_progress", preferred=GPT))
    out = r.route("tell me something")
    assert sent == [] and out["mode"] == "declined" and out["reason"] == "local_switching:swap_in_progress" and "swapped" in r.last_why_spoken()


def test_router_still_refuses_a_non_loopback_choice(sent):
    r = DirectRouter(resolve_local=resolver(endpoint="http://example.com:1234/v1", model=GPT, reason=None, preferred=GPT))
    with pytest.raises(PermissionError):
        r.route("tell me something")
    assert sent == []


@pytest.mark.parametrize("text, task_type", [
    ("tell me something", None),
    ("what should I cook tonight?", None),
    ("I need to classify this feeling somehow, any thoughts?", None),        # not a request to classify
    ("Classify this message as spam or not: you won a prize", "classify"),
    ("tag these ideas: garden, taxes, gym", "tag"),
    ("please extract the date from: see you on 4 May", "extract-short"),
    ("Summarise this: the meeting moved to Friday", "summarise-short"),
    ("summarise this: " + "word " * 1000, None),                             # too long for the quick role
    ("fix the function that parses dates in utils.py", "small-code"),
    ("fix my dinner plan", None),
    ("think hard about whether I should move house", "hard-reasoning"),
])
def test_cheap_rules_label_a_desktop_request_and_unsure_has_no_task_type(text, task_type):
    assert job_of(text).get("task_type") == task_type and job_of(text)["input_tokens"] > 0


def test_the_resolver_sees_the_label_only_during_its_request(sent):
    seen = []
    r = DirectRouter(resolve_local=lambda: seen.append(dict(LOCAL_JOB.get())) or contextlib.nullcontext(
        {"endpoint": "http://127.0.0.1:1234/v1", "model": GPT, "reason": None, "preferred": GPT}))
    r.route("Classify this message: hello")
    assert seen[0]["task_type"] == "classify" and LOCAL_JOB.get() == {}


@pytest.fixture
def server(tmp_path, monkeypatch, sent):
    gpu_swap = pytest.importorskip("hive.gpu_swap", reason="this HIVE checkout has no gpu_swap")
    from scaffold.coordinator.server import create_app
    from scaffold.gateway import big_model

    swap = tmp_path / "swap"
    swap.mkdir()
    monkeypatch.setenv("HIVE_SWAP_DIR", str(swap))
    monkeypatch.setattr(big_model, "_state_path", lambda tool: tmp_path / "hexgenie-local-big.json")
    monkeypatch.setattr(big_model, "_health", lambda lane: None)
    monkeypatch.setattr(gpu_swap, "_big", lambda *a, **k: pytest.fail("a desktop request must never start or stop a model"))
    client = TestClient(create_app(tmp_path / "state", token=USER, hive_token=HIVE, use_dbos=False))
    hdr = {"Authorization": f"Bearer {USER}"}

    def ask(text="tell me something"):
        out = client.post("/api/v4/route", json={"text": text, "confidence": 0.99}, headers=hdr)
        assert out.status_code == 200, out.text
        return out.json(), client.get("/api/v4/route/why", headers=hdr).json()
    return tmp_path, swap, ask


def test_server_request_uses_the_everyday_model_and_the_why_log_names_it(server, sent):
    _, _, ask = server
    out, why = ask()
    assert out["result"] == "hi" and sent[0][1]["model"] == GPT and ":1234/" in sent[0][0]
    assert why["last_entry"]["model_choice_reason"] == "preferred_is_running" and GPT in why["why_spoken"]
    assert why["last_entry"]["model_role"] == "medium" and "(role: medium)" in why["why_spoken"]
    team = {m["id"]: m for m in why["roster"]}
    assert team[GPT]["state"] == "running" and team[BIG]["state"] == "not_ready" and "load check not passed" in team[BIG]["missing"]


@pytest.mark.parametrize("name, owner, declined", [("media", None, True), ("media", "hive", True), ("lms", None, True), ("lms", "hive", False)])
def test_server_request_never_loads_beside_a_lane_that_holds_the_card(server, sent, name, owner, declined):
    tmp, _, ask = server
    (tmp / f"hexgenie-{name}-lane.json").write_text(json.dumps({"model": "x", "owner": owner}), encoding="utf-8")
    out, _ = ask()
    assert (sent == [] and out["mode"] == "declined") if declined else sent


def test_server_passes_the_label_to_the_hive_and_still_never_swaps(server, sent, monkeypatch):
    from hive import gpu_swap
    real, jobs = gpu_swap.interactive, []
    monkeypatch.setattr(gpu_swap, "interactive", lambda state, job=None: jobs.append(job) or real(state, job=job))
    _, _, ask = server
    out, _ = ask("think hard about whether I should move house")
    assert jobs[0]["task_type"] == "hard-reasoning" and out["mode"] == "local-model" and sent[0][1]["model"] == GPT


def test_server_request_treats_an_unreadable_lane_file_as_held(server, sent):
    tmp, _, ask = server
    (tmp / "hexgenie-lms-lane.json").write_text("{", encoding="utf-8")
    assert ask()[0]["mode"] == "declined" and sent == []


def test_server_request_during_a_load_returns_at_once(server, sent):
    tmp, swap, ask = server
    (swap / "swap.json").write_text(json.dumps({"backend": BIG, "phase": "loading", "jobs": 0}), encoding="utf-8")
    (tmp / "hexgenie-local-big.json").write_text(json.dumps({"procs": []}), encoding="utf-8")
    out, why = ask()
    assert sent == [] and out["mode"] == "declined" and out["reason"] == "local_switching:swap_in_progress" and why["why_spoken"]
