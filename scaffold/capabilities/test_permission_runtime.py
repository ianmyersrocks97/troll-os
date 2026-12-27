"""Permission guard runtime and fixed transition tests (offline, no devices)."""
import json
import os
from pathlib import Path
import stat
from types import SimpleNamespace

import pytest

from scaffold.capabilities import app_mobile, permission_guard as runtime
from scaffold.capabilities.core import Blocked


@pytest.fixture
def stock(monkeypatch):
    # Model a desktop with the stock interpreter but no Node. Don't replace
    # either the path resolver or the actual wrappers under test.
    exists = Path.is_file
    def available(path):
        if path.as_posix() == "/usr/bin/node":
            return False
        if path.as_posix() == "/usr/bin/python3.13":
            return True
        return exists(path)
    monkeypatch.setattr(Path, "is_file", available)
    monkeypatch.setattr(app_mobile, "os", SimpleNamespace(name="posix"))


def test_debian_worker_has_only_transition_data(stock, tmp_path, monkeypatch):
    seen = []
    data = app_mobile.example(210, tmp_path)
    def isolated(cmd, folder, env, seconds, *, data):
        assert cmd == ["/usr/bin/python3.13", "-ISB", Path(runtime.__file__).resolve()]
        assert env["JSC_useJIT"] == "false" and env["GIO_USE_VFS"] == "local"
        assert Path(env["XDG_CACHE_HOME"]) == Path(env["HOME"]) == folder
        assert folder.parent == tmp_path and not list(folder.iterdir())
        assert seconds == 15 and not ({"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "NODE_PATH"} & env.keys())
        seen.append(json.loads(data))
        return SimpleNamespace(returncode=69)
    monkeypatch.setattr(app_mobile, "isolated", isolated)
    with pytest.raises(Blocked, match="JavaScriptCore"):
        app_mobile.run(210, data, tmp_path)
    assert seen == [{"targets": data["targets"], "events": data["events"]}]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("error", [InterruptedError, ValueError])
def test_debian_worker_reaps_on_error(stock, tmp_path, monkeypatch, error):
    def failed(*args, **kwargs):
        if error is InterruptedError:
            raise InterruptedError
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr(app_mobile, "isolated", failed)
    with pytest.raises(error):
        app_mobile.run(210, app_mobile.example(210, tmp_path), tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("value", ["location", "camera ", '"; throw Error("wrong input")'])
def test_bad_transition_never_starts_worker(stock, tmp_path, monkeypatch, value):
    monkeypatch.setattr(app_mobile, "isolated", lambda *a, **kw: pytest.fail("unexpected worker"))
    data = app_mobile.example(210, tmp_path)
    data["events"][0][-1] = value
    with pytest.raises(ValueError):
        app_mobile.run(210, data, tmp_path)
    assert not list(tmp_path.iterdir())


def test_simulator_reuses_the_exported_guard():
    assert runtime._GUARD.removeprefix("export ") in runtime._PROBE
    assert runtime._STEPS in runtime._PERMISSION_TEST and runtime._STEPS in runtime._PROBE
    assert "JSON.parse(settings)" in runtime._PROBE


@pytest.mark.parametrize("uid,mode", [(0, stat.S_IFREG | 0o622), (1000, stat.S_IFREG | 0o444),
                                     (0, stat.S_IFDIR | 0o755), (0, stat.S_IFLNK | 0o777)])
def test_unsafe_runtime_refused(uid, mode):
    simulated = SimpleNamespace(lstat=lambda: SimpleNamespace(st_uid=uid, st_mode=mode))
    with pytest.raises(ImportError):
        runtime._owned(simulated, stat.S_ISREG)


@pytest.mark.skipif(os.name != "posix", reason="Debian SONAME links")
def test_pinned_pair_rejects_tamper(monkeypatch, tmp_path):
    import hashlib
    payload = tmp_path / "girepository-1.0"
    payload.mkdir()
    alias = tmp_path / runtime._SONAME
    image = tmp_path / runtime._IMAGE
    lookup = payload / "JavaScriptCore-4.1.typelib"
    for f in (image, lookup):
        f.write_bytes(b"known")
    alias.symlink_to(image.name)
    expected = {k: (5, hashlib.sha256(b"known").hexdigest()) for k in runtime._PINS}
    monkeypatch.setattr(runtime, "_LIB", tmp_path)
    monkeypatch.setattr(runtime, "_PINS", expected)
    # Ownership and modes are covered separately. Model a root-owned tree here.
    real_lstat = Path.lstat
    def trusted(path):
        info = real_lstat(path)
        if not path.is_relative_to(tmp_path) and path not in tmp_path.parents:
            return info
        return os.stat_result((info.st_mode & ~0o022, info.st_ino, info.st_dev,
                               info.st_nlink, 0, *info[5:]))
    monkeypatch.setattr(Path, "lstat", trusted)
    runtime._admit()
    for item in (lookup, image):
        item.write_bytes(b"other")
        with pytest.raises(ImportError):
            runtime._admit()
        item.write_bytes(b"known")
    alias.unlink()
    alias.symlink_to("other.so")
    with pytest.raises(ImportError):
        runtime._admit()
