"""Scope local intent notes and whole-vault export using only temporary synthetic state."""
import asyncio
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
import threading

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from scaffold.coordinator.server import create_app
from scaffold.harmonia.membrane import Membrane
from scaffold.harmonia.wind_down import read_latest_snapshot

USER = {"X-HG-Token": "test-intent-user"}
WORKER = {"X-HG-Token": "test-intent-worker"}
INTENT = "/api/harmonia/intent"
READ = INTENT + "/readback"
CLOSE = INTENT + "/close"
WIND = "/api/harmonia/wind-down"
EXIT = "/api/system/graceful-exit"
REVIEW = {"confirm_t2": True, "readback_phrase": "export my data"}
FIRST = "rhubarb pink opal"
SECOND = "brass teapot"
LEGACY = "unassigned silver note"


@contextmanager
def mounted(state):
    app = create_app(state, token=USER["X-HG-Token"], hive_token=WORKER["X-HG-Token"], use_dbos=False)
    events = []
    app.state.hub.listeners.append(events.append)
    with TestClient(app, base_url="http://127.0.0.1:8765", headers=USER) as client:
        client.events = events
        yield client


def other(client, kind="adult"):
    return client.post("/api/profiles", json={"name": "Other", "kind": kind}).json()["profile"]["id"]


def switch(client, pid):
    response = client.post("/api/profiles/switch", json={"profile_id": pid})
    assert response.is_success, response.text


def private(client, path, body=None, headers=None):
    res = client.get(path, headers=headers) if body is None else client.post(path, json=body, headers=headers)
    assert "no-store" in res.headers["cache-control"]
    return res


def test_readback_snapshot_close_and_wind_down_stay_with_the_named_profile(tmp_path):
    state = tmp_path / "state"
    with mounted(state) as c:
        owner = c.get("/api/profiles").json()["active_profile"]["id"]
        recipient = other(c)
        assert c.post("/api/voice/command", json={
            "text": f"set intent {FIRST} done when the document is complete"}).is_success
        assert FIRST in private(c, READ).text
        original = c.get("/api/snapshot").json()["active_intent"]
        assert original["intent"] == FIRST
        for headers in (WORKER, None):
            if headers is None:
                assert c.post("/api/profiles/guest/enter", json={}).is_success
            for path, data in ((READ, None), (INTENT, {"intent": "no"}), (CLOSE, {"id": original["id"]}),
                               (WIND, {}), (EXIT, REVIEW)):
                denied = private(c, path, data, headers)
                assert denied.status_code == 403 and FIRST not in denied.text
            view = c.get("/api/snapshot", headers=headers)
            assert FIRST not in view.text
            if view.is_success:
                assert view.json()["active_intent"] is None
            if headers is None:
                assert c.post("/api/profiles/guest/exit", json={}).is_success
        switch(c, recipient)
        assert FIRST not in private(c, READ).text
        assert c.get("/api/snapshot").json()["active_intent"] is None
        assert FIRST not in c.post("/api/voice/command", json={"text": "what was I doing"}).text
        assert private(c, CLOSE, {"id": original["id"]}).status_code == 404
        assert private(c, INTENT, {"intent": SECOND}).is_success
        assert SECOND in private(c, READ).text
        wind = private(c, WIND, {"next_step": SECOND})
        assert wind.is_success, wind.text
        path = Path(wind.json()["snapshot_path"])
        assert SECOND in path.read_text("utf-8") and FIRST not in path.read_text("utf-8")
        assert "snapshot_path" not in c.get("/api/harmonia/why").text
        switch(c, owner)
        assert FIRST in private(c, READ).text
        assert SECOND not in c.get("/api/snapshot").text
        assert Path(original["note_path"]).parent != path.parent
        with closing(Membrane(state / "harmonia.sqlite", state / "notes")) as m:
            m.for_intents(owner)
            assert read_latest_snapshot(m) is None
            with pytest.raises((PermissionError, ValueError)):
                m.read_note(path)
        with closing(Membrane(state / "harmonia.sqlite", state / "notes")) as m:
            m.for_intents(recipient)
            assert SECOND in read_latest_snapshot(m)["text"]
        for text in (FIRST, SECOND, "snapshot_path", "note_path"):
            assert text not in str(c.events)
    with mounted(state) as c:
        assert FIRST in private(c, READ).text
        assert private(c, CLOSE, {"id": original["id"], "outcome": "done"}).is_success
        assert c.get("/api/snapshot").json()["active_intent"] is None


