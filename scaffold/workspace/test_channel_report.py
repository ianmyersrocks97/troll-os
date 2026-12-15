"""Offline W22 channels. Trusted parent reads only pinned public inputs. No interactive mode."""
import asyncio
import hashlib
import io
import json
import os
import re
import runpy
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urljoin, urlsplit

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKETS = LEDGER / "packets"
OWN = PACKETS / "W22-CHANNELS/a1"
SOURCE = Path("D:/Repos/mominc-mbs.github.io")
APP = BASE / "scaffold/workspace/channel_report.py"
RUNNER = APP.with_name("test_channel_report.py")
START = time.monotonic()
W21 = "3aa94e44b5f5b6e31555f7c68a8623d7bae14db78197cd6f4775eef1a27d5629"
W22 = "aa97d4ae0c17362410788517f543229faafd90fe499b79b49360e1bc8eef1fe3"
NAMES = ("corgi", "djscratch")
ORIGIN = "https://mominc.online"
GROUPS = {"test": [("hold", "resume", "reopen"), ("dj",)],
          "contract": [("transfer",), ("cancel",), ("original",)],
          "security": [("authority",), ("drift",), ("missing",)]}


def stop_check():
    assert not any((p / "STOP").exists() for p in (BASE, LEDGER, OWN))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fixed(path, expected=None):
    """Check ordinary components before descent, then descriptor identity and bounds."""
    dirs = list(reversed(path.parents))
    parents = []
    for part in dirs:
        info = part.lstat()
        assert stat.S_ISDIR(info.st_mode) and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        parents.append(info)
    before = path.lstat()
    assert stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= 65536
    assert not before.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    with path.open("rb") as handle:
        opened = os.fstat(handle.fileno())
        assert os.path.samestat(before, opened)
        data = handle.read(65537)
        closed = os.fstat(handle.fileno())
    for info in (opened, closed, path.lstat()):
        assert os.path.samestat(before, info) and info.st_nlink == 1 and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        assert before.st_size == info.st_size == len(data) and before.st_mtime_ns == info.st_mtime_ns
    assert all(os.path.samestat(parent, part.lstat()) for parent, part in zip(parents, dirs))
    assert expected is None or sha(data) == expected
    return data


def preflight():
    stop_check()
    # Reuse the accepted launcher as a library. Verify both LF identities before loading it.
    loader = APP.with_name("test_pantheon_desk.py")
    raw_pins = {}
    for path, want in ((loader, "4f5dca8c2327f529fe925bff5fbc070f536e3dcb10dc7f657e73418c718cbad5"),
                       (APP.with_name("pantheon_desk.py"),
                        "8d4a0a9c1b5219cdac42dac66cdc1c64bf70927261337c42fd5a6e0184c5467e")):
        raw = fixed(path)
        lf = raw.replace(b"\r\n", b"\n")
        assert raw in (lf, lf.replace(b"\n", b"\r\n")) and sha(lf) == want
        raw_pins[path] = sha(raw)
    w = SimpleNamespace(**runpy.run_path(str(loader)))
    pins = w.preflight()
    assert pins[w.SOURCE] == raw_pins[w.SOURCE] and sha(fixed(loader)) == raw_pins[loader]
    prior = json.loads(fixed(PACKETS / "W11/a1/s9-recipe-baseline.json",
                             "7512cd8f5d02cf9d7b7748cbcdf4d8b6fc5fbe397d2a613e1d6ba92e2aa279dd"))
    assert prior["exit"] == 0 and prior["closure"] == pins[w.CLOSURE]
    assert all(pins[w.OWNER / k] == v for k, v in prior["source_pins"].items())
    fixed(w.PACKET / "integration.json", "0d8a1e2c79455a67222d2bd2c5ae3f25d345b647cab6ddc710c23f878c2335ca")
    return w, pins | raw_pins | {path: sha(fixed(path)) for path in (APP, RUNNER)}


