# The Linux worker takes checked data, never arbitrary supplied scripts.
import json
import pytest

from scaffold.capabilities import webkit_replay as replay
from scaffold.capabilities.core import Blocked


@pytest.mark.parametrize("mode", replay._TEMPLATES)
def test_only_authored_pages(tmp_path, mode):
    page = replay.template(mode, tmp_path)
    with pytest.raises(Blocked, match="not been executed"):
        replay.run(tmp_path, page + "<script>1</script>", {"mode": mode}, None)


def test_sizes_and_selectors_are_data(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    job = {"mode": "touch", "viewports": [[440, 720]], "taps": [chr(34) + ');throw 0;//']}
    page, data, sizes = replay.reconstruct(job)
    assert sizes == [[440, 720]]
    html, init, check = replay.prepare(page, data, 0)
    assert job["taps"][0] not in html
    assert json.dumps(job["taps"][0]) in check
    with pytest.raises(ValueError):
        replay.reconstruct(dict(job, viewports=[[100000, 720]]))


@pytest.mark.parametrize("mode", ["zones", "theme"])
def test_fixture_requires_exactly_one_replacement(mode, tmp_path):
    source = replay.template(mode, tmp_path)
    changed, _, _ = replay.prepare(source, {"mode": mode}, 0)
    assert changed != source
    for stale in ("", source * 2):
        with pytest.raises(ValueError, match="template"):
            replay.prepare(stale, {"mode": mode}, 0)


def test_missing_results_and_worker_errors(tmp_path, monkeypatch):
    from scaffold.capabilities import app_webkit
    monkeypatch.setattr(app_webkit, "_admit", lambda: None)
    page = replay.template("zones", tmp_path)
    for result, reason in [([], "Missing"), ([{"selector_error": True}]*2, "selectors")]:
        monkeypatch.setattr(app_webkit, "_probe", lambda *args: result)
        with pytest.raises(ValueError, match=reason):
            replay.run(tmp_path, page, {"mode": "zones"}, None)
    def unavailable(*args):
        raise OSError
    monkeypatch.setattr(app_webkit, "_probe", unavailable)
    with pytest.raises(Blocked):
        replay.run(tmp_path, page, {"mode": "zones"}, None)

def test_cancel_during_probe_is_not_a_missing_browser(tmp_path, monkeypatch):
    from scaffold.capabilities import app_webkit
    def cancelled(*args):
        raise InterruptedError
    monkeypatch.setattr(app_webkit, "_admit", lambda: None)
    monkeypatch.setattr(app_webkit, "_probe", cancelled)
    with pytest.raises(InterruptedError):
        replay.run(tmp_path, replay.template("zones", tmp_path), {"mode": "zones"}, None)


def test_theme_emits_valid_media_rules(tmp_path):
    source = replay.template("theme", tmp_path)
    for i in range(4):
        css, _, _ = replay.prepare(source, {"mode": "theme"}, i)
        assert ("@media all{" if i >= 2 else "@media not all{") in css


def test_linux_theme_rejects_two_light_captures(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(replay.web, "sys", SimpleNamespace(platform="linux"))
    (tmp_path / "theme-audit.json").write_text(json.dumps({
        "themes": [], "missing_controls": {"light": [], "dark": []}
    }), encoding="utf-8")
    assert replay.web._theme_check({}, {}, tmp_path) is False
