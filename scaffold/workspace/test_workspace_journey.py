"""W15 acceptance. Fixed Pilot keyboard paths, disposable fixtures, no foreground launch."""
import asyncio
import copy
import hashlib
import io
import json
import math
import os
import re
import runpy
import stat
import subprocess
import sys
import tempfile
import time
import types
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
SCRIPT = ROOT / "scaffold/workspace/test_workspace_journey.py"
CURRENT_LF = {
    "pantheon_desk.py": "8d4a0a9c1b5219cdac42dac66cdc1c64bf70927261337c42fd5a6e0184c5467e",
    "test_pantheon_desk.py": "4f5dca8c2327f529fe925bff5fbc070f536e3dcb10dc7f657e73418c718cbad5",
}
# Historical 80x24 recording only. These are never accepted as current sources.
GLASS_CRLF = {
    "pantheon_desk.py": "148e36a821de8eb4403ef20092da1cc1878fb0626eb8bfd621fe6757fa291d5d",
    "test_pantheon_desk.py": "5523328e02b56538ff50505e87eb8bb3c30af2eef3309a9336b4e6b1fb407995",
}
# Each tuple starts empty. Only the trusted launcher carries a ticket between interpreters.
GROUPS = {"test": (("focus",), ("prints", "resume", "results")),
          "contract": (("fallback",),),
          "security": (("hold", "cancel"), ("prepare", "substitute"), ("prepare", "lost"))}
REOPEN = ("resume", "results", "cancel", "substitute", "lost")
WIDE, SMALL = (80, 24), (62, 20)
LABELS = ("1 Prints", "2 Glass", "P Plan", "R Research", "D Do", "A Check", "Z Pack", "H Hold",
          "U Resume", "C Cancel", "M Make", "O Outputs", "T Status", "S Settings", "Q Quit")
START = time.monotonic()


def sources():
    """Validate the accepted launcher itself before using any of its helpers."""
    raw = {}
    for name, desired in CURRENT_LF.items():
        path = SCRIPT.with_name(name)
        info = path.lstat()
        assert path.resolve(strict=True) == path and stat.S_ISREG(info.st_mode)
        assert info.st_nlink == 1 and not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        assert info.st_size < 50000
        data = path.read_bytes()
        lf = data.replace(b"\r\n", b"\n")
        windows = lf.replace(b"\n", b"\r\n")
        assert data in (lf, windows) and b"\r" not in lf and hashlib.sha256(lf).hexdigest() == desired
        raw[name] = hashlib.sha256(data).hexdigest()
    return raw


def preflight():
    raw = sources()
    pins = w15.preflight()
    assert pins[w15.SOURCE] == raw["pantheon_desk.py"]
    assert w15.UI.resolve(strict=True) == w15.UI and not (w15.UI / "STOP").exists()
    return raw, pins, w15.sha(w15.blob(SCRIPT))


def launch(group):
    baseline = preflight()
    print(json.dumps(dict(current_lf=CURRENT_LF, current_raw=baseline[0])), flush=True)
    clipped = set()
    for stages in GROUPS[group]:
        assert preflight() == baseline
        with tempfile.TemporaryDirectory(prefix="desk-", dir=w15.PACKET) as tmp:
            path = Path(tmp)
            assert path.resolve(strict=True) == path and not any(path.iterdir())
            env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE",
                   "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "OS")}
            env.update(dict.fromkeys(w15.HOME, tmp))
            env.update(PATH=os.pathsep.join([str(w15.PYTHON.parent), os.path.join(env["SYSTEMROOT"], "System32")]),
                       DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true",
                       HIVE_RESOURCE_FIXTURE="1", PYTHONDONTWRITEBYTECODE="1")
            checkpoint = dict(tree=w15.tree(path), ticket=None)
            expected = {}
            for phase in stages:
                assert preflight() == baseline and w15.tree(path) == checkpoint["tree"]
                # run() kills and waits for its single child on timeout and on interruption.
                proc = subprocess.run([str(w15.PYTHON), "-IB", "-S", str(SCRIPT), group, phase],
                                      cwd=path, env=env, input=json.dumps(checkpoint).encode(),
                                      capture_output=True, timeout=70)
                if proc.returncode or proc.stderr:
                    print("FAIL", phase, re.findall(r'([\w_]+\.py)", line (\d+)', proc.stderr.decode("ascii", "replace"))[-12:])
                    print(proc.stderr.decode("ascii", "replace").splitlines()[-1].split(":")[0][:80])
                    raise SystemExit(1)
                assert len(proc.stdout) < 20000
                record = json.loads(proc.stdout)
                assert record["phase"] == phase and record["tree"] == w15.tree(path)
                assert checkpoint["ticket"] == record["reopened"]
                facts = record["facts"]
                assert all(facts[k] == value for k, value in expected.items())
                expected = {k: facts[k] for k in ("job", "binding", "archive", "result") if k in facts}
                checkpoint = dict(tree=record["tree"], ticket=record["ticket"])
                print(json.dumps(record, sort_keys=True), flush=True)
                clipped.update(record["facts"].get("clipped", {}))
        assert not path.exists() and preflight() == baseline
        if group == "contract":
            history(record["facts"]["glass"], len(baseline[1]))
    print(json.dumps(dict(group=group, wall_s=round(time.monotonic()-START, 3), pins=len(baseline[1]),
                          unchanged=True, cleanup=True, activation="NOT_RUN")))
    if clipped:
        print("FAIL incomplete rendered labels:", ", ".join(sorted(clipped)), flush=True)
    assert not clipped, "Incomplete rendered button labels"


