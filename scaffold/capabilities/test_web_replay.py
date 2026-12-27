"""HIVE-656..660 in the real offline Chrome, against the checks in the capability file of 26 Dec 2026."""
import json
import socket
import threading

import pytest

from scaffold.capabilities import web_replay as web
from scaffold.capabilities.execution import execute
from scaffold.capabilities.operations import get_tool

REPORTS = {656: "touch-targets.json", 657: "time-zones.json", 658: "locale-audit.json",
           659: "geofence-trace.json", 660: "theme-audit.json"}


def run(n, root, data):
    execute(get_tool(f"HIVE-{n}"), data, root)
    return json.loads((root / REPORTS[n]).read_text(encoding="utf-8"))


def example(n, root):
    return get_tool(f"HIVE-{n}").example(root)


def test_656_overlap_mismatches_on_the_phone_and_passes_on_desktop(tmp_path):
    small, desktop = run(656, tmp_path, example(656, tmp_path))["screens"]
    assert small["mismatch"] and small["overlapping_controls"] == [["#save", "#close"]]
    assert [(t["target"], t["status"]) for t in small["taps"]] == [("#save", "covered"), ("#close", "ok")]
    assert not desktop["mismatch"] and [t["status"] for t in desktop["taps"]] == ["ok", "ok"]
    assert not list(tmp_path.glob(".replay-*"))


def test_656_reports_a_missing_tap_target(tmp_path):
    data = dict(example(656, tmp_path), viewports=[[1280, 800]], taps=["#gone"])
    assert run(656, tmp_path, data)["screens"][0]["taps"] == [{"target": "#gone", "status": "missing"}]


def test_657_same_instant_two_local_dates(tmp_path):
    out = run(657, tmp_path, example(657, tmp_path))
    west, east = out["zones"]
    assert (west["local_date"], east["local_date"]) == ("2026-02-28", "2026-03-01")
    assert out["same_instant"] and out["local_date_differs"] and out["shown_text_differs"] == ["#when"]
    assert "2/28/2026" in west["shown"]["#when"] and "3/1/2026" in east["shown"]["#when"]


def test_657_unknown_zone_is_named(tmp_path):
    data = dict(example(657, tmp_path), zones=["Mars/Olympus", "Asia/Tokyo"])
    with pytest.raises(ValueError, match="Mars/Olympus"):
        run(657, tmp_path, data)


def test_658_both_locales_keep_the_quantity(tmp_path):
    out = run(658, tmp_path, example(658, tmp_path))
    assert [r["typed"] for r in out["rows"]] == ["1,234.5", "1.234,5"] and out["all_preserved"]


def test_658_a_page_that_assumes_us_numbers_is_caught_in_german_only(tmp_path):
    web._write(tmp_path, "us.html", '<input id="a"><output></output><script>document.getElementById("a")'
               '.addEventListener("change",e=>{document.querySelector("output").textContent=new Intl.NumberFormat('
               "navigator.language).format(parseFloat(e.target.value.replace(/,/g,'')))});</script>")
    out = run(658, tmp_path, {"page": "us.html"})
    assert [r["preserved"] for r in out["rows"]] == [True, False] and not out["all_preserved"]


def test_659_one_entry_and_one_exit(tmp_path):
    out = run(659, tmp_path, example(659, tmp_path))
    assert [(e["step"], e["event"]) for e in out["events"]] == [(1, "enter"), (3, "exit")]
    assert (out["entries"], out["exits"]) == (1, 1) and out["matches_fence"]


def test_659_a_page_that_fires_on_every_point_does_not_match(tmp_path):
    data = example(659, tmp_path)
    web._write(tmp_path, "noisy.html", '<ul id="events"></ul><script>navigator.geolocation.watchPosition(()=>{'
               'const li=document.createElement("li");li.textContent="enter";'
               'document.getElementById("events").append(li)});</script>')
    (tmp_path / "path.json").write_text(json.dumps({"path": data["path"], "fence": data["fence"]}), "utf-8")
    out = run(659, tmp_path, {"page": "noisy.html", "path": "path.json"})
    assert out["entries"] >= 4 and out["matches_fence"] is False


def test_660_invisible_icon_is_flagged_in_the_dark_theme_only(tmp_path):
    out = run(660, tmp_path, example(660, tmp_path))
    assert out["missing_controls"] == {"light": [], "dark": ["#bad"]}
    assert (tmp_path / "light.png").stat().st_size and (tmp_path / "dark.png").stat().st_size


def test_the_network_is_really_refused(tmp_path):
    """A live loopback listener receives nothing, by fetch, image, socket, popup or navigation."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(8)
    server.settimeout(0.2)
    hits, done = [], threading.Event()

    def accept():
        while not done.is_set():
            try:
                hits.append(server.accept()[1])
            except OSError:
                pass

    thread = threading.Thread(target=accept)
    thread.start()
    try:
        at = f"127.0.0.1:{server.getsockname()[1]}"
        web._write(tmp_path, "leak.html", f'<img src="http://{at}/i"><link rel="preconnect" href="http://{at}">'
                   f'<button id="go">go</button><script>fetch("http://{at}/f").catch(()=>0);'
                   f'try{{new WebSocket("ws://{at}/w")}}catch(e){{}}navigator.sendBeacon("http://{at}/b");'
                   f'document.getElementById("go").onclick=()=>{{window.open("http://{at}/p");'
                   f'setTimeout(()=>location.href="http://{at}/n",20)}};</script>')
        run(656, tmp_path, {"page": "leak.html", "viewports": [[1280, 800]]})
    finally:
        done.set()
        thread.join()
        server.close()
    assert hits == []


DATA = {656: {}, 657: {"instant": "2026-03-01T00:30:00Z", "zones": ["Europe/Paris", "Asia/Tokyo"]},
        658: {}, 659: {"path": [[0, 0], [1, 1]]}, 660: {}}


@pytest.mark.parametrize("n", sorted(REPORTS))
@pytest.mark.parametrize("body", [b"", b"\xff\xfe\x00\x81 broken", b"   ", None],
                         ids=["empty", "not-utf8", "blank", "nothing"])
def test_damaged_or_empty_input_writes_nothing(tmp_path, n, body):
    if body is not None:
        (tmp_path / "bad.html").write_bytes(body)
    with pytest.raises((ValueError, OSError)):
        execute(get_tool(f"HIVE-{n}"), dict(DATA[n], page="bad.html") if body is not None else {}, tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ([] if body is None else ["bad.html"])


@pytest.mark.parametrize("n,change", [
    (656, lambda o: o["screens"][0].update(mismatch=False)),
    (657, lambda o: o["zones"][0].update(local_date="2026-03-01")),
    (658, lambda o: o["rows"][0]["after_edit"].update(shown="1.2345")),
    (659, lambda o: o.update(matches_fence=False)),
    (660, lambda o: [c.update(invisible=False) for t in o["themes"] for c in t["controls"]]),
])
def test_the_independent_check_rejects_a_wrong_answer(tmp_path, n, change):
    tool = get_tool(f"HIVE-{n}")
    data = tool.example(tmp_path)
    result = tool.run(data, tmp_path)
    assert tool.verify(data, result, tmp_path)
    path = tmp_path / REPORTS[n]
    out = json.loads(path.read_text(encoding="utf-8"))
    change(out)
    path.write_text(json.dumps(out), encoding="utf-8")
    assert not tool.verify(data, result, tmp_path)
