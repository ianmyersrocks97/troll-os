"""The existing user-only Offline Switch remains the only writer. Never call host nft in tests."""
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from scaffold.coordinator import host_policy
from scaffold.coordinator.server import create_app


SWITCH = "/api/system/offline-switch"
USER = {"X-HG-Token": "test-host-owner"}
WORKER = {"X-HG-Token": "test-host-worker"}


def make(tmp_path):
    return TestClient(create_app(tmp_path, token=USER["X-HG-Token"], hive_token=WORKER["X-HG-Token"], use_dbos=False))


def is_offline(c):
    r = c.get("/api/snapshot", headers=USER)
    assert r.status_code == 200
    return r.json()["control_state"]["offline_switch"]


def post(c, value):
    return c.post(SWITCH, headers=USER, json={"enabled": value})


def test_switch_rejects_invalid_or_unauthorized_before_network(tmp_path, monkeypatch):
    history = []
    monkeypatch.delenv("HEXGENIE_HOST_POLICY", raising=False)
    monkeypatch.setattr(host_policy, "apply", history.append)
    with make(tmp_path) as c:
        for hdr in ({}, WORKER, {**USER, "Origin": "https://untrusted.invalid"}):
            assert c.post(SWITCH, headers=hdr, json={"enabled": False}).status_code in (401, 403)
        for raw in ['{"enabled":false,"enabled":true}', '{}', 'null', '{"enabled":0}',
                    '{"enabled":"false"}', '{"enabled":false,"argv":["other"]}', '{"enabled":null}']:
            assert c.post(SWITCH, headers=USER, content=raw).status_code == 400
        assert c.post(SWITCH, headers=USER, content=" " * 513).status_code == 413
        assert c.post("/api/profiles/guest/enter", headers=USER).status_code == 200
        assert post(c, False).status_code == 403
        assert history == []


def test_mirror_restore_failure_and_round_trip(tmp_path, monkeypatch):
    changes = []

    def service(offline):
        changes.append(offline)
        raise OSError("private policy diagnostics")

    monkeypatch.setenv("HEXGENIE_HOST_POLICY", "1")
    monkeypatch.setattr(host_policy, "apply", service)
    with make(tmp_path) as c:
        assert len(changes) == 1 and is_offline(c) is True
        for want in (False, True):
            r = post(c, want)
            assert r.status_code == 503 and "private" not in r.text
            assert is_offline(c) is True
        assert changes[-3:] == [False, True, True]
        monkeypatch.setattr(host_policy, "apply", changes.append)
        assert post(c, False).json()["offline_switch"] is False
        assert is_offline(c) is False
    with make(tmp_path) as c:
        assert changes[-2:] == [False, False]
        assert post(c, True).json()["offline_switch"] is True
        assert changes[-1] is True
        assert is_offline(c) is True


@pytest.mark.parametrize("path", ["stop", "profiles/guest/enter"])
def test_delayed_service_cannot_release_after_close(tmp_path, monkeypatch, path):
    entered, release = threading.Event(), threading.Event()
    transitions = []

    def wait_for_ack(offline):
        transitions.append(offline)
        if not offline:
            entered.set()
            assert release.wait(45)

    monkeypatch.delenv("HEXGENIE_HOST_POLICY", raising=False)
    monkeypatch.setattr(host_policy, "apply", wait_for_ack)
    with make(tmp_path) as c, ThreadPoolExecutor(max_workers=1) as pool:
        assert post(c, True).status_code == 200
        pending = pool.submit(post, c, False)
        try:
            assert entered.wait(30)
            assert c.post("/api/" + path, headers=USER).status_code == 200
        finally:
            release.set()
        assert pending.result(timeout=30).status_code == 409
        assert transitions == [True, False, True]
        if path == "stop":
            assert is_offline(c) is True
            assert post(c, False).status_code == 423
            assert post(c, True).status_code == 200


def test_held_old_disable_loses_to_new_offline_action(tmp_path, monkeypatch):
    import scaffold.coordinator.f17_http as http
    import asyncio
    entered, release = threading.Event(), threading.Event()
    original = http.read_json

    async def held(request, **kwargs):
        if request.headers.get("x-delay-test"):
            entered.set()
            assert await asyncio.to_thread(release.wait, 40)
        return await original(request, **kwargs)

    monkeypatch.setattr(http, "read_json", held)
    monkeypatch.delenv("HEXGENIE_HOST_POLICY", raising=False)
    transitions = []
    monkeypatch.setattr(host_policy, "apply", transitions.append)
    with make(tmp_path) as c, ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(c.post, SWITCH, headers={**USER, "x-delay-test": "1"}, json={"enabled": False})
        try:
            assert entered.wait(30)
            assert post(c, True).status_code == 200
        finally:
            release.set()
        assert pending.result(timeout=30).status_code == 409
        assert transitions == [True] and is_offline(c) is True


@pytest.mark.parametrize("close", ["stop", "profile", "isolated", "isolated_clear"])
def test_close_after_host_ack_before_database_write(tmp_path, monkeypatch, close):
    """A stop or profile change while waiting for SQLite must win the last write."""
    from contextlib import closing
    from fastapi import HTTPException
    from scaffold.harmonia.membrane import Membrane

    db = tmp_path / "controls.sqlite"
    entered, release, invalid = threading.Event(), threading.Event(), threading.Event()
    updates, policy = [], []
    mirror = host_policy.Mirror(lambda: Membrane(db), updates.append)
    monkeypatch.setattr(host_policy, "apply", policy.append)
    original = Membrane._write_control

    def delayed(m, **kw):
        if kw.get("offline_switch") is False:
            entered.set()
            assert release.wait(45)
        return original(m, **kw)

    def validate():
        if invalid.is_set():
            raise HTTPException(409, detail="Session changed.")

    monkeypatch.setattr(Membrane, "_write_control", delayed)
    with closing(Membrane(db)) as owner, ThreadPoolExecutor(max_workers=1) as pool:
        owner.set_offline_switch(True)
        pending = pool.submit(mirror.change, False, mirror.ticket(), validate)
        try:
            assert entered.wait(30) and policy == [False]
            if close != "profile":
                owner.latch_stop_isolated()
                assert owner.control_state()["stop_latched"] is True
            if close == "isolated_clear":
                owner.clear_stop()
                assert owner.control_state()["stop_latched"] is False
            if close in ("stop", "profile"):
                invalid.set()
        finally:
            release.set()
        with pytest.raises(HTTPException) as err:
            pending.result(timeout=30)
        assert err.value.status_code == (423 if close == "isolated" else 409)
        assert policy == [False, True]
        assert owner.control_state()["offline_switch"] is True
        assert updates and all(row["control_state"]["offline_switch"] is True for row in updates)