def child(phase):
    root = Path.cwd()
    assert Path(sys.executable) == w15.PYTHON and root == root.resolve() and root.parent == w15.PACKET
    assert re.fullmatch("desk-[a-z0-9_]{8}", root.name) and os.environ["HIVE_RESOURCE_FIXTURE"] == "1"
    assert all(Path(os.environ[key]) == root for key in w15.HOME)
    checkpoint = json.loads(sys.stdin.buffer.read(4096))
    assert w15.tree(root) == checkpoint["tree"]
    ticket = checkpoint["ticket"]
    if phase in REOPEN:
        assert ticket and ticket["name"] == "prints"
    else:
        assert ticket is None and not any(root.iterdir())
    _, pins, _ = preflight()
    sys.pycache_prefix = str(root / "pycache")
    loop = asyncio.new_event_loop()  # Windows stdlib self-pipe, before third-party imports
    denied = w15.isolate(root, pins, set())
    try:
        sys.modules["attr"] = None  # same optional adapter exclusion as W15
        sys.path[:] = [str(Path(sys.base_prefix) / d) for d in ("DLLs", "Lib")] + [str(w15.SITE), str(ROOT)]
        from scaffold.runner import stage_receipt, test_site_recipe
        stage_receipt._gateway_module()
        from scaffold.workspace import pantheon_desk as desk
        import textual
        assert Path(textual.__file__).resolve() == w15.SITE / "textual/__init__.py" and textual.__version__ == "6.2.1"
        assert Path(desk.__file__).resolve() == w15.SOURCE
        if phase in REOPEN:
            # Desk rechecks the job, projection and both journals against the closed ticket.
            host = desk.Desk(copy.deepcopy(ticket))
            assert host.ticket == ticket and w15.tree(root) == checkpoint["tree"]
        else:
            (root / "policy.yaml").write_bytes(desk.POLICY)
            for name in desk.GOALS:
                (root / name).mkdir()
                for label, raw in test_site_recipe.site(name).items():
                    (root / name / label).write_bytes(raw)
            host = desk.Desk()
            assert not host.ticket and not host.name and not host.planned and not host.state.exists()
        start = time.monotonic()
        if phase == "fallback":
            facts = w15.controls(phase, desk, host, denied)
            facts["glass"] = {n: [len(b), w15.sha(b)] for n, b in test_site_recipe.site("glass").items()}
        else:
            run = journey(phase, desk, host, test_site_recipe.site("prints"))
            facts = loop.run_until_complete(asyncio.wait_for(run, timeout=55))
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
    finally:
        loop.close()
    assert not denied and not (w15.LEDGER / "STOP").exists()
    print(json.dumps(dict(phase=phase, run_s=round(time.monotonic()-start, 3), facts=facts,
                          denied=denied, fixture=True, textual=textual.__version__, tree=w15.tree(root),
                          ticket=host.ticket, reopened=ticket)))