class Links(HTMLParser):
    """No body callbacks. Discard parameters at the point of observation."""
    def __init__(self, page):
        super().__init__()
        self.base = self.url = ORIGIN + page
        self.rows = []
        self.missed = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        kind = {"script": "JS", "link": "CSS", "a": "Link", "base": "Base"}.get(tag)
        if not kind or (tag == "link" and "stylesheet" not in a.get("rel", "").lower().split()):
            return
        raw = a.get("src" if tag == "script" else "href")
        if raw is None:
            return
        if raw.startswith("#"):
            assert kind == "Link"
            self.rows.append(["Fragment", "", False])
            return
        target = urlsplit(urljoin(self.base, raw))
        query = "?" in raw.split("#")[0]
        if target.netloc != "mominc.online":
            assert kind == "CSS" and target.scheme == "https"
            self.rows.append(["External", "", query])
            return
        assert target.scheme == "https" and re.fullmatch(r"/[a-z0-9./-]+", target.path)
        if kind == "Base":
            assert self.url == self.base and raw == "../../tv/" and target.path == "/tv/"
            self.base = target.geturl()
        if kind in ("CSS", "JS"):
            self.missed += urlsplit(urljoin(self.url, raw)).path != target.path
        self.rows.append([kind, target.path, query])


def check_page(page, witness, play):
    # The independent projection groups by element type. Also check interleaving
    # and query presence from the host review, including the two pre-base scripts.
    rows = page["rows"]
    for kind, key in (("JS", "script_links"), ("CSS", "stylesheet_links"), ("Link", "anchors")):
        assert [p for k, p, _ in rows if k == kind] == witness[key]
    assert [ORIGIN + p for k, p, _ in rows if k == "Base"] == witness["base"]
    assert sum(k == "Fragment" for k, _, _ in rows) == witness["fragment_count"]
    shape = " ".join(k[0] + ("?" if q else "") for k, _, q in rows)
    if play:
        assert shape == "J? J B " + "C " * len(witness["stylesheet_links"]) + "J J J? J J L? L? J J? J J J J?"
    else:
        assert shape == "J? J C C C E? J J J? J J F L? F F L L? L L? L? L J J? J"


def metadata(raw):
    return dict(found=True, bytes=len(raw), sha256=sha(raw))


def project():
    stop_check()
    old = json.loads(fixed(PACKETS / "W21/a1/s9-public-links.json", W21))
    w = json.loads(fixed(PACKETS / "W22/a1/s9-channel-projection.json", W22))
    assert w["directory"] == SOURCE.as_posix() and w["source_sha256"] == W21
    raw = fixed(SOURCE / "tv/channel-manifest.json", w["manifest_sha256"])
    assert metadata(raw) == old["channel_manifest"]
    fields = ("id", "title", "active", "route", "gameRoute")
    records = [{k: row[k] for k in fields} for row in json.loads(raw)["channels"] if row.get("id") in NAMES]
    assert len(records) == len(NAMES)
    # Only the hash-pinned W22 allowlist supplies opaque asset locations. No page is a read capability.
    assets = {}
    assert len(w["assets"]) == 20
    for asset, evidence in w["assets"].items():
        assert re.fullmatch(r"/tv/[a-z-]+\.(css|js)", asset)
        entry = metadata(fixed(SOURCE / asset[1:], evidence["sha256"]))
        assert entry == evidence
        if asset[1:] in old["assets"]:
            assert entry == old["assets"][asset[1:]]
        assets[asset] = entry
    assert sum(x["bytes"] for x in assets.values()) == 203943
    assert sum(a[1:] in old["assets"] for a in assets) == 16
    result, missed, used = {}, 0, set()
    for key in NAMES:
        channel, = [r for r in records if r["id"] == key]
        witness = w["channels"][key]
        assert channel == {k: witness[k] for k in fields} and channel["active"] is True
        assert channel["gameRoute"] == f"/games/{key}/" and channel["route"] == "?ch=" + key
        pages, local = {}, set()
        for role in ("games", "play"):
            path = f"/{role}/{key}/"
            ref = witness["pages"][path]
            data = fixed(SOURCE / role / key / "index.html", ref["sha256"])
            assert metadata(data) == old["public_targets"][path] == {k: ref[k] for k in metadata(data)}
            parser = Links(path)
            parser.feed(data.decode("utf-8-sig"))
            parser.close()
            page = dict(metadata(data), path=path, rows=parser.rows)
            check_page(page, ref, role == "play")
            refs = {p for k, p, _ in parser.rows if k in ("JS", "CSS")}
            assert refs <= assets.keys()
            if role == "games":
                assert metadata(data) == old["active_game_routes"][path]
                assert refs == {"/" + a for a, pages_ in old["script_references"].items()
                                if path[1:] + "index.html" in pages_}
            pages[role] = page
            missed += parser.missed
            local.update(refs)
        result[key] = dict(channel, pages=pages, manifest=sha(raw),
                           assets={p: assets[p] for p in sorted(local)})
        used.update(local)
    assert used == assets.keys() and missed == 19
    return result


