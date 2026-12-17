"""Trusted Windows Python 3.11 launcher for the W15 desk and isolated Pilot checks."""
import asyncio
import base64
import csv
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path, PurePosixPath

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W15-WORKSPACE/a1"
UI = LEDGER / "packets/W15/a1"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
SITE = PYTHON.parents[1] / "Lib/site-packages"
_HIVE = Path(__file__).resolve().parents[2]
if str(_HIVE) not in sys.path:
    sys.path.insert(0, str(_HIVE))
from scaffold.hive_root import HIVE_ROOT  # noqa: E402
OWNER = HIVE_ROOT
SOURCE = BASE / "scaffold/workspace/pantheon_desk.py"
CLOSURE = BASE / "scaffold/durable/executor_dependencies.json"
START = time.monotonic()
FOCUS = {"narrow": (62, 20), "wide": (80, 24)}
GROUPS = {"focus": tuple(FOCUS), "test": ("hold", "resume", "glass", *FOCUS), "contract": ("fallback", "cancel"),
          "security": ("authority", "drift", "missing", "spoof"), "desk": ("foreground",)}
HOME = ("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME", "XDG_CACHE_HOME",
        "XDG_CONFIG_HOME", "XDG_DATA_HOME", "HIVE_STATE_DIR")
FILES = {
    CLOSURE: "80e92fcd3aae6adfce1bfa2877ea6433971639c79da1c72276bb3d96959861ce",
    BASE / "scaffold/runner/stage_receipt.py": "4299d4f944b40d5b6512640a96e98bd8b0d83eff2c0f8a5dfdd1736b8f291037",
    BASE / "scaffold/durable/executor_bridge.py": "d90fea8b729e951f89e3b4bf8c368b252141d3e8d641c09ec5676c82fdecf277",
    BASE / "scaffold/durable/receipt_effect.py": "bd6eb0425f2de148b1d4a194193fe6e898cfd603238df3469bcc4241d23676c8",
    BASE / "evals/hive_sql/data/shop.sqlite": "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392",
}
LF = {
    BASE / "scaffold/runner/site_recipe.py": "4db8fe7c2fb42cddd2b5186d932bb7a51b61f043c88f2b19cc453c49e799dae4",
    BASE / "scaffold/runner/test_site_recipe.py": "f4269066b76a821a3284dd2cbfaf5cd5b8581400fbc9211af0c0f775fe12727f",
    BASE / "pins.yaml": "99662a1760e057ca8d574213dcc67e9155423685c5e0babfa01454dc6d9a65b6",
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def regular(path):
    info = path.lstat()
    assert not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    assert stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 20 << 20
    assert path.resolve(strict=True) == path
    return info


def blob(path, want=None):
    regular(path)
    raw = path.read_bytes()
    if want:
        assert sha(raw) == want
    return raw


def preflight():
    assert not (LEDGER / "STOP").exists() and PACKET.resolve(strict=True) == PACKET
    pre = json.loads(blob(LEDGER / "packets/W05/a1/s9-dbos-preflight.json",
                          "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"))
    ui = json.loads(blob(UI / "s9-ui-pins.json", "686bee5f990a90e427aa2c84c4a2c0d3bd1fe9358b0e0bf54a9b5135bac59fa4"))
    pan = json.loads(blob(UI / "s9-pantheon.json", "b69231ce7a4957f9825e1a6bcbfcc6b117346c4c02cb92750dc6e641183bed99"))
    blob(UI / "s9-headless.json", "89bcfaa7c442f19daa69ab52319cc22e5e64ec57ddd76e00b233f7e09cf4f915")
    assert PYTHON == Path(pre["python"]) and ui["verified"]["textual"]["version"] == "6.2.1"
    blob(PYTHON, pre["interpreter_sha256"])
    blob(BASE / "requirements.lock", pre["lock_sha256"])
    packages = {}
    for n, d in pre["records"].items():
        blob(SITE / n / "RECORD", d["record_hash"])
        if n.startswith(("pyyaml-", "psutil-")):
            packages[n] = d["record_hash"]
    for name, item in ui["verified"].items():
        packages[name.replace("-", "_") + "-" + item["version"] + ".dist-info"] = item["record_sha256"]
    pins = {**FILES, SOURCE: sha(blob(SOURCE))}
    for path, want in LF.items():
        raw = blob(path)
        lf = raw.replace(b"\r\n", b"\n")
        assert raw in (lf, lf.replace(b"\n", b"\r\n")) and sha(lf) == want
        pins[path] = sha(raw)
    for rel, want in (json.loads(blob(CLOSURE, FILES[CLOSURE]))["files"] | pan["source_pins"]).items():
        pins[OWNER / rel] = want
    for path, want in pins.items():
        blob(path, want)
    for package, want in packages.items():
        record = SITE / package / "RECORD"
        for label, encoded, size in csv.reader(io.StringIO(blob(record, want).decode())):
            rel = PurePosixPath(label.replace("\\", "/"))
            if not encoded:
                assert rel.suffix == ".pyc" or rel.as_posix() == package + "/RECORD"
                continue
            if ".." in rel.parts:
                assert "Scripts" in rel.parts and rel.suffix == ".exe"
                continue
            assert not rel.is_absolute() and ":" not in label
            raw = blob(SITE / rel)
            assert len(raw) == int(size) and encoded == "sha256=" + base64.urlsafe_b64encode(
                hashlib.sha256(raw).digest()).decode().rstrip("=")
            pins[SITE / rel] = sha(raw)
    return pins


def tree(here):
    """In-memory witness over the closed Store, inputs, outputs, journals and profile."""
    seen = []
    size = 0

    def visit(path):
        nonlocal size
        info = path.lstat()
        assert not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT and len(seen) < 256
        if stat.S_ISDIR(info.st_mode):
            seen.append((path.name, info.st_ino))
            for item in sorted(path.iterdir()):
                visit(item)
        else:
            size += regular(path).st_size
            assert size <= 20 << 20
            seen.append((str(path), info.st_ino, info.st_mtime_ns, sha(path.read_bytes())))
    visit(here)
    return dict(entries=len(seen), bytes=size, sha256=sha(json.dumps(seen).encode()))


def db_ok(value, here):
    if isinstance(value, str) and value.startswith("file:"):
        if not re.fullmatch(re.escape(here.as_uri()) + r"/hive-readonly-[a-z0-9_]{8}/hive\.sqlite3\?mode=ro", value):
            return False
        path = Path(value[8:-8])
        return (path.parent.parent == here and path.resolve(strict=True) == path
                and path.as_uri() + "?mode=ro" == value and regular(path).st_size > 0)
    target = here / "state/hive.sqlite3"
    return str(value) == str(target) and target.resolve() == target


def isolate(here, pins, blocked):
    denied, checking = [], set()
    stdlib = (Path(sys.base_prefix) / "Lib", Path(sys.base_prefix) / "DLLs")
    scans = {BASE, OWNER, OWNER / "src", BASE / "scaffold", SITE, *[p.parent for p in pins]}
    writable = os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_RDWR | os.O_APPEND

    def deny(event):
        denied.append(event)
        raise PermissionError("disabled in preview")

    def local(value):
        path = Path(value or ".")
        if str(path).startswith("\\\\") or path.drive and path.drive.upper() not in ("C:", "D:"):
            deny("nonlocal")
        return path.resolve()

    def hook(event, args):
        if event.startswith(("socket.", "os.system", "os.spawn", "os.exec", "subprocess.", "os.startfile",
                             "os.fork", "os.posix_spawn", "webbrowser.", "sqlite3.load_extension",
                             "sqlite3.enable_load_extension", "os.link", "os.symlink", "os.chdir")):
            deny(event)
        if event == "sqlite3.connect" and not db_ok(args[0], here):
            deny(event)
        if event in ("os.remove", "os.mkdir", "os.chmod", "os.rmdir", "os.truncate", "os.utime", "os.rename"):
            if not all(local(arg).is_relative_to(here) for arg in args[:2 if event == "os.rename" else 1]):
                deny(event)
        if event not in ("open", "os.scandir", "os.walk", "os.listdir") or type(args[0]) is int:
            return
        path = local(args[0])
        if path.is_relative_to(here):
            return
        if event == "open" and args[2] & writable:
            deny(event)
        if path in blocked:
            deny("verifier unavailable")
        if path in pins:
            if path not in checking:
                checking.add(path)
                try:
                    blob(path, pins[path])
                finally:
                    checking.remove(path)
            return
        if event != "open" and path in scans:
            return
        if not any(path.is_relative_to(lib) for lib in stdlib):
            deny(event)

    sys.addaudithook(hook)
    return denied


def launch(group):
    assert Path.cwd() == BASE.resolve() == BASE and not sys.flags.no_site
    assert group in GROUPS and (group != "desk" or (sys.stdin.isatty() and sys.stdout.isatty()))
    pins = None
    completed = []
    for phase in GROUPS[group]:
        if phase == "resume":
            continue
        with tempfile.TemporaryDirectory(dir=PACKET, prefix="desk-") as tmp:
            here = Path(tmp)
            env = {k: v for k, v in os.environ.items() if k.upper() in {
                "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "OS"}}
            env.update(dict.fromkeys(HOME, tmp))
            env.update(PATH=str(PYTHON.parent) + ";" + os.path.join(os.environ["SystemRoot"], "System32"),
                       DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true",
                       HIVE_RESOURCE_FIXTURE="1", PYTHONDONTWRITEBYTECODE="1")
            checkpoint = {"tree": tree(here)}
            for step in (("hold", "resume") if phase == "hold" else (phase,)):
                assert here.resolve(strict=True) == here and tree(here) == checkpoint["tree"]
                current = preflight()
                if pins is None:
                    pins = current
                assert pins == current
                foreground = step == "foreground"
                pipes = {} if foreground else dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE)
                command = [str(PYTHON), "-IB", "-S", __file__, group, step]
                with subprocess.Popen(command, cwd=tmp, env=env, stderr=subprocess.PIPE, **pipes) as proc:
                    try:
                        data = None if foreground else json.dumps(checkpoint).encode()
                        output, err = proc.communicate(data, timeout=300 if foreground else 70)
                    except BaseException:
                        proc.kill()
                        proc.wait()
                        raise
                if proc.returncode or err:
                    print("FAIL", step, re.findall(r'([\w_]+\.py)", line (\d+)', err.decode("ascii", "replace"))[-12:])
                    raise SystemExit(1)
                if not foreground:
                    assert len(output) < 24000
                    report = json.loads(output)
                    checkpoint = report["checkpoint"]
                    assert tree(here) == checkpoint["tree"] and report["phase"] == step
                    if step in FOCUS and report["facts"]["errors"]:
                        print("FAIL", step, json.dumps(report["facts"]))
                        raise SystemExit(1)
                    if step in ("resume", "glass"):
                        completed.append(report["facts"])
                    print("PASS", step, json.dumps(report, sort_keys=True), flush=True)
        assert not here.exists()
    if group == "test":
        original, changed = completed
        assert all(original[k] != changed[k] for k in ("job", "binding", "verdict", "definition", "result"))
        assert all(a != b for a, b in zip(original["outputs"], changed["outputs"], strict=True))
    assert pins == preflight()
    print(json.dumps(dict(group=group, pins=len(pins), unchanged=True, cleanup=True,
                          activation="NOT_RUN", wall_s=round(time.monotonic() - START, 3))))


def child(phase):
    here = Path.cwd()
    assert sys.flags.no_site and Path(sys.executable) == PYTHON and here == here.resolve() and here.parent == PACKET
    assert re.fullmatch("desk-[a-z0-9_]{8}", here.name) and os.environ["HIVE_RESOURCE_FIXTURE"] == "1"
    assert all(Path(os.environ[k]) == here for k in HOME)
    checkpoint = {} if phase == "foreground" else json.loads(sys.stdin.buffer.read(4096))
    if phase != "resume":
        assert not any(here.iterdir())
    if checkpoint:
        assert tree(here) == checkpoint["tree"]
    pins = preflight()
    sys.pycache_prefix = str(here / "pycache")
    loop = asyncio.new_event_loop()  # Windows stdlib self-pipe only, before any app imports
    blocked = set()
    denied = isolate(here, pins, blocked)
    try:
        sys.modules["attr"] = None  # Optional Rich adapter outside the admitted set
        sys.path[:] = [str(Path(sys.base_prefix) / d) for d in ("DLLs", "Lib")] + [str(SITE), str(BASE)]
        from scaffold.runner import stage_receipt as stage, test_site_recipe
        stage._gateway_module()
        from scaffold.workspace import pantheon_desk as desk
        import textual
        assert Path(textual.__file__).resolve() == SITE / "textual/__init__.py" and textual.__version__ == "6.2.1"
        assert Path(desk.__file__).resolve() == SOURCE
        if phase != "resume":
            (here / "policy.yaml").write_bytes(desk.POLICY)
            for name in desk.GOALS:
                (here / name).mkdir()
                for file, data in test_site_recipe.site(name).items():
                    (here / name / file).write_bytes(data)
        host = desk.Desk(checkpoint.get("ticket"))
        start = time.monotonic()
        run = exercise(phase, desk, host, blocked, denied)
        facts = loop.run_until_complete(asyncio.wait_for(run, timeout=270 if phase == "foreground" else 55))
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
    finally:
        loop.close()
    assert not denied and not blocked and not (LEDGER / "STOP").exists()
    if phase != "foreground":
        print(json.dumps(dict(phase=phase, prep_s=round(start - START, 3), run_s=round(time.monotonic() - start, 3),
                              facts=facts, fixture=True, denied=denied, textual=textual.__version__,
                              checkpoint=dict(ticket=host.ticket, tree=tree(here)))))


async def walk_focus(phase, desk, host):
    """Compare all three painted rows, including gaps, after each keyboard move."""
    size = FOCUS[phase]
    rows = ("1 Prints 2 Glass P Plan R Research D Do", "A Check Z Pack H Hold U Resume C Cancel",
            "M Make O Outputs T Status S Settings Q Quit")
    labels = tuple(desk.LABELS.values())
    assert len(labels) == 15
    app = desk.Preview(host)
    errors, samples = {}, {}
    frames = 0
    async with app.run_test(size=size) as pilot:
        for toggle, pack, contrast in (("", "Plain", "Standard"), ("b", "Plain", "High"),
                                       ("g", "Greek", "High"), ("b", "Greek", "Standard")):
            if toggle:
                await pilot.press(toggle)
            for key, delta in (("tab", 1), ("shift+tab", -1)):
                for n in range(16):  # Include both the starting point and wraparound.
                    if n:
                        await pilot.press(key)
                    await pilot.pause()
                    frame = [strip.text.rstrip() for strip in app.screen._compositor.render_strips()]
                    assert app.is_headless and app.size == size and len(frame) == size[1]
                    assert "Tab to move   Enter to choose   PgUp/PgDn to scroll" in frame[-1]
                    if toggle:
                        assert all(word in "\n".join(frame) for word in (pack, contrast, "Queued"))
                    else:
                        assert "Choose a sample" in frame[2]
                    label = labels[n * delta % 15]
                    assert app.focused.id == "key" + label[0].lower()
                    marked = "> " + label
                    actual = [" ".join(line.split()) for line in frame[-5:-2]]
                    expected = [row.replace(label, marked) for row in rows]
                    if actual != expected or marked not in "\n".join(frame[-5:-2]):
                        errors.setdefault(label, dict(pack=pack, contrast=contrast, key=key, presses=n,
                                                      actual=actual, expected=expected))
                    if label in ("R Research", "O Outputs", "S Settings"):
                        samples.setdefault(label, actual)
                    frames += 1
            if not toggle:
                assert not host.ticket and not host.name and not host.planned
                await pilot.press("1", "p", "d")
                await pilot.pause()
                assert host.ticket and host.name == "prints" and host.planned
                ticket, before = host.ticket.copy(), tree(host.root)
            else:
                assert host.ticket == ticket and tree(host.root) == before
        await pilot.press("q")
    assert not app.is_running
    return dict(size=size, frames=frames, errors=errors, samples=samples)


async def exercise(phase, desk, host, blocked, denied):
    if phase in FOCUS:
        return await walk_focus(phase, desk, host)
    if phase == "foreground":
        await desk.Preview(host).run_async(mouse=False)
        return
    if phase in ("fallback", "authority", "drift"):
        return controls(phase, desk, host, denied)
    if phase == "spoof":
        host.make("glass")
        host.plan()
        for key in "daz":
            host.act(key)
    app = desk.Preview(host)
    size = (80, 24) if phase == "hold" else (62, 20)
    facts = {"size": size, "keys": []}

    async with app.run_test(size=size) as pilot:
        async def see(*parts, keys=""):
            if keys:
                seq = keys.split()
                facts["keys"].extend(seq)
                await pilot.press(*seq)
            await pilot.pause()
            frame = [s.text.rstrip() for s in app.screen._compositor.render_strips()]
            content = "\n".join(frame)
            assert len(frame) == size[1] and all(len(s) <= size[0] and re.fullmatch(r"[ -~\u2580-\u259f]*", s) for s in frame)
            assert app.is_headless and app.size == size and app.focused and app.focused.id.startswith("key")
            assert "> " + desk.LABELS[app.focused.id[-1]] in content
            assert all(label in content for label in desk.LABELS.values())
            assert all(s in content for s in parts)
            assert "Traceback" not in content and str(BASE) not in content and "secret" not in content
            return frame

        if phase == "spoof":
            job, _ = host.inspect()
            await see("Verified", "5 files", keys="o")
            # Only this throwaway example is corrupted. A successful cached result is insufficient.
            path = Path(job["steps"][0]["accepted"])
            path.write_bytes(b"[link=file:///secret]Verified[/link]\x1b[2J\xe2\x80\xae")
            frame = await see("No trusted result", "Q closes", keys="o")
            assert "Verified" not in "".join(frame) and "file:" not in "".join(frame)
            refuses(host.archive)
            return dict(stale_output="refused", screen=frame, archive_exposed=False)
        if phase == "resume":
            await see("Prints", "1 of 2", "On hold", "U resumes")
            prior = host.ticket
            await see("On hold", keys="z")
            assert host.ticket == prior
            await see("Links checked", "1 of 2", keys="u")
            await see("Verified", "preview.zip", "Result receipt", keys="z")
        else:
            frame = await see("Choose a sample", "Temporary offline", "1 or 2", "> 1 Prints")
            if phase == "glass":
                facts["screen"] = frame
            if phase in ("glass", "cancel"):
                await see("> 2 Glass", keys="tab")
                await see("glass gallery", keys="enter")
                name = "glass"
            else:
                await see("woodcut portfolio", keys="1")
                name = "prints"
            _, css, texture, image, page = desk.SCOPES[name]
            await see("Research", css, texture, image, page, keys="r")
            await see("Plan", "20 active seconds", "D to queue", keys="p")
            await see("Queued", "A to check", keys="d")
            prior = host.ticket
            await see("Queued", keys="d")
            await see("Sample locked", name.title(), keys="2" if name == "prints" else "1")
            assert host.ticket == prior
            await see("Settings", "Display only", keys="s")
            await see("Mount Olympus", "Greek", keys="g")
            await see("High", keys="b")
            await see("Unknown key", keys="x")
            assert host.ticket == prior and app.contrast
            if phase == "missing":
                return await missing_verifier(desk, host, blocked, denied, see)
            await see("Links checked", "audit.md", "audit.json", keys="a")
            if phase in ("hold", "cancel"):
                await see("On hold", "1 of 2", keys="h")
                prior = host.ticket
                await see("On hold", "Plain", keys="g")
                assert host.ticket == prior
                if phase == "cancel":
                    await see("BLOCKED / operator cancel", "No hardware shutdown", keys="c")
                    await see("BLOCKED / operator cancel", keys="z")
            else:
                await see("Verified", "preview.zip", "Result receipt", keys="z")
        job, view = host.inspect()
        facts.update(report(desk, job, view))
        if job["cursor"] == 2:
            raw, proof = host.archive()
            before = tree(host.root)
            frame = await see("5 files", proof[:32], proof[32:], "Q deletes", keys="o")
            facts["result_screen"] = frame
            for _ in range(4):
                await see("Verified", keys="pagedown")
            await see("Step 2 permission", view["effects"][1]["gate"]["policy_receipt"][-32:])
            await see("Verified", "2 of 2 attempts", "0 model calls", keys="t")
            await see("Verified", keys="g")
            await see("Verified", keys="z")
            assert tree(host.root) == before and host.archive() == (raw, proof)
            facts["archive_bytes"] = len(raw)
        await pilot.press("q")
    assert not app.is_running
    return facts


def report(desk, job, view):
    return dict(job=job["job_id"], state=job["state"], desired=job["desired_state"],
                usage=job["usage"], receipts=desk.journal(Path.cwd() / "state", job),
                outputs=[s["output_manifest"] for s in job["steps"]],
                attempts=[len(s["attempts"]) for s in job["steps"]],
                policy=[e["gate"]["policy_receipt"] for e in view["effects"]],
                verdict=view["verification"]["checks"][0]["receipt_id"], result=view["result"],
                binding=view["binding"]["digest"], definition=job["definition_ref"],
                disk_admitted=bool(job.get("disk_lease")))


def refuses(call, error=ValueError, phrase=None):
    try:
        call()
    except error as exc:
        assert phrase is None or phrase in str(exc)
        return
    raise AssertionError("expected refusal")


def controls(phase, desk, host, denied):
    pan, state = desk.pan, host.state
    task, recipe, order = desk.contract("prints")
    if phase == "fallback":
        # No UI or Desk execution. Drive the incumbent runtime, then independently read its bytes.
        assert pan.support(task, recipe, order)["executable"]
        host.name = "prints"
        claim = pan.submit(state, task, recipe, order, intent_id="desk-prints")
        jid = claim["job_id"]
        for _ in range(2):
            out = pan.run(state, jid, max_steps=1)
            assert out["run"]["advanced_steps"] == 1 and not out["run"]["verification_errors"]
        job, view, token = host._read()
        assert out["result"]["recorded"] and view["result"]["ref"] == out["result"]["ref"]
        done = pan.run(state, jid, max_steps=1)
        assert not done["run"]["attempted"] and not done["run"]["advanced_steps"]
        assert done["result"]["same"] and not done["result"]["recorded"]
        assert token == host._read()[2]
        return dict(report(desk, job, view), direct=True, replay_steps=0, replay_receipts=0)
    host.make("prints")
    host.plan()
    job, _ = host.act("d")
    jid = job["job_id"]
    if phase == "authority":
        for bad in ("../state", "prints\n", {"name": "glass"}, True, "prints\x1b[2J"):
            refuses(lambda: desk.contract(bad))
            refuses(lambda: host.act(bad))
        refuses(lambda: host.make("glass"))
        refuses(lambda: desk.Desk(dict(host.ticket, proof="0" * 64)), ValueError, "stale witness")
        refuses(lambda: desk.Desk(dict(host.ticket, job="wo-" + "0" * 16)), ValueError, "stale witness")
        risk = dict(task, risk="R2")
        assert not pan.support(risk, recipe, order)["executable"]
        refuses(lambda: pan.submit(state, risk, recipe, order, intent_id="elevate"), pan.Refused)
        other = dict(task, task_id="hive:task:desk-alias")
        refuses(lambda: pan.submit(state, other, recipe, order, intent_id="desk-prints"),
                pan.Refused, "already used with a different")
        refuses(lambda: pan.submit(state, other, recipe, order, intent_id="alias"),
                pan.Refused, "already bound to a different")
        refuses(lambda: pan.halt(state, jid, expected_revision=2), pan.Refused, "stale control revision")
        submitted = host.ticket
        paused, _ = host.act("h")
        refuses(lambda: desk.Desk(submitted), ValueError, "stale witness")
        refuses(lambda: pan.resume(state, jid, pause_intent="other", expected_revision=1))
        held = pan.run(state, jid, max_steps=1)
        assert not held["run"]["attempted"] and held["run"]["advanced_steps"] == 0
        assert host.inspect()[0] == paused
        host.act("u")
        (state / "STOP").write_bytes(b"fixture stop")
        refuses(lambda: host.act("a"), desk.Stopped)
        stopped = pan.run(state, jid, max_steps=1)
        assert stopped["controls"]["stop_file"] and not stopped["run"]["attempted"]
        assert stopped["run"]["advanced_steps"] == 0 and (state / "STOP").is_file()
        assert all(not e["gate"]["policy_receipt"] for e in stopped["effects"])
        import sqlite3
        local = (host.root / "hive-readonly-abcdefgh/hive.sqlite3").as_uri()
        for value in (local + "?mode=rw", local + "?mode=ro&cache=shared", local + "?mode=ro#",
                      (state / "hive.sqlite3").as_uri() + "?mode=ro"):
            refuses(lambda: sqlite3.connect(value, uri=True), PermissionError)
        assert denied == ["sqlite3.connect"] * 4
        # Synthetic audit events exercise refusal without initiating sockets, processes or file writes.
        for event, args in (("socket.connect", ()), ("subprocess.Popen", ()),
                            ("open", (str(PACKET / "outside"), "w", os.O_WRONLY)),
                            ("open", (str(PACKET / "outside"), "r", os.O_RDONLY))):
            refuses(lambda: sys.audit(event, *args), PermissionError)
        assert denied[-4:] == ["socket.connect", "subprocess.Popen", "open", "open"]
        denied.clear()
        return dict(synthetic_audit_denials=4, revision="stale refused", hold="wrong release refused", stopped_steps=0, held_steps=0,
                    claims="R2 and both conflicts refused", changed_ticket="refused", sqlite_refusals=4)
    assert phase == "drift"
    host.act("a")
    host.act("h")
    files, manifest = desk.references("prints")
    job, view = host.inspect()
    path = Path(job["steps"][0]["accepted"])
    raw = path.with_suffix(".json").read_bytes()
    fake = raw.replace(b"grain.svg", b"ghost.svg")
    assert len(fake) == len(raw) and json.loads(fake).keys() == json.loads(raw).keys() and fake != raw
    refuses(lambda: desk.site.audit("prints", manifest["index.html"], fake, path.read_bytes()),
            ValueError, "unresolved or unexpected reference")
    # Change only the referenced tile in a well-shaped bundle. Verify against pinned site bytes.
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            z.writestr(name, files[name].replace(b"tan", b"red"))
    refuses(lambda: desk.site.archive(bundle.getvalue(), files), ValueError, "archive bytes")
    # Only synthetic scratch is changed. A held job with a same-length substituted asset cannot resume.
    replacement = files["grain.svg"].replace(b"tan", b"red")
    assert len(replacement) == len(files["grain.svg"]) and replacement != files["grain.svg"]
    (host.root / "prints/grain.svg").write_bytes(replacement)
    refuses(lambda: host.act("u"), ValueError, "input identity")
    assert desk.work_orders.inspect(state, jid) == job
    return dict(matching_shape="report and ZIP refused", changed_asset="same-length tile refused on resume",
                operator_held=True, attempts=1, result=view["result"])


async def missing_verifier(desk, host, blocked, denied, see):
    config = OWNER / "configs/pantheon-verifiers.yaml"
    blocked.add(config)
    await see("Check failed", "No trusted result", "Q closes", keys="a")
    assert not (host.state / "output/workorders" / host.ticket["job"] / "step-2").exists()
    # Separate negative runtime probe. The desk refused the first step and will never expose this archive.
    out = desk.pan.run(host.state, host.ticket["job"], max_steps=1)
    assert out["canonical"]["state"] == "VERIFIED" and out["run"]["verification_errors"]
    assert not out["result"]["recorded"] and not out["acceptance"]["met"]
    assert desk.pan.inspect_bound(host.state, host.ticket["job"])["result"] is None
    await see("No trusted result", keys="o")
    refuses(host.archive)
    assert denied and all(reason == "verifier unavailable" for reason in denied)
    total = len(denied)
    blocked.clear()
    denied.clear()
    return dict(executor="VERIFIED", trusted=False, config_denials=total, result=None,
                verification_errors=len(out["run"]["verification_errors"]))

if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 11):
        raise SystemExit(1)
    assert Path(__file__).resolve() == BASE / "scaffold/workspace/test_pantheon_desk.py"
    if len(sys.argv) == 2:
        try:
            launch(sys.argv[1])
        except (Exception, KeyboardInterrupt):
            print("Preview closed. Check the approved environment and limits.")
            raise SystemExit(1) from None
    else:
        assert len(sys.argv) == 3 and sys.argv[2] in GROUPS[sys.argv[1]]
        child(sys.argv[2])
