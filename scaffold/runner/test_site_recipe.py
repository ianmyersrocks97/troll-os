"""Isolated Windows checks. Parent retains checkpoint witnesses outside the disposable Store."""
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
from pathlib import Path

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/W11/a1"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
_HIVE = Path(__file__).resolve().parents[2]
if str(_HIVE) not in sys.path:
    sys.path.insert(0, str(_HIVE))
from scaffold.hive_root import HIVE_ROOT  # noqa: E402
OWNER = HIVE_ROOT
CLOSURE = BASE / "scaffold/durable/executor_dependencies.json"
START = time.monotonic()
GROUPS = {"test": ("original", "transfer", "resume"), "contract": ("contract",), "security": ("security",)}
FILES = {
    CLOSURE: "80e92fcd3aae6adfce1bfa2877ea6433971639c79da1c72276bb3d96959861ce",
    BASE / "scaffold/runner/stage_receipt.py": "4299d4f944b40d5b6512640a96e98bd8b0d83eff2c0f8a5dfdd1736b8f291037",
    BASE / "scaffold/durable/executor_bridge.py": "d90fea8b729e951f89e3b4bf8c368b252141d3e8d641c09ec5676c82fdecf277",
    BASE / "scaffold/durable/receipt_effect.py": "bd6eb0425f2de148b1d4a194193fe6e898cfd603238df3469bcc4241d23676c8",
    BASE / "catalog/HIVE_catalog_620_flagged_v2.csv": "81db63e5a176721b4f42cdc749f71877553788736ea2792e579b3af90230caae",
    BASE / "evals/hive_sql/data/shop.sqlite": "ddfc5b95960cdd83ff0e11d534a63225a613704443792fb8ef2ebed6d265a392",
}
PRE = LEDGER / "packets/W05/a1/s9-dbos-preflight.json"
S9 = PACKET / "s9-recipe-baseline.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def regular(path):
    info = path.lstat()
    assert not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    assert stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 20 << 20
    assert path.resolve(strict=True) == path
    return info


def pinned(path, expected):
    regular(path)
    data = path.read_bytes()
    assert sha(data) == expected
    return data


def preflight():
    assert not (LEDGER / "STOP").exists() and PACKET.resolve(strict=True) == PACKET
    pre = json.loads(pinned(PRE, "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"))
    earlier = json.loads(pinned(S9, "7512cd8f5d02cf9d7b7748cbcdf4d8b6fc5fbe397d2a613e1d6ba92e2aa279dd"))
    assert Path(pre["python"]) == PYTHON
    assert pre["interpreter_sha256"] == "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082"
    pinned(PYTHON, pre["interpreter_sha256"])
    pinned(BASE / "requirements.lock", pre["lock_sha256"])
    for name, item in pre["records"].items():
        pinned(PYTHON.parents[1] / "Lib/site-packages" / name / "RECORD", item["record_hash"])
    for path, expected in FILES.items():
        pinned(path, expected)
    assert earlier["closure"] == FILES[CLOSURE] and len(earlier["source_pins"]) == 6
    adapter = BASE / "scaffold/runner/site_recipe.py"
    regular(adapter)
    data = adapter.read_bytes()
    lf = data.replace(b"\r\n", b"\n")
    assert data in (lf, lf.replace(b"\n", b"\r\n"))
    assert sha(lf) == "4db8fe7c2fb42cddd2b5186d932bb7a51b61f043c88f2b19cc453c49e799dae4"
    source = json.loads(CLOSURE.read_bytes())["files"] | earlier["source_pins"]
    return {OWNER / k: v for k, v in source.items()}


def verify(pins):
    for path, identity in pins.items():
        pinned(path, identity)