def inspect_zip(blob, name, report):
    """Parent readback uses only the source observations. Never import the child renderer."""
    roles = ["games", "play", "assets"]
    names = sorted(["index.html", "report.css", *(f"{name}-{k}.txt" for k in roles)])
    assert blob.startswith(b"PK\x03\x04") and blob[-22:-18] == b"PK\x05\x06" and blob[-2:] == b"\0\0"
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.namelist() == names and not z.comment
        assert all(0 < info.file_size < 8192 and info.compress_type == zipfile.ZIP_DEFLATED
                   and info.orig_filename == info.filename and not info.extra and not info.comment
                   and info.external_attr >> 16 == 0o600 and not info.flag_bits for info in z.infolist())
        assert z.testzip() is None
        texts = {n: z.read(n).decode("ascii") for n in names}
    page = texts["index.html"]
    assert sorted(re.findall(r'href="([^"]+)"', page)) == sorted(set(names) - {"index.html"})
    assert all(ord(c) in range(32, 127) or c == "\n" for text in texts.values() for c in text)
    assert not re.search(r"(?i)<script|https?:|\son[a-z]+\s*=|src\s*=", page)
    assert not re.search(r"(?i)url\s*\(|@import|https?:", texts["report.css"])
    assets = report["assets"]
    total = sum(x["bytes"] for x in assets.values())
    for line in (report["title"], "Active in the local MOM TV manifest", "/tv/" + report["route"],
                 f"{report['gameRoute']}  links to  /play/{name}/",
                 f"{len(assets)} unique JS and CSS files, {total} bytes",
                 "No browser, runtime, game, Android or live checks."):
        assert line in page
    listing = texts[f"{name}-assets.txt"].splitlines()
    assert report["manifest"] in listing[2] and listing[6:] == [
        f"{p}  {a['bytes']}  {a['sha256']}" for p, a in sorted(assets.items())]
    for role, obs in report["pages"].items():
        lines = texts[f"{name}-{role}.txt"].splitlines()
        assert report["title"] in lines[0] and lines[2] == obs["path"] + "index.html" and obs["sha256"] in lines[3]
        assert ("../../tv/" in lines[4]) == (role == "play")
        actual = [line.split() for line in lines[8:]]
        expected = [[f"{i:02}", kind, path, "query=yes" if q else "query=no"]
                    for i, (kind, path, q) in enumerate(obs["rows"], 1) if path]
        assert actual == expected
        n = [row[1] for row in actual]
        assert f"{n.count('JS')} scripts, {n.count('CSS')} stylesheets, {n.count('Link')} links" in lines[1]
        assert lines[1] in page
    return {n: sha(v.encode()) for n, v in texts.items()}


def readback(root, inputs, record):
    key, jid = record["name"], record["job"]
    assert key in NAMES and re.fullmatch("wo-[a-f0-9]{16}", jid)
    step = root / "state/output/workorders" / jid
    raw = fixed(step / "step-2/attempt-1/preview.zip", record["zip"])
    hashes = inspect_zip(raw, key, inputs[key])
    assert all(sha(fixed(root / key / n)) == v for n, v in hashes.items())
    report = json.loads(fixed(step / "step-1/attempt-1/audit.json", record["audit"]))
    assert report["index_sha256"] == hashes["index.html"] and not report["external"]
    assert [r["path"] for r in report["references"] if r["status"] == "present"] == sorted(set(hashes) - {"index.html"})
    assert fixed(step / "step-1/attempt-1/audit.md", record["markdown"]).count(b"| present |") == 4
    return len(raw)


