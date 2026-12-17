"""Windows developer host. One approved, disposable Notes-pair trial per receipt.

This is the only authority entry point. It is never exposed by the desktop or a
listener. --check verifies the pins without launching any service. A live run
also needs the independent review digest of a fixed local approval document.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
import threading

ROOT = Path("D:/hive-work/genesis-1217")
WORK = ROOT.parent / "genesis-checks-1217"
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
GIT = Path("C:/Program Files/Git/cmd/git.exe")
LEGACY = "cc993b9abadcabca56cb8d8d0e88cecac93a2b0b7b390c80802a639ece0fae79"
PIN = ROOT / "ops/g1_publication_review.json"
REHEARSAL = ROOT / "receipts/g1_publication_rehearsal.json"
LOCK = WORK / "builder6-running"  # same exclusive reservation as every guest trial
# -B only stops writing bytecode. Pointing the cache at a missing folder stops
# reading it too, so repo modules always compile from their hash-checked source.
PYCACHE = WORK / "host-no-pycache"
TRIALS = {
    "rehearse": None,
    "harbor": ("harbor-compare", "nanbeige"),
    "orchard": ("orchard-checklist-c1-c3", "nanbeige"),
    "alternate": ("orchard-checklist-c1-c3", "incumbent"),
}
PROGRAMS = (
    "ops/g1_publication_host.py", "ops/g1_publication_authority.py", "ops/g1_trial_release.py",
    "ops/g1_successor/identity.py", "ops/g1_successor/driver.py", "ops/g1_successor/worker.py",
    "ops/g1_publication_source/__init__.py", "ops/g1_publication_source/_child.py",
    "ops/g1_publication_source/_wire.py", "ops/g1_publication_trial/adapter.py",
    "ops/model_publication/contracts.py", "ops/model_publication/ledger.py",
    "ops/typed_genie/genie.py", "ops/typed_genie/worker.py", "ops/typed_genie/host.py", "ops/typed_genie/proof.py",
    "ops/g1_dispatch.py", "ops/g1_sidecar.py", "ops/g1_trial_scope.py",
    "ops/g1_worker.py", "ops/g1_worker.cs", "ops/g1_worker_completion.py",
    "ops/g1_worker_completion.cs", "ops/g1_route_decision.py", "ops/g1_abi.py",
    "ops/g1_token_gate.py", "ops/g1_journey.py", "ops/g1_journey_trial.py",
    "tools/g1_token_probe.py", "tools/g1_token_candidates.py", "tools/g1_token_framed.py",
    "tools/windows_isolation.py", "tools/admit_model.py", "scaffold/gateway/gwenv.py",
    "scaffold/runner/genie_notes.py",
    # Imported transitively by load_runtime(); it refuses any repo module not listed here.
    "ops/g1_cpu_preflight.py", "scaffold/durable/executor_bridge.py", "scaffold/durable/receipt_effect.py",
    "scaffold/runner/file_primitives.py", "scaffold/runner/genie_documents.py", "scaffold/runner/stage_receipt.py",
    # Imported under bare names through sys.path entries inside ROOT.
    "ops/check_s0_05_routes.py", "tools/g1_upstream.py", "tools/telemetry.py",
)
# Every directory holding pinned code; none may carry a bytecode cache.
PACKAGES = ("ops", "tools", "scaffold", "scaffold/runner", "scaffold/gateway", "scaffold/durable",
            "ops/typed_genie", "ops/g1_publication_trial", "ops/model_publication", "ops/g1_successor",
            "ops/g1_publication_source")
# Names that can only mean repo code: the repo packages and the bare name of every pinned module.
REPO_NAMES = frozenset(("ops", "scaffold", "tools", *(Path(p).stem for p in PROGRAMS)))
HOLD = dict(production_admission="BLOCKED", permanent_activation=False, activation=False,
            release_gate="NOT_RUN", fixture=True, paid_usd=0)
ACTIVE = None


def need(value, message):
    if not value:
        raise ValueError(message)


def wire(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("ascii")


def digest(data):
    return sha256(data).hexdigest()


def fingerprint(value):
    return digest(wire(value))


def hash_ok(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value)


def file(path, limit=2 << 20):
    st = path.lstat()
    need(path.resolve(strict=True) == path and stat.S_ISREG(st.st_mode) and st.st_nlink == 1
         and not st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT and 0 < st.st_size <= limit,
         "unsafe input")
    with path.open("rb") as f:
        data = f.read(limit+1)
        need(len(data) == st.st_size and os.path.samestat(st, os.fstat(f.fileno())), "input drift")
    return data


def record(path, data):
    with path.open("xb") as f:
        f.write(wire(data) + b"\n")
        f.flush()
        os.fsync(f.fileno())
    need(file(path) == wire(data) + b"\n", "evidence readback")


def plain(path):
    st = path.lstat()
    need(path.resolve(strict=True) == path and stat.S_ISDIR(st.st_mode)
         and not st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT, "directory changed")
    return st


def platform_checks():
    need(sys.platform == "win32" and Path(sys.executable) == PYTHON and sys.version_info[:3] == (3,11,9)
         and Path(__file__).resolve(strict=True) == ROOT / PROGRAMS[0] and Path.cwd() == ROOT
         and sys.flags.isolated and sys.flags.dont_write_bytecode and __debug__ and not sys.flags.interactive
         and "sitecustomize" not in sys.modules and "usercustomize" not in sys.modules, "launcher")
    need(digest(file(PYTHON)) == "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082",
         "interpreter changed")
    plain(WORK)
    for directory in (WORK, ROOT, ROOT / "ops", ROOT / "ledger/overseer", ROOT / "runtime",
                      ROOT / "ops/g1_successor", ROOT / "ops/model_publication",
                      ROOT / "ops/g1_publication_source", ROOT / "ops/g1_publication_trial",
                      ROOT / "ops/typed_genie", LOCK):
        need(not os.path.lexists(directory/"STOP"), "STOP")


def inputs():
    platform_checks()
    # The base checkout uses namespace packages here. A new initializer could
    # otherwise execute before the hash-checked module or shadow the package.
    for directory in PACKAGES[:-1]:
        need(not os.path.lexists(ROOT / directory / "__init__.py"), "unexpected initializer")
    for directory in PACKAGES:  # a stale cache must be cleared by the owner, never read or ignored
        need(not os.path.lexists(ROOT / directory / "__pycache__"), "bytecode cache " + directory)
    return {p:digest(file(ROOT/p).replace(b"\r\n", b"\n")) for p in PROGRAMS}


def snapshot(base):
    need(type(base) is str and re.fullmatch("[0-9a-f]{40}", base), "reviewed commit required")
    env = dict(SYSTEMROOT=r"C:\Windows", WINDIR=r"C:\Windows", PATH=r"C:\Windows\System32",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="NUL", GIT_TERMINAL_PROMPT="0",
               GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    raw = subprocess.check_output([str(GIT), "--no-replace-objects", "ls-tree", "-r", "-z",
                                   base, "--", *PROGRAMS], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  env=env, cwd=ROOT, timeout=15)
    entries = {}
    for row in raw.rstrip(b"\x00").split(b"\x00"):
        info, name = row.decode("ascii").split("\t")
        mode, kind, oid = info.split()
        need(mode == "100644" and kind == "blob" and name in PROGRAMS and name not in entries,
             "snapshot entry")
        entries[name] = oid
    need(len(entries) == len(PROGRAMS), "snapshot incomplete")
    # The repo's native Git blob identifiers cover these exact raw bytes.
    from hashlib import sha1
    for name, oid in entries.items():
        raw = file(ROOT/name)
        blobs = (raw, raw.replace(b"\r\n", b"\n"))
        need(any(sha1(b"blob " + str(len(b)).encode() + b"\0" + b).hexdigest() == oid for b in blobs),
             "working tree diverges")


def verify_module(name, module, source):
    """Repo code is decided by where the module's file lives, not by its dotted name."""
    spec = getattr(module, "__spec__", None)
    claims = name.split(".")[0] in REPO_NAMES
    files = [p for p in (getattr(module, "__file__", None), getattr(spec, "origin", None))
             if p is not None and p not in ("built-in", "frozen")]
    if not files:
        places = list(getattr(spec, "submodule_search_locations", None) or ())
        if claims or any(Path(p).resolve().is_relative_to(ROOT) for p in places):
            # only a bare namespace package of the same repo directory carries no file
            home = ROOT / name.replace(".", "/")
            need(spec is not None and spec.origin is None and places and home.is_dir()
                 and {Path(p).resolve() for p in places} == {home}
                 and {Path(p).resolve() for p in getattr(module, "__path__", ())} == {home}, "unverified module")
        return
    need(not any(str(p).startswith(("\\\\?\\", "//?/")) for p in files), "unverified module")
    paths = {Path(p).resolve() for p in files}
    if claims or any(p.is_relative_to(ROOT) for p in paths):
        need(len(paths) == 1, "unverified module")
        path = paths.pop().resolve(strict=True)
        need(path.is_relative_to(ROOT) and path.relative_to(ROOT).as_posix() in source, "unverified module")
        # Only the source loader, and never with bytecode on disk: a module imported
        # from a cache (or a sourceless .pyc) before load_runtime() cannot pass.
        cached = [c for c in (getattr(module, "__cached__", None), getattr(spec, "cached", None)) if c]
        need(type(getattr(module, "__loader__", None)) is SourceFileLoader
             and (spec is None or type(spec.loader) is SourceFileLoader)
             and not any(os.path.lexists(c) for c in cached), "unverified module")