def inspect_bundle(raw, files):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert len(files) == 5 and z.namelist() == sorted(files)
        assert z.testzip() is None and all(z.read(n) == expected for n, expected in files.items())
    return sum(map(len, files.values()))


def substituted(raw, files):
    altered = dict(files)
    altered["grain.svg"] = altered["grain.svg"].replace(b'tan', b'red')
    assert altered != files
    target = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as z, zipfile.ZipFile(target, "w") as out:
        for entry in z.infolist():
            out.writestr(entry, altered[entry.filename])
    wrong = target.getvalue()
    assert len(wrong) == len(raw) and inspect_bundle(wrong, altered) == sum(map(len, files.values()))
    w15.refuses(lambda: inspect_bundle(wrong, files), AssertionError)
    return wrong


def snapshot(desk, host, binding):
    with closing(desk.open_readonly(host.state)) as store:
        events = list(store.iter_events(host.ticket["job"]))
        # Compare logical rows of this one synthetic Store. Keep record bodies out of logs.
        assert binding["intent_id"] == "desk-prints"
        key = desk.pan.SUBMIT + binding["intent_id"]
        submission = store.get(key)
        at = submission.pop("at")
        assert submission == dict(state="DONE", job_id=host.ticket["job"], digest=binding["digest"])
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", at)
        queries = (("SELECT * FROM jobs ORDER BY id", ()),
                   ("SELECT * FROM events ORDER BY seq", ()),
                   ("SELECT * FROM kv WHERE key <> ? ORDER BY key", (key,)),
                   ("SELECT * FROM sqlite_sequence ORDER BY name", ()))
        logical = [desk.digest([tuple(row) for row in store.db.execute(sql, args)]) for sql, args in queries]
    types_seen = [e["event_type"] for e in events]
    assert types_seen.count("workorder.attempt_observed") == 2 and types_seen.count("pantheon.result_recorded") == 1
    files = {}
    for path in host.root.rglob("*"):
        if path.is_file():
            info = w15.regular(path)
            files[path.relative_to(host.root).as_posix()] = (w15.sha(path.read_bytes()), info.st_ino, info.st_mtime_ns)
    return files, events, logical, datetime.fromisoformat(at)


def accounting(host, job, view):
    usage, costs = job["usage"], view["costs"]
    attempts = [a for step in job["steps"] for a in step["attempts"]]
    count = job["cursor"]
    assert len(attempts) == count == costs["attempts"] and len(set(a["invocation_id"] for a in attempts)) == count
    rows = [json.loads(line) for line in (host.state / "workorder-usage.jsonl").read_bytes().splitlines()] if count else []
    for index, (row, attempt) in enumerate(zip(rows, attempts, strict=True)):
        assert row["step"] == index and row["attempt"] == 1 and row["model"] == "local-tool" and row["accepted"] is True
        assert row["task_id"] == job["job_id"] and row["active_s"] >= 0
        assert all(row[k] == attempt[k] for k in ("operation_id", "observation_ref", "invocation_id"))
        assert all(row[k] == 0 for k in ("fresh_input_tokens", "cached_read_tokens", "cache_write_tokens",
                                         "output_tokens", "model_calls", "cost_usd"))
    assert 0 <= usage["active_s"] <= 20 and math.isclose(usage["active_s"], sum(r["active_s"] for r in rows), abs_tol=1e-6)
    assert costs["wall_s"] == round(usage["active_s"], 3)
    assert usage["model_calls"] == costs["executor_reported_model_calls"] == costs["model_calls"] == costs["spend"] == 0
    assert all(usage[k] == 0 and costs[k] is None for k in ("input_tokens", "cached_tokens", "output_tokens"))
    return dict(store=usage, rows=len(rows), local_tool_usd=sum(r["cost_usd"] for r in rows))


def colors(strips, marker):
    """Sample actual compositor glyph colors, before any terminal palette conversion."""
    line, = [strip for strip in strips if marker in strip.text]
    index = line.text.index(marker)
    for segment in line:
        if index >= len(segment.text):
            index -= len(segment.text)
            continue
        style = segment.style
        assert not style.reverse and not style.dim
        fg, bg = (color.get_truecolor() for color in (style.color, style.bgcolor))

        def luminance(rgb):
            def linear(x):
                return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
            return 0.05 + sum(w * linear(c / 255) for w, c in zip((0.2126, 0.7152, 0.0722), rgb, strict=True))
        low, high = sorted((luminance(fg), luminance(bg)))
        assert high / low >= 4.5
        return dict(fg=fg.hex, bg=bg.hex, ratio=round(high / low, 2))
    raise AssertionError("missing sample")