def tree(here):
    """No reparse points, file aliases or unbounded snapshots. Anchor closed DB and artifacts together."""
    seen = []
    size = 0

    def walk(path):
        nonlocal size
        info = path.lstat()
        assert not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT and len(seen) < 256
        if stat.S_ISDIR(info.st_mode):
            seen.append((str(path), info.st_ino))
            for item in sorted(path.iterdir()):
                walk(item)
        else:
            size += regular(path).st_size
            assert size <= 20 << 20
            seen.append((str(path), info.st_ino, info.st_mtime_ns, sha(path.read_bytes())))
    walk(here)
    return dict(entries=len(seen), bytes=size, sha256=sha(json.dumps(seen).encode()))


def isolate(here, pins):
    denied, busy = [], []
    dirs = {OWNER, OWNER / "src", OWNER / "src/hive", OWNER / "src/hive/adapters",
            OWNER / "scripts", OWNER / "configs"}
    reads = set(FILES) | {BASE / "scaffold/runner/site_recipe.py",
                          BASE / "scaffold/skills/site-preview-transfer/SKILL.md",
                          BASE / "scaffold/skills/site-preview-transfer/hive.capability.yaml"}
    libraries = (Path(sys.base_prefix) / "Lib", Path(sys.base_prefix) / "DLLs", PYTHON.parents[1] / "Lib")
    module_dirs = {BASE, BASE / "scaffold", BASE / "scaffold/runner", BASE / "scaffold/durable",
                   BASE / "scaffold/skills/site-preview-transfer"}
    write_flags = os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_RDWR | os.O_APPEND

    def deny(event):
        denied.append(event)
        raise PermissionError(event)

    def guard(event, args):
        if event.startswith(("socket.", "os.system", "os.spawn", "os.exec", "subprocess.",
                             "os.startfile", "os.fork", "os.posix_spawn", "sqlite3.load_extension")):
            deny(event)
        if event in ("os.rename", "os.link", "os.symlink"):
            if not all(Path(arg).resolve().is_relative_to(here) for arg in args[:2]):
                deny(event)
        if event == "sqlite3.connect" and Path(args[0]).resolve() != here / "state/hive.sqlite3":
            deny(event)
        if event in ("os.remove", "os.mkdir", "os.chmod", "os.rmdir", "os.truncate", "os.utime"):
            if not Path(args[0]).resolve().is_relative_to(here):
                deny(event)
        if event not in ("open", "os.listdir", "os.scandir", "os.walk") or type(args[0]) is int:
            return
        path = Path(args[0] or ".").resolve()
        if path.is_relative_to(here):
            return
        if event == "open" and args[2] & write_flags:
            deny(event)
        if path in pins:
            if not busy:
                busy.append(True)
                try:
                    pinned(path, pins[path])
                finally:
                    busy.pop()
            return
        if path in reads or (event != "open" and path in dirs | module_dirs):
            return
        if not any(path.is_relative_to(lib) for lib in libraries):
            deny(event)

    sys.addaudithook(guard)
    sys.pycache_prefix = str(here / "cache")
    return denied