def verify_modules(source):
    for name, module in list(sys.modules.items()):
        verify_module(name, module, source)


def load_runtime(source):
    # Do not import project code until all its reviewed bytes are matched.
    need(not os.path.lexists(PYCACHE), "bytecode cache")
    sys.pycache_prefix = str(PYCACHE)
    sys.path.insert(0, str(ROOT))
    import ops
    sys.modules["ops.g1_publication_host"] = ops.g1_publication_host = sys.modules[__name__]
    from ops.g1_successor import identity, driver
    from ops import g1_trial_scope
    from ops import g1_publication_authority, g1_publication_source
    inventory = identity.inventory()
    need(all(source.get(p) == v for p,v in inventory.items()) and len(inventory) == 28,
         "dependency inventory")
    evidence = driver.verify_evidence()
    need(evidence == LEGACY, "frozen trial changed")
    legacy = g1_trial_scope.checked_release(evidence)
    verify_modules(source)
    return dict(source_sha256=fingerprint(source), frozen=legacy, runtime=g1_trial_scope.inventory(),
                schema="g1-publication-evidence-v1", **HOLD)


def read_approval(pin, target):
    need(hash_ok(pin) and target in TRIALS, "unknown approval")
    raw = file(PIN, 4096)
    need(digest(raw) == pin, "wrong approval")
    data = json.loads(raw)
    need(set(data) == {"base","source_sha256","review_sha256","rehearsal_sha256","actions"}
         and raw == wire(data)+b"\n" and type(data["actions"]) is list and target in data["actions"]
         and all(type(a) is str and a in TRIALS for a in data["actions"])
         and len(set(data["actions"])) == len(data["actions"]) and hash_ok(data["source_sha256"])
         and hash_ok(data["review_sha256"]), "unapproved action")
    approval = {k:data[k] for k in ("base","source_sha256","review_sha256")}
    if target == "rehearse":
        need(data["actions"] == ["rehearse"] and data["rehearsal_sha256"] is None, "wrong rehearsal")
        approval.update(mode="rehearse")
    else:
        need("rehearse" not in data["actions"] and hash_ok(data["rehearsal_sha256"]), "no rehearsal")
        recipe,model = TRIALS[target]
        approval.update(mode="complete", recipe=recipe, model=model, rehearsal_sha256=data["rehearsal_sha256"])
    return approval