async def journey(phase, desk, host, files):
    app = desk.Preview(host)
    full = phase in ("prints", "resume", "results")
    size = WIDE if phase in ("focus", "results") else SMALL
    facts = {"keys": [], "samples": {}, "clipped": {}}
    index = 0
    async with app.run_test(size=size) as pilot:
        async def see(*words, keys=()):
            if keys:
                facts["keys"].extend(keys)
                await pilot.press(*keys)
            await pilot.pause()
            strips = list(app.screen._compositor.render_strips())
            lines = [strip.text.rstrip() for strip in strips]
            assert app.is_headless and app.size == size and len(lines) == size[1]
            assert all(len(s) <= size[0] and re.fullmatch(r"[ -~\u2580-\u259f]*", s) for s in lines)
            text = "\n".join(lines)
            assert all(word in text for word in words) and "Traceback" not in text and str(ROOT) not in text
            assert app.focused.id == "key" + LABELS[index][0].lower()
            assert "Tab to move   Enter to choose   PgUp/PgDn to scroll" in lines[-1]
            buttons = " ".join(" ".join(lines[-5:-2]).split())
            assert buttons.count("> ") == 1 and "> " + LABELS[index][0] in buttons
            expected = " ".join(("> " if i == index else "") + label for i, label in enumerate(LABELS))
            if buttons != expected:
                facts["clipped"][f"{size} {LABELS[index]}"] = buttons
            return text

        async def choose(label, *words):
            nonlocal index
            target = next(i for i, s in enumerate(LABELS) if s.startswith(label + " "))
            distance = (target - index) % 15
            index = target
            await see(keys=("tab",) * distance if distance <= 7 else ("shift+tab",) * (15-distance))
            if label == "Q":
                facts["keys"].append("enter")
                await pilot.press("enter")
                return
            return await see(*words, keys=("enter",))

        async def resize(dimensions, *words):
            nonlocal size
            size = dimensions
            await pilot.resize_terminal(*size)
            facts["keys"].append(f"{size[0]}x{size[1]}")
            return await see(*words)

        async def walk():
            nonlocal index
            for key, delta in (("tab", 1), ("shift+tab", -1)):
                for _ in LABELS:
                    index = (index + delta) % 15
                    await see("Choose a sample", keys=(key,))
                assert index == 0
            assert not host.ticket and not host.state.exists()
            facts.setdefault("focus", []).append(dict(size=size, forward=15, reverse=15))

        async def settings(progress):
            before, tree = host.inspect(), w15.tree(host.root)
            original = copy.deepcopy(app.pack)
            assert original["pack"] == "plain" and not app.contrast
            samples = []
            await choose("S", "Settings", progress)
            for key, pack, mode in (("", "Plain", "Standard"), ("g", "Greek", "Standard"), ("b", "Greek", "High")):
                home = "Mount Olympus / Home" if pack == "Greek" else "Home"
                text = await see(home + "   /   Settings", progress, "G   Labels       " + pack,
                                 "B   Contrast     " + mode, "Display only. Permissions and results stay fixed.",
                                 "M returns to Make. T shows task status.", keys=(key,) if key else ())
                assert ("Mount Olympus" in text) == (pack == "Greek")
                assert app.pack["pack"] == pack.lower() and app.contrast == (mode == "High")
                assert all(app.pack[k] == original[k] for k in ("controls", "authority"))
                assert host.inspect() == before and w15.tree(host.root) == tree
                strips = list(app.screen._compositor.render_strips())
                samples.append([colors(strips, marker) for marker in ("> S", "Display only.", "Tab to move")])
            assert samples[0] == samples[1]
            for normal, strong in zip(samples[0], samples[2], strict=True):
                assert normal["fg"] != strong["fg"] and normal["bg"] != strong["bg"]
                assert strong["ratio"] > normal["ratio"]
            facts["samples"][str(size)] = dict(standard=samples[0], high=samples[2])

        async def scroll(first, progress, values):
            seen = first
            for _ in range(5):
                last = await see(progress, keys=("pagedown",))
                seen += "\n" + last
                if values[-1][-32:] in last:
                    break
            assert values[-1][-32:] in last and values[-1][-32:] not in first
            for digest in values:
                assert digest[:32] in seen and digest[-32:] in seen
            for _ in range(5):
                if await see(progress, keys=("pageup",)) == first:
                    return seen
            raise AssertionError("PageUp did not return to the first screen")

        async def results():
            job, view = host.inspect(status=True)
            usage = accounting(host, job, view)
            raw, proof = host.archive()
            unpacked = inspect_bundle(raw, files)
            outputs = {n: h for step in job["steps"] for n, h in step["output_manifest"].items()}
            assert w15.sha(raw) == outputs["preview.zip"] and view["result"]["sha256"] == proof
            receipts = [e["gate"]["policy_receipt"].split(":")[-1] for e in view["effects"]]
            verdict = view["verification"]["checks"][0]["receipt_id"].split(":")[-1]
            assert len(set(receipts)) == 2 and view["acceptance"]["met"]
            progress = "Prints   /   2 of 2   /   Verified"
            first = await choose("O", progress, "4 local links present", "1 stylesheet checked", "report fields accepted",
                                 f"preview.zip   /   5 files, {unpacked} bytes unpacked", "Result receipt", proof[:32], proof[32:])
            pages = await scroll(first, progress, [*outputs.values(), verdict, *receipts])
            assert all(label in pages for label in (*outputs, "Report verdict", "Step 1 permission", "Step 2 permission"))
            top = await choose("T", progress, job["job_id"], "revision 1  /  R1 practice", "2 of 2 attempts",
                               f"{view['costs']['wall_s']:.3f} of 20 active seconds", "0 model calls  /  $0 spend  /  no network",
                               "20 MiB disk estimate", "one attempt per stage", "Disk admission recorded.", "Fixture accounting only.")
            await scroll(top, progress, [view["task"]["sha256"], view["binding"]["digest"]])
            assert host.inspect() == (job, view)
            facts.update(job=job["job_id"], result=proof, archive=w15.sha(raw), zip_bytes=len(raw), unpacked=unpacked,
                         files=sorted(files), policy=receipts, verdict=verdict, binding=view["binding"]["digest"],
                         accounting=usage, ledgers=desk.journal(host.state, job))

        async def pack(queued, base, audit, first_gate):
            await choose("Z", "Verified", "preview.zip", "Result receipt")
            job, view = host.inspect()
            assert job["job_id"] == queued["job_id"] and job["steps"][:1] == audit["steps"]
            assert view["binding"] == base["binding"] and view["effects"][0]["gate"] == first_gate
            raw, proof = host.archive()
            facts.update(job=job["job_id"], archive=w15.sha(raw), result=proof, binding=view["binding"]["digest"])

        held = "Prints   /   1 of 2   /   On hold"
        if phase not in REOPEN:
            opened = ("Choose a sample", "Temporary offline demo", "1 or 2", "Local files only.", "4-minute timeout", "> 1 Prints")
            await see(*opened)
            if phase == "focus":
                await walk()
                await resize(SMALL, *opened)
                await walk()
                await choose("Q")
                return facts
            await choose("1", "woodcut portfolio", "Ready to plan", "R inspects files")
            if full:
                research = await choose("R", "Research", "index.html links to ink.css, hill.svg, studio.html",
                                        "ink.css loads grain.svg", "Four local references.", "One CSS level.")
                await scroll(research, "Ready to plan", [w15.sha(files[name]) for name in sorted(files)])
            await choose("P", "Plan", "Check local links", "Pack preview.zip", "One try each.", "20 active seconds",
                         "20 MiB estimate", "D to queue.")
            assert host.planned and not host.ticket and not host.state.exists()
            await choose("D", "0 of 2   /   Queued", "A to check links", "R1 practice", "Disk check pending")
            queued, base = host.inspect()
            accounting(host, queued, base)
            assert len(base["effects"]) == 2 and all(e["risk"] == "R1" and e["permission"] == "Make"
                                                   and not e["gate"]["policy_receipt"] for e in base["effects"])
            await choose("A", "1 of 2   /   Links checked", "audit.md", "audit.json", "Archive pending.")
            audit, partial = host.inspect()
            accounting(host, audit, partial)
            first_gate = partial["effects"][0]["gate"]
            assert first_gate["decision"] == "allow" and first_gate["ready"] and first_gate["policy_receipt"]
            assert not partial["effects"][1]["gate"]["policy_receipt"] and not partial["result"]
            if phase == "prepare":
                await pack(queued, base, audit, first_gate)
            else:
                assert phase in ("prints", "hold")
                await choose("H", held, "U resumes this hold.", "1 of 2 attempts")
                paused = host.inspect()
                assert paused[1]["controls"]["held_pause"] and paused[0]["desired_state"] == "PAUSED"
                assert paused[0]["job_id"] == queued["job_id"] and paused[0]["steps"] == audit["steps"]
                assert paused[1]["binding"] == base["binding"] and paused[1]["effects"][0]["gate"] == first_gate
                facts.update(job=queued["job_id"], binding=base["binding"]["digest"], held=True)
        elif phase in ("resume", "cancel"):
            await see(held, "U resumes this hold.", "1 of 2 attempts")
            paused = host.inspect()
            audit, base = paused
            assert base["controls"]["held_pause"] and audit["desired_state"] == "PAUSED"
            await settings(held)
            before = w15.tree(host.root)
            await choose("Z", held, "Archive pending.")
            assert host.inspect() == paused and w15.tree(host.root) == before
            w15.refuses(host.archive)
            facts["held_pack"] = "refused"
            if full:
                await resize(WIDE, held, "Mount Olympus", "Archive pending.")
                assert host.inspect() == paused
                await choose("U", "Links checked", "Z to pack", "1 of 2 attempts")
                resumed, ready = host.inspect()
                assert not ready["controls"]["held_pause"] and resumed["steps"] == audit["steps"]
                assert resumed["desired_state"] == "RUNNING"
                assert resumed["job_id"] == audit["job_id"]
                await pack(resumed, base, audit, base["effects"][0]["gate"])
            else:
                await choose("C", "BLOCKED / operator cancel", "No hardware shutdown.")
                cancelled = host.inspect()
                assert cancelled[0]["desired_state"] == "CANCELLED" and cancelled[0]["steps"] == audit["steps"]
                assert cancelled[1]["result"] is None and cancelled[1]["binding"] == base["binding"]
                for key in ("g", "b"):
                    await see("BLOCKED / operator cancel", keys=(key,))
                await choose("Z", "Packaging cancelled.", "BLOCKED / operator cancel")
                assert host.inspect() == cancelled
                w15.refuses(host.archive)
                facts.update(job=cancelled[0]["job_id"], binding=cancelled[1]["binding"]["digest"],
                             cancelled=True, held_pack="refused", accounting=accounting(host, *cancelled))
        else:
            await see("Prints   /   2 of 2   /   Verified", "2 of 2 attempts")
            job, view = host.inspect()
            raw, proof = host.archive()
            facts.update(job=job["job_id"], archive=w15.sha(raw), result=proof, binding=view["binding"]["digest"])
            if full:
                # Presentation preferences reset on restart. Restore them only through visible shortcuts.
                await choose("S", "Plain", "Standard", "Verified")
                await see("Greek", "Standard", "Verified", keys=("g",))
                await see("Greek", "High", "Verified", keys=("b",))
                await results()
                await see("Plain", "High", "Verified", keys=("g",))
                await see("Standard", "Verified", keys=("b",))
                await settings("Prints   /   2 of 2   /   Verified")
                await resize(SMALL, "Settings", "High", "Mount Olympus", "Verified")
                await see("Plain", "Verified", keys=("g",))
                await see("Standard", "Verified", keys=("b",))
                await results()
            if full or phase == "substitute":
                previous, events, logical, at = snapshot(desk, host, view["binding"])
                facts["replay_changes"] = {}
                repeat = ("Z",) if full else ("D", "A", "Z")
                for key in repeat:
                    start = datetime.now(timezone.utc).replace(microsecond=0)
                    await choose(key, "Verified")
                    assert host.inspect() == (job, view) and host.archive() == (raw, proof)
                    current, after, rows, refreshed = snapshot(desk, host, view["binding"])
                    assert rows == logical
                    if key == "D":
                        assert at < refreshed and start <= refreshed <= datetime.now(timezone.utc)
                        facts["duplicate_do"] = dict(changed="pantheon/submit/desk-prints.at",
                                                     delta_s=(refreshed-at).total_seconds(), other_rows_unchanged=True)
                    else:
                        assert refreshed == at
                    at = refreshed
                    assert after == events and previous.keys() == current.keys()
                    changes = {n: ("bytes" if previous[n][0] != current[n][0] else "metadata")
                               for n in previous if previous[n] != current[n]}
                    assert set(changes) <= {"state/hive.sqlite3"}
                    facts["replay_changes"][key] = changes
                    previous = current
                facts["replayed"] = repeat
            if not full:
                await choose("O", proof[:32], proof[32:])
                if phase == "substitute":
                    wrong = substituted(raw, files)
                    path = Path(job["steps"][1]["accepted"])
                    assert path.resolve(strict=True).is_relative_to(host.state) and w15.blob(path) == raw
                    path.write_bytes(wrong)
                    facts.update(size=len(raw), original=w15.sha(raw), wrong=w15.sha(wrong))
                else:
                    assert phase == "lost"
                    (host.state / "workorder-usage.jsonl").unlink()
                for key in ("O", "Z", "T"):
                    denied = await choose(key, "Check failed", "No trusted result", "No preview approved.")
                    assert all(word not in denied for word in ("Verified", "preview.zip", "Result receipt", proof[:32]))
                w15.refuses(host.archive)
                facts.update(trusted=False)
        await choose("Q")
    assert not app.is_running
    return facts



