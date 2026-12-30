"""Exercise recovery only against disposable markers and test databases. Never invoke hardware-stop.sh."""
from __future__ import annotations

from pathlib import Path
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE / "rootfs_overlay/usr/libexec/hexgenie")]
from scaffold.coordinator import native_stop
from scaffold.harmonia.membrane import Membrane


class Mode:
    active = True

    def enter_safe_mode(self, *, actor, reason):
        self.active = True

    def exit_safe_mode(self, *, actor):
        self.active = False
        return {"active": False}


@pytest.fixture
def sandbox(tmp_path):
    marker = tmp_path / "STOP"
    marker.write_bytes(b"sandbox stop")
    marker.chmod(0o600)
    m = Membrane(tmp_path / "harmonia.sqlite")
    try:
        m.latch_stop_isolated(actor="user")
        review = {"control_generation": m.control_state()["generation"], "hardware_stamp": native_stop.stamp(marker)}
        yield marker, m, review, Mode()
    finally:
        m.close()


def test_native_clear_does_not_touch_host_or_other_state_roots(sandbox):
    marker, m, review, safety = sandbox
    assert native_stop.marker_for(marker.parent) is None
    state, _ = native_stop.release(marker, review, m, safety, lambda: None)
    assert not marker.exists() and not state["stop_latched"] and not safety.active
    with pytest.raises(native_stop.StaleStop):
        native_stop.release(marker, review, m, safety, lambda: None)


def test_replaced_stop_marker_cannot_be_removed_by_older_review(sandbox):
    marker, m, review, safety = sandbox
    newer = marker.with_name("replacement")
    newer.write_bytes(b"replacement stop")
    newer.chmod(0o600)
    newer.replace(marker)
    with pytest.raises(native_stop.StaleStop):
        native_stop.release(marker, review, m, safety, lambda: None)
    assert m.control_state()["stop_latched"] and safety.active and marker.read_bytes() == b"replacement stop"


def test_stop_between_read_and_begin_immediate_vetoes_stale_release(sandbox, monkeypatch):
    marker, m, review, safety = sandbox
    original = m.clear_stop

    def second_stop(**kwargs):
        m.latch_stop_isolated(actor="user")
        return original(**kwargs)

    monkeypatch.setattr(m, "clear_stop", second_stop)
    with pytest.raises(native_stop.StaleStop):
        native_stop.release(marker, review, m, safety, lambda: None)
    state = m.control_state()
    assert state["stop_latched"] and state["generation"] == review["control_generation"] + 1
    assert marker.exists() and safety.active


def test_removal_fault_rolls_back_before_clearing_stop(sandbox, monkeypatch):
    marker, m, review, safety = sandbox
    original = Path.unlink

    def reject_marker(path, *a, **kw):
        if path == marker:
            raise OSError("intentional test failure")
        return original(path, *a, **kw)

    monkeypatch.setattr(Path, "unlink", reject_marker)
    with pytest.raises(OSError):
        native_stop.release(marker, review, m, safety, lambda: None)
    assert m.control_state()["stop_latched"] and marker.exists() and safety.active


@pytest.mark.parametrize("phase", (1, 2, 3, 4))
def test_profile_or_stop_change_aborts_release_and_fails_closed(sandbox, phase):
    marker, m, review, safety = sandbox
    checks = 0

    def invalidated():
        nonlocal checks
        checks += 1
        if checks == phase:
            raise native_stop.StaleStop()

    with pytest.raises(native_stop.StaleStop):
        native_stop.release(marker, review, m, safety, invalidated)
    assert m.control_state()["stop_latched"] and marker.exists() and safety.active


def test_late_recovery_failure_never_overwrites_newer_stop(sandbox, monkeypatch):
    marker, m, review, safety = sandbox

    def fail(*, actor):
        marker.write_bytes(b"a newer STOP")
        raise OSError("aborted recovery")

    monkeypatch.setattr(safety, "exit_safe_mode", fail)
    with pytest.raises(OSError):
        native_stop.release(marker, review, m, safety, lambda: None)
    assert m.control_state()["stop_latched"] and marker.read_bytes() == b"a newer STOP" and safety.active


def test_legacy_user_and_actor_guards_preserved(sandbox):
    _, m, _, _ = sandbox
    with pytest.raises(PermissionError):
        m.clear_stop(actor="hive")
    assert m.control_state()["stop_latched"]
    assert m.clear_stop(actor="user")["stop_latched"] is False