def controls(rows, legacy):
    from ops.g1_dispatch import boundary, cpu
    need(set(rows) == {"nanbeige","incumbent"}, "control routes")
    for model, pair in rows.items():
        off, vocab = pair
        for item, mode, verdict in zip(pair, ("disabled","smoke"), ("REFUSED","VOCAB_ONLY"), strict=True):
            need(item["model"] == model and item["mode"] == mode and item["status"] == verdict
                 and item["model_loaded"] is False and item["backend_requests"] == 1
                 and item["other_backend_requests"] == 0 and item["response_sent"] is True
                 and item["manifest"]["evidence_sha256"] == legacy and item["manifest"]["release"] is None,
                 "invalid control")
        boundary(vocab)
        need(off["request_id"] == vocab["request_id"] and vocab["activation"] is False
             and vocab["gpu_offload"] is False and vocab["artifact_sha256"] == cpu.ZERO[model]
             and vocab["cleanup"] is True and vocab["output_tokens"] == 0, "vocabulary drift")


def rehearsal_release(approval, identity):
    from ops.g1_publication_authority import _clean
    raw = file(REHEARSAL)
    need(digest(raw) == approval["rehearsal_sha256"], "wrong rehearsal")
    receipt = json.loads(raw)
    need(raw == wire(receipt)+b"\n" and receipt["result"] == "PASS" and receipt["mode"] == "rehearse"
         and receipt["model_calls"] == 0 and receipt["review_base"] == approval["base"]
         and receipt["review_sha256"] == approval["review_sha256"] == fingerprint(identity)
         and receipt["authority"]["erased"] is False
         and [k for k,h in receipt["authority"]["steps"]] == ["start","ready","rehearse","finished"]
         and wire(receipt["evidence"]) == wire(identity)
         and wire({k:receipt[k] for k in HOLD}) == wire(HOLD), "unverified rehearsal")
    controls(receipt["routes"], LEGACY)
    _clean(receipt["teardown"])
    return dict(base=approval["base"], evidence_sha256=approval["review_sha256"],
                rehearsal_sha256=digest(raw))