LOG_HASH = "0cdaa873cdc71c659e7e3cea6bf56fa9c769bd5589c4a4e26cb979b0bb6be45d"


def reconcile(record, chunks, glass, pins):
    """Only normalized observations, never interpret a recorded command or timing as a measurement."""
    assert record["revision"] == "6435baf02ba16f04e66c5c9aff130935e473fe7d"
    assert record["source_sha256"] == GLASS_CRLF and record["transcript_sha256"] == LOG_HASH
    assert record["command"] == ["python", "-IB", "scaffold/workspace/test_pantheon_desk.py", "desk"]
    assert record["console"] == [80, 24] and record["exit"] == 0 and record["activation"] == "NOT_RUN"
    order = "launch Tab Enter r p d a h z s g b u z o read PageDown PageDown PageDown t z q".split()
    assert record["key_sequence"] == [chunk["key"] for chunk in chunks] == order
    lines = [chunk["text"] for chunk in chunks]
    job = record["job"]
    assert re.fullmatch(r"wo-[a-f0-9]{16}", job)
    assert set(re.findall(r"wo-[a-f0-9]{16}", " ".join(lines))) == {job}
    expected = {0: "> 1 Prints", 1: "> 2 Glass", 2: "Check links and package a glass gallery",
                3: "Four local references", 4: "One try each", 5: job, 6: "Archive pending",
                7: "U resumes this hold", 8: "On hold", 9: "Display only", 10: "Mount Olympus",
                11: "Contrast High", 15: "2 of 2 / Verified", 16: "Step 1 permission",
                17: "Step 2 permission", 19: job, 20: "2 of 2 / Verified"}
    assert record["observations"] == {str(k): v for k, v in expected.items()}
    assert all(value in lines[i] for i, value in expected.items())
    assert "Glass / 0 of 2 / Queued" in lines[5] and "Glass / 1 of 2 / Links checked" in lines[6]
    assert record["hold_refused_pack"] is True and "Archive pending." in lines[8]
    assert all("Glass / 1 of 2 / On hold" in lines[i] for i in (7, 8, 9, 10, 11))
    assert "Labels Plain" in lines[9] and "Labels Greek" in lines[10] and "Contrast Standard" in lines[10]
    assert "Glass / 1 of 2 / Links checked" in lines[13] and "Z to pack" in lines[13]
    assert not any("Result receipt" in line or "2 of 2 / Verified" in line for line in lines[:15])
    assert record["report"] == "4 local links and 1 stylesheet"
    proof = record["observed_before_and_after_repack"]
    assert proof["matching_w11_files"] == sorted(glass) and proof["zip_bytes"] == 966
    assert sum(pair[0] for pair in glass.values()) == proof["unpacked_bytes"] == 543
    assert proof["usage_rows"] == 2 and proof["result_rows"] == 1
    for key in ("archive_sha256", "result_sha256"):
        assert re.fullmatch("[0-9a-f]{64}", proof[key])
    for label in ("bowl.svg", "grid.svg"):
        size, digest = glass[label]
        assert f"{label} {size} bytes {digest[:32]} {digest[32:]}" in lines[3]
    for i, attempts, seconds in ((5, 0, "0.000"), (7, 1, "0.172"), (13, 1, "0.172"), (19, 2, "0.516")):
        assert f"{job} / revision 1 / R1 practice {attempts} of 2 attempts / {seconds} of 20 active seconds" in lines[i]
        assert "0 model calls / $0 spend / no network" in lines[i]
    for i in (15, 20):
        assert "4 local links present / 1 stylesheet checked" in lines[i]
        assert "preview.zip / 5 files, 543 bytes unpacked" in lines[i]
        assert "Glass / 2 of 2 / Verified" in lines[i]
        digest = proof["result_sha256"]
        assert f"Result receipt / SHA-256 {digest[:32]} {digest[32:]}" in lines[i]
    digest = proof["archive_sha256"]
    assert f"preview.zip {digest[:32]} {digest[32:]}" in lines[16].replace("\u2581", "")
    assert re.search(r"Report verdict (?:[0-9a-f]{32} ){1}[0-9a-f]{32}", lines[17])
    receipts = re.findall(r"Step ([12]) permission ([0-9a-f]{32} [0-9a-f]{32})", lines[17])
    assert [r[0] for r in receipts] == ["1", "2"] and receipts[0][1] != receipts[1][1]
    assert json.loads(lines[-1]) == record["profile"] == dict(group="desk", pins=pins, unchanged=True,
                                                             cleanup=True, activation="NOT_RUN", wall_s=79.844)


