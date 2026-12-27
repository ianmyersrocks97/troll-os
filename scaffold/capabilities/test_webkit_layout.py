"""Fixed-template protocol, runtime identity, cleanup and cancellation for Debian WebKit."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import stat
from types import SimpleNamespace

import pytest

from scaffold.capabilities import app_web as app, app_webkit as wk
from scaffold.capabilities.core import Blocked


def body(n, root):
    d = app.example(n, root)
    page, checks, sizes, style, _, cfg = app._view(n, d, root)
    return wk._spec(page, sizes, style, cfg, d), (page, checks, sizes)


@pytest.mark.parametrize("n", [213, 214, 215, 217, 219])
def test_only_fixed_specs_cross_the_process_boundary(n, tmp_path):
    request, expected = body(n, tmp_path)
    assert b"<html" not in request and b".html" not in request and b".json" not in request
    assert wk.reconstruct(request) == expected
    data = json.loads(request)
    data["digest"] = "1" * 64
    with pytest.raises(ValueError):
        wk.reconstruct(json.dumps(data))


def test_escape_titles_and_drop_extra_fields(tmp_path):
    title = 'Tea &amp; </title><script>name()</script>'
    style = dict(app.DEFAULT, heading=title)
    cfg = dict(multiplier=-3, offset=7)
    doc = app.utility_page(cfg, style)
    wire = wk._spec(doc, [[360, 720]], app._style(style), cfg, {"path": "private.txt"})
    assert b"private.txt" not in wire
    page = wk.reconstruct(wire)[0]
    assert page == doc and "<script>name" not in doc and "&amp;amp;" in doc
    inputs = app.example(217, tmp_path)
    inputs["samples"][0]["path"] = "private.txt"
    page, _cases, sizes, style, _, cfg = app._view(217, inputs, tmp_path)
    wire = wk._spec(page, sizes, style, cfg, inputs)
    assert b"private.txt" not in wire and wk.reconstruct(wire)[0] == page


@pytest.mark.parametrize("screens", [None, [], [[320, 609]], [[1441, 720]], [[320, True]],
                                     [[360.0, 610]], [[500, 700]] * 2, [[500, 610+i] for i in range(6)]])
def test_worker_bounds(screens, tmp_path):
    packet = json.loads(body(214, tmp_path)[0])
    packet["screens"] = screens
    with pytest.raises(ValueError):
        wk.reconstruct(json.dumps(packet))


@pytest.mark.parametrize("key", ["html", "script", "document", "url", "source", "filename"])
def test_worker_accepts_no_source_or_file_inputs(key, tmp_path):
    packet = json.loads(body(217, tmp_path)[0])
    for place in (packet, packet["values"], packet["values"]["samples"][0]):
        place[key] = "extra"
        with pytest.raises(ValueError):
            wk.reconstruct(json.dumps(packet))
        del place[key]
    packet["values"]["samples"][0]["class"] = "</script>"
    with pytest.raises(ValueError):
        wk.reconstruct(json.dumps(packet))
    with pytest.raises(ValueError):
        wk.reconstruct(b" " * 24577)


def test_foreign_page_never_enters_browser(tmp_path, monkeypatch):
    d = app.example(215, tmp_path)
    original = tmp_path / d["page"]
    original.write_bytes(original.read_bytes() + b" ")
    monkeypatch.setattr(app, "_runtime", lambda: "WebKitGTK")
    monkeypatch.setattr(wk, "check_layout", lambda *a: pytest.fail("must not launch"))
    with pytest.raises(ValueError, match="matching HIVE"):
        app.run(215, d, tmp_path)


def test_requires_installed_policy(monkeypatch):
    monkeypatch.setattr(wk, "_confined", lambda: False)
    monkeypatch.setattr(wk.app_gtk, "_admit", lambda: pytest.fail("must not launch"))
    with pytest.raises(Blocked):
        wk._admit()


def test_private_sway_and_worker_exit(tmp_path, monkeypatch):
    closed = []
    folder = tmp_path.resolve()
    monkeypatch.setattr(wk.app_gtk, "_session", lambda f: {"HOME": str(f)})
    monkeypatch.setattr(wk.app_gtk, "_display", lambda f, child: "wayland-1")
    monkeypatch.setenv("HIVE_APP_TEST_MARKER", "private")
    @contextmanager
    def launch(cmd, cwd, env, **kwargs):
        assert Path(cmd[0]) == Path("/usr/bin/sway") and cwd == folder
        assert (cwd / "config").read_bytes().splitlines() == [b"xwayland disable"]
        assert "WAYLAND_DISPLAY" not in env and "HIVE_APP_TEST_MARKER" not in env
        try:
            yield SimpleNamespace(poll=lambda: None)
        finally:
            closed.append(True)
    def isolated(cmd, cwd, env, *, timeout, data):
        assert cmd == ["/usr/bin/python3.13", "-ISBu", wk._WORKER]
        assert env["WAYLAND_DISPLAY"] == "wayland-1" and "HIVE_APP_TEST_MARKER" not in env
        assert env["JSC_useJIT"] == "false" and env["LIBGL_ALWAYS_SOFTWARE"] == "1"
        assert 0 < timeout <= 120 and data == b"fixed" and cwd == folder
        raise InterruptedError
    monkeypatch.setattr(wk.process_lease, "launch", launch)
    monkeypatch.setattr(wk, "isolated", isolated)
    with pytest.raises(InterruptedError):
        wk._probe(folder, b"fixed")
    assert closed == [True]


@pytest.mark.parametrize("reason", ["cancel", "unavailable", "wrong name", "missing"])
def test_staged_app_cleans_up_on_error(tmp_path, monkeypatch, reason):
    def probe(folder, payload):
        assert folder.is_relative_to(tmp_path)
        page, cases, screens = wk.reconstruct(payload)
        assert cases and len(screens) == 1
        (folder / "layout-0.png").write_bytes(b"partial")
        if reason == "cancel":
            raise InterruptedError
        if reason == "unavailable":
            raise OSError
        return [{"file": "../layout-0.png"}] if reason == "wrong name" else []
    monkeypatch.setattr(wk, "_probe", probe)
    monkeypatch.setattr(wk, "_admit", lambda: None)
    monkeypatch.setattr(app, "_runtime", lambda: "WebKitGTK")
    entry = next(t for t in app.TOOLS if t.number == 213)
    d = entry.example(tmp_path)
    with pytest.raises({"cancel": InterruptedError, "unavailable": Blocked}.get(reason, ValueError)):
        entry.run(d, tmp_path)
    assert {p.name for p in tmp_path.iterdir()} == {"mockup.json"}


@pytest.mark.skipif(os.name != "posix", reason="uses a real SONAME link")
def test_lib_identity_and_changed_bytes(tmp_path, monkeypatch):
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "webkit2gtk-4.1").mkdir()
    (lib / "lib.so.1").write_bytes(b"once")
    link = lib / "lib.so"
    link.symlink_to("lib.so.1")
    monkeypatch.setattr(wk, "_confined", lambda: True)
    monkeypatch.setattr(wk, "_WORKER", Path(wk.__file__).with_name("webkit_checks.py"))
    monkeypatch.setattr(wk, "_LIB", lib)
    monkeypatch.setattr(wk, "_LINKS", {"lib.so": "lib.so.1"})
    monkeypatch.setattr(wk, "_PINS", {"lib.so.1": (4, hashlib.sha256(b"once").hexdigest())})
    monkeypatch.setattr(wk.app_gtk, "_admit", lambda: None)
    def owned(path, kind):
        info = path.lstat()
        assert kind(info.st_mode)
        return info
    monkeypatch.setattr(wk.app_gtk, "_owned", owned)
    original = Path.lstat
    def fixture_info(p, *args, **kwargs):
        if p == link:
            return SimpleNamespace(st_mode=stat.S_IFLNK, st_uid=0)
        return original(p, *args, **kwargs)
    monkeypatch.setattr(Path, "lstat", fixture_info)
    wk._admit()
    (lib / "lib.so.1").write_bytes(b"edit")
    with pytest.raises(Blocked):
        wk._admit()
    link.unlink()
    link.symlink_to("other.so")
    with pytest.raises(Blocked):
        wk._admit()
