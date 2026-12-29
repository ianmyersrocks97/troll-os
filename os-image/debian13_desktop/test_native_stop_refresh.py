"""Live STOP revocation of an already-open GTK draft through the native client."""
from pathlib import Path
from queue import Empty, Queue
import sys
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE / "rootfs_overlay/usr/libexec/hexgenie")]


@pytest.fixture
def local(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import kiosk_intent as native
    from scaffold.coordinator import native_stop
    from scaffold.coordinator.server import create_app
    from scaffold.voice import local_speech, tts

    marker = tmp_path / "STOP"
    monkeypatch.setattr(native_stop, "marker_for", lambda _: marker)
    monkeypatch.setattr(native, "HARDWARE_STOP", str(marker))
    probes = []

    def probe(**_):
        probes.append(1)
        return {"ready": False, "engine": None}

    monkeypatch.setattr(local_speech, "readiness", probe)
    monkeypatch.setattr(tts, "output_readiness", probe)
    html = tmp_path / "desk.html"
    html.write_text("<title>Test</title>", encoding="utf-8")
    app = create_app(tmp_path / "state", html_path=html, token="user-test", hive_token="worker-test",
                     use_dbos=False)
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-HG-Token": "user-test"}) as client:
        reads = []

        class Pipe:
            def __init__(self, sock, timeout):
                assert sock == native.COORD_SOCK

            def request(self, method, path, body, headers):
                assert method == "GET" and body is None
                reads.append((path, headers.get("X-HG-Stop-Status")))
                self.reply = client.get(path, headers=headers)

            def getresponse(self):
                return SimpleNamespace(status=self.reply.status_code, read=lambda n: self.reply.content[:n])

            def close(self):
                pass

        monkeypatch.setattr(native, "UnixHTTPConnection", Pipe)
        intent = native.NativeIntent()
        intent._store = SimpleNamespace(refresh=lambda: "user-test", uds=native.COORD_SOCK)
        yield SimpleNamespace(client=client, intent=intent, reads=reads, marker=marker, probes=probes)
        intent.close()


def test_stop_monitor_no_inventory_and_no_renderer_or_worker_authority(local):
    def health(**extra):
        reply = local.client.get("/api/health", headers={"X-HG-Stop-Status": "epoch", **extra})
        assert reply.status_code == 200 and "no-store" in reply.headers["Cache-Control"]
        return reply.json()

    first = health()
    assert set(first) == {"ok", "native_stop"} and not first["native_stop"]["latched"]
    assert "native_stop" not in health(**{"X-HG-Read-Only-Kiosk": "1"})
    assert "native_stop" not in health(**{"X-HG-Token": "worker-test"})
    assert not local.probes
    assert local.client.post("/api/stop", json={}).status_code == 200
    second = health()["native_stop"]
    assert second["latched"] and second["stop_generation"] > first["native_stop"]["stop_generation"]
    assert not local.probes


@pytest.mark.parametrize("mode", ["unchanged", "hardware", "software", "cleared", "pending", "recovery"])
def test_open_dialog_rejects_revoked_drafts_without_clearing_stop(local, mode):
    from kiosk_intent_ui import IntentDialog

    if mode == "recovery":
        assert local.client.post("/api/stop", json={}).status_code == 200
    _, review = local.intent.status()
    assert (review is not None) == (mode == "recovery")
    assert ("/api/health", "1") in local.reads
    local.reads.clear()
    local.probes.clear()
    if mode == "hardware":
        local.marker.write_bytes(b"test marker")
        local.marker.chmod(0o600)
    elif mode in {"software", "cleared", "pending"}:
        assert local.client.post("/api/stop", json={}).status_code == 200
        if mode == "cleared":
            assert local.client.post("/api/system/clear-stop", json={}).json()["stop_latched"] is False

    idle = Queue()
    ui = IntentDialog.__new__(IntentDialog)
    ui._ready = True
    ui._current = lambda: True
    ui._intent = local.intent
    ui._checking = ui._reset_document = False
    ui._busy = ui._poll_job = mode == "pending"
    ui._library = ui._selection = ui._version = None
    ui._stopped = review is not None
    ui._idle = lambda fn, *args: idle.put((fn, args))
    ui.dialog = SimpleNamespace(destroy=local.intent.close)
    assert ui._refresh() is True
    callback, args = idle.get(timeout=12)
    assert callback(*args) is False
    assert not ui._checking
    assert local.intent.closed.is_set() == ui._reset_document == (mode not in {"unchanged", "recovery"})
    assert not local.probes
    if review is None:
        assert ("/api/health", "epoch") in local.reads
    if mode in {"software", "recovery", "pending"}:
        assert local.client.get("/api/health", headers={"X-HG-Stop-Status": "epoch"}).json()["native_stop"]["latched"]
    if mode == "hardware":
        assert local.marker.read_bytes() == b"test marker"


@pytest.mark.parametrize("mode", ["busy", "stale", "unreadable", "recovery", "closed"])
def test_marker_revokes_without_waiting_for_coordinator(local, monkeypatch, mode):
    from kiosk_intent_ui import IntentDialog
    import kiosk_intent as native

    ui = IntentDialog.__new__(IntentDialog)
    ui._intent = local.intent
    ui._busy = ui._checking = True
    ui._ready = mode != "stale"
    ui._reset_document = ui._stopped = False
    shutdowns = []

    def destroy():
        shutdowns.append("closed")
        local.intent.close()

    ui.dialog = SimpleNamespace(destroy=destroy)
    local.reads.clear()
    assert ui._watch_stop() is True
    if mode == "closed":
        local.intent.close()
    ui._stopped = mode == "recovery"
    if mode == "unreadable":
        def unreadable(_):
            raise PermissionError()
        # Replace only the client's binding, never the shared os module.
        monkeypatch.setattr(native, "os", SimpleNamespace(lstat=unreadable))
    else:
        local.marker.write_bytes(b"local marker")
    assert ui._watch_stop() is False
    assert ui._watch_stop() is False
    revoke = mode not in ("closed", "recovery")
    assert ui._reset_document is revoke
    assert len(shutdowns) == int(revoke)
    assert not local.reads
    if mode != "unreadable":
        assert local.marker.read_bytes() == b"local marker"


@pytest.mark.parametrize("stopped", [True, False])
def test_a_core_that_is_away_after_stop_is_explained(local, stopped):
    from kiosk_intent_ui import IntentDialog

    if stopped:
        local.marker.write_bytes(b"local marker")
    idle, said = Queue(), []
    ui = IntentDialog.__new__(IntentDialog)
    ui._intent, ui._idle, ui._show = local.intent, lambda fn, *args: idle.put((fn, args)), said.append
    ui._current, ui._controls, ui._clear_version, ui._leave_library = lambda: True, *([lambda: None] * 3)
    ui.entry = SimpleNamespace(set_text=lambda _: None)

    def gone():
        raise ConnectionRefusedError()

    ui._work(gone, lambda _: None)
    callback, args = idle.get(timeout=12)
    callback(*args)
    assert (("STOP is on. The AI restarts" in said[0]), ("connection failed" in said[0])) == (stopped, not stopped)


def test_trollie_waits_for_a_slow_clear_but_not_longer_than_the_yes_lasts(monkeypatch):
    """Given up after 30 seconds, a clear that the core finished later was undone by the STOP service."""
    import re
    import kiosk_intent as native

    waits = []

    def connect(_, timeout):
        waits.append(timeout)
        raise ConnectionRefusedError()

    monkeypatch.setattr(native, "UnixHTTPConnection", connect)
    intent = native.NativeIntent()
    intent._token = "t"
    with pytest.raises(ConnectionRefusedError):
        intent._exchange(native._RELEASE, {"native_review": {}})
    here = HERE / "real_os/overlay/usr/libexec/hexgenie"
    lasts = int(re.search(r"^CLEAR_SECONDS.*= (\d+),", (here / "troll-stop.py").read_text("utf-8"), re.M)[1])
    held = int(re.search(r"def hold\(.*seconds=(\d+)\)", (here / "troll-safety.py").read_text("utf-8"))[1])
    assert 120 < waits[0] < min(lasts, held)


def test_a_slow_clear_is_seen_to_be_working(monkeypatch):
    """The core answers nothing else meanwhile: the window stays, says what it does and counts, and tells how it ended."""
    import kiosk_intent_ui as page

    idle, said, now, wait = Queue(), [], [100.0], Queue()
    monkeypatch.setattr(page, "time", SimpleNamespace(monotonic=lambda: now[0]), raising=False)

    def silent(**_):
        raise TimeoutError()

    ui = page.IntentDialog.__new__(page.IntentDialog)
    ui._intent = SimpleNamespace(closed=SimpleNamespace(is_set=lambda: False), check=silent, status=silent, shortcuts=SimpleNamespace(generation=None, clear=lambda: None))
    ui._idle, ui._show = lambda fn, *args: idle.put((fn, args)), said.append
    ui._current, ui._controls, ui._clear_version, ui._leave_library = lambda: True, *([lambda: None] * 3)
    ui.entry = SimpleNamespace(set_text=lambda _: None)
    ui.dialog = SimpleNamespace(destroy=lambda: said.append("closed"))
    ui._ready = ui._stopped = True
    ui._checking = ui._poll_job = ui._reset_document = False
    ui._library = ui._selection = ui._version = None
    ui._clearing = now[0]

    def clear():
        raise page.IntentError(wait.get(timeout=12))

    ui._work(clear, lambda _: None)
    for later in (107.0, 200.0):
        now[0] = later
        assert ui._refresh() is True
    with pytest.raises(Empty):
        idle.get(timeout=1)
    assert "7 seconds" in said[0] and "100 seconds" in said[1] and all("Clearing STOP. It stays on" in text for text in said)
    wait.put("why")
    callback, args = idle.get(timeout=12)
    callback(*args)
    assert said[2:] == ["why"] and not ui._clearing