def child(phase):
    here = Path.cwd()
    w, pins = preflight()
    assert sys.flags.no_site and Path(sys.executable) == w.PYTHON and here.parent == w.PACKET
    assert here.resolve(strict=True) == here and re.fullmatch("desk-[a-z0-9_]{8}", here.name)
    assert os.environ["HIVE_RESOURCE_FIXTURE"] == "1" and all(Path(os.environ[k]) == here for k in w.HOME)
    payload = json.loads(sys.stdin.buffer.read(32768))
    assert payload["tree"] == w.tree(here)
    assert payload["pins"] == pin_digest(pins)
    restart = phase in ("resume", "reopen")
    assert restart == bool(payload.get("ticket")) == any(here.iterdir())
    sys.pycache_prefix = str(here / "pycache")
    loop = asyncio.new_event_loop()
    blocked = set()
    denied = w.isolate(here, pins, blocked)
    try:
        sys.modules["attr"] = None
        sys.path[:] = [str(Path(sys.base_prefix) / d) for d in ("DLLs", "Lib")] + [str(w.SITE), str(BASE)]
        from scaffold.runner import stage_receipt
        stage_receipt._gateway_module()
        from scaffold.workspace import channel_report as app, pantheon_desk as desk
        import textual
        assert Path(app.__file__).resolve() == APP and Path(desk.__file__).resolve() == w.SOURCE
        assert Path(textual.__file__).resolve() == w.SITE / "textual/__init__.py" and textual.__version__ == "6.2.1"
        if not restart:
            (here / "policy.yaml").write_bytes(desk.POLICY)
        if phase == "original":
            from scaffold.runner import test_site_recipe
            for key in desk.GOALS:
                (here / key).mkdir()
                for filename, data in test_site_recipe.site(key).items():
                    (here / key / filename).write_bytes(data)
            host = desk.Desk()
            run = w.exercise("glass", desk, host, blocked, denied)
        else:
            host = app.ChannelDesk(payload["inputs"], payload["expires"], payload.get("ticket"))
            if not restart:
                for key in NAMES:
                    host.authorize(key, stage=True)
            run = exercise(phase, app, host, w, blocked, denied)
        start = time.monotonic()
        facts = loop.run_until_complete(asyncio.wait_for(run, timeout=55))
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
        if phase == "original":
            assert facts["state"] == "VERIFIED" and facts["attempts"] == [1, 1]
            facts = dict(original_steps=2, original_zip=facts["outputs"][1]["preview.zip"])
    finally:
        loop.close()
    stop_check()
    assert not denied and not blocked
    print(json.dumps(dict(phase=phase, tree=w.tree(here), facts=facts, ticket=host.ticket,
                          prep_s=round(start-START, 3), run_s=round(time.monotonic()-start, 3))))


def pin_digest(pins):
    return sha(json.dumps(sorted((str(k), v) for k, v in pins.items())).encode())


