"""Linux app admission, hidden display lifetime, and export integrity."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import stat
from types import SimpleNamespace

import pytest

from scaffold.capabilities import app_gtk as gtk, app_native as native
from scaffold.capabilities.core import Blocked


def test_only_two_integers_in_desktop_source(monkeypatch):
    cfg = dict(multiplier=-11, offset=12)
    monkeypatch.setattr(native, "sys", SimpleNamespace(platform="linux"))
    code = native.gui_source(cfg)
    assert "Gtk.Window" in code and "sway" not in code and "subprocess" not in code
    assert "return value * (-11) + (12)" in code
    compile(code, "desktop.py", "exec")
    for invalid in (True, 100001, "7", "3; print(2)"):
        with pytest.raises(ValueError):
            native.gui_source(dict(cfg, multiplier=invalid))
    monkeypatch.setattr(native, "sys", SimpleNamespace(platform="win32"))
    assert "import tkinter as tk" in native.gui_source(cfg)
    assert "Gtk.Window" not in native.gui_source(cfg)


@pytest.mark.parametrize("fault", ["none", "stop", "display", "check", "runtime", "died"])
def test_desktop_session_closed(tmp_path, monkeypatch, fault):
    events = []
    monkeypatch.setattr(native, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(gtk, "_admit", lambda: events.append("admit"))
    monkeypatch.setattr(gtk, "_session", lambda folder: {"XDG_RUNTIME_DIR": str(folder)})
    monkeypatch.setattr(gtk, "cancelled", lambda: fault == "stop" and "leased" in events)

    @contextmanager
    def launch(command, folder, env, **limits):
        assert command == [Path("/usr/bin/sway"), "--config", folder/"config"]
        assert (folder/"config").read_text() == "xwayland disable\n"
        assert folder.parent == tmp_path and "WAYLAND_DISPLAY" not in env
        events.append("leased")
        try:
            yield SimpleNamespace(poll=lambda: 1 if fault in {"died", "display"} else None)
        finally:
            events.append("closed")

    def isolated(command, folder, env, timeout):
        assert command == [str(Path("/usr/bin/python3.13")), "-ISB", "desktop.py", "--self-test"]
        assert env == {"XDG_RUNTIME_DIR": str(folder), "WAYLAND_DISPLAY": "wayland-1"}
        assert timeout == 20 and (folder/"desktop.py").read_text().endswith(gtk.CONTROLS)
        events.append("checked")
        if fault == "check":
            raise InterruptedError
        return SimpleNamespace(returncode=69 if fault == "runtime" else 0, stderr=b"",
            stdout=b'{"result":"Result  53","labels":["Whole number","Calculate","Reset"],'
                   b'"empty":true,"invalid":true,"keyboard":true}')

    if fault not in {"display", "stop"}:
        monkeypatch.setattr(gtk, "_display", lambda folder, child: "wayland-1")
    monkeypatch.setattr(gtk.process_lease, "launch", launch)
    monkeypatch.setattr(gtk, "isolated", isolated)
    data = native.example(202, tmp_path)
    if fault == "none":
        import json
        result = native.run(202, data, tmp_path)
        body = json.loads((tmp_path/"result.json").read_bytes())
        assert result["files"] == ["result.json", "desktop.py"]
        assert native.verify(202, data, body, ["desktop.py"], tmp_path)
        assert set(p.name for p in tmp_path.iterdir()) == {"desktop.py", "result.json"}
        (tmp_path/"desktop.py").write_text("changed")
        assert not native.verify(202, data, body, ["desktop.py"], tmp_path)
    else:
        with pytest.raises(InterruptedError if fault in {"stop", "check"} else Blocked):
            native.run(202, data, tmp_path)
        assert not list(tmp_path.iterdir())
    assert events[:2] == ["admit", "leased"] and events[-1] == "closed"
    assert ("checked" in events) == (fault not in {"display", "stop"})


def test_display_does_not_accept_file(tmp_path, monkeypatch):
    monkeypatch.setattr(gtk, "cancelled", lambda: False)
    (tmp_path/"wayland-0").write_bytes(b"")
    with pytest.raises(Blocked):
        gtk._display(tmp_path, SimpleNamespace(poll=lambda: None))


def test_worker_scrubs_session_and_home(monkeypatch):
    class Dir(type(Path())):
        def lstat(self):
            return SimpleNamespace(st_mode=stat.S_IFDIR | 0o700, st_uid=32)

        def resolve(self):
            return self

    monkeypatch.setattr(os, "geteuid", lambda: 32, raising=False)
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "SWAYSOCK", "DBUS_SESSION_BUS_ADDRESS", "PYTHONPATH", "GTK_MODULES"):
        monkeypatch.setenv(key, "outside")
    folder = Dir("/test")
    env = gtk._session(folder)
    assert "outside" not in env.values()
    assert env["XDG_RUNTIME_DIR"] == env["XDG_CACHE_HOME"] == env["HOME"] == str(folder)
    assert env["WLR_HEADLESS_OUTPUTS"] == "0"
    assert env["WLR_RENDERER"] == "pixman" and env["WLR_BACKENDS"] == "headless"
    assert env["GDK_BACKEND"] == "wayland" and env["WLR_LIBINPUT_NO_DEVICES"] == "1"
    with pytest.raises(Blocked):
        gtk._session(folder/("x"*90))


@pytest.mark.parametrize("mode,uid", [(stat.S_IFDIR | 0o777, 0), (stat.S_IFLNK, 0),
                                      (stat.S_IFDIR | 0o755, 1000), (stat.S_IFREG | 0o444, 0)])
def test_untrusted_parent_refused(mode, uid):
    with pytest.raises(Blocked):
        gtk._owned(SimpleNamespace(lstat=lambda: SimpleNamespace(st_uid=uid, st_mode=mode)), stat.S_ISDIR)


@pytest.mark.skipif(os.name != "posix", reason="Debian ownership and symlink checks")
def test_alias_and_byte_pins(tmp_path, monkeypatch):
    usr = tmp_path/"usr"
    lib = usr/gtk._LIB
    (usr/"bin").mkdir(parents=True)
    (lib/"girepository-1.0").mkdir(parents=True)
    alias = lib/"libgtk-3.so.0"
    alias.symlink_to(gtk._GTK)
    image = lib/gtk._GTK
    image.write_bytes(b"valid")
    monkeypatch.setattr(gtk, "_USR", usr)
    monkeypatch.setattr(gtk, "_PINS", {str(image.relative_to(usr)): (5, hashlib.sha256(b"valid").hexdigest())})
    original = Path.lstat

    def owned(path):
        row = list(original(path))
        row[stat.ST_UID] = 0
        row[stat.ST_MODE] &= ~0o022
        return os.stat_result(row)
    monkeypatch.setattr(Path, "lstat", owned)
    gtk._admit()
    image.write_bytes(b"wrong")
    with pytest.raises(Blocked):
        gtk._admit()
    image.write_bytes(b"valid")
    alias.unlink()
    alias.symlink_to(image)
    with pytest.raises(Blocked):
        gtk._admit()
