"""Troll OS: a STOP the STOP service (troll-stop.py) did not confirm is incomplete, and one that was cut off is settled at the
start. The two over a real socket: os-image/debian13_desktop/real_os/test_safety.py."""
import threading
import time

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


@pytest.mark.parametrize("left", ('{"pending": true, "reason": "stop"}', "{"))
def test_a_stop_that_was_only_begun_can_be_cleared_after_a_restart(tmp_path, monkeypatch, left):
    """The power went after the first line of a STOP: nothing is latched yet. The restart shows a STOP, and a reviewed yes clears it whole."""
    mark = tmp_path / "STOP"
    monkeypatch.setattr(native_stop, "marker_for", lambda root: mark)
    monkeypatch.setattr(native_stop, "NOW_STOP", tmp_path / "now")
    (tmp_path / "state").mkdir()
    pending = tmp_path / "state/stop_pending.json"
    pending.write_text(left, "utf-8")
    with TestClient(app(tmp_path), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        def stop():
            return client.get("/api/health", headers={"X-HG-Stop-Status": "1"}).json()["native_stop"]
        assert stop()["latched"] is True and mark.exists()
        assert client.post("/api/system/clear-stop", json={}).status_code == 423, "never without the review"
        now = stop()
        review = {k: now[k] for k in ("profile_generation", "stop_generation", "control_generation")}
        reply = client.post("/api/system/clear-stop", json={"native_review": {**review, "hardware_stamp": native_stop.stamp(mark), "input_modality": "keyboard"}})
        assert reply.status_code == 200, reply.text
        assert not mark.exists() and not pending.exists()
        assert stop()["latched"] is False


def test_an_unfinished_stop_is_shown_as_a_stop(tmp_path):
    with TestClient(app(tmp_path), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        ask = lambda: client.get("/api/health", headers={"X-HG-Stop-Status": "1"}).json()["native_stop"]["latched"]
        assert ask() is False
        (tmp_path / "state/stop_pending.json").write_text('{"pending": true, "reason": "stop"}', "utf-8")
        assert ask() is True


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """A real PC's marks, in a folder of the test."""
    (tmp_path / "run").mkdir()
    monkeypatch.setenv("HEXGENIE_STOP_SERVICE", "/nowhere")
    monkeypatch.setattr(native_stop, "marker_for", lambda root: tmp_path / "STOP")
    monkeypatch.setattr(native_stop, "NOW_STOP", tmp_path / "run/now")
    monkeypatch.setattr(native_stop, "CLEARING", tmp_path / "run/clearing")
    monkeypatch.setattr(native_stop, "KEYS_STOP", tmp_path / "run/keys", raising=False)
    monkeypatch.setattr(native_stop, "_begun", 0, raising=False)
    monkeypatch.setattr(native_stop, "tell_system", lambda mark: None)
    return tmp_path


def native_stop_of(client):
    return client.get("/api/health", headers={"X-HG-Stop-Status": "1"}).json()["native_stop"]


def clear(client, mark):
    now = native_stop_of(client)
    review = {k: now[k] for k in ("profile_generation", "stop_generation", "control_generation")}
    return client.post("/api/system/clear-stop", json={"native_review": {**review, "hardware_stamp": native_stop.stamp(mark), "input_modality": "keyboard"}})


@pytest.mark.parametrize("path, body", (("/api/stop", {}), ("/api/voice/barge-in", {}), ("/api/harmonia/override", {"kind": "stop"})))
def test_a_stop_is_in_memory_before_the_drive_is_touched(pc, monkeypatch, path, body):
    """The drive hangs in the first write of this STOP. The mark that ends everything, this core too, is there by then."""
    import os
    let_go, hung, real = threading.Event(), threading.Event(), os.replace
    def replace(a, b):
        if str(b).endswith("stop_pending.json"):
            hung.set(); let_go.wait(20)
        return real(a, b)
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        monkeypatch.setattr(os, "replace", replace)
        got = []
        asks = threading.Thread(target=lambda: got.append(client.post(path, json=body))); asks.start()
        assert hung.wait(15)
        try:
            assert native_stop.NOW_STOP.exists()
        finally:
            let_go.set(); asks.join(30)
        assert got[0].status_code == 200, got[0].text
        assert not native_stop.NOW_STOP.exists(), "it finished, so nobody has to end this core"


def test_a_stop_that_left_work_running_keeps_its_mark_in_memory(pc, monkeypatch):
    monkeypatch.setattr(native_stop, "tell_system", lambda mark: "stop_service: no answer, own mark: OSError")
    monkeypatch.setattr(native_stop, "restore", lambda path, real=native_stop.restore: real(path) if path == native_stop.NOW_STOP else (_ for _ in ()).throw(OSError(30, "read-only")))
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        assert client.post("/api/stop", json={}).status_code == 503
        assert native_stop.NOW_STOP.exists()


@pytest.mark.parametrize("name", ("NOW_STOP", "KEYS_STOP"))
def test_no_job_begins_while_only_memory_knows_of_stop(pc, monkeypatch, name):
    """The STOP service is frozen and a look at the drive never returns. A job of the core asks as it always does."""
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        status = lambda: client.get("/api/health", headers={"X-HG-Stop-Status": "1"}).json()["native_stop"]["latched"]
        assert status() is False
        getattr(native_stop, name).touch()
        monkeypatch.setattr(native_stop, "stamp", lambda path: time.sleep(60))
        begun = time.monotonic()
        made = client.post("/api/tasks", json={"goal": "count to ten"})
        assert made.status_code == 423, made.text
        assert time.monotonic() - begun < 10


def test_until_a_clear_is_done_stop_counts_for_new_work_and_the_clear_is_no_new_stop(pc, monkeypatch):
    """Check 11 and the virtual PC: the marks were gone, and the clear waited for the drive. New work could begin. And a look at STOP between
    the two marks, both of the same STOP, called the clear off."""
    monkeypatch.setattr(native_stop, "_ask", lambda path, word, patience: {"ok": True})
    (pc / "STOP").touch(); native_stop.NOW_STOP.touch()
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        native_stop.NOW_STOP.touch(); native_stop_of(client)
        codes, unlink = [], type(pc).unlink
        def look(path, *a, **k):
            unlink(path, *a, **k)
            if path in (native_stop.NOW_STOP, pc / "STOP"):
                native_stop_of(client); codes.append(client.post("/api/tasks", json={"goal": "count to ten"}).status_code)
        monkeypatch.setattr(type(pc), "unlink", look)
        reply = clear(client, pc / "STOP")
        assert reply.status_code == 200, reply.text
        assert codes[:2] == [423, 423] and not native_stop.CLEARING.exists()
        assert native_stop_of(client)["latched"] is False
        assert client.post("/api/tasks", json={"goal": "count to ten"}).status_code != 423


@pytest.mark.parametrize("left", (False, True))
def test_a_clear_that_was_cut_off_is_a_stop_again(pc, monkeypatch, left):
    """The core was ended after its database said that STOP is off. Nothing else was on the drive yet."""
    asked = []
    monkeypatch.setattr(native_stop, "tell_system", lambda mark: asked.append(mark))
    native_stop.CLEARING.touch()
    if left:
        (pc / "STOP.left").touch()
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        assert native_stop_of(client)["latched"] is True and not native_stop.CLEARING.exists()
        assert (len(asked), (pc / "STOP").exists()) == ((0, False) if left else (1, True)), "a STOP of the core alone stays one"
        assert client.post("/api/tasks", json={"goal": "count to ten"}).status_code == 423


def test_a_core_that_was_ended_puts_what_it_left_in_order(pc, monkeypatch):
    """Troll OS ends the core at every STOP, in the middle of whatever it does. The next one begins under the mark: a run it finds is
    paused, a request is called stopped, and STOP is latched as if the old one had done it. Nothing of it goes on, also not after a clear."""
    from scaffold.coordinator import photo_workflow
    from scaffold.coordinator.task_store import TaskStore
    asked = []
    monkeypatch.setattr(native_stop, "tell_system", lambda mark: asked.append(mark) and None)
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH):
        pass
    ts = TaskStore(pc / "state")
    try:
        for tid, kind in (("run-1", "photo_batch"), ("genie-" + "a" * 32, "intent")):
            ts.store.set("task/" + tid, {"id": tid, "rev": 1, "kind": kind, "state": "running", "title": "x", "profile_id": "p", "events": [], "recovery": {"mode": "do", "version": 1},
                                         "versions": [], "run": {"state": "running", "workflow_id": "w", "items": [{"id": "i", "status": "pending"}]}})
        ts.store.set("intent/active", ["genie-" + "a" * 32]); ts.store.set("task/index", ["run-1"])
    finally:
        ts.close()
    (pc / "STOP").touch()
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        now = client.get("/api/health", headers={"X-HG-Stop-Status": "1"}).json()["native_stop"]
        assert now["latched"] is True and asked == [], "this STOP is known. A core that keeps dying must not press it again and again"
        ts = TaskStore(pc / "state")
        try:
            assert ts.get_task("run-1")["run"]["state"] == "paused"
            intent = ts.store.get("task/genie-" + "a" * 32)
            assert (intent["state"], intent["run"]["error"]) == ("cancelled", "Stopped. No file was published.")
        finally:
            ts.close()
    assert not native_stop.NOW_STOP.exists() and not (pc / "state/stop_pending.json").exists()
    assert photo_workflow._stop_requested(pc / "state") is True


def test_a_stop_that_was_cleared_without_the_core_still_counts_for_it(pc, monkeypatch):
    """The core was broken, so the owner cleared STOP without it. It never learned of that STOP. When it works again it begins stopped.
    That is its own business until it is cleared too: it never writes stop_pending.json, which would be a STOP for the whole PC."""
    import os
    from scaffold.harmonia import membrane
    latched, seen, real = lambda client: native_stop_of(client)["latched"], [], os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: seen.append(os.path.basename(str(b))) or real(a, b))
    asked = []
    monkeypatch.setattr(native_stop, "_ask", lambda path, word, patience: asked.append(word) or {"ok": len(asked) > 1}, raising=False)
    (pc / "STOP.left").touch()
    with monkeypatch.context() as broken:
        broken.setattr(membrane.Membrane, "override", lambda *a, **k: (_ for _ in ()).throw(OSError(28, "full")))
        with pytest.raises(RuntimeError, match="taken over"), TestClient(app(pc)):
            pass
    assert (pc / "STOP.left").exists() and not (pc / "STOP").exists() and not (pc / "run/now").exists(), "a core that dies here locks nobody in STOP"
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        assert latched(client) is True and (pc / "STOP.left").exists(), "it is the sign until the clear"
    (pc / "state/stop_left.json").write_text('{"pending": true, "reason": "global_stop"}')        # it was ended in the middle of that
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        assert latched(client) is True
        assert client.post("/api/system/clear-stop", json={}).status_code == 423
        assert clear(client, pc / "STOP").status_code == 503 and latched(client) is True, "no yes of the owner"
        reply = clear(client, pc / "STOP")
        assert reply.status_code == 200, reply.text
        assert latched(client) is False and len(asked) == 2 and asked[0] == asked[1][:4] + asked[0][4:]
        assert not (pc / "STOP.left").exists() and not (pc / "state/stop_left.json").exists()
        assert "stop_pending.json" not in seen and "stop_left.json" in seen and not (pc / "STOP").exists()
        assert client.post("/api/stop", json={}).status_code == 200 and "stop_pending.json" in seen
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        assert latched(client) is True


