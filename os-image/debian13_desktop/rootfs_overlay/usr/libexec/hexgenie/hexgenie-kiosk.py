#!/usr/bin/python3
"""HexGenie kiosk shell: one fullscreen GTK3 window with a WebKit2GTK view on HexGenieOS.html.

Clean-room; PyGObject, GTK and WebKitGTK are LGPL. Loads the local file only and
refuses every navigation off file:// so the kiosk never opens a TCP connection.

  hexgenie-kiosk.py               run the kiosk (Wayland, inside Sway)
  hexgenie-kiosk.py --self-check  headless-capable proof: import, build window, load page, print JSON
"""
import json
import os
import sys

HTML = "/usr/lib/hexgenie/interface/genesis/HexGenieOS.html"
URI = "file://" + HTML


def build(Gtk, WebKit2):
    win = Gtk.Window(title="HexGenieOS")
    settings = WebKit2.Settings(enable_developer_extras=False, enable_write_console_messages_to_stdout=False,
                                allow_file_access_from_file_urls=False)
    view = WebKit2.WebView(settings=settings)

    def policy(_view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri() or ""
            if not uri.startswith(URI) and uri != "about:blank":
                decision.ignore()
                return True
        return False
    view.connect("decide-policy", policy)
    win.add(view)
    win.connect("destroy", Gtk.main_quit)
    return win, view


def main(argv):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import GLib, Gtk, WebKit2
    html = open(HTML, "rb").read()
    if "--self-check" not in argv:
        win, view = build(Gtk, WebKit2)
        win.fullscreen()
        win.show_all()
        view.load_uri(URI)
        Gtk.main()
        return 0
    result = {"gtk": f"{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}",
              "webkit": f"{WebKit2.get_major_version()}.{WebKit2.get_minor_version()}.{WebKit2.get_micro_version()}",
              "html_bytes": len(html), "hg_coordinator_meta": html.count(b'<meta name="hg-coordinator"'),
              "display": os.environ.get("WAYLAND_DISPLAY"), "loaded": False, "title": None}
    win, view = build(Gtk, WebKit2)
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
