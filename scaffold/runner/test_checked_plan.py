"""Windows 3.11 launcher and synthetic controls. Never accepts graph, path or authority arguments."""
import copy
import hashlib
import itertools
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = BASE / "ledger/overseer"
PACKET = LEDGER / "packets/HI-06-DAG/a1"
EXE = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
_HIVE = Path(__file__).resolve().parents[2]
if str(_HIVE) not in sys.path:
    sys.path.insert(0, str(_HIVE))
from scaffold.hive_root import HIVE_ROOT  # noqa: E402
OWNER = HIVE_ROOT
GROUPS = {"test": ("fork", "join", "replay"), "contract": ("matrix",), "security": ("deny",)}
START = time.monotonic()


def ready():
    assert all(not (p / "STOP").exists() for p in (BASE, LEDGER, PACKET))
    assert PACKET.resolve(strict=True) == PACKET


def pin(path, expected, *, source=False):
    info = path.lstat()
    assert path.resolve(strict=True) == path and path.is_file() and info.st_nlink == 1 and info.st_size <= 20 << 20
    data = path.read_bytes()
    if source:
        lf = data.replace(b"\r\n", b"\n")
        assert data in (lf, lf.replace(b"\n", b"\r\n"))
        data = lf
    assert hashlib.sha256(data).hexdigest() == expected
    return data


def preflight():
    ready()
    pre = json.loads(pin(LEDGER / "packets/W05/a1/s9-dbos-preflight.json",
                         "a64a36da34d3a589767192f1e24db8054a77cb1eb0f539ed207dcffc29723cc7"))
    old = json.loads(pin(LEDGER / "packets/W11/a1/s9-recipe-baseline.json",
                         "7512cd8f5d02cf9d7b7748cbcdf4d8b6fc5fbe397d2a613e1d6ba92e2aa279dd"))
    assert Path(pre["python"]) == EXE
    assert pre["interpreter_sha256"] == "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082"
    pin(EXE, pre["interpreter_sha256"])
    pin(BASE / "requirements.lock", pre["lock_sha256"])
    for name, item in pre["records"].items():
        pin(EXE.parents[1] / "Lib/site-packages" / name / "RECORD", item["record_hash"])
    for name, value in (
        ("test_site_recipe", "f4269066b76a821a3284dd2cbfaf5cd5b8581400fbc9211af0c0f775fe12727f"),
        ("site_recipe", "4db8fe7c2fb42cddd2b5186d932bb7a51b61f043c88f2b19cc453c49e799dae4"),
        ("checked_plan", "4ed547bef0493b40a74ae77d2cb2b34b24eb728339e720cd21593d2fca9348ea"),
    ):
        pin(BASE / f"scaffold/runner/{name}.py", value, source=True)
    sys.pycache_prefix = str(Path.cwd() / "cache" if Path.cwd() != BASE else PACKET / "cache")
    if str(BASE) not in sys.path:
        sys.path.insert(0, str(BASE))
    from scaffold.runner import test_site_recipe as fixtures
    # Exact W11 pins excluding only the unrelated catalog. No skill or catalog access.
    for path, identity in fixtures.FILES.items():
        if path.suffix != ".csv":
            pin(path, identity)
    assert old["closure"] == fixtures.FILES[fixtures.CLOSURE] and len(old["source_pins"]) == 6
    pins = json.loads(fixtures.CLOSURE.read_bytes())["files"] | old["source_pins"]
    approved = {OWNER / rel: identity for rel, identity in pins.items()}
    fixtures.verify(approved)
    return fixtures, approved


