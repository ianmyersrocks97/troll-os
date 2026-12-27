"""Exercise private creator jobs through the mounted API, including live gate races."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import threading
import time

import pytest

from scaffold.coordinator.test_routes_comp import (
    HIVE, USER, SOURCE, _sample_plan_json, client, isolated_model_choice,
)
from scaffold.coordinator.task_store import TaskStore
from scaffold.creative import rose_studio
from scaffold.harmonia.membrane import Membrane
from scaffold.v4_runtime.router import DirectRouter


def _plan(c, text="Make a blue 3D rose with 21 petals"):
    p = c.post("/api/comp/intent/plan", headers=USER, json={"text": text})
    assert p.status_code == 200, p.text
    data = p.json()
    return {"proposal_id": data["t2_proposal"]["id"], "input_modality": "keyboard",
            "plan_sha256": data["plan_sha256"]}


def _start(c, text="Make a blue 3D rose with 21 petals"):
    r = c.post("/api/comp/intent/confirm", headers=USER, json=_plan(c, text))
    assert r.status_code == 200, r.text
    return r.json()["task_id"]


def _wait(c, tid):
    url = "/api/comp/intent/jobs/" + tid
    deadline = time.monotonic() + 15
    while True:
        response = c.get(url, headers=USER)
        assert response.status_code == 200, response.text
        data = response.json()
        if data["task"]["state"] not in ("queued", "running"):
            return data
        assert time.monotonic() < deadline, data
        time.sleep(.02)


def test_only_reusable_sources_are_approved(client, monkeypatch, isolated_model_choice):
    def respond(self, url, body):
        return {"choices": [{"message": {"content": json.dumps(payload)}}]}
    monkeypatch.setattr(DirectRouter, "_post_once", respond)
    for template in ("summarize_note(title={{title}})", "summarize_note(text={{title}})"):
        payload = _sample_plan_json()
        payload["nodes"][0]["layer3_execution"]["command_template"] = template
        reply = client.post("/api/comp/intent/plan", headers=USER,
                            json={"text": "Summarize my missing notes", "data_class": "speech"})
        assert reply.status_code == 200, reply.text
        assert reply.json()["status"] == "needs_input" and "t2_proposal" not in reply.json()
        assert not reply.json()["requires_approval"] and SOURCE not in reply.text
    assert not list(client.state_dir.rglob("plans/*.json"))


@pytest.mark.parametrize("path", ("/api/snapshot", "/api/tasks", "/api/tasks/{id}"))
def test_private_reads_are_fenced_even_if_guest_enters_during_serialization(client, path, monkeypatch):
    tid = _start(client, "Summarize this note: This private cucumber harvest must wait.")
    assert _wait(client, tid)["task"]["state"] == "done"
    path = path.format(id=tid)
    page = client.get(path, headers=USER)
    assert tid in page.text and page.headers["cache-control"] == "no-store, private"
    for headers in (HIVE, {}):
        other = client.get(path, headers=headers)
        assert tid not in other.text and other.headers["cache-control"] == "no-store, private"
    read = TaskStore._read_task
    entered, release = threading.Event(), threading.Event()

    def delayed(self, key):
        row = read(self, key)
        if key == tid and self.intent_profile:
            entered.set()
            assert release.wait(8)
        return row

    with monkeypatch.context() as patch, ThreadPoolExecutor(1) as pool:
        patch.setattr(TaskStore, "_read_task", delayed)
        pending = pool.submit(client.get, path, headers=USER)
        try:
            assert entered.wait(5)
            assert client.post("/api/profiles/guest/enter", headers=USER).status_code == 200
        finally:
            release.set()
        stale = pending.result(timeout=8)
        assert stale.status_code == 409 and tid not in stale.text
        assert stale.headers["cache-control"] == "no-store, private"
    assert tid not in client.get(path, headers=USER).text
    assert client.get("/api/comp/intent/jobs/" + tid + "/output", headers=USER).status_code == 403


@pytest.mark.parametrize(("path", "body"), [
    ("/api/stop", {}), ("/api/voice/barge-in", {}),
    ("/api/harmonia/override", {"kind": "stop"}), ("/api/voice/command", {"text": "stop"}),
])
def test_stop_then_clear_never_releases_queued_or_inflight_jobs(client, monkeypatch, path, body):
    release, all_started = threading.Event(), threading.Event()
    invoked, stopped = [], []

    def slow(name, params, out, stop):
        invoked.append(name)
        if len(invoked) == 2:
            all_started.set()
        assert release.wait(15)
        stopped.append(stop())
        # Even a worker ignoring STOP cannot commit or grant adoption credit.
        file = out / "late.txt"
        file.write_text("late", encoding="utf-8")
        return file

    monkeypatch.setattr(rose_studio, "create", slow)
    jobs = client.app.state.intent_jobs
    try:
        old = _plan(client)
        ids = [_start(client) for _ in range(3)]
        assert all_started.wait(5)
        assert client.get("/api/tasks/" + ids[-1], headers=USER).json()["task"]["state"] == "queued"
        before = client.app.state.f17_gates.stop_gen
        r = client.post(path, headers=USER, json=body)
        assert r.status_code == 200, r.text
        assert client.app.state.f17_gates.stop_gen > before
        assert client.post("/api/system/clear-stop", headers=USER).status_code == 200
        assert client.post("/api/comp/intent/confirm", headers=USER, json=old).status_code == 409
        for tid in ids:
            data = _wait(client, tid)
            assert not data["ok"] and data["task"]["state"] == "cancelled"
    finally:
        release.set()
    barrier = threading.Barrier(3)
    done = [jobs.pool.submit(barrier.wait, 12) for _ in range(2)]
    barrier.wait(12)
    for future in done:
        future.result(timeout=5)
    assert invoked == ["rose", "rose"] and stopped == [True, True]
    with closing(TaskStore(client.state_dir)) as store:
        assert not store.store.get("intent/active")
        for tid in ids:
            assert not store.store.get("intent/output/" + tid)
            assert not store.store.get("task/" + tid)["outputs"]
    new = _start(client, "Summarize this note: A new request still works.")
    assert _wait(client, new)["task"]["state"] == "done"


def test_cancel_is_owner_only_and_final(client, monkeypatch):
    release, started, finished = threading.Event(), threading.Event(), threading.Event()

    def slow(name, params, out, stop):
        started.set()
        release.wait(15)
        if stop():
            finished.set()
        raise ValueError

    monkeypatch.setattr(rose_studio, "create", slow)
    try:
        tid = _start(client)
        assert started.wait(5)
        path = "/api/tasks/" + tid + "/revoke"
        assert client.post(path, headers=HIVE).status_code == 403
        response = client.post(path, headers=USER)
        assert response.status_code == 200 and response.json()["task"]["state"] == "cancelled"
        assert client.post(path, headers=USER).status_code == 409
        other = client.post("/api/profiles", headers=USER, json={"name": "Another", "kind": "adult"}).json()
        assert client.post("/api/profiles/switch", headers=USER,
                           json={"profile_id": other["profile"]["id"]}).status_code == 200
        assert client.post(path, headers=USER).status_code == 404
        assert client.get("/api/comp/intent/jobs/" + tid, headers=USER).status_code == 404
    finally:
        release.set()
    assert finished.wait(5)


@pytest.mark.parametrize("operation", ("submit", "confirm_and_consume_proposal"))
def test_slow_membrane_does_not_block_stop_or_authorize_late_output(client, monkeypatch, operation):
    entered, release = threading.Event(), threading.Event()
    real = getattr(Membrane, operation)

    def slow(*args, **kwargs):
        result = real(*args, **kwargs)
        entered.set()
        assert release.wait(12)
        return result

    data = {"text": "Make a blue 3D rose"} if operation == "submit" else _plan(client)
    endpoint = "/api/comp/intent/" + ("plan" if operation == "submit" else "confirm")
    monkeypatch.setattr(Membrane, operation, slow)
    with ThreadPoolExecutor(2) as pool:
        pending = pool.submit(client.post, endpoint, headers=USER, json=data)
        try:
            assert entered.wait(5)
            halt = pool.submit(client.post, "/api/stop", headers=USER)
            assert halt.result(timeout=2).status_code == 200
            assert client.post("/api/system/clear-stop", headers=USER).status_code == 200
        finally:
            release.set()
        assert pending.result(timeout=8).status_code == 423
    assert not [t for t in client.get("/api/tasks", headers=USER).json()["tasks"] if t.get("kind") == "intent"]


@pytest.mark.parametrize("cancel", ["stop", "revoke", "none"])
def test_recovery_warning_survives_a_previously_recorded_cancellation(client, monkeypatch, cancel):
    from scaffold.capabilities.core import RecoveryRequired
    from scaffold.gateway import creator
    entered, release = threading.Event(), threading.Event()

    def recover(*args, **kwargs):
        entered.set()
        assert release.wait(20)
        raise RecoveryRequired("internal diagnostic must not be displayed")

    monkeypatch.setattr(rose_studio, "create", recover)
    try:
        tid = _start(client)
        assert entered.wait(5)
        if cancel == "stop":
            assert client.post("/api/stop", headers=USER, json={}).status_code == 200
            assert client.post("/api/system/clear-stop", headers=USER).status_code == 200
        elif cancel == "revoke":
            assert client.post("/api/tasks/" + tid + "/revoke", headers=USER).status_code == 200
    finally:
        release.set()
    gate = threading.Barrier(3)
    done = [client.app.state.intent_jobs.pool.submit(gate.wait, 15) for _ in range(2)]
    gate.wait(15)
    for future in done:
        future.result(timeout=5)
    task = _wait(client, tid)["task"]
    assert task["state"] == ("failed" if cancel == "none" else "cancelled")
    assert task["run"]["blocked"] and task["run"]["recovery_required"]
    assert task["message"] == creator.ERRORS["cleanup"] and not task["outputs"]
    with closing(TaskStore(client.state_dir)) as store:
        assert not store.store.get("intent/output/" + tid)
