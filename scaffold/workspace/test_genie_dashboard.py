"""Repeatable isolated W32 checks. Only temporary profiles under the two private runtime roots."""
from contextlib import contextmanager
import copy
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import genie_dashboard as dash
import test_genie as original
from genie_dashboard import ui, genie, need

GROUPS = ("test", "contract", "security", "fallback", "no_duplicate_effects", "no_duplicate_receipts")


def refused(fn):
    try:
        fn()
    except (ValueError, OSError, PermissionError):
        return
    raise AssertionError("expected refusal")


@contextmanager
def temporary(local=True):
    from scaffold.runner import test_paired_trial as trusted
    trusted.plain(genie.BASE.parent)
    if not genie.BASE.exists():
        trusted.create_home(genie.BASE)
    trusted.plain(genie.BASE)
    with tempfile.TemporaryDirectory(dir=genie.BASE, prefix="check-" if local else "trial-") as directory:
        home = Path(directory)
        path = ui.BASE / home.name / "research.a2ui.json"
        need(not path.parent.exists(), "test layout collision")
        try:
            yield home, path
        finally:
            ui.guard(home, path)
            if path.exists():
                ui.docs.read(path)
                path.unlink()
            if path.parent.exists():
                path.parent.rmdir()


def entry(home, *args):
    need(home.parent == genie.BASE and re.fullmatch("(check|trial)-[a-z0-9_]{8}", home.name)
         and not genie.stopped(home), "private trials only")
    return [sys.executable, "-IB", "-u", str(HERE), "_trial", home.name, *args]


def invoke(home, *args, keys="", denied=False):
    proc = subprocess.run(entry(home, *args), cwd=genie.ROOT, capture_output=True, timeout=210, input=keys.encode())
    print(*args, "exit", proc.returncode, flush=True)
    if denied:
        need(proc.returncode != 0, "missing refusal")
        return
    need(proc.returncode == 0, proc.stderr.decode(errors="replace")[-800:])
    return proc.stdout.decode() if keys else json.loads(proc.stdout)


def probe(home, mode, *args):
    if mode == "web":
        dash.launch(home, "web")
        return
    if mode == "desk":
        dash.shutil.get_terminal_size = lambda *unused: tuple(map(int, args))
        dash.launch(home, "desk")
        return
    if mode == "view":
        path = ui.install(home)
        journey, _ = genie.boot(home, viewer=True)
        return [ui.snapshot(journey, path, name) for name in args]
    journey, _ = genie.boot(home)
    if mode == "race":
        for name, action in (("brief", "cancel"), ("compare", "withdraw")):
            job = journey.submit(name)["job"]
            first = journey.claim(journey.get(job))
            saved = journey.update

            def race(old, target, *rest, **kw):
                journey.update = saved
                lease = first["lease"] if action == "cancel" else None
                saved(old, "CLAIMED", "restart", lease=lease)
                return saved(old, target, *rest, **kw)

            journey.update = race  # Actual Store checkpoint wins between native cancellation and the projection CAS.
            result = journey.control(job, action)
            need(journey.update == saved and result["state"] == ("CANCELLED" if action == "cancel" else "WITHDRAWN"),
                 "lost terminal control")
            need(journey.view(job)["controls"]["desired_state"] == "CANCELLED", "underlying native control")
            refused(lambda: journey.claim(first))
            refused(lambda: journey.submit(name))
        return True
    if mode == "create":
        refused(lambda: genie.drain(journey, "before"))
        return [journey.submit(name) for name in args]
    if mode == "cancel_prompt":
        genie.desk(journey)
        return
    return genie.command(journey, [mode, *args])