def run(group):
    assert Path.cwd() == BASE == BASE.resolve() and sys.version_info[:2] == (3, 11)
    fixtures, pins = preflight()
    with tempfile.TemporaryDirectory(dir=PACKET, prefix="dag-") as tmp:
        here = Path(tmp)
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "SYSTEMROOT", "WINDIR", "COMSPEC", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE",
            "NUMBER_OF_PROCESSORS", "PATHEXT", "OS"}}
        env.update(dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                                  "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "HIVE_STATE_DIR"), tmp))
        env.update(PATH=str(EXE.parent) + ";" + os.path.join(env["SYSTEMROOT"], "System32"),
                   DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true",
                   HIVE_RESOURCE_FIXTURE="1", PYTHONDONTWRITEBYTECODE="1")
        proof = {"tree": fixtures.tree(here)}
        previous = None
        for phase in GROUPS[group]:
            ready()
            assert here.resolve(strict=True) == here and fixtures.tree(here) == proof["tree"]
            result = subprocess.run([str(EXE), "-IB", __file__, group, phase], env=env, cwd=tmp,
                                    input=json.dumps(proof).encode(), timeout=70, capture_output=True)
            if result.returncode or result.stderr:
                print("FAIL", phase, re.findall(r'([\w_]+\.py)", line (\d+)',
                                                result.stderr.decode("ascii", "replace"))[-10:])
                raise SystemExit(1)
            assert len(result.stdout) < 8192
            record = json.loads(result.stdout)
            proof = record.pop("proof")
            assert record["phase"] == phase and fixtures.tree(here) == proof["tree"]
            facts = record["facts"]
            if previous:
                keys = (("first_glass", "receipt", "children") if phase == "join" else
                        ("receipt", "children", "parent_record", "graph", "evidence", "usage_sha256", "terminal_sha256"))
                assert all(facts[k] == previous[k] for k in keys)
            previous = facts
            print(json.dumps(dict(record, closed=proof["tree"]), sort_keys=True), flush=True)
    assert not here.exists() and preflight()[1] == pins
    print(json.dumps(dict(group=group, pins=len(pins), cleanup=True, activation="NOT_RUN",
                          wall_s=round(time.monotonic() - START, 3))))


def fixture(ids, edges, order):
    nodes = []
    for index in order:
        label = ids[index]
        deps = [ids[a] for a, b in edges if b == index]
        if index == len(ids)-1:
            kind, child = "combine", "self"
        else:
            kind = "execute"
            child = dict(work_order=dict(goal="fixture " + label)) if deps else dict(job_id="fixture-" + label)
        nodes.append(dict(id=label, type=kind, deps=deps, child=child))
    return dict(nodes=nodes)


def compare(h, mod, ids, order):
    pairs = list(itertools.combinations(range(5), 2))
    assert len(pairs) == 10
    result = {}
    for label, validate in (("native", h.graph.validate_graph), ("checked", mod.complete)):
        seen = set()
        shape = gap = complete = wrong = elapsed = 0
        for mask in range(1024):
            if mask % 64 == 0:
                ready()
            edges = tuple(edge for bit, edge in enumerate(pairs) if mask & (1 << bit))
            seen.add(edges)
            # Independent oracle on forward indices, with no HIVE code or ancestry computation.
            contributes = all(any(i == a for a, b in edges) for i in range(4))
            empty = all(b != 4 for a, b in edges)
            data = fixture(ids, edges, order)
            expected = copy.deepcopy(data["nodes"])
            start = time.perf_counter_ns()
            try:
                plan = validate(data)
            except ValueError as e:
                if empty:
                    assert "exactly one combine node" in str(e)
                else:
                    assert label == "checked" and not contributes and str(e) == "outside combination"
                shape += int(empty)
                gap += int(not empty)
                continue
            finally:
                elapsed += time.perf_counter_ns() - start
            assert not empty and (contributes or label == "native")
            nodes = plan["nodes"]
            actual = [n["id"] for n in nodes]
            assert len(nodes) == len(set(actual)) == 5 and plan["combine"] == ids[-1]
            assert {n["id"]: n for n in nodes} == {n["id"]: n for n in expected}
            wrong += int(any(actual.index(ids[a]) >= actual.index(ids[b]) for a, b in edges))
            if contributes:
                assert actual[-1] == ids[-1]
                complete += 1
            else:
                gap += 1
        assert len(seen) == 1024 and (shape, gap, complete, wrong) == (64, 645, 15*7*3*1, 0)
        result[label] = dict(shape_refused=shape, incomplete_allowed=gap if label == "native" else 0,
                             incomplete_refused=gap if label == "checked" else 0, complete=complete,
                             wrong_order=wrong, validation_ms=round(elapsed / 1e6, 3))
    return result


def matrix(h, mod, f):
    a = compare(h, mod, ["found", "links", "read", "audit", "combine"], [4, 3, 2, 1, 0])
    b = compare(h, mod, ["z-1", "D_2", "x.3", "9Z", "0Final"], [2, 4, 1, 3, 0])
    ids = ["A", "B", "C", "D"]
    fork = fixture(ids, [(0, 3), (1, 3), (2, 3)], range(4))
    repeat = fixture(ids, [(2, 1), (0, 3), (1, 3), (0, 3)], range(4))
    assert h.graph.validate_graph(repeat)["nodes"][-1]["deps"] == ["A", "B", "A"]
    f.refused(lambda: mod.complete(repeat), "dependencies")
    cyclic = fixture(ids, [(0, 1), (1, 0), (2, 1), (1, 3)], range(4))
    assert h.graph.MAX_NODES == 16
    for check in (h.graph.validate_graph, mod.complete):
        f.refused(lambda: check(cyclic), "graph has a dependency cycle")
        for count in (16, 17):
            chain = fixture([f"n{i}" for i in range(count)], [(i, i+1) for i in range(count-1)],
                            reversed(range(count)))
            if count == 16:
                assert [n["id"] for n in check(chain)["nodes"]] == [f"n{i}" for i in range(count)]
            else:
                f.refused(lambda: check(chain))
    cases = [dict(id=bad) for bad in (True, 0, "", "A\n", "a/", "B", "x"*65, "a b")]
    cases += [dict(type="reason"), dict(type="unknown"), dict(child=dict(job_id="fixture-B")),
              dict(deps=["A"]), dict(deps=["D"]), dict(deps=["missing"]), dict(action="run")]
    for mutation in cases:
        data = copy.deepcopy(fork)
        data["nodes"][0].update(mutation)
        f.refused(lambda: mod.complete(data))
    assert h.wo.list_jobs(h.store) == [] and not h.store.get(h.graph.GRAPHS)
    return dict(original=a, permuted=b, bad_nodes=len(cases), cycle_refused=True, max_nodes=16,
                repeated_edge="native allowed, checked refused", attempts=0, model_calls=0)


def approve(h, mod, operation, body):
    # Trusted harness, never a grant derived from proposal bytes submitted by a caller.
    return mod.w04.Grant(mod.WORK, operation, h.state / "hive.sqlite3", mod.digest(body),
                         time.time_ns() + 45_000_000_000)


def receipt(h, mod, f):
    request = dict(operation="stage_receipt", work_id=mod.WORK, filename="receipt.json", purpose="preflight")
    if not h.jobs:
        stage = h.root / ("stage-" + secrets.token_hex(8))
        stage.mkdir()
        grant = replace(approve(h, mod, request["operation"], request), destination=stage / "receipt.json")
        submit = h.receipts.bind(directory=stage, grant=grant)
        stop = h.root / "STOP"
        stop.touch(exist_ok=False)
        assert submit(request) == "denied"
        stop.unlink()
        assert submit(dict(request, purpose="preview")) == "denied" and not any(stage.iterdir())
        assert submit(request) == "created"
        before = f.tree(stage)
        assert submit(request) == "exists_identical"
        grant.revoke()
        assert submit(request) == "denied" and before == f.tree(stage)
    stage, = h.root.glob("stage-*")
    assert re.fullmatch("stage-[a-f0-9]{16}", stage.name)
    assert [p.name for p in stage.iterdir()] == ["receipt.json"]
    raw = mod.w11.read(stage / "receipt.json", 1024)
    assert json.loads(raw) == dict(work_id=mod.WORK, input_digest=mod.digest(request), status="NOT_RUN",
                                   verdict={"purpose": "preflight"}, usage={}, routes_used=[{"kind": "stub"}])
    return f.sha(raw)


def snapshot(h, mod, f):
    ledgers = [h.state / p for p in ("run_ledger.jsonl", "workorder-usage.jsonl")]
    return dict(rows=[f.sha(mod.w11.read(p, 131072)) for p in ledgers],
                jobs=[mod.digest(h.wo.inspect(h.store, j["job_id"])) for j in h.wo.list_jobs(h.store)],
                graphs=h.store.get(h.graph.GRAPHS, []), output=f.tree(h.state / "output"),
                artifacts=f.tree(h.state / "artifacts"))


def denied_grants(h, body, operation, call, mod, f):
    g = approve(h, mod, operation, body)
    revoked = approve(h, mod, operation, body)
    revoked.revoke()
    for invalid in (None, revoked, replace(g, work_id="HX-OTHER"), replace(g, operation="run"),
                    replace(g, destination=h.root / "hive.sqlite3"), replace(g, input_digest="0"*64),
                    replace(g, expires_ns=time.time_ns()-1), replace(g, expires_ns=True),
                    replace(g, expires_ns=time.time_ns()+120_000_000_000)):
        f.refused(lambda: call(invalid), "grant")
    for root in (h.root, h.state):
        stop = root / "STOP"
        stop.touch(exist_ok=False)
        f.refused(lambda: call(g), "stop or drift")
        stop.unlink()
    return 11


def substitutions(h, mod, f, body, grant):
    before = snapshot(h, mod, f)
    nodes = body["graph"]["nodes"]
    proof = body["evidence"]
    attacks = [
        (("graph", "nodes", 2, "deps"), ["prints"]),
        (("graph", "nodes", 2, "deps"), []),
        (("graph", "nodes", 2, "deps"), ["glass", "prints"]),
        (("graph", "nodes", 2, "deps"), ["prints", "glass", "prints"]),
        (("graph", "nodes", 0, "deps"), ["glass"]),
        (("graph", "nodes", 1, "id"), "prints\n"),
        (("graph", "nodes", 1, "id"), "PRINTS"),
        (("graph", "nodes", 0, "type"), "retrieve"),
        (("graph", "nodes", 1, "child"), nodes[0]["child"]),
        (("graph", "nodes", 1, "child"), {"job_id": "wo-" + "a"*16}),
        (("graph", "nodes", 1, "child"), {"work_order": body["parent"]}),
        (("graph", "nodes"), nodes + [dict(nodes[0], id="extra")]),
        (("graph", "registry"), {}),
        (("evidence", "glass"), proof["prints"]),
        (("evidence", "prints", "observations"), proof["glass"]["observations"]),
        (("evidence", "glass", "outputs"), proof["prints"]["outputs"]),
        (("parent", "steps", 0, "action"), "run"),
        (("parent", "input"), "../glass"),
    ]
    for keys, bad in attacks:
        candidate = node = copy.deepcopy(body)
        for k in keys[:-1]:
            node = node[k]
        node[keys[-1]] = bad
        f.refused(lambda: h.submit(mod.canonical(candidate), grant), "proposal")
    for value in (body, b'{"graph":{},' + mod.canonical(body)[1:]):
        f.refused(lambda: h.submit(value, grant), "proposal")
    rejected = denied_grants(h, body, mod.GRAPH, lambda g: h.submit(mod.canonical(body), g), mod, f)
    assert before == snapshot(h, mod, f) and not before["graphs"]
    # Replay a once-valid proposal after changing an equally named and sized output.
    jid = h.jobs["glass"][0]
    audit = h.state / "output/workorders" / jid / "step-1/attempt-1/audit.json"
    raw = mod.w11.read(audit)
    bad = raw.replace(b"bowl.svg", b"fake.svg")
    assert raw != bad and len(raw) == len(bad)
    assert len(json.loads(bad)["references"]) == len(json.loads(raw)["references"]) == 4
    audit.write_bytes(bad)
    try:
        f.refused(lambda: h.submit(mod.canonical(body), grant), "output hash")
    finally:
        audit.write_bytes(raw)
    after = snapshot(h, mod, f)
    assert before.pop("output")["bytes"] == after.pop("output")["bytes"] and before == after
    assert h.proposal() == body
    return dict(proposal_refusals=len(attacks)+2, permission_refusals=rejected, stale_result_refused=True)


def cancel(h, mod, f, paused):
    prior = snapshot(h, mod, f)
    step, body = h.child_request("glass")
    grant = approve(h, mod, step, body)
    # Test a genuine gateway refusal under an empty authority set.
    request = dict(kind="PERMISSION_CHECK", tool=step, allowed_tools=[], path=str(h.state),
                   allowed_roots=[str(h.state)], input_digest=mod.digest(body))
    refusal = h.gateway.decide(request)
    assert refusal.outcome == "DENY" and refusal.inputs_sha256 == h.module.DecisionRequest.from_mapping(request).sha256()
    n = denied_grants(h, body, step, lambda g: h.child("glass", g), mod, f)
    invalid = [dict(lease=dict(at=0, generation=0)), dict(state="RUNNING"),
               dict(state="HOST_PENDING"), dict(desired_state="CANCELLED"), dict(generation=50)]
    for mutation in invalid:
        f.refused(lambda: mod.boundary(dict(paused, **mutation)), "uncertain job")
    # Disposable fixture only. Keep filename, byte count, reference count and JSON shape.
    jid = h.jobs["prints"][0]
    audit = h.state / "output/workorders" / jid / "step-1/attempt-1/audit.json"
    original = mod.w11.read(audit)
    changed = original.replace(b"hill.svg", b"fake.svg")
    assert changed != original and len(changed) == len(original)
    assert len(json.loads(changed)["references"]) == len(json.loads(original)["references"]) == 4
    audit.write_bytes(changed)
    try:
        f.refused(h.proposal, "output hash")
    finally:
        audit.write_bytes(original)
    css = h.root / "glass/light.css"
    original = mod.w11.read(css)
    css.write_bytes(original.replace(b"navy", b"blue"))
    try:
        f.refused(lambda: h.child("glass", grant), "input identity")
    finally:
        css.write_bytes(original)
    real = h.jobs["glass"]
    h.jobs["glass"] = [real[0], h.jobs["prints"][1]]
    f.refused(lambda: h.child("glass", grant), "child witness")
    h.jobs["glass"] = real
    after = snapshot(h, mod, f)
    # The synthetic rewrite deliberately changed one timestamp. Check the restored bytes independently.
    assert prior.pop("output")["bytes"] == after.pop("output")["bytes"] and prior == after
    assert h.inspect("glass") == paused and h.inspect("prints")["state"] == "VERIFIED"
    before = snapshot(h, mod, f)
    control = dict(job=paused["job_id"], kind="cancel", revision=1, record=mod.digest(paused))
    h.permit(approve(h, mod, "work_orders.control", control), "work_orders.control", control)
    result = h.wo.control(h.store, control["job"], control["kind"], requirement_revision=control["revision"])
    assert result["job"]["desired_state"] == "CANCELLED" and result["job"]["state"] == "BLOCKED"
    f.refused(lambda: h.child("glass", grant), "uncertain job")
    f.refused(lambda: h.submit(b"", None), "uncertain job")
    stopped = h.wo.inspect(h.store, control["job"])
    assert stopped["steps"] == paused["steps"] and stopped["generation"] == paused["generation"]
    after = snapshot(h, mod, f)
    assert before["rows"] == after["rows"] and before["output"] == after["output"] and not after["graphs"]
    return dict(cancelled=True, stale_input=True, changed_audit=True, substituted_witness=True,
                uncertain_job_refusals=len(invalid), permission_refusals=n, gateway_denied=True)


def orders(phase, h, mod, f):
    def run(edition):
        return h.child(edition, approve(h, mod, *h.child_request(edition)))

    facts = dict(receipt=receipt(h, mod, f))
    if phase in ("fork", "deny"):
        for edition in mod.EDITIONS:
            assert run(edition)["state"] == "QUEUED"
            assert run(edition)["state"] == "PAUSED"
            if edition == "prints":
                assert run(edition)["state"] == "VERIFIED"
        paused = h.inspect("glass")
        assert not h.store.get(h.graph.GRAPHS)
        f.refused(lambda: h.submit(b"", None), "unfinished")
        facts.update(unfinished_refused=True, first_glass=paused["steps"][0]["attempts"][0]["invocation_id"])
        counts = f.receipts(h)
        assert (counts["attempts"], counts["terminal"]) == (3, 1)
        if phase == "deny":
            facts.update(cancel(h, mod, f, paused))
    else:
        if phase == "join":
            prior = h.inspect("glass")
            assert prior["state"] == "PAUSED" and run("glass")["state"] == "VERIFIED"
            facts.update(first_glass=prior["steps"][0]["attempts"][0]["invocation_id"])
        else:
            assert phase == "replay" and h.parent
            before = snapshot(h, mod, f)
            assert run("prints") == h.inspect("prints") and before == snapshot(h, mod, f)
            facts.update(direct_fallback="unchanged")
        body = h.proposal()
        grant = approve(h, mod, mod.GRAPH, body)
        if phase == "join":
            facts.update(substitutions(h, mod, f, body, grant))
        row = h.submit(mod.canonical(body), grant)
        bound = snapshot(h, mod, f)
        h.ready()
        refusal = h.graph.advance(h.store, None)
        assert refusal == {"advanced": False, "why": "only the current registered supervisor advances workflow graphs"}
        assert h.submit(mod.canonical(body), grant) == row and bound == snapshot(h, mod, f)
        if phase == "replay":
            assert before == bound
        counts = f.receipts(h)
        assert (counts["attempts"], counts["terminal"]) == (4, 2)
        facts.update(parent=row["job_id"], parent_record=mod.digest(row), graph=mod.digest(row["graph"]),
                     order=row["graph"]["order"], state=row["graph"]["state"], graph_count=len(bound["graphs"]),
                     bindings={k: n["child_job_id"] for k, n in row["graph"]["nodes"].items()},
                     dependencies=row["graph"]["nodes"]["join"]["deps"],
                     advanced=refusal["advanced"], replay="unchanged", evidence=mod.digest(body["evidence"]))
    facts.update(counts, children={name: data[0] for name, data in h.jobs.items()},
                 usage=[h.wo.inspect(h.store, data[0])["usage"] for data in h.jobs.values()])
    return facts


def sandbox(phase):
    here = Path.cwd()
    assert sys.executable == str(EXE) and here.parent == PACKET and here.resolve(strict=True) == here
    assert re.fullmatch("dag-[a-z0-9_]{8}", here.name) and Path(os.environ["HIVE_STATE_DIR"]) == here
    assert os.environ.get("HIVE_RESOURCE_FIXTURE") == "1"
    f, pins = preflight()
    proof = json.loads(sys.stdin.buffer.read(8192))
    assert f.tree(here) == proof["tree"]
    # Import the reviewed stdlib-only host before imposing W11's narrow read allowlist.
    from scaffold.runner import checked_plan as mod
    denied = f.isolate(here, pins)

    def exclude_unused(event, args):
        if event in ("open", "os.listdir", "os.scandir", "os.walk") and type(args[0]) is not int:
            path = Path(args[0] or ".").resolve()
            if path.is_relative_to(BASE / "catalog") or path.is_relative_to(BASE / "scaffold/skills"):
                denied.append(event)
                raise PermissionError(event)

    sys.addaudithook(exclude_unused)
    f.verify(pins)
    if not proof.get("jobs"):
        assert not any(here.iterdir())
        (here / "policy.yaml").write_bytes(b"policy_version: 1\n")
        for edition in mod.EDITIONS:
            directory = here / edition
            directory.mkdir()
            for name, data in f.site(edition).items():
                (directory / name).write_bytes(data)
    host = mod.Host(proof)
    started = time.monotonic()
    try:
        if phase == "matrix":
            facts = matrix(host, mod, f)
        else:
            facts = orders(phase, host, mod, f)
    finally:
        host.store.close()
    f.verify(pins)
    ready()
    assert not denied
    print(json.dumps(dict(phase=phase, facts=facts, prep_s=round(started-START, 3),
                          execution_s=round(time.monotonic()-started, 3),
                          proof=dict(tree=f.tree(here), jobs=host.jobs, parent=host.parent))))


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise SystemExit(1)
    assert Path(__file__).resolve() == BASE / "scaffold/runner/test_checked_plan.py"
    group = sys.argv[1]
    if len(sys.argv) == 2 and group in GROUPS:
        run(group)
    else:
        assert len(sys.argv) == 3 and sys.argv[2] in GROUPS[group]
        sandbox(sys.argv[2])
