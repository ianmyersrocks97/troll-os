#!/usr/bin/python3 -B
"""Proof of Trollie's camera on the packaged web view: real windows, real PipeWire, a made-up camera. No person and no real camera needed.

  troll-senses-proof.py            in the graphical session of the logged-in person (never as root on the image, and never with sudo)

Prints one line HX_SENSES:{...}. It fails on a missing tool, a timeout or any error. The controls: the made-up camera must be seen
in use while the camera is on (so "not in use" later means something), and the tracker must find the hand in the picture.
"""
import ctypes
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.environ.get("HX_LIB") or os.path.dirname(HERE)
FILES = os.environ.get("HX_SENSES_DIR", "/usr/share/hexgenie/senses").rstrip("/") + "/"
CAMS = ("HX Proof Camera A", "HX Proof Camera B")


def fake_camera(name, picture):
    """A PipeWire camera made of one picture. The GStreamer library is used directly: its Python parts are not in the image.
    Five pictures a second, because this kind of camera stops for good once a slow reader has all its buffers, and without a graphics card every reader is slow."""
    g = ctypes.CDLL("libgstreamer-1.0.so.0")
    g.gst_parse_launch.restype = ctypes.c_void_p
    g.gst_init(None, None)
    error = ctypes.c_void_p()
    line = (f'multifilesrc location="{picture}" loop=true caps="image/jpeg,framerate=5/1" ! jpegdec ! videoconvert ! '
            'video/x-raw,format=YUY2,width=640,height=480,framerate=5/1 ! pipewiresink mode=provide '
            f'stream-properties="props,media.class=(string)Video/Source,media.role=(string)Camera,node.name=(string)\\"{name}\\",'
            f'node.description=(string)\\"{name}\\""')
    pipe = g.gst_parse_launch(line.encode(), ctypes.byref(error))
    if not pipe or error.value or g.gst_element_set_state(ctypes.c_void_p(pipe), 4) == 0:
        raise SystemExit("the made-up camera did not start")
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    signal.pause()


def nodes():
    out = subprocess.run(["pw-dump"], capture_output=True, timeout=10, check=True).stdout
    return json.loads(out)


def in_use(name):
    """How many programs take pictures from this camera now."""
    rows = nodes()
    ids = {r["id"] for r in rows if (((r.get("info") or {}).get("props") or {}).get("node.name")) == name}
    return sum(1 for r in rows if r.get("type", "").endswith(":Link") and (r.get("info") or {}).get("output-node-id") in ids)


