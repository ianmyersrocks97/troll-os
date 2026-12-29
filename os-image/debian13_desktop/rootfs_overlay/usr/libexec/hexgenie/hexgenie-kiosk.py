#!/usr/bin/python3
"""HexGenie kiosk shell: one fullscreen GTK3 window with a WebKit2GTK view on HomeRoom.html (the 3D Home Room).

Clean-room; PyGObject, GTK and WebKitGTK are LGPL. Loads the local file only.
Kiosk engine is WebKitGTK 2.52.6. Navigation is pinned to the exact committed URI.
If the Home Room cannot be shown (cut-off file, load-failed, crash loop) the host re-pins the same rules to the flat
desk page HexGenieOS.html and says so in a native label above the view; Super+Z tries the room again.
Typed native messages use window.webkit.messageHandlers.hg (and hgSway); replies
go through the isolated-world callback. hgIntent offers draft text to GTK only.
No fetch; CSP is unchanged.
One inert adapter user script is registered before the first load (top frame, isolated world, document
start, allow-listed to the exact page URI). kiosk_lifecycle mints a capability only at COMMITTED and hands it
to that adapter; STARTED, load failure, process end and Super+Z recovery revoke it.

  hexgenie-kiosk.py               run the kiosk (Wayland, inside Sway)
  hexgenie-kiosk.py --self-check  headless-capable proof: import, build window, load page, print JSON
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from kiosk_contract import (  # noqa: E402
    BRIDGE_HANDLER,
    COMMITTED_URI,
    FALLBACK_URI,
    INTENT_FOCUS_FLAG,
    INTENT_HANDLER,
    READY_FILE,
    RELOAD_FLAG,
    SCRIPT_WORLD,
    SWAY_HANDLER,
)
from kiosk_gate_ipc import start_gate_socket, test_overlay_present  # noqa: E402
from kiosk_host import CoordinatorNative, dispatch_coord, dispatch_sway, sway_ipc  # noqa: E402
from kiosk_intent import parse_prefill  # noqa: E402
from kiosk_intent_ui import IntentDialog  # noqa: E402
from kiosk_lifecycle import KioskLifecycle  # noqa: E402
from kiosk_protocol import (  # noqa: E402
    DocumentSession,
    TokenStore,
    install_call_spec,
    isolated_world_missing,
    navigation_allowed,
    reply_call_spec,
)

HTML = "/usr/lib/hexgenie/interface/genesis/HomeRoom.html"
URI = "file://" + HTML
FLAT_HTML = "/usr/lib/hexgenie/interface/genesis/HexGenieOS.html"  # shown only if the Home Room cannot be
if URI != COMMITTED_URI or "file://" + FLAT_HTML != FALLBACK_URI:
    raise SystemExit("committed URI drifted from the H1a contract")
# load-failed codes that do not mean the page is broken: policy interrupted (102), load cancelled (302).
BENIGN_LOAD_ERRORS = (102, 302)
INJECT = os.path.join(HERE, "kiosk_inject.js")
STATE_FILE = "/run/hexgenie/kiosk-state.json"
# Proof image only: a document-start main-world script that makes every canvas refuse a WebGL context.
NO_WEBGL_JS = ("(function(){var g=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext="
               "function(t){if(/webgl/i.test(String(t)))return null;return g.apply(this,arguments)}})()")


def unusable(path):
    """An empty or cut-off page loads "successfully" and shows nothing, so it is refused before loading. A missing
    or unreadable file is left to WebKit's own load-failed."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(64).lstrip().lower()
            fh.seek(max(0, fh.seek(0, 2) - 64))
            tail = fh.read().rstrip().lower()
    except OSError:
        return None
    return None if head.startswith(b"<!doctype html") and tail.endswith(b"</html>") else "truncated"


def notice_text(row):
    """The native label above the view; None while the Home Room is the pinned page."""
    if not row.get("fallback_reason"):
        return None
    if row.get("phase") == "failed":
        return "Troll OS cannot show the Home Room or the flat desk. Press Super+Z to retry."
    return "Home Room unavailable: showing the flat desk. Press Super+Z to retry the room."


def _read_inject():
    return open(INJECT, encoding="utf-8").read()


def _write_state(row):
    try:
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(row, fh, sort_keys=True)
        os.replace(tmp, STATE_FILE)
    except OSError:
        pass


def _log(text):
    sys.stderr.write(text + "\n")
    sys.stderr.flush()


