"""Isolated worker for fixed offline app templates, never a general browser."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_WATCH = """
window.addEventListener('error', () => { window.__viewFault = true; }, true);
window.addEventListener('unhandledrejection', () => { window.__viewFault = true; });
document.addEventListener('securitypolicyviolation', () => { window.__viewFault = true; });
"""

_CHECK = r"""(cases => {
    const q = id => document.querySelector(id);
    const require = ok => { if (!ok) throw new Error('app check'); };
    const bounds = id => {
        const r = q(id).getBoundingClientRect();
        require(r.width > 0 && r.height > 0 && getComputedStyle(q(id)).visibility === 'visible');
        return [r.x, r.y, r.width, r.height];
    };
    const input = q('#value'), submit = q('#apply'), output = q('#answer');
    require(document.URL === 'about:blank' && !window.__viewFault && output.textContent === 'Ready');
    const checks = cases.map(({value,expected}, i) => {
        input.focus();
        require(document.activeElement === input);
        input.value = String(value);
        const start = performance.now();
        if(i % 2) submit.click();
        else input.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
        const result = output.textContent;
        require(result === String(expected));
        return {result, latency_ms: performance.now()-start};
    });
    input.value = 'oops';
    submit.click();
    require(output.textContent.startsWith('Enter ') && q('#reset').textContent === 'Reset');
    q('#reset').click();
    require(input.value === '' && output.textContent === 'Ready' && !window.__viewFault);
    const layout = {card:bounds('main'), button:bounds('#apply'), field:bounds('input'),
        overflow:document.documentElement.scrollWidth > innerWidth,
        label:!!q('label[for="value"]'), live:output.getAttribute('aria-live')};
    require(!layout.overflow && layout.label && layout.live === 'polite');
    return JSON.stringify({width:innerWidth, height:innerHeight, layout, checks});
})"""


def _startup():
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (40, 40))
    root = Path("/usr/lib/hexgenie")
    if (not sys.flags.isolated or not sys.flags.no_site or os.geteuid() == 0
            or Path(__file__) != root / "scaffold/capabilities/webkit_checks.py"
            or os.environ.get("XDG_RUNTIME_DIR") != str(Path.cwd())
            or "DISPLAY" in os.environ or os.environ.get("GDK_BACKEND") != "wayland"
            or os.environ.get("WAYLAND_DISPLAY") not in ("wayland-0", "wayland-1")
            or os.environ.get("JSC_useJIT") != "false" or os.environ.get("LIBGL_ALWAYS_SOFTWARE") != "1"):
        raise SystemExit(69)
    sys.path.extend([str(root), "/usr/lib/python3/dist-packages"])
    from scaffold.capabilities import app_webkit
    app_webkit._admit()
    app_webkit.app_gtk._session(Path.cwd())
    body = sys.stdin.buffer.read(24577)
    if len(body) > 24576:
        raise ValueError("Invalid worker request.")
    packet = json.loads(body)
    if isinstance(packet, dict) and set(packet) == {"replay"}:
        from scaffold.capabilities import webkit_replay
        return (*webkit_replay.reconstruct(packet["replay"]), webkit_replay.prepare)
    return app_webkit.reconstruct(body)


def _run(page, cases, screens, replay=None):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gdk, GLib, Gtk, WebKit2 as Web
    display = Gdk.Display.get_default()
    if display is None or display.get_name() != os.environ["WAYLAND_DISPLAY"]:
        raise SystemExit(69)
    context = Web.WebContext.new_ephemeral()
    if not context.is_ephemeral():
        raise SystemExit(69)
    settings = Web.Settings(enable_developer_extras=False, allow_file_access_from_file_urls=False,
                            allow_universal_access_from_file_urls=False, enable_webgl=False,
                            enable_media=False, enable_webaudio=False, javascript_can_open_windows_automatically=False)
    settings.set_hardware_acceleration_policy(Web.HardwareAccelerationPolicy.NEVER)

    def capture(index, width, height):
        if replay:
            document, init, js = replay(page, cases, index)
        else:
            document, init = page, ""
            js = _CHECK + "(" + json.dumps(cases, allow_nan=False, ensure_ascii=True) + ")"
        watcher = Web.UserContentManager()
        watcher.add_script(Web.UserScript.new(_WATCH + init, Web.UserContentInjectedFrames.ALL_FRAMES,
                                             Web.UserScriptInjectionTime.START, None, None))
        view = Web.WebView(web_context=context, settings=settings, user_content_manager=watcher)
        window = Gtk.OffscreenWindow()
        window.set_default_size(width, height)
        view.set_size_request(width, height)
        window.add(view)
        loop = GLib.MainLoop()
        result = {}
        fault = False
        started = False
        name = f"layout-{index}.png"

        def fail(*_):
            nonlocal fault
            fault = True
            loop.quit()
            return False

        def policy(_, decision, kind):
            try:
                if kind == Web.PolicyDecisionType.NAVIGATION_ACTION:
                    uri = decision.get_navigation_action().get_request().get_uri()
                elif kind == Web.PolicyDecisionType.RESPONSE:
                    uri = decision.get_request().get_uri()
                else:
                    uri = None
                if uri == "about:blank":
                    decision.use()
                    return True
            except Exception:
                pass
            decision.ignore()
            fail()
            return True

        def request(_, resource, req):
            if req.get_uri() != "about:blank":
                fail()

        def snapshot(widget, reply, *_):
            try:
                if widget.evaluate_javascript_finish(reply).to_string() != "ok" or fault:
                    return fail()
                pixbuf = window.get_pixbuf()
                if not pixbuf or (pixbuf.get_width(), pixbuf.get_height()) != (width, height):
                    return fail()
                if not pixbuf.savev(name, "png", [], []):
                    return fail()
                result.update(file=name, requests=0, errors=0)
                loop.quit()
            except Exception:
                fail()

        def painted():
            try:
                view.evaluate_javascript("window.__viewFault?'error':'ok'", -1, None, None, None, snapshot, None)
            except Exception:
                fail()
            return False

        def checked(widget, reply, *_):
            try:
                result.update(json.loads(widget.evaluate_javascript_finish(reply).to_string()))
                if result["width"] != width or result["height"] != height:
                    return fail()
                GLib.timeout_add(400, painted)
            except Exception:
                fail()

        def loaded(browser, event):
            nonlocal started
            if event == Web.LoadEvent.FINISHED:
                if started or browser.get_uri() != "about:blank":
                    return fail()
                started = True
                try:
                    browser.evaluate_javascript(js, -1, None, None, None, checked, None)
                except Exception:
                    fail()

        view.connect("decide-policy", policy)
        view.connect("resource-load-started", request)
        view.connect("web-process-terminated", fail)
        view.connect("load-failed", fail)
        view.connect("load-changed", loaded)
        window.show_all()
        view.load_html(document, None)
        timer = GLib.timeout_add_seconds(16, fail)
        if not fault:
            loop.run()
        if not fault:
            GLib.source_remove(timer)
        window.destroy()
        if fault or result.get("file") != name:
            raise ValueError("WebKit check failed.")
        return result

    return [capture(i, *size) for i, size in enumerate(screens)]


if __name__ == "__main__":
    try:
        spec = _startup()
    except Exception:
        raise SystemExit(69) from None
    try:
        print(json.dumps(_run(*spec), allow_nan=False, separators=(",", ":")))
    except ImportError:
        raise SystemExit(69) from None
    except Exception:
        raise SystemExit(2) from None