class Client:
    def __init__(self, home):
        self.home = home

    def __enter__(self):
        self.proc = subprocess.Popen(entry(self.home, "web"), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, cwd=genie.ROOT, text=True)
        line = self.proc.stdout.readline().strip()
        match = re.fullmatch(r"Research viewer  http://127\.0\.0\.1:(\d+)/  \|  Q \+ Enter closes", line)
        if not match:
            self.__exit__()
            raise AssertionError("bad launch")
        self.port = int(match[1])
        self.host = "127.0.0.1:" + str(self.port)
        self.headers = {"Origin":"http://" + self.host, "Sec-Fetch-Site":"same-origin"}
        return self

    def __exit__(self, *exc):
        _, error = self.proc.communicate("q\n", timeout=20)
        need(not error and self.proc.returncode == 0, error[-500:] or "unclean shutdown")

    def call(self, route, expected, *, method="POST", headers=None, body=None, approve=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=25)
        try:
            conn.request(method, route, headers=self.headers if headers is None else headers, body=body)
            if approve:
                line = self.proc.stdout.readline()
                need("Browser reference " + body in line, "wrong pairing session")
                self.proc.stdin.write(approve + "\n")
                self.proc.stdin.flush()
            response = conn.getresponse()
            raw = response.read()
            need(response.status == expected and response.getheader("Cache-Control") == "no-store",
                 f"{route} expected {expected} got {response.status}")
            if method == "GET" and expected == 200:
                need(response.getheader("Content-Security-Policy") == dash.CSP and raw == dash.PAGE, "page drift")
            elif expected == 200:
                return json.loads(raw)
            else:
                need(not raw, "unexpected content")
        finally:
            conn.close()

    def pair(self):
        self.headers["Authorization"] = self.call("/pair", 200, body="273109", approve="yes")


def security():
    with temporary() as (home, path):
        row, = invoke(home, "create", "brief")
        with Client(home) as client:
            client.call("/", 200, method="GET", headers={})
            client.call("/", 403, method="GET", headers={"Host":"localhost"})
            client.call("/brief", 403)
            client.call("/pair", 403, body="123456", approve="no")
            client.pair()
            client.call("/brief", 403, headers=dict(client.headers, Host="localhost"))
            client.call("/brief", 403, headers=dict(client.headers, Origin="null"))
            client.call("/brief", 403, headers={"Authorization":client.headers["Authorization"]})
            client.call("/brief", 403, headers=dict(client.headers, Authorization="bad"))
            client.call("/brief", 403, headers={**client.headers, "Sec-Fetch-Site":"cross-site"})
            client.call("/submit", 403)
            client.call("/brief", 403, body="extra")
            need(client.call("/brief", 200)["state"] == "QUEUED", "missing live job")
            invoke(home, "withdraw", row["job"])
            revoked = client.call("/brief", 200)
            need(revoked["state"] == "WITHDRAWN" and not revoked["preview"] and not revoked["sources"], "revoked")
            client.call("/disconnect", 204)
            client.call("/brief", 403)
        refused(lambda: ui.guard(home, path.parent / "../other"))
    with temporary() as (home, _):
        need(invoke(home, "race"), "race")