def attested(approval, guard):
    """Authority must be issued in the host process and on the approved thread."""
    if ACTIVE is None:
        return False
    target, proof, check, token = ACTIVE
    return (__name__ == "__main__" and threading.current_thread() is threading.main_thread()
            and approval is proof and guard is check and sys.argv[1:] == ["--run",target,token]
            and check() is True)


@contextmanager
def reserve(target, approval, source, token):
    global ACTIVE
    need(ACTIVE is None and not os.path.lexists(LOCK), "guest or CPU work already running")
    key = fingerprint([approval["review_sha256"],target])
    home = WORK/("publication-"+key)
    LOCK.mkdir(mode=0o700)
    lock = plain(LOCK)
    try:
        home.mkdir(mode=0o700)
        origin = plain(home)
        record(home/"started.json",dict(trial=target,scope_sha256=fingerprint(approval),**HOLD))

        def check():
            need(os.path.samestat(plain(LOCK),lock) and os.path.samestat(plain(home),origin)
                 and not os.path.lexists(home/"STOP") and inputs() == source
                 and read_approval(token,target) == approval and sys.pycache_prefix == str(PYCACHE)
                 and not os.path.lexists(PYCACHE), "authorization or inputs changed")
            verify_modules(source)  # nothing unpinned imported since load_runtime()
            if target != "rehearse":
                need(digest(file(REHEARSAL)) == approval["rehearsal_sha256"], "rehearsal removed")
            return True

        ACTIVE = (target, approval, check, token)
        yield home, check
    finally:
        ACTIVE = None
        need(os.path.samestat(plain(LOCK),lock), "reservation changed")
        LOCK.rmdir()


def rehearse(approval, check, result):
    from ops.g1_successor import driver
    from ops import g1_publication_authority as auth
    result.update(step="vocabulary", model_calls=0)
    with auth.session(approval,check) as lease:
        with driver.service(lease.lease,mode="rehearse") as service:
            rows = service.rehearse()
        controls(rows, LEGACY)
        auth._clean(service.teardown)
        result.update(routes=rows,teardown=service.teardown,authority=lease.result())