def _arguments_variant(GLib, arguments):
    packed = {key: GLib.Variant("s", value) for key, value in arguments.items()}
    return GLib.Variant("a{sv}", packed)


def build(Gtk, WebKit2, GLib, session, store, coord, fallback_uri=FALLBACK_URI):
    win = Gtk.Window(title="Troll OS")
    # Console messages (CSP refusals included) go to the journal only on the proof image, so the guest gates can
    # count them; the product image (no test overlay) keeps them off.
    settings = WebKit2.Settings(enable_developer_extras=False, enable_write_console_messages_to_stdout=test_overlay_present(),
                                allow_file_access_from_file_urls=False)
    view = WebKit2.WebView(settings=settings)
    manager = view.get_user_content_manager()
    missing = isolated_world_missing(manager, WebKit2.UserScript, view)
    bridge_on = not missing
    if missing:
        sys.stderr.write("kiosk bridge refused: missing isolated-world APIs: " + ",".join(missing) + "\n")
        sys.stderr.flush()

    def register(name):
        manager.register_script_message_handler_in_world(name, SCRIPT_WORLD)

    def add_adapter(uri):
        # One persistent adapter, registered BEFORE the first load_uri so it runs at document start of every
        # load. Top frame only, isolated world, allow-listed to the one pinned page URI. It carries no capability.
        manager.add_script(WebKit2.UserScript.new_for_world(
            _read_inject(), WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.START,
            SCRIPT_WORLD, [uri], None))

    if bridge_on:
        register(BRIDGE_HANDLER)
        register(SWAY_HANDLER)
        register(INTENT_HANDLER)
        add_adapter(URI)

    notice = Gtk.Label()
    notice.set_no_show_all(True)  # hidden unless the Home Room failed

    def reply(payload):
        if not bridge_on or payload is None:
            return
        try:
            body, arguments = reply_call_spec(payload)
            variant = _arguments_variant(GLib, arguments)
            view.call_async_javascript_function(body, -1, variant, SCRIPT_WORLD, None, None, None, None)
        except Exception as exc:
            _log("kiosk reply failed: " + type(exc).__name__)

    def current_uri():
        return view.get_uri() or ""

    intent = None

    def open_intent(text=""):
        nonlocal intent
        if intent is not None or life.phase != "live" or life.gate(current_uri()):
            return
        ticket = life.ticket()

        def current():
            return life.phase == "live" and life.ticket_current(ticket) and not life.gate(current_uri())

        def closed(reset_document=False):
            nonlocal intent
            intent = None
            win.fullscreen()
            if current() and not reset_document:
                # Hand the keyboard back to WebKit after the transient closes.
                # A destroyed or replaced document cannot take focus.
                view.grab_focus()
            elif current():
                # A profile change discards the old draft, selections and document capability.
                view.load_uri(life.uri)

        # On Sway, a transient over a fullscreen surface may be visible
        # while keyboard focus stays in WebKit. Keep the borderless parent
        # tiled until the native modal, including any file pickers, closes.
        win.unfullscreen()
        try:
            intent = IntentDialog(Gtk, GLib, win, text, current, closed)
        except Exception:
            win.fullscreen()
            raise

    class Ops:
        """What the lifecycle needs from WebKit and the disk."""

        def deliver(self, cap, generation, done):
            body, arguments = install_call_spec(cap, generation)
            variant = _arguments_variant(GLib, arguments)

            def _finished(v, result, _data):
                try:
                    value = v.call_async_javascript_function_finish(result)
                    ok = bool(value.to_boolean()) if hasattr(value, "to_boolean") else bool(value)
                    done(ok, "" if ok else "adapter_missing")
                except Exception as exc:
                    done(False, type(exc).__name__)

            view.call_async_javascript_function(body, -1, variant, SCRIPT_WORLD, None, None, _finished, None)

        def terminate(self):
            view.terminate_web_process()

        def load(self):
            why = unusable(HTML) if life.uri == URI else None
            if why and life.fall_back(why):
                return
            view.load_uri(life.uri)

        def pin(self, uri):
            if bridge_on:
                manager.remove_all_scripts()
                add_adapter(uri)

        def write_state(self, row):
            if intent is not None and not row["live"]:
                intent.dialog.destroy()
            row = dict(row)
            row["uri"] = current_uri()
            row["notice"] = notice_text(row)
            if row["notice"]:
                notice.set_text(row["notice"])
                notice.show()
            else:
                notice.hide()
            _write_state(row)

        def log(self, text):
            _log(text)

    ops = Ops()
    life = KioskLifecycle(session, URI, ops, bridge_on=bridge_on, fallback_uri=fallback_uri)

    def handle(handler_name, raw, uri, top_frame, coord_call):
        """Every host message: committed/live state, exact URI, capability, generation; reply re-checked."""
        ticket = life.ticket()
        code = life.gate(uri, top_frame)
        if code:
            out = life.refuse(raw, code)
        elif handler_name == SWAY_HANDLER:
            out = dispatch_sway(session, raw, sway_ipc, uri=uri, top_frame=top_frame)
        else:
            out = dispatch_coord(session, raw, coord_call, uri=uri, top_frame=top_frame)
        if not life.ticket_current(ticket):
            _log("kiosk reply dropped: document changed while the request was in flight")
            return None
        return out

    def coord_request(method, path, body):
        if method == "RESYNC":
            return coord.resync()
        return coord.request(method, path, body)

    def on_script(handler_name):
        def _got(_manager, js_result):
            try:
                raw = None
                try:
                    val = js_result.get_js_value() if hasattr(js_result, "get_js_value") else js_result
                    raw = val.to_json(0) if hasattr(val, "to_json") else str(val)
                except Exception:
                    raw = None
                if handler_name == INTENT_HANDLER:
                    if life.phase == "live" and not life.gate(current_uri()):
                        open_intent(parse_prefill(raw, session, current_uri()))
                    return
                reply(handle(handler_name, raw, current_uri(), True, coord_request))
            except Exception as exc:
                _log("kiosk callback contained: " + type(exc).__name__)
        return _got

    if bridge_on:
        manager.connect("script-message-received::" + BRIDGE_HANDLER, on_script(BRIDGE_HANDLER))
        manager.connect("script-message-received::" + SWAY_HANDLER, on_script(SWAY_HANDLER))
        manager.connect("script-message-received::" + INTENT_HANDLER, on_script(INTENT_HANDLER))

    def policy(_view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri() or ""
            if not navigation_allowed(uri, life.uri):
                decision.ignore()
                return True
        return False

    def on_load(_view, event):
        uri = current_uri()
        if event == WebKit2.LoadEvent.STARTED:
            life.on_started(uri)
        elif event == WebKit2.LoadEvent.REDIRECTED:
            life.on_redirected(uri)
        elif event == WebKit2.LoadEvent.COMMITTED:
            life.on_committed(uri)
        elif event == WebKit2.LoadEvent.FINISHED:
            life.on_finished(uri)

    def on_load_failed(_view, _event, failing_uri, error):
        life.on_load_failed(failing_uri or "", getattr(error, "message", "") or "",
                            cancelled=getattr(error, "code", None) in BENIGN_LOAD_ERRORS)
        # With a fallback, never let WebKit draw its own error page: it commits under the pinned URI and would be
        # handed a capability.
        return fallback_uri is not None

    def on_terminated(_view, reason):
        life.on_process_terminated(getattr(reason, "value_nick", None) or str(reason))

    view.connect("decide-policy", policy)
    view.connect("load-changed", on_load)
    view.connect("load-failed", on_load_failed)
    view.connect("web-process-terminated", on_terminated)
    layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    layout.pack_start(notice, False, False, 6)
    layout.pack_start(view, True, True, 0)
    win.add(layout)
    win.connect("destroy", Gtk.main_quit)

    def poll_reload():
        life.tick()
        if os.path.exists(RELOAD_FLAG):
            try:
                os.remove(RELOAD_FLAG)
            except OSError:
                pass
            life.recover()
        if os.path.lexists(INTENT_FOCUS_FLAG):
            is_link = os.path.islink(INTENT_FOCUS_FLAG)
            try:
                os.remove(INTENT_FOCUS_FLAG)
            except OSError:
                pass
            else:
                if not is_link:
                    try:
                        open_intent()
                    except Exception as exc:
                        _log("kiosk focus-intent failed: " + type(exc).__name__)
        return True

    GLib.timeout_add(250, poll_reload)
    try:
        store.load()
    except Exception:
        pass

    def on_gate(req):
        op = req.get("op")
        if op == "ping":
            snap = life.snapshot(current_uri())
            # Proof image only. Observe native focus and progress, never draft text,
            # approval credentials or control of the dialog.
            native = None if intent is None else {
                "ready": intent._ready, "busy": intent._busy, "length": intent.entry.get_text_length(),
                "editing": intent.entry.has_focus(), "review": intent._review is not None,
                "page": intent._stack.get_visible_child_name(), "camera": "camera is " in getattr(intent, "_desk_text", intent._confirm).get_label(),
                "approve_focused": intent._confirm.has_focus(), "task_id": intent.task_id, "state": intent.task_state,
            }
            return {"ok": True, "bridge": bridge_on, "generation": snap["generation"], "live": snap["live"],
                    "intent": native,
                    "phase": snap["phase"], "recovering": snap["recovering"], "failure": snap["failure"],
                    "terminate_error": snap["terminate_error"], "termination_reason": snap["termination_reason"],
                    "overlaps_refused": snap["overlaps_refused"], "fallback_reason": snap["fallback_reason"],
                    "crashes": snap["crashes"]}
        if op == "dispatch":
            raw = req.get("message")
            handler = req.get("handler") or BRIDGE_HANDLER
            if handler == SWAY_HANDLER:
                out = handle(SWAY_HANDLER, raw, current_uri(), True, None)
            else:
                uri = req.get("uri") if isinstance(req.get("uri"), str) else current_uri()
                out = handle(BRIDGE_HANDLER, raw, uri, bool(req.get("top_frame", True)), coord_request)
            reply(out)
            return {"ok": True, "reply": out}
        if op == "webgl":  # proof image only (this socket exists only with the test overlay): next load has no WebGL
            manager.remove_all_scripts()
            if bridge_on:
                add_adapter(life.uri)
            enabled = bool(req.get("enabled", True))
            if not enabled:
                manager.add_script(WebKit2.UserScript.new(
                    NO_WEBGL_JS, WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.START,
                    [life.uri], None))
            return {"ok": True, "webgl": enabled}
        if op == "eval":
            source = req.get("source")
            if not isinstance(source, str) or len(source) > 4096:
                return {"ok": False, "error": "bad_source"}
            box = {"value": None, "error": None, "done": False}

            def _finished(v, result, _data):
                try:
                    js_result = v.run_javascript_finish(result)
                    val = js_result.get_js_value()
                    box["value"] = val.to_string() if hasattr(val, "to_string") else str(val)
                except Exception as exc:
                    box["error"] = type(exc).__name__
                box["done"] = True

            view.run_javascript(source, None, _finished, None)
            return {"ok": True, "async": True, "box": box}
        return {"ok": False, "error": "unknown_op"}

    start_gate_socket(GLib, view, session, on_gate)
    return win, view, ops.load


def main(argv):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import GLib, Gtk, WebKit2
    session = DocumentSession(URI)
    store = TokenStore(READY_FILE)
    coord = CoordinatorNative(store)
    if "--self-check" not in argv:
        win, _view, start = build(Gtk, WebKit2, GLib, session, store, coord)
        win.fullscreen()
        win.show_all()
        start()
        Gtk.main()
        return 0
    try:
        with open(HTML, "rb") as fh:
            html = fh.read()
    except OSError:
        html = b""
    result = {"gtk": f"{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}",
              "webkit": f"{WebKit2.get_major_version()}.{WebKit2.get_minor_version()}.{WebKit2.get_micro_version()}",
              "html_bytes": len(html), "hg_coordinator_meta": html.count(b'<meta name="hg-coordinator"'),
              "display": os.environ.get("WAYLAND_DISPLAY"), "loaded": False, "title": None}
    # the self-check judges the Home Room itself: no fallback here
    win, view, _start = build(Gtk, WebKit2, GLib, session, store, coord, fallback_uri=None)
    win.set_default_size(1280, 800)
    win.show_all()

    def changed(v, event):
        if event == WebKit2.LoadEvent.FINISHED:
            result["loaded"] = True
            result["title"] = v.get_title()
            Gtk.main_quit()

    def failed(_v, _event, uri, err):
        result["error"] = f"{uri}: {err.message}"
        Gtk.main_quit()
        return True
    view.connect("load-changed", changed)
    view.connect("load-failed", failed)
    GLib.timeout_add_seconds(90, lambda: (result.setdefault("error", "timeout"), Gtk.main_quit()))
    view.load_uri(URI)
    Gtk.main()
    result["pass"] = result["loaded"] and result["hg_coordinator_meta"] == 0 and "error" not in result
    print("HX_KIOSK_SELF_CHECK:" + json.dumps(result, sort_keys=True), flush=True)
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