def history(glass, pins):
    record = json.loads(w15.blob(w15.UI / "s9-foreground.json",
                                "34edec65712ff4357446f580d3025819ebf1d917e438bb6c8bc052f65b3a02ca"))
    chunks = json.loads(w15.blob(w15.UI / "s9-foreground.log", LOG_HASH))
    reconcile(record, chunks, glass, pins)
    # Mutate copies after pin checks so the semantic checks themselves must refuse.
    for change in ("source", "stage_order", "wrong_job", "counter", "drift", "cleanup"):
        altered, log = copy.deepcopy((record, chunks))
        if change == "source":
            altered["source_sha256"] = sources()
        elif change == "stage_order":
            log[3], log[4] = log[4], log[3]
            altered["key_sequence"] = [c["key"] for c in log]
        elif change == "wrong_job":
            log[19]["text"] = log[19]["text"].replace(record["job"], "wo-" + "a"*16)
        elif change == "counter":
            altered["observed_before_and_after_repack"]["usage_rows"] += 1
        elif change == "drift":
            log[20]["text"] = log[20]["text"].replace("Result receipt", "Pending result")
        else:
            log[-1]["text"] = json.dumps(dict(record["profile"], cleanup=False))
        w15.refuses(lambda: reconcile(altered, log, glass, pins), AssertionError)
        print("Glass mutation refused", change)
    print("Glass prior history reconciled", record["revision"], record["job"], LOG_HASH)


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 11):
        raise SystemExit(1)
    assert Path(__file__).resolve() == SCRIPT and sys.argv[1] in GROUPS
    assert not (ROOT / "ledger/overseer/STOP").exists()
    assert (len(sys.argv) == 2 and not sys.flags.no_site and Path.cwd() == ROOT.resolve() == ROOT or
            len(sys.argv) == 3 and sys.flags.no_site and any(sys.argv[2] in stages for stages in GROUPS[sys.argv[1]]))
    sources()
    w15 = types.SimpleNamespace(**runpy.run_path(str(SCRIPT.with_name("test_pantheon_desk.py"))))
    if len(sys.argv) == 2:
        launch(sys.argv[1])
    else:
        child(sys.argv[2])
