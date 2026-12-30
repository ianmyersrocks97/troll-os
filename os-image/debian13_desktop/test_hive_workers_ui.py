"""Trollie's HIVE page through the native client. Replace GTK and the coordinator socket."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from test_native_intent import HERE, api, native, writes  # noqa: F401 - the native socket fixture
from kiosk_protocol import ProtocolError, authorize_coord

PATH = "/api/self-tune/hive"


@pytest.fixture
def page(api, monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(HERE / "real_os/overlay/usr/libexec/hexgenie"))
    monkeypatch.setattr(native, "HARDWARE_STOP", str(tmp_path / "STOP"))
    import troll_models_ui

    class Ask:
        def __init__(self, Gtk, GLib, parent):
            self._gtk, self._intent, self._profiles = Gtk, api.client, MagicMock()
            self._stopped = False
            self._stack = MagicMock()
            self._stack.get_visible_child_name.return_value = "ask"
            self._stack.set_visible_child_name.side_effect = lambda name: setattr(self._stack.get_visible_child_name, "return_value", name)
            self._idle = lambda callback: callback()

        def _app_review(self, request, modality):
            return False

    gtk, buttons = MagicMock(), {}
    def make_button(label, **kwargs):
        button = buttons[label] = MagicMock()
        button.get_visible.return_value = True
        button.set_visible.side_effect = lambda value: setattr(button.get_visible, "return_value", value)
        button.set_sensitive.side_effect = lambda value: setattr(button.get_sensitive, "return_value", value)
        return button
    gtk.Button.side_effect = make_button
    gtk.Label.side_effect = lambda **kwargs: MagicMock()
    dialog = troll_models_ui.with_models(Ask)(gtk, None, None)
    dialog.buttons = buttons
    monkeypatch.setattr(troll_models_ui, "threading", SimpleNamespace(Thread=lambda target, **kw: SimpleNamespace(start=target)))
    api.replies["/api/health"] = (200, {"native_stop": {
        "hardware": False, "latched": False, "profile_generation": api.generation,
        "stop_generation": 1, "control_generation": 1}})
    api.replies[PATH] = (200, dict(ok=True, enabled=False, running=False, message="Off", pending=0,
                                   last_run="", processed=0, briefing="", drafts=[]))
    return dialog


def click(page, action):
    page._hive_controls[action].connect.call_args.args[1]()


def test_hive_reads_first_then_one_request_for_each_choice(page, api):
    assert not page._app_review("open HIVE and turn it on", "keyboard")
    assert page._app_review("Show me HIVE workers", "keyboard")
    assert ("GET", PATH, None) in api.calls and not writes(api)
    page._hive_controls["run"].set_sensitive.assert_called_with(False)
    note = page._hive_note.set_text.call_args.args[0]
    assert "128" in note and "7 days" in note and "never your prompts" in note
    off = api.replies[PATH][1]
    on = dict(off, enabled=True, message="On", pending=3)
    api.replies[PATH + "/enable"] = 200, on
    click(page, "enable")
    page._hive_controls["run"].set_sensitive.assert_called_with(True)
    api.replies[PATH + "/run"] = 200, dict(on, running=True)
    click(page, "run")
    page._hive_controls["run"].set_sensitive.assert_called_with(False)
    api.replies[PATH] = 200, dict(on, last_run="2026-12-30T01:00:00+00:00", processed=3, pending=0,
                                  briefing="One recurring problem.", drafts=["<b>check</b>"])
    click(page, "")
    note = page._hive_note.set_text.call_args.args[0]
    assert "One recurring problem." in note and "<b>check</b>" in note and "Failures reviewed: 3" in note
    page._hive_note.set_markup.assert_not_called()
    api.replies[PATH + "/disable"] = 200, off
    click(page, "disable")
    page._sure = MagicMock(side_effect=[False, True])
    api.replies[PATH + "/clear"] = 200, off
    click(page, "clear")
    assert len(writes(api)) == 3
    click(page, "clear")
    ticket = {"profile_generation": api.generation, "stop_generation": 1}
    assert writes(api) == [("POST", PATH + "/" + name, ticket) for name in ("enable", "run", "disable", "clear")]
    assert "<b>check</b>" not in page._hive_note.set_text.call_args.args[0]


@pytest.mark.parametrize("refusal", ["guest", "child", "stop", "changed"])
def test_hive_refuses_revoked_dialog(page, api, refusal):
    page._show_hive()
    api.guest = refusal == "guest"
    if refusal == "child":
        api.profiles[0]["kind"] = "child"
    if refusal == "stop":
        api.replies["/api/health"][1]["native_stop"]["latched"] = True
    if refusal == "changed":
        api.generation += 1
    click(page, "enable")
    assert not writes(api)
    assert "could not confirm" in page._hive_note.set_text.call_args.args[0]
    page._hive_controls["enable"].set_sensitive.assert_called_with(False)


def test_home_room_cannot_read_or_run_hive():
    with pytest.raises(ProtocolError):
        authorize_coord("GET", PATH, None)
    for action in ("enable", "run", "disable", "clear"):
        with pytest.raises(ProtocolError):
            authorize_coord("POST", PATH + "/" + action, {})


@pytest.mark.parametrize("hardware", [False, True])
def test_fresh_stopped_dialog_can_only_forget_or_disable(page, api, tmp_path, monkeypatch, hardware):
    import troll_models_ui
    monkeypatch.setattr(troll_models_ui, "keeper", lambda _: {"ok": True, "now": {"stopped": True}, "models": []})
    if hardware:
        (tmp_path / "STOP").touch()
    stop = api.replies["/api/health"][1]["native_stop"]
    stop.update(hardware=hardware, latched=True)
    page._stopped = api.client.status()[1] is not None
    assert page._stopped
    off = api.replies[PATH][1]
    api.replies[PATH] = (200, dict(off, enabled=True, message="Queued for review."))
    api.replies[PATH + "/disable"] = api.replies[PATH + "/clear"] = (200, off)
    for label in ("_Models", "_HIVE"):
        page.buttons[label].connect.call_args.args[1]()
    assert page._stack.get_visible_child_name() == "hive"
    assert ("GET", PATH, None) in api.calls and not writes(api)
    assert "STOP is on" in page._hive_note.set_text.call_args.args[0]
    assert page._hive_controls["disable"].get_sensitive()
    assert not page._hive_controls["run"].get_sensitive()
    click(page, "disable")
    assert not page._hive_controls["enable"].get_sensitive()
    assert page._hive_controls["clear"].get_sensitive()
    page._sure = MagicMock(return_value=True)
    click(page, "clear")
    for action in ("run", "enable"):
        click(page, action)  # attempt even with the button disabled
    assert [path for _, path, _ in writes(api)] == [PATH + "/disable", PATH + "/clear"]
    assert api.client.status()[1] is not None and (tmp_path / "STOP").exists() == hardware


def test_hive_errors_are_specific_and_refresh_recovers(page, api):
    def away(*_):
        raise ConnectionRefusedError("socket private detail")
    available = api.replies[PATH]
    api.replies[PATH] = away
    page._show_hive()
    note = page._hive_note.set_text.call_args.args[0]
    assert "core" in note and "adult" not in note and "socket" not in note
    api.replies[PATH] = available
    click(page, "")
    assert page._hive_controls["enable"].get_sensitive()
    api.profiles[0]["kind"] = "child"
    click(page, "")
    assert "adult" in page._hive_note.set_text.call_args.args[0]
    assert not writes(api)


def test_refresh_and_run_keep_focus_on_the_button_used(page, api):
    on = dict(api.replies[PATH][1], enabled=True, message="Queued.")
    api.replies[PATH] = api.replies[PATH + "/run"] = 200, on
    page._show_hive()
    page._hive_back.grab_focus.reset_mock()
    for action in ("", "run"):
        button = page._hive_controls[action]
        button.grab_focus.reset_mock()
        click(page, action)
        button.grab_focus.assert_called_once()
    page._hive_back.grab_focus.assert_not_called()