def main():
    sys.path.insert(0, LIB)
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import GLib, Gtk, WebKit2
    import troll_apps
    import troll_senses
    GLib.set_prgname("troll-senses-proof")
    work = tempfile.TemporaryDirectory(prefix="hx-senses-")
    run, state = work.name + "/run", work.name + "/state"
    os.mkdir(run), os.mkdir(state)
    stop, seat, page = work.name + "/STOP", run + "/" + troll_senses.SEAT, work.name + "/home.html"
    troll_apps.STOP_MARKERS = (stop,)
    with open(page, "w") as f:
        f.write("""<!doctype html><title>home</title><section id=homeRoom style="height:90vh"></section><script>
            hits=[];addEventListener('keydown',e=>{hits.push(e.key+e.isTrusted);document.title=hits.join()})
            navigator.mediaDevices.getUserMedia({video:true}).then(()=>{document.title='camera'},e=>{document.title=e.name})</script>""")
    rows, children = {}, []

    def spin(test, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while Gtk.events_pending():
                Gtk.main_iteration()
            if test():
                return True
            time.sleep(.02)
        return False

    def check(name, ok, note=""):
        rows[name] = "PASS" if ok else "FAIL " + str(note)[:200]

    def start(name):
        children.append(subprocess.Popen([sys.executable, "-B", os.path.abspath(__file__), "--camera", name, HERE + "/palm.jpg"]))
        return children[-1]

    try:
        win = Gtk.Window(title="Troll OS proof", default_width=1000, default_height=700)
        box, home = Gtk.Box(orientation=Gtk.Orientation.VERTICAL), WebKit2.WebView()
        box.pack_start(home, True, True, 0)
        win.add(box)
        uri = "file://" + page
        s = troll_senses.Senses(home, run, state, files=FILES, pages=(uri,))
        win.show_all()
        win.present()
        # The Home Room asks for the camera by itself: refused, although a camera is there.
        start(CAMS[0])
        assert spin(lambda: any(((r.get("info") or {}).get("props") or {}).get("node.name") == CAMS[0] for r in nodes()), 120), f"no made-up camera, its program: {children[0].poll()}"   # the first start reads every media plugin
        home.load_uri(uri)
        spin(lambda: home.get_title() not in ("home", None, ""), 90)
        check("home_room_is_refused", home.get_title() == "NotAllowedError" and not in_use(CAMS[0]), home.get_title())

        s.turn_on()
        check("stays_off_when_lock_is_unknown", s.view is None and "locked" in s.words.get_text(), s.words.get_text())
        open(seat, "w").close()
        open(stop, "w").close()
        s.turn_on()
        check("stays_off_under_stop", s.view is None and "STOP" in s.words.get_text(), s.words.get_text())
        os.unlink(stop)

        s.turn_on()
        on = spin(lambda: s.on, 90)
        check("on", on and in_use(CAMS[0]) == 1, s.words.get_text())
        check("visible_sign", s.strip.get_visible() and "camera is on" in s.words.get_text() and s.view and s.view.get_mapped(), s.words.get_text())
        check("no_microphone", s.view and s.view.get_microphone_capture_state() == WebKit2.MediaCaptureState.NONE)
        spin(lambda: "Pause" in (home.get_title() or ""), 30)
        check("tracker_sees_the_hand", "Pausefalse" in (home.get_title() or ""), home.get_title())
        os.unlink(seat)
        began = time.monotonic()
        spin(lambda: not in_use(CAMS[0]), 5)
        check("lock_turns_it_off", s.view is None and not in_use(CAMS[0]) and time.monotonic() - began < 3, s.words.get_text())
        open(seat, "w").close()
        s.turn_on()
        again = spin(lambda: s.on and in_use(CAMS[0]) == 1, 60)
        open(stop, "w").close()
        began = time.monotonic()
        spin(lambda: not in_use(CAMS[0]), 5)
        check("stop_turns_it_off", again and s.view is None and not in_use(CAMS[0]) and time.monotonic() - began < 3, s.words.get_text())
        os.unlink(stop)
        spin(lambda: False, 1)
        check("stays_off_after_stop", s.view is None and not in_use(CAMS[0]))
        s.turn_on()
        again = spin(lambda: s.on, 60)
        s.gap -= 60  # as if the boot clock had run on for a minute while everything slept
        spin(lambda: s.view is None, 3)
        check("sleep_turns_it_off", again and s.view is None and "slept" in s.words.get_text(), s.words.get_text())

        second = start(CAMS[1])
        spin(lambda: False, 4)
        s.save(camera=None)
        s.turn_on()
        spin(lambda: "Which camera" in s.words.get_text() or s.on, 60)
        labels = [b.get_label() for b in s.buttons.get_children()]
        check("several_ask_which", s.view is None and set(CAMS) <= set(labels), labels or s.words.get_text())
        spin(lambda: not in_use(CAMS[0]) and not in_use(CAMS[1]), 3)
        check("off_while_it_asks", not in_use(CAMS[0]) and not in_use(CAMS[1]))
        next((b for b in s.buttons.get_children() if b.get_label() == CAMS[1]), Gtk.Button()).clicked()
        spin(lambda: s.on, 60)
        check("opens_the_chosen_one", s.on and in_use(CAMS[1]) == 1 and in_use(CAMS[0]) == 0, s.words.get_text())
        s.turn_off()
        fresh = troll_senses.Senses(home, run, state, files=FILES, pages=(uri,))
        check("remembers", fresh.saved["camera"] == s.saved["camera"] and fresh.saved["camera"])
        fresh.turn_on()
        spin(lambda: fresh.on, 60)
        check("same_one_after_restart", fresh.on and in_use(CAMS[1]) == 1, fresh.words.get_text())
        second.kill()
        spin(lambda: fresh.view is None, 15)
        check("unplugged_says_so", fresh.view is None and "unplugged" in fresh.words.get_text(), fresh.words.get_text())
        fresh.turn_on()
        spin(lambda: fresh.view is None, 60)
        check("chosen_missing_says_so", "not plugged in" in fresh.words.get_text(), fresh.words.get_text())
        fresh.save(camera=None)
        fresh.turn_on()
        again = spin(lambda: fresh.on, 60)
        other = subprocess.Popen([sys.executable, "-B", "-c", "import gi;gi.require_version('Gtk','3.0')\nfrom gi.repository import Gtk\n"
                                  "w=Gtk.Window(title='other');w.show_all();w.present();Gtk.main()"])
        children.append(other)
        spin(lambda: fresh.view is None, 20)
        check("another_app_turns_it_off", again and fresh.view is None and "another app" in fresh.words.get_text(), fresh.words.get_text())
        other.kill()
        children[0].kill()
        spin(lambda: False, 3)
        win.present()
        fresh.turn_on()
        spin(lambda: fresh.view is None, 60)
        check("no_camera_says_so", "cannot find a camera" in fresh.words.get_text() or "not plugged in" in fresh.words.get_text(), fresh.words.get_text())
        left = [f for _d, _s, fs in os.walk(state) for f in fs if f.endswith((".webm", ".mp4", ".png", ".jpg", ".raw"))]
        check("nothing_recorded", not left, left)
        rows["real_hand_head_and_eyes"] = "NOT_RUN: needs a person at a real camera"
    except BaseException:
        rows["error"] = "FAIL " + traceback.format_exc()[-600:]
    finally:
        for c in children:
            c.kill()
    ok = len(rows) >= 21 and all(v == "PASS" or v.startswith("NOT_RUN") for v in rows.values())
    print("HX_SENSES:" + json.dumps({"pass": ok, "webkit": f"{WebKit2.get_major_version()}.{WebKit2.get_minor_version()}.{WebKit2.get_micro_version()}",
                                     "rows": rows}), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["--camera"]:
        fake_camera(*sys.argv[2:4])
    def too_long(*_):
        raise TimeoutError("this proof took too long")
    signal.signal(signal.SIGALRM, too_long)   # a hang is a failure too, and the line says how far it came
    signal.alarm(900)
    sys.exit(main())
