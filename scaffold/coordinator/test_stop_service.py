"""Troll OS: a STOP the STOP service (troll-stop.py) did not confirm is incomplete, and one that was cut off is settled at the
start. The two over a real socket: os-image/debian13_desktop/real_os/test_safety.py."""
import pytest
from fastapi.testclient import TestClient

from scaffold.coordinator import native_stop
from scaffold.coordinator.server import create_app

AUTH = {"X-HG-Token": "private-stop-test"}


def app(tmp_path):
    return create_app(tmp_path / "state", token=AUTH["X-HG-Token"], boot_token="private-boot", hive_token="worker", use_dbos=False)


@pytest.mark.parametrize("why, code", ((None, 200), ("stop_service: no answer", 503)))
@pytest.mark.parametrize("path", ("/api/stop", "/api/voice/barge-in"))
def test_only_a_confirmed_stop_is_complete(tmp_path, monkeypatch, why, code, path):
    asked = []
    monkeypatch.setattr(native_stop, "tell_system", lambda mark: asked.append(mark) or why)
    with TestClient(app(tmp_path), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        reply = client.post(path, json={})
        assert (reply.status_code, len(asked)) == (code, 1), reply.text
        assert (why or "") in reply.text
        assert (tmp_path / "state/stop_pending.json").exists() is bool(why), "an incomplete STOP stays written down"


def test_a_cut_stop_is_settled_before_anything_else(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(native_stop, "tell_system", lambda mark: asked.append(mark) or None)
    app(tmp_path / "clean")
    assert asked == []
    (tmp_path / "state").mkdir()
    (tmp_path / "state/stop_pending.json").write_text("{", "utf-8")   # the power went while it was written
    app(tmp_path)
    assert len(asked) == 1


def test_a_stop_that_cannot_be_written_down_keeps_the_core_from_starting(tmp_path, monkeypatch):
    monkeypatch.setattr(native_stop, "tell_system", lambda mark: "no answer")
    (tmp_path / "state").mkdir()
    (tmp_path / "state/stop_pending.json").write_text("{}", "utf-8")
    monkeypatch.setattr(native_stop, "marker_for", lambda root: tmp_path / "gone/STOP")
    with pytest.raises(RuntimeError):
        app(tmp_path)