def launch(group):
    assert Path.cwd() == BASE == BASE.resolve(strict=True) and not sys.flags.no_site and group in GROUPS
    w, pins = preflight()
    inputs = project()
    completed = []
    for phases in GROUPS[group]:
        with tempfile.TemporaryDirectory(prefix="desk-", dir=w.PACKET) as tmp:
            here = Path(tmp)
            env = {k: v for k, v in os.environ.items() if k.upper() in {
                "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "OS"}}
            env.update(dict.fromkeys(w.HOME, tmp))
            env.update(PATH=str(w.PYTHON.parent) + ";" + os.path.join(os.environ["SystemRoot"], "System32"),
                       HIVE_RESOURCE_FIXTURE="1", DBOS_DISABLE_TELEMETRY="true", OTEL_SDK_DISABLED="true",
                       DO_NOT_TRACK="1", PYTHONDONTWRITEBYTECODE="1")
            checkpoint = dict(tree=w.tree(here), inputs=inputs, pins=pin_digest(pins), expires=time.time_ns()+240*10**9)
            for phase in phases:
                assert here.resolve(strict=True) == here and w.tree(here) == checkpoint["tree"]
                assert pins == preflight()[1] and project() == inputs
                command = [str(w.PYTHON), "-IB", "-S", str(RUNNER), group, phase]
                with subprocess.Popen(command, cwd=tmp, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE) as proc:
                    try:
                        output, err = proc.communicate(json.dumps(checkpoint).encode(), timeout=70)
                    except BaseException:
                        proc.kill()
                        proc.wait()
                        raise
                if proc.returncode or err:
                    # Never relay a traceback, terminal output, exception text or local paths.
                    trace = re.findall(rb'(\w+\.py)", line (\d+)', err)
                    print("FAIL", phase, [int(n) for f, n in trace if f in (b"channel_report.py", b"test_channel_report.py")])
                    raise SystemExit(1)
                assert len(output) < 16384
                result = json.loads(output)
                assert result["phase"] == phase and result["tree"] == w.tree(here)
                if phase == "reopen":
                    assert result["ticket"] == checkpoint["ticket"] and result["tree"] == checkpoint["tree"]
                checkpoint.update(tree=result["tree"], ticket=result["ticket"])
                for record in result["facts"].get("finished", []):
                    record["zip_bytes"] = readback(here, inputs, record)
                    if phase in ("resume", "dj"):
                        completed.append(record)
                stop_check()
                print("PASS", phase, json.dumps(result, sort_keys=True), flush=True)
        assert not here.exists()
    if group == "test":
        a, b = completed
        assert all(a[k] != b[k] for k in ("job", "binding", "verdict", "zip", "result", "audit", "markdown"))
    assert pins == preflight()[1] and inputs == project()
    print(json.dumps(dict(group=group, pins=len(pins), cleanup=True, unique_assets=20, bytes=203943,
                          missed_without_base=19, wall_s=round(time.monotonic()-START, 3), activation="NOT_RUN")))


def record(name, job, view=None):
    assert job["state"] == "VERIFIED" and job["cursor"] == 2
    first, second = [s["output_manifest"] for s in job["steps"]]
    assert all(len(s["attempts"]) == 1 for s in job["steps"])
    facts = dict(name=name, job=job["job_id"], usage=job["usage"], attempts=len(job["steps"]), audit=first["audit.json"],
                 markdown=first["audit.md"], zip=second["preview.zip"], definition=job["definition_ref"][10:74])
    if view:
        facts.update(result=view["result"]["sha256"], binding=view["binding"]["digest"],
                     verdict=view["verification"]["checks"][0]["receipt_id"][-64:],
                     permissions=[e["gate"]["policy_receipt"][-64:] for e in view["effects"]])
    return facts


async def exercise(phase, app, host, w, blocked, denied):
    if phase == "transfer":
        return transfer(app, host, w)
    if phase == "authority":
        return authority(app, host, w, denied)
    ui = app.Channels(host)
    size = (80, 24) if phase in ("hold", "dj") else (62, 20)
    frames = 0
    async with ui.run_test(size=size) as pilot:
        async def see(*parts, keys=""):
            nonlocal frames
            if keys:
                await pilot.press(*keys.split())
            await pilot.pause()
            lines = [s.text.rstrip() for s in ui.screen._compositor.render_strips()]
            frame = "\n".join(lines)
            assert ui.is_headless and ui.size == size and len(lines) == size[1]
            assert all(len(t) <= size[0] and re.fullmatch(r"[ -~\u2580-\u259f]*", t) for t in lines)
            assert all(text in frame for text in app.KEYS.values())
            assert "> " + app.KEYS[ui.focused.id[-1]] in frame
            assert all(part in frame for part in parts) and str(BASE) not in frame and "Traceback" not in frame
            frames += 1
            return lines

        if phase not in ("resume", "reopen"):
            await see("Make", "The School Hunt", "The Music Desk", "> 1 Corgi")
            await see("> 2 DJ Scratch", keys="tab")
            await see("> 1 Corgi", keys="shift+tab")
            if phase in ("hold", "cancel"):
                labels = list(app.KEYS.values())
                for focus in labels[1:] + labels[:1]:
                    await see("> " + focus, keys="tab")
                assert not host.name and not host.ticket
            dj = phase in ("dj", "cancel")
            title = "The Music Desk" if dj else "The School Hunt"
            await see(title, keys="tab enter" if dj else "1")
            await see("Plan", "20 active seconds", "D to queue", keys="p")
            await see("Research", title, "Active", "/play/" + host.name + "/",
                      "4 stylesheets" if dj else "3 stylesheets", keys="r")
            await see("Do", "Queued", "0 of 2 attempts", keys="d")
            before = host.ticket.copy()
            await see("Queued", keys="d")
            await see("Channel locked", keys="1" if dj else "2")
            await see("Settings", "Greek", keys="s g")
            await see("High", keys="b")
            await see("Unknown key", keys="x")
            assert before == host.ticket
            if phase == "missing":
                return await w.missing_verifier(app.desk, host, blocked, denied, see)
            await see("Checked", "audit.json", keys="a")
            if phase in ("hold", "cancel"):
                await see("On hold", keys="h")
                if phase == "cancel":
                    await see("BLOCKED / operator cancel", keys="c")
                    await see("BLOCKED / operator cancel", keys="z")
        elif phase == "resume":
            before = host.ticket.copy()
            await see("1 of 2", "On hold")
            await see("On hold", keys="z")
            assert host.ticket == before
            await see("Checked", keys="u")
        if phase not in ("hold", "cancel", "reopen"):
            await see("Verified", "preview.zip", keys="z")
        job, view = host.inspect()
        facts = dict(steps=job["cursor"], desired=job["desired_state"], usage=job["usage"])
        if job["cursor"] == 2:
            raw, proof = host.archive()
            before = w.tree(host.root)
            await see("Verified", "preview.zip", host.inputs[host.name]["title"], keys="o")
            assert proof == view["result"]["sha256"]
            await see("Verified", keys="pagedown")
            paper = ui.query_one("#paper")
            assert paper.scroll_y > 0
            for _ in range(32):
                if paper.scroll_y == paper.max_scroll_y:
                    break
                await pilot.press("pagedown")
            await see("Verdict", view["verification"]["checks"][0]["receipt_id"][-32:])
            await see("Verified", "2 of 2 attempts", keys="t")
            await see("Verified", keys="z")
            assert w.tree(host.root) == before and host.archive() == (raw, proof)
            if phase == "drift":
                return await drift(app, host, w, job, view, raw, see)
            facts.update(finished=[record(host.name, job, view)])
        await pilot.press("q")
    assert not ui.is_running
    return dict(facts, frames=frames)


def transfer(app, host, w):
    """Direct Pantheon fallback, then a separate W11 compiled transfer within the same Store."""
    from contextlib import closing
    first, other = NAMES
    host.name = first
    docs = host.authorize(first)
    state = host.state
    assert app.pan.support(*docs)["executable"]
    claim = app.pan.submit(state, *docs, intent_id="channel-" + first)
    assert claim["bound"] and not claim["duplicate"]
    jid = claim["job_id"]
    w.refuses(lambda: app.graph.compile_recipe(state, jid))
    for _ in range(2):
        host.authorize(first)
        out = app.pan.run(state, jid, max_steps=1)
        assert out["run"]["advanced_steps"] == 1 and not out["run"]["verification_errors"]
    source, view, ticket = host._read()
    assert out["result"]["recorded"] and view["result"]["ref"] == out["result"]["ref"]
    old = app.pan.run(state, jid, max_steps=1)
    assert old["result"]["same"] and not old["result"]["recorded"] and not old["run"]["advanced_steps"]
    assert host._read()[2] == ticket
    compiled = app.graph.compile_recipe(state, jid)
    ref = compiled["recipe_ref"]
    destination = host.authorize(other)[2]

    def validate(check_target=False):
        host.authorize(first)
        host.authorize(other)
        with closing(app.desk.open_readonly(state)) as store:
            reader = app.Reader(store)
            assert reader.inspect(first, host.inputs[first]) == (source, view)
            r = reader.artifact(ref)
            assert r == compiled["recipe"] and r["schema"] == app.graph.RECIPE_SCHEMA
            assert r["source"] == {"kind": "work_order", "job_id": jid} and r["evidence_job"] == jid
            assert r["goal"] == source["goal"] and not r["research_sources"] and r["composition"] is None
            assert reader.artifact(r["registry_ref"]) == app.REGISTRY
            assert all(r[k] == docs[2][k] == destination[k] for k in ("steps", "disk_bytes", "wall_s"))
            current = app.wo.current_snapshot(app.REGISTRY)
            tools = {t: current["tools"][t]["descriptor_sha256"] for t, _ in app.STEPS}
            source_inputs = reader.artifact(source["definition_ref"])["input_manifest"]
            assert r["preconditions"] == dict(registry_pins={}, tool_snapshot_revision=current["revision"],
                                             tools=tools, evidence_input_sha256=app.digest(source_inputs),
                                             checkers={t: "builtin:" + t for t in tools})
            stages = r["stages"]
            ids = ["retrieve-input", "execute-1", "verify-1", "execute-2", "verify-2", "combine"]
            assert [s["id"] for s in stages] == ids
            assert [s["type"] for s in stages] == ["retrieve", "execute", "verify", "execute", "verify", "combine"]
            assert stages[0]["reads"] == ["input manifest"] and stages[-1]["output"] == "accepted step artifacts + manifests"
            for i, node in enumerate(stages):
                assert node["deps"] == ids[max(i-1, 0):i] and node["effect"] is (i in (1, 3))
            for (t, action), run, verify in zip(app.STEPS, stages[1:5:2], stages[2:5:2], strict=True):
                assert run["capability"] == t and run["action"] == action and verify["checker"] == "builtin:" + t
                assert run["descriptor_sha256"] == verify["descriptor_sha256"] == tools[t]
                assert run["repeat_safe"] is current["tools"][t]["repeat_safe"]
            if check_target:
                return reader.inspect(other, host.inputs[other], transfer=ref)

    validate()
    queued = app.graph.submit_recipe(state, ref, destination["input"], goal=destination["goal"])
    assert queued["input_identity"] == "new input (reuse)" and queued["recipe_ref"] == ref and queued["job_id"] != jid
    prior = validate(True)
    for i in (1, 2):
        host.authorize(other)
        next_job = app.wo.run_job(state, queued["job_id"], max_steps=1)
        assert next_job == validate(True) and next_job["cursor"] == i
        assert next_job["steps"][:-1] == prior["steps"] and next_job["tools"] == prior["tools"]
        prior = next_job
    stages = app.graph.stages(state, queued["job_id"])
    assert len(stages["stages"]) == 6 and all(s["state"] == "DONE" for s in stages["stages"])
    expected = []
    for job in (source, prior):
        for step in job["steps"]:
            attempt, = step["attempts"]
            expected.append((job["job_id"], attempt["invocation_id"], attempt["observation_ref"], step["operation_id"]))
    assert len({row[1] for row in expected}) == len(set(row[3] for row in expected)) == 4
    for file in ("workorder-usage.jsonl", "run_ledger.jsonl"):
        path = state / file
        assert app.wo.UsageLedger(path, {}).verify_chain()
        rows = [json.loads(row) for row in app.read(path, 131072).splitlines()]
        if file.startswith("workorder"):
            assert [(r["task_id"], r["invocation_id"], r["observation_ref"], r["operation_id"]) for r in rows] == expected
            assert all(r["accepted"] is True and r["cost_usd"] == r["model_calls"] == 0 for r in rows)
        else:
            assert [r["task_id"] for r in rows] == [jid, prior["job_id"]]
    return dict(finished=[record(first, source, view), record(other, prior)], typed_stages=6,
                recipe=ref[10:74], unique_operations=4, direct=True, replay_steps=0, replay_receipts=0)


def authority(app, host, w, denied):
    from dataclasses import replace
    import sqlite3
    refuses = w.refuses
    for value in ("../corgi", "corgi\n", "prints", True, {"name": "corgi"}):
        refuses(lambda: host.make(value))
    host.grants["djscratch"].revoke()
    refuses(lambda: host.make("djscratch"), ValueError, "grant")
    host.make("corgi")
    refuses(lambda: host.act("d"))
    original = host.grants["corgi"]
    for bad in (replace(original, destination=host.state), replace(original, expires_ns=1),
                host.grants["djscratch"], replace(original, input_digest="0"*64)):
        host.grants["corgi"] = bad
        refuses(host.plan)
    host.grants["corgi"] = original
    host.plan()
    task, recipe, order = host.authorize("corgi")
    higher = dict(task, risk="R2")
    assert not app.pan.support(higher, recipe, order)["executable"]
    refuses(lambda: app.pan.submit(host.state, higher, recipe, order), app.pan.Refused)
    response = host.gateway.decide(dict(kind="PERMISSION_CHECK", tool="site.preview", allowed_tools=["site.preview"],
                                       path=str(host.state), allowed_roots=[str(original.destination)],
                                       input_digest=original.input_digest))
    assert response.outcome == "DENY"
    job, _ = host.act("d")
    jid = job["job_id"]
    refuses(lambda: host.make("djscratch"))
    refuses(lambda: app.pan.submit(host.state, dict(task, task_id="hive:task:other"), recipe, order,
                                   intent_id="channel-corgi"), app.pan.Refused)
    refuses(lambda: app.pan.halt(host.state, jid, expected_revision=2), app.pan.Refused)
    before = host.ticket
    paused, _ = host.act("h")
    refuses(lambda: app.ChannelDesk(host.inputs, host.expires, before), ValueError, "stale witness")
    refuses(lambda: host.act("a"))
    assert host.inspect()[0] == paused
    refuses(lambda: app.pan.resume(host.state, jid, pause_intent="wrong", expected_revision=1))
    # Rejected release appends task.intent_stale even though the held job did not move.
    assert app.wo.inspect(host.state, jid) == paused
    refuses(host.inspect, ValueError, "stale witness")
    original.revoke()
    refuses(lambda: host.act("u"), ValueError, "grant")
    (host.state / "STOP").write_bytes(b"fixture")
    refuses(lambda: host.act("a"), app.desk.Stopped)
    stopped = app.pan.run(host.state, jid, max_steps=1)
    assert stopped["controls"]["stop_file"] and not stopped["run"]["attempted"]
    assert stopped["run"]["advanced_steps"] == 0 and not any(e["gate"]["policy_receipt"] for e in stopped["effects"])
    assert (host.state / "STOP").is_file() and not original.destination.exists()
    refuses(lambda: sqlite3.connect((host.state / "hive.sqlite3").as_uri()+"?mode=rw", uri=True), PermissionError)
    for event, args in (("socket.connect", ()), ("subprocess.Popen", ()),
                        ("open", (str(OWN / "outside"), "w", os.O_WRONLY)),
                        ("open", (str(OWN / "outside"), "r", os.O_RDONLY))):
        refuses(lambda: sys.audit(event, *args), PermissionError)
    assert denied == ["sqlite3.connect", "socket.connect", "subprocess.Popen", "open", "open"]
    denied.clear()
    return dict(steps=0, stopped=True, revoked=True, wrong_scope=True, stale=True, denials=5, risk_refused=True)


async def drift(app, host, w, job, view, raw, see):
    from copy import deepcopy
    from contextlib import closing
    name = host.name
    data = host.inputs[name]
    w.refuses(lambda: app.reports(name, host.inputs["djscratch"]))
    for index, field, bad in ((2, 1, "/xx/"), (0, 2, False), (1, 1, "/tv/fault-pointer.js")):
        fake = deepcopy(data)
        fake["pages"]["play"]["rows"][index][field] = bad
        assert len(json.dumps(fake)) == len(json.dumps(data)) or field == 2
        w.refuses(lambda: app.reports(name, fake))
    fake = deepcopy(data)
    fake["assets"]["/tv/card.js"]["sha256"] = "1"*64
    w.refuses(lambda: app.reports(name, fake))
    files = app.reports(name, data)[0]
    # Swap two real same-length local references in a structurally sound ZIP.
    leaf = name + "-play.txt"
    paths = [p.encode() for k, p, q in data["pages"]["play"]["rows"] if k == "JS"]
    a, b = next((a, b) for a in paths for b in paths if a != b and len(a) == len(b))
    fake = files[leaf].replace(a, b"~"*len(a)).replace(b, a).replace(b"~"*len(a), b)
    assert len(fake) == len(files[leaf]) and fake != files[leaf]
    forged = io.BytesIO()
    with zipfile.ZipFile(forged, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for n in sorted(files):
            z.writestr(n, fake if n == leaf else files[n])
    w.refuses(lambda: inspect_zip(forged.getvalue(), name, data), AssertionError)
    w.refuses(lambda: app.site.archive(forged.getvalue(), files), ValueError, "archive bytes")
    with closing(app.desk.open_readonly(host.state)) as store:
        changed = deepcopy(view)
        changed["effects"][0]["gate"]["policy_receipt"] = "hive:policy:" + "0"*64
        w.refuses(lambda: app.desk.check_result(app.Reader(store), changed, job), ValueError, "result member")
    # Only change private synthetic report files. An old Verified badge must disappear.
    path = host.root / name / leaf
    path.write_bytes(fake)
    w.refuses(host.archive, ValueError, "report input")
    path.write_bytes(files[leaf])
    assert host.archive()[0] == raw
    target = Path(job["steps"][0]["accepted"])
    target.write_bytes(b"[link=bad]Verified[/link]\x1b[2J")
    frame = await see("No trusted result", "Q closes", keys="o")
    assert "Verified" not in "".join(frame)
    w.refuses(host.archive)
    return dict(steps=2, same_size_swap=True, wrong_channel=True, drift_refused=True, withheld=True)


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 11):
        raise SystemExit(1)
    try:
        assert Path(__file__).resolve() == RUNNER
        if len(sys.argv) == 2:
            launch(sys.argv[1])
        else:
            assert len(sys.argv) == 3 and any(sys.argv[2] in phases for phases in GROUPS[sys.argv[1]])
            child(sys.argv[2])
    except Exception as exc:
        if sys.flags.no_site:
            raise
        pointer = exc.__traceback__
        while pointer.tb_next:
            pointer = pointer.tb_next
        print("FAIL", type(exc).__name__, pointer.tb_lineno)
        raise SystemExit(1) from None
