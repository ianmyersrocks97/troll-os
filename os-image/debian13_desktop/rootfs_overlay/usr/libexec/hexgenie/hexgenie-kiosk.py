#!/usr/bin/python3
"""HexGenie kiosk shell: one fullscreen GTK3 window with a WebKit2GTK view on HexGenieOS.html.

Clean-room; PyGObject, GTK and WebKitGTK are LGPL. Loads the local file only.
Kiosk engine is WebKitGTK 2.52.6. Navigation is pinned to the exact committed URI.
Typed native messages use window.webkit.messageHandlers.hg (and hgSway); replies
go through the isolated-world callback. No fetch; CSP is unchanged.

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
    READY_FILE,
    RELOAD_FLAG,
    SCRIPT_WORLD,
    SWAY_HANDLER,
)
from kiosk_gate_ipc import start_gate_socket  # noqa: E402
from kiosk_host import CoordinatorNative, dispatch_coord, dispatch_sway, sway_ipc  # noqa: E402
from kiosk_protocol import (  # noqa: E402
    DocumentSession,
    TokenStore,
    isolated_world_missing,
    navigation_allowed,
    reply_call_spec,
)

HTML = "/usr/lib/hexgenie/interface/genesis/HexGenieOS.html"
URI = "file://" + HTML
if URI != COMMITTED_URI:
    raise SystemExit("committed URI drifted from the H1a contract")
INJECT = os.path.join(HERE, "kiosk_inject.js")
STATE_FILE = "/run/hexgenie/kiosk-state.json"


def _read_inject(cap):
    src = open(INJECT, encoding="utf-8").read()
    return src.replace("__HG_CAP__", cap)


def _write_state(session, uri, loaded):
    row = {
        "generation": session.generation,
        "uri": uri or "",
        "live": bool(session.capability),
        "loaded": bool(loaded),
    }
    try:
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(row, fh, sort_keys=True)
        os.replace(tmp, STATE_FILE)
    except OSError:
        pass


def _arguments_variant(GLib, arguments):
    packed = {key: GLib.Variant("s", value) for key, value in arguments.items()}
    return GLib.Variant("a{sv}", packed)


def build(Gtk, WebKit2, GLib, session, store, coord):
    win = Gtk.Window(title="HexGenieOS")
    settings = WebKit2.Settings(enable_developer_extras=False, enable_write_console_messages_to_stdout=False,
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

    if bridge_on:
        register(BRIDGE_HANDLER)
        register(SWAY_HANDLER)

    def inject_adapter(cap):
        manager.remove_all_scripts()
        source = _read_inject(cap)
        frames = WebKit2.UserContentInjectedFrames.TOP_FRAME
        when = WebKit2.UserScriptInjectionTime.START
        script = WebKit2.UserScript.new_for_world(source, frames, when, SCRIPT_WORLD, None, None)
        manager.add_script(script)

    def reply(payload):
        if not bridge_on:
            return
        try:
            body, arguments = reply_call_spec(payload)
            variant = _arguments_variant(GLib, arguments)
            view.call_async_javascript_function(body, -1, variant, SCRIPT_WORLD, None, None, None, None)
        except Exception as exc:
            sys.stderr.write("kiosk reply failed: " + type(exc).__name__ + "\n")
            sys.stderr.flush()

    def current_uri():
        return view.get_uri() or ""

    def on_script(handler_name):
        def _got(_manager, js_result):
            try:
                raw = None
                try:
                    val = js_result.get_js_value() if hasattr(js_result, "get_js_value") else js_result
                    raw = val.to_json(0) if hasattr(val, "to_json") else str(val)
                except Exception:
                    raw = None
                uri = current_uri()
                top = True
                if handler_name == SWAY_HANDLER:
                    out = dispatch_sway(session, raw, sway_ipc, uri=uri, top_frame=top)
                else:
                    def coord_request(method, path, body):
                        if method == "RESYNC":
                            return coord.resync()
                        return coord.request(method, path, body)
                    out = dispatch_coord(session, raw, coord_request, uri=uri, top_frame=top)
                reply(out)
            except Exception as exc:
                sys.stderr.write("kiosk callback contained: " + type(exc).__name__ + "\n")
                sys.stderr.flush()
        return _got

    if bridge_on:
        manager.connect("script-message-received::" + BRIDGE_HANDLER, on_script(BRIDGE_HANDLER))
        manager.connect("script-message-received::" + SWAY_HANDLER, on_script(SWAY_HANDLER))

    def policy(_view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri() or ""
            if not navigation_allowed(uri, URI):
                decision.ignore()
                return True
        return False

    loaded = {"ok": False}

    def on_load(_view, event):
        if event == WebKit2.LoadEvent.STARTED:
            session.revoke()
            manager.remove_all_scripts()
            loaded["ok"] = False
            _write_state(session, current_uri(), False)
        elif event == WebKit2.LoadEvent.COMMITTED:
            uri = current_uri()
            if bridge_on and navigation_allowed(uri, URI):
                cap = session.mint(uri, top_frame=True)
                inject_adapter(cap)
            else:
                session.revoke()
            _write_state(session, uri, loaded["ok"])
        elif event == WebKit2.LoadEvent.FINISHED:
            loaded["ok"] = True
            _write_state(session, current_uri(), True)

    view.connect("decide-policy", policy)
    view.connect("load-changed", on_load)
    win.add(view)
    win.connect("destroy", Gtk.main_quit)

    def poll_reload():
        if os.path.exists(RELOAD_FLAG):
            try:
                os.remove(RELOAD_FLAG)
            except OSError:
                pass
            session.recover()
            manager.remove_all_scripts()
            view.load_uri(URI)
            _write_state(session, current_uri(), False)
        return True

    GLib.timeout_add(250, poll_reload)
    try:
        store.load()
    except Exception:
        pass

    def on_gate(req):
        op = req.get("op")
        if op == "ping":
            return {"ok": True, "bridge": bridge_on, "generation": session.generation, "live": bool(session.capability)}
        if op == "dispatch":
            raw = req.get("message")
            handler = req.get("handler") or BRIDGE_HANDLER
            if handler == SWAY_HANDLER:
                out = dispatch_sway(session, raw, sway_ipc, uri=current_uri(), top_frame=True)
            else:
                def coord_request(method, path, body):
                    if method == "RESYNC":
                        return coord.resync()
                    return coord.request(method, path, body)
                uri = req.get("uri") if isinstance(req.get("uri"), str) else current_uri()
                out = dispatch_coord(session, raw, coord_request, uri=uri, top_frame=bool(req.get("top_frame", True)))
            reply(out)
            return {"ok": True, "reply": out}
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
    return win, view


def main(argv):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import GLib, Gtk, WebKit2
    html = open(HTML, "rb").read()
    session = DocumentSession(URI)
    store = TokenStore(READY_FILE)
    coord = CoordinatorNative(store)
    if "--self-check" not in argv:
        win, view = build(Gtk, WebKit2, GLib, session, store, coord)
        win.fullscreen()
        win.show_all()
        view.load_uri(URI)
        Gtk.main()
        return 0
    result = {"gtk": f"{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}",
              "webkit": f"{WebKit2.get_major_version()}.{WebKit2.get_minor_version()}.{WebKit2.get_micro_version()}",
              "html_bytes": len(html), "hg_coordinator_meta": html.count(b'<meta name="hg-coordinator"'),
              "display": os.environ.get("WAYLAND_DISPLAY"), "loaded": False, "title": None}
    win, view = build(Gtk, WebKit2, GLib, session, store, coord)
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
