"""Hidden GTK control check on a private software Wayland display for HIVE-202."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat
import time

from . import process_lease
from .buildkit import isolated, offline_env
from .core import Blocked
from .execution import cancelled, stopped

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

# Debian 13 amd64 image. Python, GI and the loader belong to the base OS.
_USR = Path("/usr")
_LIB = "lib/x86_64-linux-gnu"
_GTK = "libgtk-3.so.0.2417.32"
_PINS = {
    "bin/sway": (605352, "3215708678fc8552ef097c85d21560ab1811846a1a419646174b04279237a49c"),
    f"{_LIB}/libwlroots-0.18.so": (1226240, "3e3d751ea69ff9a5f6237a5a720e0d7683049bd259ecb1dd1208397a0659441b"),
    f"{_LIB}/{_GTK}": (8358040, "a56aed9f46dc47d054555880c6dc543f41846b0732520c7d2e5ef45c5c7f2ddf"),
    f"{_LIB}/girepository-1.0/Gtk-3.0.typelib":
        (679420, "b6a84990a36abca416ec7429bbacf7bd2cbac01431a0b8b176232436dda06f7b"),
}
_UNAVAILABLE = "The desktop check needs the installed Debian 13 GTK and headless Sway runtime."


def _owned(path, kind):
    info = path.lstat()
    if not kind(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise Blocked(_UNAVAILABLE)
    return info


def _admit():
    for parent in (*_USR.parents, _USR, _USR/"bin", _USR/"lib", _USR/_LIB, _USR/_LIB/"girepository-1.0"):
        _owned(parent, stat.S_ISDIR)
    alias = _USR/_LIB/"libgtk-3.so.0"
    if alias.lstat().st_uid != 0 or os.readlink(alias) != _GTK:
        raise Blocked(_UNAVAILABLE)
    for name, (size, digest) in _PINS.items():
        stopped(cancelled)
        path = _USR/name
        info = _owned(path, stat.S_ISREG)
        if info.st_size != size:
            raise Blocked(_UNAVAILABLE)
        with path.open("rb") as stream:
            if not os.path.samestat(info, os.fstat(stream.fileno())) or hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise Blocked(_UNAVAILABLE)


def _session(folder):
    info = folder.lstat()
    if (not stat.S_ISDIR(info.st_mode) or folder.resolve() != folder or info.st_uid != os.geteuid()
            or info.st_mode & 0o077 or len(os.fsencode(folder)) > 89):
        raise Blocked("Use a short private job directory for the hidden desktop check.")
    env = offline_env(folder)
    env.update(XDG_RUNTIME_DIR=str(folder), XDG_CACHE_HOME=str(folder), XDG_CONFIG_HOME=str(folder),
               LANG="C.UTF-8", LC_ALL="C.UTF-8", XDG_SESSION_TYPE="wayland", GIO_USE_VFS="local",
               GSETTINGS_BACKEND="memory", NO_AT_BRIDGE="1", GTK_USE_PORTAL="0",
               WLR_RENDERER="pixman", WLR_BACKENDS="headless", WLR_HEADLESS_OUTPUTS="0",
               WLR_LIBINPUT_NO_DEVICES="1", GDK_BACKEND="wayland", GDK_SCALE="1",
               GI_TYPELIB_PATH=str(_USR/_LIB/"girepository-1.0"))
    return env


def _display(folder, child):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        stopped(cancelled)
        if child.poll() is not None:
            break
        for name in ("wayland-0", "wayland-1"):
            try:
                entry = (folder/name).lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISSOCK(entry.st_mode) and entry.st_uid == os.geteuid():
                return name
            raise Blocked(_UNAVAILABLE)
        time.sleep(0.05)
    raise Blocked(_UNAVAILABLE)


def smoke(folder):
    """app_native has written only the fixed, integer-parameterized desktop.py."""
    try:
        stopped(cancelled)
        _admit()
        env = _session(folder)
        with (folder/"config").open("x", encoding="ascii") as stream:
            stream.write("xwayland disable\n")
        stopped(cancelled)
        with process_lease.launch([_USR/"bin/sway", "--config", folder/"config"], folder, env,
                                  max_mib=512) as child:
            display = _display(folder, child)
            result = isolated([str(_USR/"bin/python3.13"), "-ISB", "desktop.py", "--self-test"],
                              folder, {**env, "WAYLAND_DISPLAY": display}, timeout=20)
            stopped(cancelled)
            if child.poll() is not None or result.returncode == 69:
                raise Blocked(_UNAVAILABLE)
            return result
    except InterruptedError:
        raise
    except OSError:
        raise Blocked(_UNAVAILABLE) from None


# The export opens normally with Debian's /usr/bin/python3 desktop.py.
# The build uses this same program in isolated mode on the temporary display.
CONTROLS = '''import json
import os
import sys


def app(smoke=False):
    if sys.flags.isolated and sys.flags.no_site:
        sys.path.append("/usr/lib/python3/dist-packages")
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, Gtk
    except (ImportError, ValueError):
        raise SystemExit(69)
    if not Gtk.init_check()[0]:
        raise SystemExit(69)
    if smoke:
        display = Gdk.Display.get_default()
        if ("Wayland" not in type(display).__name__
                or display.get_name() != os.environ.get("WAYLAND_DISPLAY")):
            raise SystemExit(69)

    window = Gtk.Window(title="HIVE Scale")
    window.set_default_size(360, 246)
    grid = Gtk.Grid(column_spacing=10, row_spacing=12, margin=24)
    window.add(grid)
    label = Gtk.Label.new_with_mnemonic("_Whole number")
    label.set_xalign(0)
    field = Gtk.Entry(hexpand=True)
    label.set_mnemonic_widget(field)
    submit = Gtk.Button(label="Calculate")
    reset = Gtk.Button(label="Reset")
    response = Gtk.Label(label="Ready", wrap=True, xalign=0)
    grid.attach(label, 0, 0, 2, 1)
    grid.attach(field, 0, 1, 2, 1)
    grid.attach(submit, 0, 2, 1, 1)
    grid.attach(reset, 1, 2, 1, 1)
    grid.attach(response, 0, 3, 2, 1)

    def calculate_now(*_):
        try:
            response.set_text("Result  " + str(calculate(int(field.get_text()))))
        except ValueError:
            response.set_text("Enter an integer from -100000 to 100000.")
        field.grab_focus()

    def clear(*_):
        field.set_text("")
        response.set_text("Ready")
        field.grab_focus()

    def key_pressed(widget, event):
        if event.keyval == Gdk.KEY_Escape:
            clear()
            return True
        return False

    submit.connect("clicked", calculate_now)
    reset.connect("clicked", clear)
    field.connect("activate", calculate_now)
    window.connect("key-press-event", key_pressed)
    field.grab_focus()
    if smoke:
        field.set_text("17")
        submit.clicked()
        result = response.get_text()
        reset.clicked()
        empty = field.get_text() == "" and response.get_text() == "Ready"
        field.set_text("bad")
        submit.clicked()
        invalid = response.get_text().startswith("Enter an integer")
        field.set_text("-1")
        field.emit("activate")
        entered = response.get_text() == "Result  " + str(calculate(-1))
        escape = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        escape.keyval = Gdk.KEY_Escape
        escaped = window.emit("key-press-event", escape)
        keyboard = (entered and escaped and not field.get_text() and response.get_text() == "Ready"
                    and label.get_mnemonic_widget() == field and not window.get_visible())
        labels = [label.get_text(), submit.get_label(), reset.get_label()]
        window.destroy()
        print(json.dumps(dict(result=result, empty=empty, invalid=invalid, keyboard=keyboard, labels=labels)))
    else:
        window.connect("destroy", Gtk.main_quit)
        window.show_all()
        Gtk.main()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Desktop scale calculator.")
    parser.add_argument("--self-test", action="store_true")
    app(parser.parse_args().self_test)
'''