def test_unassigned_legacy_data_remains_intact_and_only_whole_vault_export_includes_it(tmp_path):
    state = tmp_path / "state"
    notes = state / "notes"
    notes.mkdir(parents=True)
    old = notes / "legacy.md"
    old.write_text(LEGACY, encoding="utf-8")
    db = state / "harmonia.sqlite"
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("CREATE TABLE intent_anchor(id INTEGER PRIMARY KEY, started_ts TEXT NOT NULL, "
                    "intent TEXT NOT NULL, done_when TEXT, ended_ts TEXT, outcome TEXT, note_path TEXT)")
        con.execute("INSERT INTO intent_anchor VALUES (1, '2026-01-01T00:00:00', ?, NULL, NULL, NULL, ?)",
                    (LEGACY, str(old)))
    with mounted(state) as c:
        owner = c.get("/api/profiles").json()["active_profile"]["id"]
        child = other(c, "child")
        view = c.get("/api/snapshot").json()
        reviewed = view["profile_generation"]
        assert view["active_intent"] is None and LEGACY not in private(c, READ).text
        assert private(c, CLOSE, {"id": 1}).status_code == 404
        assert private(c, INTENT, {"intent": FIRST}).is_success
        for extra in ({"confirm_t2": 1}, {"confirm_t2": "true"}, {"readback_phrase": "export all"},
                      {"readback_phrase": None}, {"readback_phrase": "yes"}):
            assert private(c, EXIT, {**REVIEW, **extra}).status_code == 403
        switch(c, child)
        assert private(c, EXIT, REVIEW).status_code == 403
        assert private(c, READ).json()["active"] is False
        assert private(c, INTENT, {"intent": SECOND}).is_success
        switch(c, owner)
        assert private(c, EXIT, {**REVIEW, "profile_generation": reviewed}).status_code == 409
        assert private(c, EXIT, {**REVIEW, "profile_generation": False}).status_code == 409
        assert not list((state / "exports").glob("exit-*"))
        capture = c.get("/api/snapshot").json()["profile_generation"]
        exported = private(c, EXIT, {**REVIEW, "profile_generation": capture})
        assert exported.is_success, exported.text
        dest = Path(exported.json()["dest"])
        assert str(dest) not in str(c.events) and LEGACY not in str(c.events)
        with closing(sqlite3.connect(dest / "harmonia_export.sqlite")) as con:
            assert {r[0] for r in con.execute("SELECT intent FROM intent_anchor")} == {LEGACY, FIRST, SECOND}
        contents = [f.read_text("utf-8") for f in (dest / "notes").glob("*.md")]
        assert all(any(marker in doc for doc in contents) for marker in (LEGACY, FIRST, SECOND))
    with closing(sqlite3.connect(db)) as con:
        assert con.execute("SELECT intent, profile_scope, ended_ts FROM intent_anchor WHERE id=1").fetchone() == (
            LEGACY, None, None)
    assert old.read_text("utf-8") == LEGACY


def test_encrypted_scopes_reopen_and_reject_cross_profile_close(tmp_path):
    db, notes = tmp_path / "private.sqlite", tmp_path / "notes"
    with closing(Membrane(db, notes, passphrase="private-test")) as m:
        m.for_intents("one")
        anchor = m.start_intent(FIRST)
        source = Path(anchor["note_path"])
        assert source.suffix == ".enc" and FIRST.encode() not in source.read_bytes()
    with closing(Membrane(db, notes, passphrase="private-test")) as m:
        m.for_intents("two")
        assert m.active_intent() is None
        with pytest.raises(KeyError):
            m.close_intent(anchor["id"])
        assert not m.export_notes()
    with closing(Membrane(db, notes, passphrase="private-test")) as m:
        m.for_intents("one")
        assert m.active_intent()["intent"] == FIRST
        assert FIRST in m.read_note(source)


@pytest.mark.parametrize("event,status", [("guest", 409), ("stop", 423)])
def test_stale_visible_controls_cannot_pin_close_or_export(tmp_path, event, status):
    state = tmp_path / "state"
    with mounted(state) as c:
        def capture():
            snapshot = c.get("/api/snapshot").json()
            return {k: snapshot[k] for k in ("profile_generation", "stop_generation")}

        review = capture()
        anchor = private(c, INTENT, {"intent": FIRST, **review}).json()["intent"]
        if event == "guest":
            assert c.post("/api/profiles/guest/enter", json={}).is_success
            assert c.post("/api/profiles/guest/exit", json={}).is_success
        else:
            assert c.post("/api/stop", json={}).is_success
            assert c.post("/api/system/clear-stop", json={}).is_success
        for path, payload in ((INTENT, {"intent": SECOND}), (CLOSE, {"id": anchor["id"]}), (EXIT, REVIEW)):
            assert private(c, path, {**payload, **review}).status_code == status
        assert private(c, READ).json()["intent"] == FIRST
        assert not list((state / "exports").glob("exit-*"))
        fresh = capture()
        assert fresh != review
        assert private(c, CLOSE, {"id": anchor["id"], **fresh}).is_success
        assert not private(c, READ).json()["active"]


@pytest.mark.parametrize("path,body", [(INTENT, {"intent": FIRST}), (EXIT, REVIEW), (WIND, {"next_step": FIRST})])
@pytest.mark.parametrize("invalidation", ["guest", "stop"])
def test_approval_in_progress_is_invalid_after_guest_or_stop_even_when_cleared(tmp_path, monkeypatch, path,
                                                                             body, invalidation):
    state = tmp_path / "state"
    began, release = threading.Event(), threading.Event()
    original = Request.stream

    async def delayed(self):
        if self.url.path == path:
            began.set()
            assert await asyncio.to_thread(release.wait, 20)
        async for chunk in original(self):
            yield chunk

    monkeypatch.setattr(Request, "stream", delayed)
    with mounted(state) as c:
        results = []
        worker = threading.Thread(target=lambda: results.append(c.post(path, json=body)))
        worker.start()
        try:
            assert began.wait(10)
            if invalidation == "guest":
                assert c.post("/api/profiles/guest/enter", json={}).is_success
                assert c.post("/api/profiles/guest/exit", json={}).is_success
            else:
                assert c.post("/api/stop", json={}).is_success
                assert c.post("/api/system/clear-stop", json={}).is_success
        finally:
            release.set()
            worker.join(12)
        assert results[0].status_code in (409, 423), results[0].text
        assert not list((state / "exports").glob("exit-*"))
        assert not list((state / "notes").rglob("*.md*"))
        assert not private(c, READ).json()["active"]