@pytest.mark.parametrize("when", ("before it starts", "at the write"))
def test_a_stop_that_is_cleared_while_the_core_begins_is_not_published(pc, monkeypatch, when):
    """The core found STOP when it was built. The owner clears it without the core before the core has written that it is stopped."""
    import os
    mark, left, seen, real = pc / "STOP", pc / "STOP.left", [], os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: seen.append(os.path.basename(str(b))) or real(a, b))
    mark.touch()
    made = app(pc)
    def free():
        with native_stop._guard(mark):                                  # as troll-stop.py does
            (pc / "state/stop_pending.json").unlink(missing_ok=True)
            real(mark, left)
    if when == "before it starts":
        free()
    else:
        import tempfile
        monkeypatch.setattr(tempfile, "mkstemp", lambda *a, real=tempfile.mkstemp, **k: (k.get("prefix") == "stop_pending." and mark.exists() and free(), real(*a, **k))[1])
    with TestClient(made, base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        assert native_stop_of(client)["latched"] is True and left.exists() and not mark.exists()
        assert "stop_pending.json" not in seen and "stop_left.json" in seen


def test_a_core_that_outlives_a_clear_without_it_keeps_its_own_clear_to_itself(pc, monkeypatch):
    """The kernel could not end it. Its STOP is cleared later, and nothing outside may take that for a new one."""
    import os
    (pc / "STOP").touch()
    monkeypatch.setattr(native_stop, "_ask", lambda *a: {"ok": True})
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        seen, real = [], os.replace
        monkeypatch.setattr(os, "replace", lambda a, b: seen.append(os.path.basename(str(b))) or real(a, b))
        real(pc / "STOP", pc / "STOP.left")
        assert clear(client, pc / "STOP").status_code == 200
        assert "stop_pending.json" not in seen and "stop_left.json" in seen and not (pc / "STOP.left").exists()


def test_the_yes_is_asked_for_right_before_the_mark_goes(pc, monkeypatch):
    """Everything that can take long is done by then: the database is open and locked for the release. A yes that has ended meanwhile is no yes."""
    from scaffold.harmonia.membrane import Membrane
    over, did = [], []
    monkeypatch.setattr(native_stop, "_ask", lambda path, word, patience: did.append(("asked", patience)) or {"ok": not over})
    monkeypatch.setattr(native_stop, "retire", lambda *a, real=native_stop.retire: did.append("retired") or real(*a))
    (pc / "STOP.left").touch()
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        with monkeypatch.context() as slow:
            slow.setattr(Membrane, "clear_stop", lambda self, *a, real=Membrane.clear_stop, **k: over.append("locked") or real(self, *a, **k))
            assert clear(client, pc / "STOP").status_code == 503 and native_stop_of(client)["latched"] is True and (pc / "STOP.left").exists()
        assert did == [("asked", 2)]
        over.clear(); did.clear()
        assert clear(client, pc / "STOP").status_code == 200 and did == [("asked", 2), "retired"]


@pytest.mark.parametrize("what", ("the sign", "the note", "no right to the sign", "the folder"))
def test_a_clear_that_leaves_its_sign_is_no_clear(pc, monkeypatch, what):
    """STOP.left or the note stays, or nobody knows whether their end is on the drive: STOP would be back after the next start."""
    monkeypatch.setattr(native_stop, "_ask", lambda *a: {"ok": True})
    left, note, synced = pc / "STOP.left", pc / "state/stop_left.json", []
    left.touch()
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        with monkeypatch.context() as broken:
            if what == "the folder":
                broken.setattr(native_stop, "sync", lambda folder: (_ for _ in ()).throw(OSError(5, "io")), raising=False)
                broken.setattr(native_stop, "restore", lambda path: path.touch())
            else:
                from pathlib import Path
                bad, real = note if what == "the note" else left, Path.unlink
                note.exists() or note.write_text("{}")
                broken.setattr(Path, "unlink", lambda self, **k: (_ for _ in ()).throw(OSError(1 if what.startswith("no right") else 30, "refused")) if self == bad and k else real(self, **k))
            reply = clear(client, pc / "STOP")
            assert reply.status_code == 503 and "not complete" in reply.text, reply.text
            assert native_stop_of(client)["latched"] is True and left.exists()
        monkeypatch.setattr(native_stop, "sync", lambda folder: synced.append(folder), raising=False)
        assert clear(client, pc / "STOP").status_code == 200 and native_stop_of(client)["latched"] is False
        assert not left.exists() and not note.exists() and synced == [pc]


@pytest.mark.parametrize("path, body", (("/api/stop", {}), ("/api/voice/barge-in", {}), ("/api/harmonia/override", {"kind": "stop"})))
def test_a_new_stop_is_for_the_whole_pc_again(pc, monkeypatch, path, body):
    """Only the core was still stopped. STOP is pressed in Trollie, and everything outside has to see it before the first work on it."""
    import os
    (pc / "STOP.left").touch()
    with TestClient(app(pc), base_url="http://127.0.0.1:8765", headers=AUTH) as client:
        seen, real = [], os.replace
        monkeypatch.setattr(os, "replace", lambda a, b: seen.append((os.path.basename(str(b)), (pc / "STOP.left").exists())) or real(a, b))
        monkeypatch.setattr(native_stop, "tell_system", lambda mark: mark.touch())
        assert client.post(path, json=body).status_code == 200
        assert ("stop_pending.json", True) in seen and "stop_left.json" not in dict(seen)
        assert not (pc / "STOP.left").exists() and not (pc / "state/stop_left.json").exists()
    (pc / "STOP").unlink(); (pc / "STOP.left").touch(); (pc / "state/stop_pending.json").write_text("{")     # the power went right there
    asked = []
    monkeypatch.setattr(native_stop, "tell_system", lambda mark: asked.append(mark))
    app(pc)
    assert len(asked) == 1 and (pc / "STOP").exists()


def test_a_core_that_was_ended_starts_stopped(pc):
    (pc / "run/now").touch()
    app(pc)
    assert (pc / "STOP").exists()
