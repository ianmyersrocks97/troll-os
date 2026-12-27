"""Kiosk lifecycle tests (H1a fix). No gi, no WebKit, no KVM.

A fake WebKit models the one rule that broke the first design: user scripts registered for document START
are snapshotted when the document starts; a script added later (at COMMITTED) does not run in that document.
The REAL hexgenie-kiosk.py build() is driven against it, so ordering regressions in the product wiring fail here.
The fake proves ordering and state logic only; whether the real WebKitGTK honours the allow-list and the
isolated-world call is proven by the KVM gates.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
LIBEXEC = HERE / "rootfs_overlay" / "usr" / "libexec" / "hexgenie"
sys.path.insert(0, str(LIBEXEC))

from kiosk_contract import BRIDGE_HANDLER, COMMITTED_URI, INSTALL_JS_BODY, REPLY_JS_BODY, SCRIPT_WORLD  # noqa: E402
from kiosk_lifecycle import KioskLifecycle  # noqa: E402
from kiosk_protocol import DocumentSession, TokenStore  # noqa: E402

URI = COMMITTED_URI
INJECT_SRC = (LIBEXEC / "kiosk_inject.js").read_text(encoding="utf-8")


# ---- fake WebKit ------------------------------------------------------------------------------------------

class _Enum:
    def __init__(self, nick):
        self.value_nick = nick

    def __repr__(self):
        return self.value_nick


class FakeVariant:
    def __init__(self, sig, value):
        self.sig, self.value = sig, value


class FakeGLib:
    Variant = FakeVariant

    def __init__(self):
        self.timers = []

    def timeout_add(self, _ms, fn):
        self.timers.append(fn)
        return len(self.timers)

    def idle_add(self, fn):
        return 0


class FakeWindow:
    def __init__(self, title=""):
        self.child = None
        self.fullscreen_changes = []

    def fullscreen(self):
        self.fullscreen_changes.append(True)

    def unfullscreen(self):
        self.fullscreen_changes.append(False)

    def add(self, w):
        self.child = w

    def connect(self, *_a):
        pass


class FakeLabel:
    def __init__(self):
        self.text, self.visible, self.no_show_all = "", False, False

    def set_no_show_all(self, v):
        self.no_show_all = v

    def set_text(self, text):
        self.text = text

    def show(self):
        self.visible = True

    def hide(self):
        self.visible = False


class FakeBox:
    def __init__(self, orientation=None):
        self.children = []

    def pack_start(self, child, *_a):
        self.children.append(child)


class FakeGtk:
    Window = FakeWindow
    Box = FakeBox
    Label = FakeLabel

    class Orientation:
        VERTICAL = "vertical"

    @staticmethod
    def main_quit():
        pass


class FakeUserScript:
    def __init__(self, source, frames, when, world, allow, block):
        self.source, self.frames, self.when, self.world, self.allow, self.block = source, frames, when, world, allow, block

    @classmethod
    def new_for_world(cls, source, frames, when, world, allow, block):
        return cls(source, frames, when, world, allow, block)


class FakeWebKit2:
    class Settings:
        def __init__(self, **kw):
            pass

    class UserContentInjectedFrames:
        TOP_FRAME = _Enum("top_frame")
        ALL_FRAMES = _Enum("all_frames")

    class UserScriptInjectionTime:
        START = _Enum("start")
        END = _Enum("end")

    class LoadEvent:
        STARTED = _Enum("started")
        REDIRECTED = _Enum("redirected")
        COMMITTED = _Enum("committed")
        FINISHED = _Enum("finished")

    class PolicyDecisionType:
        NAVIGATION_ACTION = _Enum("navigation")

    UserScript = FakeUserScript


class FakeManager:
    def __init__(self):
        self.scripts, self.handlers, self.signals, self.removed_all = [], [], {}, 0

    def register_script_message_handler_in_world(self, name, world):
        self.handlers.append((name, world))

    def add_script(self, script):
        self.scripts.append(script)

    def remove_all_scripts(self):
        self.removed_all += 1
        self.scripts = []

    def connect(self, sig, cb):
        self.signals.setdefault(sig, []).append(cb)


class _JsVal:
    def __init__(self, raw):
        self.raw = raw

    def to_json(self, _i):
        return self.raw

    def to_boolean(self):
        return bool(self.raw)


class _JsResult:
    def __init__(self, raw):
        self.raw = raw

    def get_js_value(self):
        return _JsVal(self.raw)


class FakeDoc:
    """A document: the scripts that were registered when it STARTED, and the adapter state they produce."""

    def __init__(self, start_scripts, uri):
        self.start_scripts = start_scripts
        self.requested = uri
        self.adapter = any("__hgKioskInstall" in s.source for s in start_scripts)
        self.cap = None
        self.replies = []
        self.page_events = []


class FakeView:
    def __init__(self, settings=None):
        self.manager = FakeManager()
        self.signals = {}
        self.uri = None
        self.requested = None
        self.doc = None
        self.js_calls = []
        self.pending_js = []
        self.terminated = 0
        self.focus_count = 0
        self.terminate_raises = None
        self.loads = []

    def get_user_content_manager(self):
        return self.manager

    def connect(self, sig, cb):
        self.signals.setdefault(sig, []).append(cb)

    def emit(self, sig, *args):
        for cb in self.signals.get(sig, []):
            cb(self, *args)

    def grab_focus(self):
        self.focus_count += 1

    def get_uri(self):
        return self.uri

    def load_uri(self, uri):
        self.requested = uri
        self.loads.append(uri)

    def terminate_web_process(self):
        if self.terminate_raises:
            raise self.terminate_raises
        self.terminated += 1
        self.doc = None
        self.emit("web-process-terminated", _Enum("terminated-by-api"))

    def call_async_javascript_function(self, body, length, arguments, world, source_uri, cancellable, callback, user_data):
        args = {k: v.value for k, v in arguments.value.items()} if arguments is not None else {}
        self.js_calls.append({"body": body, "args": args, "world": world})
        self.pending_js.append((body, args, world, callback))

    def call_async_javascript_function_finish(self, result):
        return result

    # ---- drivers -----------------------------------------------------------------------------------------
    def begin(self):
        """STARTED: the new document snapshots the START user scripts that apply to it."""
        applies = [s for s in self.manager.scripts if s.frames is FakeWebKit2.UserContentInjectedFrames.TOP_FRAME
                   and (s.allow is None or self.requested in s.allow)]
        self.doc = FakeDoc(applies, self.requested)
        self.uri = self.requested
        self.emit("load-changed", FakeWebKit2.LoadEvent.STARTED)

    def commit(self):
        self.emit("load-changed", FakeWebKit2.LoadEvent.COMMITTED)

    def finish(self):
        self.emit("load-changed", FakeWebKit2.LoadEvent.FINISHED)

    def flush_js(self):
        pend, self.pending_js = self.pending_js, []
        for body, args, world, cb in pend:
            assert world == SCRIPT_WORLD
            if body == INSTALL_JS_BODY:
                ok = bool(self.doc and self.doc.adapter)
                if ok:
                    self.doc.cap = args["cap"]
                if cb:
                    cb(self, _JsResult(ok), None)
            elif body == REPLY_JS_BODY and self.doc:
                reply = json.loads(args["replyJson"])
                if self.doc.adapter and reply.get("cap") == self.doc.cap:
                    self.doc.replies.append(reply)

    def full_load(self):
        self.begin()
        self.commit()
        self.finish()
        self.flush_js()

    def page_message(self, handler, cap, req_id="r1", path="/api/health"):
        raw = json.dumps({"v": 1, "id": req_id, "cap": cap, "method": "GET", "path": path, "body": None})
        for cb in self.manager.signals.get("script-message-received::" + handler, []):
            cb(self.manager, _JsResult(raw))


FakeWebKit2.WebView = FakeView


class FakeCoord:
    def __init__(self):
        self.calls = []
        self.during = None

    def request(self, method, path, body=None):
        self.calls.append((method, path))
        if self.during:
            self.during()
        return {"ok": True}

    def resync(self):
        return {"ok": True}


def _kiosk_module():
    spec = importlib.util.spec_from_file_location("hexgenie_kiosk_under_test", LIBEXEC / "hexgenie-kiosk.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def rig(tmp_path, monkeypatch):
    mod = _kiosk_module()
    monkeypatch.setattr(mod, "STATE_FILE", str(tmp_path / "state.json"))
    monkeypatch.setattr(mod, "RELOAD_FLAG", str(tmp_path / "reload"))
    monkeypatch.setattr(mod, "start_gate_socket", lambda *a, **k: None)

    class Rig:
        pass

    r = Rig()
    r.mod, r.glib, r.coord = mod, FakeGLib(), FakeCoord()
    r.session = DocumentSession(URI)
    room = tmp_path / "room.html"  # the guest path does not exist here: a stand-in that passes the cut-off check
    room.write_bytes(b"<!doctype html><title>room</title></html>\n")
    monkeypatch.setattr(mod, "HTML", str(room))
    r.room = room
    r.win, r.view, r.start = mod.build(FakeGtk, FakeWebKit2, r.glib, r.session, TokenStore(str(tmp_path / "none")), r.coord)
    r.notice, r.layout_view = r.win.child.children
    r.state = lambda: json.loads((tmp_path / "state.json").read_text("utf-8"))
    r.flag = tmp_path / "reload"
    r.poll = r.glib.timers[0]
    return r


# ---- B5: ordering -----------------------------------------------------------------------------------------

def test_old_ordering_adapter_absent_new_ordering_present(rig):
    # OLD ordering (the defect): the user script is added in the COMMITTED handler, after the document started.
    old = FakeView()
    old.signals["load-changed"] = [lambda v, ev: v.manager.add_script(
        FakeUserScript(INJECT_SRC, FakeWebKit2.UserContentInjectedFrames.TOP_FRAME, FakeWebKit2.UserScriptInjectionTime.START,
                       SCRIPT_WORLD, None, None)) if ev is FakeWebKit2.LoadEvent.COMMITTED else None]
    old.load_uri(URI)
    old.begin()
    old.commit()
    assert old.doc.adapter is False  # regression catcher: this is what the first design shipped
    # NEW ordering: the real build() registers the adapter before the first load_uri.
    assert len(rig.view.manager.scripts) == 1
    rig.view.load_uri(URI)
    rig.view.begin()
    assert rig.view.doc.adapter is True
    script = rig.view.manager.scripts[0]
    assert script.frames is FakeWebKit2.UserContentInjectedFrames.TOP_FRAME
    assert script.when is FakeWebKit2.UserScriptInjectionTime.START
    assert script.world == SCRIPT_WORLD
    assert script.allow == [URI] and script.block is None
    assert "__HG_CAP__" not in script.source and "CAP = null" in script.source  # inert: no capability in the source


def test_persistent_adapter_is_never_removed(rig):
    rig.view.load_uri(URI)
    rig.view.full_load()
    rig.flag.write_text("x")
    rig.poll()
    rig.view.full_load()
    rig.view.load_uri(URI)
    rig.view.full_load()
    assert rig.view.manager.removed_all == 0
    assert len(rig.view.manager.scripts) == 1
    assert rig.view.doc.adapter is True


def test_capability_is_minted_only_at_committed_and_delivered_to_the_adapter(rig):
    v = rig.view
    v.load_uri(URI)
    v.begin()
    assert rig.session.capability is None and rig.session.generation == 0
    assert v.js_calls == []  # nothing delivered at STARTED
    assert rig.state()["phase"] == "started" and rig.state()["live"] is False
    v.commit()
    assert rig.session.capability and rig.session.generation == 1
    assert rig.state()["phase"] == "delivering" and rig.state()["live"] is False  # not live until delivered
    call = v.js_calls[-1]
    assert call["body"] == INSTALL_JS_BODY
    assert call["args"]["cap"] == rig.session.capability and call["args"]["generation"] == "1"
    assert rig.session.capability not in call["body"]  # capability travels as an argument, never as script text
    v.flush_js()
    assert rig.state()["phase"] == "live" and rig.state()["live"] is True
    assert v.doc.cap == rig.session.capability


def test_message_between_started_and_committed_is_refused(rig):
    v = rig.view
    v.load_uri(URI)
    v.full_load()
    cap1 = rig.session.capability
    v.load_uri(URI)
    v.begin()  # STARTED of the next document, not yet COMMITTED
    rig.coord.calls.clear()
    v.page_message(BRIDGE_HANDLER, cap1, "early")
    assert rig.coord.calls == []
    v.commit()
    v.page_message(BRIDGE_HANDLER, rig.session.capability, "mid")  # committed but not yet acknowledged
    assert rig.coord.calls == [("GET", "/api/health")]  # the cap can only be known once delivery ran: accepted


def test_early_message_gets_a_not_committed_refusal_reply(rig):
    v = rig.view
    v.load_uri(URI)
    v.begin()
    v.page_message(BRIDGE_HANDLER, "whatever", "early2")
    replies = [json.loads(c["args"]["replyJson"]) for c in v.js_calls if c["body"] == REPLY_JS_BODY]
    assert replies and replies[-1]["error"] == "not_committed" and replies[-1]["ok"] is False
    assert rig.coord.calls == []


def test_old_generation_request_and_late_reply_refused(rig):
    v = rig.view
    v.load_uri(URI)
    v.full_load()
    cap1 = rig.session.capability
    v.page_message(BRIDGE_HANDLER, cap1, "ok1")
    v.flush_js()
    assert [r["id"] for r in v.doc.replies] == ["ok1"]
    # reload -> generation 2
    v.load_uri(URI)
    v.full_load()
    cap2 = rig.session.capability
    assert rig.session.generation == 2 and cap2 != cap1
    rig.coord.calls.clear()
    v.page_message(BRIDGE_HANDLER, cap1, "stale1")
    assert rig.coord.calls == []  # the old capability never reaches the coordinator
    v.flush_js()
    assert v.doc.replies == []  # the refusal echoes cap1; the new document's adapter ignores it
    # late reply: the document changes while a request is in flight, so its reply must not be sent
    sent_before = len([c for c in v.js_calls if c["body"] == REPLY_JS_BODY])
    rig.coord.during = lambda: (v.load_uri(URI), v.begin())  # a reload STARTs mid-request
    v.page_message(BRIDGE_HANDLER, cap2, "late1")
    sent_after = len([c for c in v.js_calls if c["body"] == REPLY_JS_BODY])
    assert sent_after == sent_before  # dropped, not sent
    assert rig.session.capability is None


# ---- recovery ----------------------------------------------------------------------------------------------

def test_two_rapid_recoveries_do_not_overlap(rig):
    v = rig.view
    v.load_uri(URI)
    v.full_load()
    rig.flag.write_text("1")
    rig.poll()
    assert v.terminated == 1 and v.loads[-1] == URI and rig.state()["recovering"] is True
    assert rig.session.capability is None  # revoked before the terminate
    n_loads = len(v.loads)
    rig.flag.write_text("2")
    rig.poll()  # second Super+Z while the first is in flight
    assert v.terminated == 1 and len(v.loads) == n_loads
    assert rig.state()["overlaps_refused"] == 1
    v.full_load()  # the one recovery completes: COMMITTED + delivery
    st = rig.state()
    assert st["recovering"] is False and st["live"] is True and st["generation"] == 2
    rig.flag.write_text("3")
    rig.poll()  # a later Super+Z is a fresh recovery
    assert v.terminated == 2


def test_terminate_failure_is_surfaced_not_swallowed(rig, capsys):
    v = rig.view
    v.load_uri(URI)
    v.full_load()
    v.terminate_raises = RuntimeError("no such process")
    rig.flag.write_text("1")
    rig.poll()
    st = rig.state()
    assert st["terminate_error"] and "RuntimeError" in st["terminate_error"]
    assert "terminate failed" in capsys.readouterr().err
    assert v.loads[-1] == URI and st["recovering"] is True  # reload still attempted, outcome decided by COMMITTED
    v.full_load()
    assert rig.state()["live"] is True and rig.state()["terminate_error"]  # evidence stays visible


def test_recovery_marks_live_only_after_commit_and_delivery(rig):
    v = rig.view
    v.load_uri(URI)
    v.full_load()
    rig.flag.write_text("1")
    rig.poll()
    assert rig.state()["live"] is False
    v.begin()
    assert rig.state()["live"] is False
    v.commit()
    assert rig.state()["live"] is False and rig.state()["phase"] == "delivering"
    v.flush_js()
    assert rig.state()["live"] is True


# ---- lifecycle unit (fake ops) -------------------------------------------------------------------------------

class Ops:
    def __init__(self):
        self.calls, self.states, self.logs, self.done = [], [], [], None
        self.terminate_raises = None

    def deliver(self, cap, generation, done):
        self.calls.append(("deliver", cap, generation))
        self.done = done

    def terminate(self):
        self.calls.append("terminate")
        if self.terminate_raises:
            raise self.terminate_raises

    def load(self):
        self.calls.append("load")

    def write_state(self, row):
        self.states.append(row)

    def log(self, text):
        self.logs.append(text)


def _life(clock=None, **kw):
    ops = Ops()
    life = KioskLifecycle(DocumentSession(URI), URI, ops, clock=clock or (lambda: 0.0), **kw)
    return life, ops


def test_wrong_uri_at_committed_never_mints():
    life, ops = _life()
    life.on_started("")
    life.on_committed(URI + "?x=1")
    assert life.session.capability is None and life.session.generation == 0
    assert life.phase == "failed" and life.failure == "wrong_document"
    assert not any(isinstance(c, tuple) for c in ops.calls)


def test_failed_load_revokes_and_clears():
    life, ops = _life()
    life.on_started("")
    life.on_committed(URI)
    life.on_delivered(1, True)
    assert life.phase == "live"
    life.on_load_failed(URI, "boom")
    assert life.session.capability is None and life.phase == "failed" and life.gate(URI) == "not_committed"


def test_delivery_failure_revokes_and_is_visible():
    life, ops = _life()
    life.on_started("")
    life.on_committed(URI)
    ops.done(False, "adapter_missing")
    assert life.session.capability is None
    assert life.phase == "failed" and life.failure.startswith("deliver_failed")
    assert life.snapshot()["live"] is False


def test_late_delivery_ack_for_an_old_document_is_ignored():
    life, ops = _life()
    life.on_started("")
    life.on_committed(URI)
    old_done = ops.done
    life.on_started("")
    life.on_committed(URI)
    old_done(True, "")
    assert life.phase == "delivering"  # generation 1 ack must not make generation 2 live
    ops.done(True, "")
    assert life.phase == "live"


def test_recovery_times_out_into_a_visible_failure_and_allows_retry():
    now = [0.0]
    life, ops = _life(clock=lambda: now[0], timeout=5.0)
    assert life.recover() == "started" and life.recovering
    now[0] = 6.0
    life.tick()
    assert life.phase == "failed" and life.failure == "recovery_timeout" and life.recovering is False
    assert life.recover() == "started"  # a later request is a new recovery


def test_recovery_touches_only_terminate_and_load():
    life, ops = _life()
    life.recover()
    assert ops.calls == ["terminate", "load"]  # no Stop latch, no jobs: the lifecycle has no handle on either


def test_gate_requires_committed_state_exact_uri_and_top_frame():
    life, ops = _life()
    assert life.gate(URI) == "not_committed"
    life.on_started("")
    assert life.gate(URI) == "not_committed"
    life.on_committed(URI)
    assert life.gate(URI) is None
    assert life.gate(URI + "?x=1") == "wrong_document"
    assert life.gate(URI, top_frame=False) == "subframe"
    life.on_started("")
    assert life.gate(URI) == "not_committed"


# ---- retired-process termination signal (expect_termination) -----------------------------------------------

def test_old_process_signal_after_replacement_live_is_ignored():
    life, ops = _life()
    life.recover()
    life.on_started("")
    life.on_committed(URI)
    ops.done(True, "")
    assert life.phase == "live"
    cap, gen = life.session.capability, life.session.generation
    life.on_process_terminated("terminated-by-api")  # the retired process, arriving late
    assert life.phase == "live" and life.recovering is False
    assert life.session.capability == cap and life.session.generation == gen
    assert life.gate(URI) is None
    assert life.failure is None


def test_old_process_signal_after_commit_before_ack_keeps_delivery_alive():
    life, ops = _life()
    life.recover()
    life.on_started("")
    life.on_committed(URI)
    assert life.phase == "delivering"
    cap = life.session.capability
    life.on_process_terminated("terminated-by-api")
    assert life.phase == "delivering" and life.session.capability == cap
    ops.done(True, "")
    assert life.phase == "live" and life.recovering is False


def test_second_api_termination_after_consumed_flag_fails_closed():
    life, ops = _life()
    life.recover()
    life.on_started("")
    life.on_committed(URI)
    ops.done(True, "")
    life.on_process_terminated("terminated-by-api")  # consumes the flag
    life.on_process_terminated("terminated-by-api")  # unexpected now
    assert life.session.capability is None
    assert life.phase == "failed" and life.failure == "web_process_terminated-by-api"


def test_crash_after_live_replacement_is_never_ignored():
    life, ops = _life()
    life.recover()
    life.on_started("")
    life.on_committed(URI)
    ops.done(True, "")
    life.on_process_terminated("crashed")
    assert life.session.capability is None
    assert life.phase == "failed" and life.failure == "web_process_crashed"


def test_terminate_raising_leaves_no_expectation():
    life, ops = _life()
    ops.terminate_raises = RuntimeError("no such process")
    life.recover()
    assert life.expect_termination is False
    life.on_started("")
    life.on_committed(URI)
    ops.done(True, "")
    assert life.phase == "live"
    life.on_process_terminated("terminated-by-api")
    assert life.session.capability is None
    assert life.phase == "failed" and life.failure == "web_process_terminated-by-api"


def test_api_termination_before_commit_then_recovery_completes():
    life, ops = _life()
    life.recover()
    life.on_process_terminated("terminated-by-api")  # retired process, before the replacement starts
    assert life.phase == "recovering" and life.recovering is True
    assert life.session.capability is None
    life.on_started("")
    life.on_committed(URI)
    ops.done(True, "")
    assert life.phase == "live" and life.recovering is False and life.failure is None