def test_guest_task_wal_open_failure_unwinds_startup(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from scaffold.coordinator import host_policy, server
    from scaffold.stage6.profiles import ProfileManager

    monkeypatch.setattr(host_policy, "required", lambda: True)
    monkeypatch.setattr(host_policy, "apply", lambda offline: None)
    root = tmp_path / "state"
    ready = tmp_path / "ready.json"
    app = server.create_app(root, token="local-user", hive_token="local-worker", use_dbos=False,
                            ready_file=ready, ready_info={"status": "ready"})
    closed = []
    shutdown = app.state.intent_jobs.shutdown
    close = ProfileManager.close

    def fail_open(*args, **kwargs):
        raise OSError("task database unavailable")

    def stop_jobs():
        shutdown()
        closed.append("jobs")

    def close_profile(manager):
        close(manager)
        closed.append("profiles")

    monkeypatch.setattr(server, "TaskStore", fail_open)
    monkeypatch.setattr(app.state.intent_jobs, "shutdown", stop_jobs)
    monkeypatch.setattr(ProfileManager, "close", close_profile)
    with pytest.raises(OSError, match="task database unavailable"):
        with TestClient(app):
            pytest.fail("the guest cannot serve requests without its task store")
    assert closed == ["jobs", "profiles"]
    assert not ready.exists()
    assert not (root / "harmonia.sqlite-wal").exists()


def test_guest_task_wal_allows_independent_readers_and_reopens_after_exit(tmp_path, monkeypatch):
    from contextlib import closing
    from fastapi.testclient import TestClient
    from scaffold.coordinator import host_policy
    from scaffold.coordinator.server import create_app
    from scaffold.coordinator.task_store import TaskStore

    monkeypatch.setattr(host_policy, "required", lambda: True)
    monkeypatch.setattr(host_policy, "apply", lambda offline: None)
    root = tmp_path / "state"
    wal = root / "hive.sqlite3-wal"
    app = create_app(root, token="local-user", hive_token="local-worker", use_dbos=False)
    with TestClient(app):
        with closing(TaskStore(root)) as writer:
            assert writer.store.db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
            assert writer.store.db.execute("PRAGMA synchronous").fetchone()[0] >= 2
            writer.store.set("test/guest_wal", {"committed": True})
        assert wal.stat().st_size > 0
        with closing(TaskStore(root)) as reader:
            assert reader.store.get("test/guest_wal") == {"committed": True}
            busy, frames, saved = reader.store.db.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
            assert busy == 0 and frames == saved and frames > 0
    assert not wal.exists()
    with closing(TaskStore(root)) as reopened:
        assert reopened.store.get("test/guest_wal") == {"committed": True}


def test_guest_stop_commit_visible_before_shutdown_and_durable_on_restart(tmp_path, monkeypatch):
    from contextlib import closing
    import sqlite3
    from fastapi.testclient import TestClient
    from scaffold.coordinator import host_policy
    from scaffold.coordinator.server import create_app

    # Use only a temporary profile and an inert stand-in for the guest policy socket.
    monkeypatch.setattr(host_policy, "required", lambda: True)
    monkeypatch.setattr(host_policy, "apply", lambda offline: None)
    root = tmp_path / "state"
    db = root / "harmonia.sqlite"
    wal = root / "harmonia.sqlite-wal"

    def client():
        app = create_app(root, token="local-user", hive_token="local-worker", use_dbos=False)
        return TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-HG-Token": "local-user"})

    with client() as first:
        assert first.post("/api/stop", json={}).status_code == 200
        assert wal.stat().st_size > 0
        with closing(sqlite3.connect(db)) as reader:
            assert reader.execute("PRAGMA journal_mode").fetchone() == ("wal",)
            assert reader.execute("SELECT stop_latched FROM control_state ORDER BY id DESC LIMIT 1").fetchone() == (1,)
            # A passive checkpoint can complete because the keeper has no read transaction.
            busy, frames, saved = reader.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
            assert busy == 0 and frames == saved and frames > 0
        assert first.get("/api/snapshot").json()["control_state"]["stop_latched"] is True
    assert not wal.exists()
    with client() as restarted:
        assert restarted.get("/api/snapshot").json()["control_state"]["stop_latched"] is True
        assert restarted.post("/api/system/clear-stop", json={}).json()["stop_latched"] is False
    assert not wal.exists()


def test_authenticated_native_recovery_rejects_stale_or_wrong_actor(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from scaffold.coordinator.server import create_app
    from scaffold.voice import local_speech

    monkeypatch.setattr(local_speech, "_probe", lambda: (None, "Disabled in test"))
    marker = tmp_path / "STOP"
    monkeypatch.setattr(native_stop, "marker_for", lambda _: marker)
    html = tmp_path / "home.html"
    html.write_text("<title>test</title>", encoding="utf-8")
    app = create_app(tmp_path / "state", html_path=html, token="native-user", hive_token="native-worker", use_dbos=False)
    route = "/api/system/clear-stop"
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-HG-Token": "native-user"}) as client:
        def status():
            stop = client.get("/api/health", headers={"X-HG-Stop-Status": "1"}).json()["native_stop"]
            assert stop.pop("latched") and stop.pop("hardware")
            return {**stop, "hardware_stamp": native_stop.stamp(marker), "input_modality": "keyboard"}

        assert "native_stop" not in client.get("/api/health").json()
        marker.write_bytes(b"test only")
        marker.chmod(0o600)
        assert client.post("/api/stop", json={}).status_code == 200
        review = status()
        payload = {"native_review": review}
        assert client.post(route, json=payload, headers={"X-HG-Token": "native-worker"}).status_code == 403
        for invalid in ({"input_modality": "voice"}, {"stop_generation": True}, {"path": "other"}):
            assert client.post(route, json={"native_review": {**review, **invalid}}).status_code == 400
        assert client.post("/api/stop", json={}).status_code == 200
        assert client.post(route, json=payload).status_code in (409, 423)
        latest = {"native_review": status()}
        assert client.post("/api/profiles/guest/enter", json={}).status_code == 423
        assert client.post(route, json=latest).json()["stop_latched"] is False
        assert client.post("/api/profiles/guest/enter", json={}).status_code == 200
        marker.write_bytes(b"guest stop")
        marker.chmod(0o600)
        assert client.post("/api/stop", json={}).status_code == 200
        assert client.post(route, json=latest).status_code == 403
        assert client.post("/api/profiles/guest/exit", json={}).status_code == 200
        assert client.post(route, json=latest).status_code == 409
        payload = {"native_review": status()}
        assert marker.exists()
        assert client.post(route, json=payload).json()["stop_latched"] is False
        assert not marker.exists()
        assert client.post(route, json=payload).status_code == 409


@pytest.mark.parametrize("hardware", [True, False], ids=["marker-only", "software-only"])
def test_child_stop_survives_restart_and_requires_fresh_adult_review(tmp_path, monkeypatch, hardware):
    from fastapi.testclient import TestClient
    from scaffold.coordinator.server import create_app
    from scaffold.voice import local_speech

    monkeypatch.setattr(local_speech, "_probe", lambda: (None, "Disabled in test"))
    monkeypatch.setattr(local_speech, "transcribe_bytes", lambda *_: pytest.fail("stopped audio reached ASR"))
    marker = tmp_path / "STOP"
    monkeypatch.setattr(native_stop, "marker_for", lambda _: marker)
    html = tmp_path / "home.html"
    html.write_text("<title>test</title>", encoding="utf-8")

    def session(token):
        app = create_app(tmp_path / "state", html_path=html, token=token, hive_token="worker", use_dbos=False)
        return TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-HG-Token": token})

    def review(client):
        status = client.get("/api/health", headers={"X-HG-Stop-Status": "1"}).json()["native_stop"]
        assert status.pop("latched") is True and status.pop("hardware") is hardware       # a start under the mark latches STOP too
        return {**status, "input_modality": "keyboard", "hardware_stamp": native_stop.stamp(marker)}

    switch, clear = "/api/profiles/switch", "/api/system/clear-stop"
    with session("first-boot") as client:
        adult = client.get("/api/profiles").json()["active_profile"]["id"]
        child = client.post("/api/profiles", json={"name": "child", "kind": "child"}).json()["profile"]["id"]
        assert client.post(switch, json={"profile_id": child}).status_code == 200
        if hardware:
            marker.write_bytes(b"no coordinator notification")
            marker.chmod(0o600)
        else:
            assert client.post("/api/stop", json={}).status_code == 200
    with session("next-boot") as client:
        assert client.get("/api/profiles").json()["active_profile"]["id"] == child
        for route in ("/api/tasks", "/api/profiles", "/api/profiles/preferences", "/api/circles",
                      "/api/comp/intent/plan", "/api/comp/intent/confirm", "/api/profiles/guest/enter"):
            assert client.post(route, json={}).status_code == 423, route
        assert client.post("/api/profiles", json={"name": "New adult", "kind": "adult"}).status_code == 423
        assert client.post("/api/profiles/guest/exit", json={}).status_code == 409
        assert len(client.get("/api/profiles").json()["profiles"]) == 2
        assert client.post("/api/voice/utterance", json={"mode": "draft", "audio_b64": "YQ=="}).status_code == 423
        assert client.post(clear, json={}).status_code == 403
        prior = review(client)
        assert client.post(clear, json={"native_review": prior}).status_code == 403
        assert client.post(switch, json={"profile_id": adult}).status_code == 423
        body = {"profile_id": adult, "native_recovery": prior}
        assert client.post(switch, json=body, headers={"X-HG-Token": "worker"}).status_code == 403
        assert client.post(switch, json={**body, "profile_id": child}).status_code == 403
        assert client.post(switch, json={**body, "native_recovery": {**prior, "input_modality": "voice"}}).status_code == 400
        assert client.post(switch, json=body).json()["active_profile"]["id"] == adult
        assert client.post(clear, json={"native_review": prior}).status_code == 409
        current = review(client)
        assert current["profile_generation"] != prior["profile_generation"]
        assert client.post(clear, json={"native_review": current}).json()["stop_latched"] is False
        assert not marker.exists()
