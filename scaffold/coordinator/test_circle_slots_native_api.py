"""Native controller → real ASGI coordinator → fresh recipient XLSX output.

Only GTK widgets, transport and speech *discovery* are substituted. The same
native picker, file copies, STOP status, action seals, approval and job run.
"""
from __future__ import annotations

from pathlib import Path
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scaffold.capabilities.productivity_xlsx import read_book
from scaffold.coordinator.test_circle_slots import attach
from scaffold.coordinator.test_circle_slots_api import COMPOSE, CONFIRM, CIRCLES, _command, _run, _view
from scaffold.coordinator.test_routes_comp import USER, client


def test_native_slot_picker_reaches_real_user_approval_and_private_result(client, tmp_path, monkeypatch):
    folder = (Path(__file__).resolve().parents[2]
              / "os-image/debian13_desktop/rootfs_overlay/usr/libexec/hexgenie")
    monkeypatch.syspath_prepend(str(folder))
    import kiosk_files as files
    import kiosk_intent as ki
    from kiosk_contract import COORD_SOCK
    from kiosk_protocol import TokenStore
    from kiosk_circles_ui import LibraryPanel
    from scaffold.voice import local_speech

    selected = attach("private.csv", b"SKU,Qty\n00011,3\n")
    task, _ = _run(client, {"text": "Convert my CSV to Excel", "input_files": [selected]}, tuple(selected.values()))
    cid = _command(client, "create", name="Supplies")["circle_id"]
    _command(client, "share", task_id=task["id"], circle_id=cid)
    code = _command(client, "invite", circle_id=cid)["code"]
    person = client.post("/api/profiles", headers=USER, json={"name": "Member"}).json()["profile"]["id"]
    assert client.post("/api/profiles/switch", headers=USER, json={"profile_id": person}).is_success
    _command(client, "join", code=code)
    secret = USER["X-HG-Token"]
    updates = []

    class LocalConnection:
        def __init__(self, path, timeout):
            assert path == COORD_SOCK and timeout > 0

        def request(self, method, path, body, headers):
            assert headers["X-HG-Token"] == secret and "Origin" not in headers
            if method == "POST":
                updates.append(path)
            self.answer = client.request(method, path, headers=headers, content=body)

        def getresponse(self):
            return SimpleNamespace(status=self.answer.status_code, read=lambda n: self.answer.content[:n],
                                   getheader=self.answer.headers.get)

        def close(self):
            pass

    home = tmp_path / "native"
    home.mkdir(mode=0o700)
    monkeypatch.setattr(files, "_HOME", home)
    monkeypatch.setattr(files, "UnixHTTPConnection", LocalConnection)
    monkeypatch.setattr(ki, "UnixHTTPConnection", LocalConnection)
    monkeypatch.setattr(ki, "HARDWARE_STOP", tmp_path / "absent-marker")
    monkeypatch.setattr(local_speech, "_probe", lambda: (None, "No speech needed for this test."))
    intent = ki.NativeIntent()
    intent._store = TokenStore("test", lambda _: {"token": secret, "uds": COORD_SOCK})
    assert intent.check()["active_profile"]["id"] == person
    private = files.NativeFiles(intent)
    assert not private.history() and not private.inputs()
    location = home / private.folder
    (location / "letter.txt").write_bytes(b"unrelated")
    (location / "my.csv").write_bytes(b"SKU,Qty\n00721,4\n")

    outcomes = []
    owner = SimpleNamespace(_intent=intent, _recovery=None, _work=lambda action, done: done(action()),
                            _controls=lambda: None, _bind=lambda *_: None, _leave_library=outcomes.append)
    gtk = Mock()
    gtk.ComboBoxText.side_effect = lambda: Mock()
    panel = LibraryPanel(owner, gtk, False)
    sections = panel.library.load()
    index = next(i for i, section in enumerate(sections) if section.key == cid)
    action = next(i for i, row in enumerate(sections[index].choices) if row.action == "prepare")
    panel.folder.get_active.return_value = index
    panel.action.get_active.return_value = action
    panel.file.get_active.return_value = 0
    panel.value.get_text.return_value = ""
    panel._selection()
    panel._review("pointer")
    panel._file_changed()
    assert [row.name for row in panel.rows] == ["my.csv"] and not panel.chosen
    panel._review("pointer")
    assert not updates
    panel._toggle("keyboard")
    assert [row.name for row in panel.chosen] == ["my.csv"]
    panel._toggle("pointer")
    assert not panel.chosen and not updates
    panel._toggle("keyboard")
    panel._review("keyboard")
    assert updates == [CIRCLES, COMPOSE]
    (plan,) = outcomes
    assert plan.review and "my.csv" in plan.message and "private.csv" not in plan.message
    panel.clear()
    assert not panel.chosen and not panel.rows and panel.files is None
    with pytest.raises(ki.IntentError):
        intent.confirm(plan.review, "voice")
    result = intent.confirm(plan.review, "keyboard")
    assert updates == [CIRCLES, COMPOSE, CONFIRM]
    deadline = time.monotonic() + 180
    while result.pending_id:
        assert time.monotonic() < deadline
        time.sleep(.15)
        result = intent.refresh_job()
    assert result.state == "done"
    row, = private.history()
    assert row.task == result.task_id
    (tmp_path / "member.xlsx").write_bytes(private.fetch(row))
    cells, formulas = read_book(tmp_path, "member.xlsx")
    assert not formulas and cells["Data!A2"] == "00721"
    assert not _view(client)["shareable"]
    intent.close()