def contract():
    raw = ui.docs.encode(ui.messages())
    order = ui.validate(raw)
    need(order == tuple(ui.PANELS), "wrong default order")
    need(ui.validate(ui.docs.encode(ui.messages(reversed(order)))) == tuple(reversed(order)), "reordering ignored")
    bad = [b"{", b"[]", raw.replace(b'"root"', b'"preview"', 1), raw+b"\x00", raw*10,
           raw.replace(b'"version"', b'"version":"1.0","version"'), b"["*1200]
    for change in (
        lambda tree, nodes: tree.reverse(),
        lambda tree, nodes: tree[0].update(version="0.9"),
        lambda tree, nodes: tree[0]["createSurface"].update(catalogId="https://invalid"),
        lambda tree, nodes: tree[1]["updateComponents"].update(surfaceId="different"),
        lambda tree, nodes: nodes[0].update(children=[*order, "root"]),
        lambda tree, nodes: nodes[1].update(id="preview"),
        lambda tree, nodes: nodes[0].update(children=["sources"]*4),
        lambda tree, nodes: nodes[0].update(children=["other", *order[1:]]),
        lambda tree, nodes: nodes[3].update(component="Shell"),
        lambda tree, nodes: nodes[4].update(children=["root"]),
        lambda tree, nodes: nodes[3].update(url="file:///forbidden"),
        lambda tree, nodes: nodes[3].update(label="<script>"),
        lambda tree, nodes: nodes[3].update(action={"event":{"name":"drain"}}),
        lambda tree, nodes: nodes[1].update(action={"functionCall":{"@call":"run"}}),
        lambda tree, nodes: nodes.pop(),
    ):
        candidate = copy.deepcopy(ui.messages())
        change(candidate, candidate[1]["updateComponents"]["components"])
        bad.append(ui.docs.encode(candidate))
    for payload in bad:
        refused(lambda: ui.validate(payload))
    print("Refused", len(bad), "invalid messages, graphs or events")
    for token in (b'role="status"', b'aria-live="polite"', b'tabIndex', b':focus-visible', b'@media(max-width:48rem)',
                  b'prefers-reduced-motion', b'<main>', b'<nav', b'pagehide', b'visibilitychange'):
        need(token in dash.PAGE, "missing accessibility or privacy control")
    for banned in (b"innerHTML", b"eval(", b"localStorage", b"sessionStorage", b"document.cookie", b"src="):
        need(banned not in dash.PAGE, "unexpected active surface")
    for name, value in (("style", dash.STYLE), ("script", dash.SCRIPT)):
        block, = re.findall("<"+name+">(.*?)</"+name+">", dash.PAGE.decode(), flags=re.S)
        need(block == value and dash.hash_source(block) in dash.CSP, "wrong content policy hash")

    def luminance(hexcolor):
        channels = [int(hexcolor[i:i+2], 16)/255 for i in (0,2,4)]
        return sum(weight*(x/12.92 if x <= .04045 else ((x+.055)/1.055)**2.4)
                   for x, weight in zip(channels, (.2126,.7152,.0722)))

    colors = dict(re.findall(r"--(\w+):#(\w{6})", dash.STYLE))
    minimum = min((luminance(bg)+.05)/(luminance(colors[fg])+.05)
                  for fg in ("ink","sub","green","accent") for bg in (colors["paper"],colors["soft"],"f3f5f1"))
    print("Minimum tested contrast", round(minimum, 2))
    need(minimum >= 4.5, "contrast")


def test():
    with temporary() as (home, path):
        row, = invoke(home, "create", "brief")
        statuses = invoke(home, "drain")
        need(statuses[0]["state"] == "ACCEPTED", str(statuses))
        for width, height in ((80,24), (62,20)):
            out = invoke(home, "desk", str(width), str(height), keys="s\na\no\nn\nb\n2\np\n1\nr\nq\n")
            screens = out.strip().split("Key + Enter >")
            need(len(screens) == 11, "missing keys")
            for screen in screens[:-1]:
                lines = screen.strip().splitlines()
                need(max(map(len, lines)) <= width-2 and len(lines) <= height-2, "overflow")
            for term in ("ACCEPTED", "SHA-256", "What happens on replay?", "genie.py local",
                         "CSV and PDF output contracts", "READY", "OS controls"):
                need(term in out, "missing " + term)
            print("Verified", width, height, "keyboard pages")
        with Client(home) as client:
            client.pair()
            view = client.call("/brief", 200)
            need(len(view["preview"]) == 2 and view["receipt"]["calls"] == 0 and
                 view["receipt"]["input_tokens"] is None, "browser preview")
            need(client.call("/compare", 200)["state"] == "READY", "switch recipe")
            edited = home / row["job"] / "saved/report.md"
            edited.write_bytes(b"edited test report")
            stale = client.call("/brief", 200)
            need(stale["state"] == "UNAVAILABLE" and not stale["preview"] and not stale["receipt"], "drift")
            invoke(home, "withdraw", row["job"])
            revoked = client.call("/brief", 200)
            need(revoked["state"] == "WITHDRAWN" and not revoked["preview"] and not revoked["sources"],
                 "stale preview after withdrawal")
            need(edited.read_bytes() == b"edited test report", "edited original lost")