def run(group):
    assert Path.cwd() == BASE.resolve() == BASE and sys.version_info[:2] == (3, 11)
    pins = preflight()
    verify(pins)
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="recipe-") as tmp:
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "SYSTEMROOT", "WINDIR", "COMSPEC", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE",
            "NUMBER_OF_PROCESSORS", "PATHEXT", "OS"}}
        env.update(dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                                  "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "HIVE_STATE_DIR"), tmp))
        env.update(PATH=str(PYTHON.parent) + ";" + os.path.join(os.environ["SystemRoot"], "System32"),
                   DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true",
                   HIVE_RESOURCE_FIXTURE="1", PYTHONDONTWRITEBYTECODE="1")
        here = Path(tmp)
        checkpoint = {"tree": tree(here)}
        for phase in GROUPS[group]:
            assert here.resolve(strict=True) == here and not (LEDGER / "STOP").exists()
            assert tree(here) == checkpoint["tree"]
            result = subprocess.run([str(PYTHON), "-IB", __file__, group, phase], env=env, cwd=tmp,
                                    timeout=70, input=json.dumps(checkpoint).encode(), capture_output=True)
            if result.returncode or result.stderr:
                print("FAIL", phase, re.findall(r'([\w_]+\.py)", line (\d+)', result.stderr.decode("ascii", "replace"))[-10:])
                raise SystemExit(1)
            assert len(result.stdout) < 16384
            report = json.loads(result.stdout)
            checkpoint = report["checkpoint"]
            assert tree(here) == checkpoint["tree"] and report["phase"] == phase
            print("PASS", phase, json.dumps(report, sort_keys=True))
    assert not here.exists() and pins == preflight()
    verify(pins)
    print(json.dumps(dict(group=group, source_pins=len(pins), pins="unchanged", cleanup=True,
                          activation="NOT_RUN", wall_s=round(time.monotonic()-START, 3))))


def site(edition):
    # These five-file inputs are independent of the reference rows in the checker.
    if edition == "prints":
        return {
            "index.html": b'<!doctype html><title>Woodcuts</title><link rel="stylesheet" href="ink.css">'
                          b'<main><h1>Woodcuts</h1><img src="hill.svg" alt="Hill print">'
                          b'<a href="studio.html">Studio notes</a></main>',
            "studio.html": b"<!doctype html><title>Studio notes</title><p>Hand carved, then printed on rice paper.</p>",
            "ink.css": b"main{color:#212121;background:url(grain.svg);font:20px serif}",
            "hill.svg": b'<svg xmlns="http://www.w3.org/2000/svg" width="80" height="60"><path d="M0 60L50 5L80 60Z"/></svg>',
            "grain.svg": b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"><circle r="1" fill="tan"/></svg>',
        }
    assert edition == "glass"
    return {
        "index.html": b'<!doctype html><title>Glass forms</title><link rel="stylesheet" href="light.css">'
                      b'<main><h1>Glass forms</h1><a href="kiln.html">Process</a>'
                      b'<img src="bowl.svg" alt="Cobalt bowl"></main>',
        "kiln.html": b"<!doctype html><title>Process</title><p>Cast blue glass, cooled slowly and polished.</p>",
        "light.css": b"main{color:navy;background:url(grid.svg);font:18px sans-serif}",
        "bowl.svg": b'<svg xmlns="http://www.w3.org/2000/svg" width="90" height="60"><path fill="blue" d="M0 0Q45 90 90 0Z"/></svg>',
        "grid.svg": b'<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"><path stroke="aqua" d="M0 9V0H9"/></svg>',
    }


def refused(action, reason=None):
    try:
        action()
    except ValueError as exc:
        assert reason is None or str(exc) == reason
        return
    raise AssertionError("expected refusal")


def receipts(driver, controls=()):
    runs = driver.state / "run_ledger.jsonl"
    usage = driver.state / "workorder-usage.jsonl"
    for path in (runs, usage):
        assert driver.wo.UsageLedger(path, {}).verify_chain()
    terminal = [json.loads(line)["task_id"] for line in runs.read_bytes().splitlines()]
    rows = [json.loads(line) for line in usage.read_bytes().splitlines()]
    expected = []
    finished = []
    for edition in ("prints", "glass"):
        if edition not in driver.jobs:
            continue
        job = driver.inspect(edition)
        if job["state"] == "VERIFIED":
            finished.append(job["job_id"])
        for step in job["steps"]:
            attempt, = step["attempts"]
            expected.append((job["job_id"], attempt["invocation_id"], attempt["observation_ref"]))
    expected.extend((c["job"], c["invocation"], c["observation"]) for c in controls)
    assert [(r["task_id"], r["invocation_id"], r["observation_ref"]) for r in rows] == expected
    assert all(r["model_calls"] == 0 and r["cost_usd"] == 0 and r["accepted"] is True for r in rows)
    assert terminal == finished and len(set(x[1] for x in expected)) == len(expected)
    return dict(attempts=len(rows), terminal=len(terminal), chain_ok=True,
                usage_sha256=sha(usage.read_bytes()), terminal_sha256=sha(runs.read_bytes()))


def trial(d, phase, r):
    src, dest = "prints", "glass"
    if phase == "original":
        queued = d.submit(src)
        refused(lambda: d.graph.compile_recipe(d.store, queued["job_id"]))
        assert d.step(src)["state"] == "PAUSED"
        assert d.step(src)["state"] == "VERIFIED"
        source = d.evidence(src)
        tools = d.compile()
        assert source == d.evidence(src) and d.candidate([source, source]) == "insufficient"
        return dict(source=source, tools=tools, stages=[s["type"] for s in d.recipe()[0]["stages"]],
                    queued_rejected=True, replay_votes=1)
    if phase == "transfer":
        d.recipe()
        d.submit(dest)
        paused = d.step(dest)
        assert paused["state"] == "PAUSED"
        refused(lambda: d.graph.compile_recipe(d.store, paused["job_id"]))
        stop = d.state / "STOP"
        stop.touch(exist_ok=False)
        assert d.wo.run_job(d.store, paused["job_id"]) == paused
        refused(lambda: d.step(dest), "stop or policy drift")
        stop.unlink()
        return dict(stop_held=True, paused_rejected=True,
                    first_invocation=paused["steps"][0]["attempts"][0]["invocation_id"])
    assert phase == "resume"
    prior = d.inspect(dest)
    assert prior["cursor"] == 1 and d.step(dest)["state"] == "VERIFIED"
    a, b = d.evidence(src), d.evidence(dest)
    assert a["outputs"] != b["outputs"] and a["projection"] == b["projection"]
    assert all(a["outputs"][i] != b["outputs"][i] for i in (0, 1))
    assert d.candidate([a, b]) == "candidate"
    for swap in (dict(input=a["input"]), dict(job=a["job"]), dict(edition="prints"),
                 dict(recipe_ref=a["definition"]), dict(outputs=a["outputs"])):
        refused(lambda: d.candidate([a, dict(b, **swap)]), "substituted sighting")
    assert d.candidate([a, a, a, a, a]) == "insufficient"
    before = tree(d.state / "output"), receipts(d)
    d.step(src)
    d.step(dest)
    assert (a, b) == (d.evidence(src), d.evidence(dest)) and before == (tree(d.state / "output"), receipts(d))
    return dict(transfer=b, classification="candidate", substitutions_refused=5, replay="unchanged",
                recovered=prior["job_id"])


def contract(d, r):
    metadata = r.skill()
    assert metadata["stages"] == ["retrieve", "execute", "verify", "execute", "verify", "combine"]
    for value in ("", "../prints", "GLASS", "site.audit", dict(registry=True), True, 1, ["glass"], None):
        refused(lambda: d.submit(value), "edition")
    refused(lambda: d.submit("glass"), "unknown job")
    assert not d.jobs
    assert [r.classification(n, True) for n in (1, 2, 5, 20)] == ["insufficient"] + ["candidate"] * 3
    assert r.classification(5, False) == "insufficient"
    queued = d.submit("prints")
    refused(lambda: d.submit("prints"), "duplicate submission")
    refused(d.compile, "cannot compile")
    assert d.step("prints")["state"] == "PAUSED"
    refused(d.compile, "cannot compile")
    d.step("prints")
    source = d.evidence("prints")
    assert not d.ref and source["binding"] is None and source["job"] == queued["job_id"]
    assert source["archive"]["paths"] == sorted(site("prints"))
    return dict(fallback=source, parameters_rejected=9, promotion=False, five_alone="insufficient",
                metadata=[metadata[k] for k in ("id", "version", "recipe")])


def negative_audits(d, r):
    # Test-only controls through native submit with separately authorized, known-broken CSS.
    # Intentionally stop at the audit. No recipe, preview, or sighting can come from these jobs.
    observations = []
    for status, url in (("missing", b"lost.svg"), ("escaping", b"../lost.svg")):
        source = d.root / status
        source.mkdir()
        data = site("glass")
        data["light.css"] = data["light.css"].replace(b"grid.svg", url)
        for name, blob in data.items():
            (source / name).write_bytes(blob)
        assert len(data) == 5 and {p.name: r.read(p) for p in source.iterdir()} == data
        plan = dict(r.order("glass"), input=str(source))
        check = dict(kind="PERMISSION_CHECK", tool="site.audit", allowed_tools=["site.audit"],
                     path=str(source), allowed_roots=[str(source)], input_digest=r.digest([plan, d.wo.manifest(source)]))
        verdict = d.gateway.decide(check)
        assert verdict.outcome == "ALLOW" and verdict.inputs_sha256 == d.module.DecisionRequest.from_mapping(check).sha256()
        d.ready()
        job = d.wo.submit(d.store, plan)
        result = d.wo.run_job(d.store, job["job_id"], max_steps=1)
        step, = result["steps"]
        attempt, = step["attempts"]
        assert result["state"] == "PAUSED" and result["cursor"] == 1 and result["usage"]["model_calls"] == 0
        assert attempt["observation"]["ok"] is True and attempt["state"] == "ACCEPTED"
        report = Path(step["accepted"])
        raw = r.read(report.with_suffix(".json"))
        facts = json.loads(raw)
        assert len(facts["references"]) == 4 and facts["references"][0]["status"] == status
        refused(lambda: r.audit("glass", sha(data["index.html"]), raw, r.read(report)),
                "unresolved or unexpected reference")
        assert not (report.parents[2] / "step-2").exists()
        refused(lambda: d.graph.compile_recipe(d.store, job["job_id"]))
        observations.append(dict(job=job["job_id"], files=len(data), facts=facts["references"][0],
                                 invocation=attempt["invocation_id"], observation=attempt["observation_ref"],
                                 native_audit=True, independent=False, packaged=False, audit=sha(raw)))
    return observations


def security(d, r):
    # Exercise the real DecisionGateway stop and the submitted site's identity before any work.
    stop = d.root / "STOP"
    stop.touch(exist_ok=False)
    refused(lambda: d.submit("prints"), "authority")
    stop.unlink()
    queued = d.submit("prints")
    css = d.root / "prints/ink.css"
    original = css.read_bytes()
    css.write_bytes(original.replace(b"grain", b"other"))
    refused(lambda: d.step("prints"), "input identity")
    css.write_bytes(original)
    alias = d.root / "alias"
    os.link(css, alias)
    refused(lambda: d.step("prints"), "unsafe file")
    alias.unlink()
    assert d.inspect("prints") == queued
    d.step("prints")
    source = d.step("prints")
    d.compile()
    d.submit("glass")
    paused = d.step("glass")
    before = receipts(d), tree(d.state / "output")
    specs, pins = d.wo.builtin_identity()
    specs = dict(specs)
    specs["site.preview"] = dict(specs["site.preview"], expect="changed development expectation")
    moved = d.wo.TD.snapshot(None, specs, pins)
    refused(lambda: d.projection(paused, moved))
    recipe = d.artifact(d.ref)
    refused(lambda: r.check_recipe(recipe, source["job_id"], recipe["registry_ref"], moved), "stale recipe")
    fresh = d.wo.current_snapshot({"capabilities": {}, "pins": {}})
    wrong = dict(recipe, stages=list(reversed(recipe["stages"])))
    refused(lambda: r.check_recipe(wrong, source["job_id"], recipe["registry_ref"], fresh), "typed stage order")
    # Tamper and alias controls never edit the Store, its artifacts or a source pin.
    os.link(Path(paused["steps"][0]["accepted"]), alias)
    refused(lambda: d.step("glass"), "unsafe file")
    alias.unlink()
    os.link(d.state / d.ref, alias)
    refused(lambda: d.step("glass"), "unsafe file")
    alias.unlink()
    # A damaged in-memory checkpoint cannot be used to take another step.
    job_id, retained = d.jobs["glass"]
    d.jobs["glass"] = [job_id, d.jobs["prints"][1]]
    refused(lambda: d.step("glass"), "job identity")
    d.jobs["glass"] = [job_id, retained]
    assert before == (receipts(d), tree(d.state / "output")) and d.inspect("glass") == paused
    data = site("glass")
    old_preview = r.read(Path(source["steps"][1]["accepted"]))
    refused(lambda: r.archive(old_preview, data), "archive membership")
    wrong = io.BytesIO()
    with zipfile.ZipFile(wrong, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name in sorted(data):
            z.writestr(name, data[name].replace(b"navy", b"blue"))
    refused(lambda: r.archive(wrong.getvalue(), data), "archive bytes or metadata")
    d.step("glass")
    finished = d.inspect("glass")
    os.link(Path(finished["steps"][1]["accepted"]), alias)
    refused(lambda: d.step("glass"), "unsafe file")
    alias.unlink()
    assert d.inspect("glass") == finished
    return dict(refused=["gateway-stop", "input-drift", "linked-input", "stale-projection", "stale-recipe",
                         "reordered-graph", "linked-audit", "linked-recipe", "old-preview", "same-size-wrong-zip",
                         "wrong-checkpoint", "linked-replay"], wrong_archive=sha(wrong.getvalue()))


def child(phase):
    here = Path.cwd()
    assert sys.executable == str(PYTHON) and here.parent == PACKET and here == here.resolve(strict=True)
    assert re.fullmatch("recipe-[a-z0-9_]{8}", here.name)
    assert Path(os.environ["HIVE_STATE_DIR"]) == here and os.environ["HIVE_RESOURCE_FIXTURE"] == "1"
    pins = preflight()
    checkpoint = json.loads(sys.stdin.buffer.read(8192))
    assert tree(here) == checkpoint["tree"]
    denied = isolate(here, pins)
    verify(pins)
    sys.path.insert(0, str(BASE))
    from scaffold.runner import site_recipe as r
    if not checkpoint.get("jobs"):
        assert not any(here.iterdir())
        (here / "policy.yaml").write_bytes(b"policy_version: 1\n")
        for edition in ("prints", "glass"):
            source = here / edition
            source.mkdir()
            for name, data in site(edition).items():
                (source / name).write_bytes(data)
    d = r.Driver(checkpoint)
    test_start = time.monotonic()
    try:
        if phase == "contract":
            facts = contract(d, r)
        elif phase == "security":
            facts = security(d, r)
        else:
            facts = trial(d, phase, r)
        if phase == "security":
            facts["negative_audits"] = negative_audits(d, r)
        counts = receipts(d, facts.get("negative_audits", ()))
    finally:
        d.store.close()
    end = time.monotonic()
    verify(pins)
    assert not denied and not (LEDGER / "STOP").exists()
    print(json.dumps(dict(phase=phase, prep_s=round(test_start-START, 3), execution_s=round(end-test_start, 3),
                          facts=facts, receipts=counts, denied=denied, fixture=True,
                          checkpoint=dict(tree=tree(here), jobs=d.jobs, recipe=d.ref))))


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or (LEDGER / "STOP").exists():
        raise SystemExit(1)
    assert Path(__file__).resolve() == BASE / "scaffold/runner/test_site_recipe.py"
    mode = sys.argv[1]
    if len(sys.argv) == 2:
        run(mode)
    else:
        assert len(sys.argv) == 3 and sys.argv[2] in GROUPS[mode]
        child(sys.argv[2])