def publication(store, stage, auth, fixture, home, result):
    from ops.g1_publication_trial import adapter
    from ops.model_publication import ledger
    from ops.model_publication.contracts import canonical
    job = fixture.job
    result["step"] = "deliver"
    receipt = adapter.deliver(store, job, stage["stage_sha256"])
    body = canonical(receipt.receipt,8192)
    need(receipt.new_delivery is True and body["acceptances"] == 1
         and body["artifact_sha256"] == receipt.artifact_sha256 and body["job_sha256"] == ledger.identity(job)
         and body["consent_sha256"] == auth.consent and body["request_id"] == auth.binding.request_id
         and body["source_sha256"] == auth.binding.source_sha256 and body["notes_sha256"] == auth.binding.artifact
         and body["decision_sha256"] == stage["launch_decision_sha256"] and
         all(body[k] == stage[k] for k in ("binding_sha256","model_sha256","worker_sha256",
                                           "stage_sha256","stage_permit_sha256","answer_sha256")),
         "wrong delivered record")
    result.update(delivery_sha256=receipt.receipt_sha256, artifact_sha256=receipt.artifact_sha256, accepted=1)
    result["step"] = "reopen"
    need(fingerprint(fixture.restart()) == fixture.audit_sha256, "source drift on restart")
    second = adapter.TypedSource(job,fixture.recipe,fixture.audit,expected_sha256=fixture.audit_sha256)
    fresh = ledger.Ledger(home,reopen=second,authority=auth.authority,fence=auth.fence)
    again = adapter.deliver(fresh, job, stage["stage_sha256"])
    need(again.new_delivery is False and again.receipt == receipt.receipt
         and again.markdown == receipt.markdown, "duplicate delivery")
    auth.next_permission("read")
    opened = fresh.reopen(job)
    need(opened.new_delivery is False and opened.receipt == receipt.receipt
         and opened.markdown == receipt.markdown, "publication changed after restart")
    result.update(reopened=True,duplicate_suppressed=True,step="withdraw")
    auth.next_permission("withdraw")
    need(fresh.withdraw(job) is True and fresh.withdraw(job) is False, "withdrawal")
    auth.next_permission("erased")
    # Check logical erasure independently of the publisher's authorization.
    # This is not a statement about physical disk sanitization.
    fresh._guard()
    db = sqlite3.connect(fresh.db.as_uri()+"?mode=ro&immutable=1", uri=True, timeout=1)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        rows = db.execute("SELECT identity,state,body,markdown,receipt FROM publication LIMIT 2").fetchall()
        need(rows == [(ledger.identity(job),"withdrawn",None,None,None)], "withdrawal tombstone")
    finally:
        db.close()
    try:
        fresh.reopen(job)
    except ValueError as ex:
        need(str(ex) == "absent or withdrawn", "unexpected post-withdrawal failure")
    else:
        raise ValueError("withdrawn output visible")
    result.update(tombstone_verified=True,read_after_withdrawal="REFUSED")