def fallback():
    with temporary(local=False) as (home, path):
        job = original.invoke(home, "submit", "compare")["job"]
        summary, = original.invoke(home, "status")
        view, = invoke(home, "view", "compare")
        need(view["job"] == job and view["scope"] == "Fixture", "fixture boundary")
        path.write_bytes(b"[]")
        invoke(home, "view", "compare", denied=True)
        need(path.read_bytes() == b"[]", "invalid layout overwritten")
        need(original.invoke(home, "status") == [summary], "fallback state drift")
        out = original.invoke(home, "desk", keys="2\nc\nno\nt\nq\n")
        need("No change." in out and "QUEUED" in out and "PANTHEON" in out, "original keyboard fallback")
        out = original.invoke(home, "desk", keys="2\nw\nno\nt\nq\n")
        need("No change." in out and "QUEUED" in out, "withdrawal confirmation")
        original.invoke(home, "hold", job)
        need(original.invoke(home, "status")[0]["state"] == "HELD", "fallback controls")


def no_duplicate_effects():
    with temporary() as (home, path):
        a, b = invoke(home, "create", "brief", "compare")
        invoke(home, "hold", b["job"])
        before = invoke(home, "status")
        sequence = ("brief", "compare", "brief")
        initial = invoke(home, "view", *sequence)
        need([v["state"] for v in initial] == ["QUEUED", "HELD", "QUEUED"], "status binding")
        first = (path.read_bytes(), path.stat().st_mtime_ns)
        invoke(home, "desk", "62", "20", keys="1\n2\ns\np\nr\nq\n")
        again = invoke(home, "view", *sequence)
        need(first == (path.read_bytes(), path.stat().st_mtime_ns), "layout rewritten")
        for v, w in zip(initial, again, strict=True):
            v.pop("resources")
            w.pop("resources")
            need(v == w, "read drift")
        changed = list(reversed(ui.PANELS))
        path.write_bytes(ui.docs.encode(ui.messages(changed)))
        desk = invoke(home, "desk", "80", "24", keys="q\n")
        need("Recovery and cancellation  /  Preview" in desk, "panel order ignored")
        with Client(home) as client:
            client.pair()
            need(client.call("/brief", 200)["order"] == changed, "web order ignored")
        need(invoke(home, "status") == before, "viewer dispatched work")
        for row in (a, b):
            folder = home / row["job"]
            need((folder / "dbos.sqlite").stat().st_size == 0 and not (folder / "saved").exists(), "worker effect")


def no_duplicate_receipts():
    with temporary() as (home, path):
        row, = invoke(home, "create", "compare")
        job = row["job"]
        status, = invoke(home, "drain")
        need(status["state"] == "ACCEPTED", str(status))
        before = original.evidence(home, job)
        for ext in ("md", "html"):
            need(b"D1 / HexGenieOS" in (home / job / "saved" / ("report."+ext)).read_bytes(), "missing scope")
        for _ in range(2):
            a, b = invoke(home, "view", "compare", "compare")
            need(a["state"] == b["state"] == "ACCEPTED" and a["preview"] == b["preview"] and
                 a["receipt"] == b["receipt"] and a["receipt"]["calls"] == 0, "accepted read")
        need(invoke(home, "submit", "compare") == dict(job=job, recipe="compare", duplicate=True), "duplicate")
        need(invoke(home, "restart")[0]["attempts"] == 1, "redispatch")
        need(original.evidence(home, job) == before, "changed acceptance or receipt")
        need(len(list(home.glob("*/saved/receipt.json"))) == 1, "extra receipt")


if __name__ == "__main__":
    start = time.monotonic()
    need(Path.cwd() == genie.ROOT and Path(sys.executable) == genie.PYTHON and sys.flags.isolated
         and not sys.flags.optimize and sys.dont_write_bytecode and not (genie.PACKETS.parent / "STOP").exists(),
         "pinned Python -IB required")
    args = sys.argv[1:]
    if args[0] == "_trial":
        _, name, mode, *rest = args
        need(re.fullmatch("(?:check|trial)-[a-z0-9_]{8}", name), "temporary trial only")
        result = probe(genie.BASE / name, mode, *rest)
        if result is not None:
            print(json.dumps(result))
    else:
        group, = args
        need(group in GROUPS, "unknown group")
        globals()[group]()
        print("PASS", group, round(time.monotonic()-start, 2), "seconds")