def complete(approval, check, home, identity, result):
    from ops.g1_successor import driver
    from ops import g1_publication_authority as auth
    from ops.g1_publication_source import Fixture
    from ops.g1_publication_trial import adapter
    from ops.model_publication import ledger
    release = rehearsal_release(approval, identity)
    recipe, model = approval["recipe"], approval["model"]
    result.update(step="capacity",model=model,recipe=recipe,release=release)
    driver.headroom(driver.cpu.MEMORY[model])
    result["step"] = "fixture"
    fixture = Fixture(recipe)
    try:
        with fixture:
            source = adapter.TypedSource(fixture.job,recipe,fixture.audit,expected_sha256=fixture.audit_sha256)
            binding = driver.c.bind(fixture.job,recipe,source(fixture.job))
            result.update(audit_sha256=source.sha256,step="prepare")
            def live():
                return check() and fixture.stopped() is False

            # The host signs off only on the exact authenticated fixture.
            need(live(), "inactive fixture")
            with auth.session(approval,check,binding=binding,audit_sha256=source.sha256,release=release) as lease:
                store = ledger.Ledger(home,reopen=source,authority=lease.authority,fence=lease.fence)
                result["step"] = "gateway"
                with driver.service(lease.lease,mode="complete") as service:
                    trial = adapter.Trial(store, fixture.job, recipe, model=model,day=lease.day,
                                          endpoint=service.endpoint,release=release,endorse=lease.endorse)
                    lease.bind(trial)
                    need(live(), "source stopped")
                    result.update(step="stage",model_calls="UNCONFIRMED")
                    stage = service.stage(fixture,trial)
                    result.update(model_calls=1,stage=stage,trace=service.trace,refusal=service.refusal)
                result.update(step="cleanup",teardown=service.teardown)
                need(live() and service.refusal["status"] == "REFUSED"
                     and service.trace["backend_requests"] == 1 and service.trace["other_backend_requests"] == 0,
                     "missing negative control")
                lease.allow_delivery(stage,service.trace,service.teardown)
                publication(store,stage,lease,fixture,home,result)
                result["authority"] = lease.result()
    finally:
        result["notes"] = fixture.evidence
    facts = fixture.evidence
    n = 1 if recipe == "harbor-compare" else 2
    need(facts["accepted_jobs"] == facts["receipts"] == n and facts["sealed_files"] == n*5
         and facts["originals_unchanged"] is True and facts["cleaned"] is True
         and facts["children"] == 3 and facts["restarts"] == 2 and facts["model_calls"] == 0,
         "incomplete Notes recovery")


def main(argv):
    source = inputs()
    if argv == ["--fingerprint"]:
        print("source_sha256",fingerprint(source))
        return
    if len(argv) == 2 and argv[0] == "--check":
        # This value must be obtained from the reviewed program inventory.
        need(argv[1] == fingerprint(source), "different sources")
        identity = load_runtime(source)
        need(inputs() == source, "source drift")
        print("review_sha256", fingerprint(identity))
        return
    need(len(argv) == 3 and argv[0] in ("--verify","--run"), "unknown operation")
    command,target,token = argv
    approval = read_approval(token,target)
    need(approval["source_sha256"] == fingerprint(source), "review changed")
    snapshot(approval["base"])
    identity = load_runtime(source)
    need(fingerprint(identity) == approval["review_sha256"] and source == inputs(), "evidence changed")
    if target != "rehearse":
        rehearsal_release(approval,identity)
    key = fingerprint([approval["review_sha256"],target])
    need(not os.path.lexists(WORK/("publication-"+key)) and not os.path.lexists(LOCK), "spent or occupied")
    if command == "--verify":
        print("VERIFIED",target,key)
        return
    with reserve(target,approval,source,token) as (home, check):
        result = dict(schema="g1-developer-trial-v1", mode=approval["mode"], trial=target,
                      review_base=approval["base"], review_sha256=approval["review_sha256"],
                      started=datetime.now(timezone.utc).isoformat(), evidence=identity,
                      approval_sha256=token, result="FAIL", step="initial", model_calls=0, **HOLD)
        try:
            need(check(), "initial guard")
            if target == "rehearse":
                rehearse(approval,check,result)
            else:
                complete(approval,check,home,identity,result)
            from ops import g1_dispatch
            need(check() and g1_dispatch.verify_evidence() == LEGACY, "final guard")
            result.update(step="done",result="PASS")
        except BaseException as error:
            # Preserve which predicate stopped the run without model text,
            # job content, host paths or gateway diagnostics.
            frames, tb = [], error.__traceback__
            while tb:
                path = Path(tb.tb_frame.f_code.co_filename)
                if path.is_absolute() and path.is_relative_to(ROOT):
                    name = path.relative_to(ROOT).as_posix()
                    if name in PROGRAMS:
                        frames.append([name,tb.tb_lineno])
                tb = tb.tb_next
            result.update(problem=type(error).__name__, location=frames[-10:])
            raise
        finally:
            result["ended"] = datetime.now(timezone.utc).isoformat()
            record(home/"evidence.json",result)
    print("PASS", target, key, digest(file(home/"evidence.json")))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception as exc:
        print("REFUSED",type(exc).__name__,file=sys.stderr)
        sys.exit(2)
