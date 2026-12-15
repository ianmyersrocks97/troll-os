"""One Pantheon work order. Its document delivery checkpoint lives in the same HIVE Store."""
from contextlib import closing, contextmanager
import ctypes
import json
import os
from pathlib import Path
import re
import secrets
import time
from threading import local

from hive import pantheon_runtime as pan, task_control, work_orders, operator_runtime, pantheon_operators
from hive.storage import Store
from scaffold.runner import file_primitives as files, genie_documents as doc, stage_receipt as stage
from scaffold.runner.genie_documents import sha, digest, read, require, encode
from scaffold.durable import receipt_effect

STOP = doc.ROOT / "ledger/overseer/STOP"
APP = (doc.ROOT / "scaffold/workspace/genie.py", Path(__file__), Path(doc.__file__))
CONSENT = "offline-project-documents-v1"
WORKER_SECONDS = 90  # W05 owner bound. Pantheon still enforces 40 active seconds.
FINAL = {"ACCEPTED", "CANCELLED", "WITHDRAWN", "PARKED"}
BUSY = {"CLAIMED", "STAGED"}
LEGAL = {
    "QUEUED": {"CLAIMED", "HELD", "CANCELLED", "WITHDRAWN"},
    "HELD": {"QUEUED", "CANCELLED", "WITHDRAWN"},
    "CLAIMED": {"CLAIMED", "STAGED", "HELD", "CANCELLED", "WITHDRAWN", "PARKED"},
    "STAGED": {"STAGED", "CLAIMED", "ACCEPTED", "HELD", "CANCELLED", "WITHDRAWN", "PARKED"},
    "ACCEPTED": {"WITHDRAWN"}, "CANCELLED": {"WITHDRAWN"}, "PARKED": {"WITHDRAWN"},
    "WITHDRAWN": set(),
}


def version():
    return digest([sha(read(p).replace(b"\r\n", b"\n")) for p in APP])


def plan(name):
    require(name in doc.SOURCES, "unknown fixture")
    capabilities = [
        dict(id="hive:cap:C07", adapter=doc.TOOL, digest=pantheon_operators.tool_metadata(doc.TOOL)["spec_sha256"],
             inputs="schema:rank_candidates@v1", outputs="schema:ranked_evidence@v1", verifier=doc.CHECK),
        dict(id="HIVE-049", adapter="genie_documents", digest=sha(read(Path(doc.__file__)).replace(b"\r\n", b"\n")),
             inputs="genie-evidence-v1", outputs="md+static-html-v1", verifier="genie_documents.verify"),
        dict(id="HIVE-023", adapter="file_pack", digest=sha(read(Path(files.__file__))),
             inputs="sorted-manifest-v1", outputs="canonical-zip-v1", verifier="file_primitives._unpack"),
    ]
    for c in capabilities:
        c.update(version=1, devices=["Windows local"], rights="project fixtures", permission=CONSENT,
                 resources="CPU only / 20 MiB", cancel="stop at barrier", probe="pins + Pantheon support",
                 fallback="open verified result only", rollback="W15 desk")
    inputs = {row[0]: row[1] for row in doc.SOURCES[name]}
    binding = dict(recipe=name, plan_version=1, inputs=inputs, capabilities=capabilities, scope=CONSENT,
                   chunker="utf8-lines-v1", embedder=None, attention=None, dimensions=None)
    return dict(binding, intent=digest(binding), application=version())


def awake(home):
    require(not any(os.path.lexists(p) for p in (STOP, doc.ROOT / "STOP", home / "STOP", home / "state/STOP")),
            "STOP")


def publish(source, target, check):
    """Same-volume create-only move with write-through. Never replace someone else's bytes."""
    move = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
    move.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong]
    for wait in (0, .02, .08, .2):
        if wait:
            time.sleep(wait)
        check()
        if move("\\\\?\\" + str(source), "\\\\?\\" + str(target), 8):
            return
        err = ctypes.get_last_error()
        if err not in (32, 33):
            break
    raise ctypes.WinError(err)


def create(path, raw, check):
    if os.path.lexists(path):
        require(read(path) == raw, "conflicting bytes")
        return
    temp = path.with_name("pending-" + sha(raw))
    check()
    if os.path.lexists(temp):
        require(read(temp) == raw, "torn private write, review required")
    else:
        with temp.open("xb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
    publish(temp, path, check)


class Journey:
    def __init__(self, home, host):
        self.home, self.host, self.state = home, host, home / "state"
        self.thread = local()

    @contextmanager
    def store(self):
        """Reuse the native Store within a single synchronous step, never across DBOS threads."""
        if hasattr(self.thread, "store"):
            yield self.thread.store
            return
        with closing(Store(self.state)) as store:
            self.thread.store = store
            try:
                yield store
            finally:
                del self.thread.store

    def view(self, jid, full=False):
        with self.store() as s:
            return pan.inspect_bound(s, jid) if full else pan.status(s, jid)

    def guard(self):
        awake(self.home)

    def allow(self, op, path, key):
        self.guard()
        require(path.is_relative_to(self.home) and path.resolve() == path, "destination denied")
        grant = stage.Grant("HX-W28", op, path, key, time.time_ns() + 10_000_000_000)
        self.host._check(grant)
        self.host._permit(grant)
        self.host._check(grant)
        return grant

    def ids(self):
        self.guard()
        if not self.state.exists():
            return []
        with self.store() as s:
            return [row["job_id"] for row in pan.list_bound(s)]

    def submit(self, name):
        spec = plan(name)
        for prior in self.ids():
            rec = self.get(prior)
            if rec["spec"]["recipe"] == name:
                require(not rec.get("tombstone"), "cancelled or withdrawn fixture")
                require(rec["spec"] == spec, "workflow or capability version changed")
        path = self.home / ("inputs-" + name)
        docs, payloads = doc.prepare(name, path)
        check = lambda: self.allow("submit", path, spec["intent"])
        check()
        path.mkdir(exist_ok=True)
        for i, data in enumerate(payloads, 1):
            create(path / pan.input_name(i), data, check)
        require(sorted(p.name for p in path.iterdir()) == ["step-1.input.json", "step-2.input.json"], "input scope")
        check()
        ack = pan.submit(self.state, *docs, intent_id=spec["intent"])
        jid = ack["job_id"]
        with self.store() as s, operator_runtime._txn(s):
            record = s.get("genie/" + jid)
            if not record:
                folder = self.home / jid
                check()
                folder.mkdir(exist_ok=True)
                db = folder / "dbos.sqlite"
                create(db, b"", check)
                stat = db.stat()
                record = dict(job=jid, spec=spec, state="QUEUED", next_action="rank", requirement_revision=1,
                              database=[stat.st_dev, stat.st_ino], attempt=0, generation=0, lease=None,
                              payloads=[sha(x) for x in payloads],
                              deadline=time.time()+86400, committed=False, artifact=None, checkpoint="submitted")
                s.commit_in_txn("genie/" + jid, job_id="delivery/" + jid, create=True, fence=None,
                                event_id="genie.submit." + jid, event_type="genie.submitted",
                                mutate=lambda r: r.update(record))
        require(self.get(jid)["spec"] == spec, "incompatible prior submission")
        return dict(job=jid, duplicate=ack["duplicate"], recipe=name)

    def get(self, jid):
        self.guard()
        require(type(jid) is str and re.fullmatch("wo-[a-f0-9]{16}", jid) and self.state.is_dir(), "unknown job")
        with self.store() as s:
            record = s.get("genie/" + jid)
            projection = s.project_job("delivery/" + jid)
            require(record and record["job"] == jid and not projection["gaps"]
                    and projection["record"] == record, "checkpoint missing or torn")
            return record

    def update(self, old, state, action, **changes):
        self.guard()
        jid = old["job"]
        with self.store() as s:
            if state not in LEGAL[old["state"]]:
                s.record_evidence("delivery/" + jid, "genie.refused", {"state":old["state"],"requested":state})
                raise ValueError("illegal transition")
            def change(row):
                require(row == {k:v for k,v in old.items() if k != "event_cursor"}, "stale checkpoint")
                row.update(changes, state=state, next_action=action)
            return s.commit_record("genie/" + jid, job_id="delivery/" + jid,
                                   event_id="genie." + secrets.token_hex(16), event_type="genie." + state.lower(),
                                   fence=dict(owner=(old["lease"] or {}).get("owner"), generation=(old["lease"] or {}).get("generation"),
                                              requirement_revision=1), mutate=change)["record"]

    def control(self, jid, action):
        rec = self.get(jid)
        target = {"hold":"HELD", "resume":"QUEUED", "cancel":"CANCELLED", "withdraw":"WITHDRAWN"}[action]
        if target == rec["state"] == "WITHDRAWN":
            return self.purge(rec)
        require(target in LEGAL[rec["state"]], "action unavailable")
        self.allow(action, self.home / jid, rec["spec"]["intent"])
        status = self.view(jid)
        held = status["controls"]["held_pause"]
        opts = dict(expected_revision=1)
        if action == "resume" and held:
            pan.resume(self.state, jid, pause_intent=held, **opts)
        elif action == "hold" and status["state"] != "VERIFIED":
            pan.halt(self.state, jid, intent_id=f"hold-{jid}-{rec['event_cursor']}", **opts)
        elif action in ("cancel", "withdraw") and status["state"] not in ("VERIFIED", "BLOCKED"):
            task_control.intent(self.state, dict(kind="cancel", task_id=jid, intent_id="stop-" + jid,
                                                reason="Operator " + action, **opts))
        rec = self.update(rec, target, {"hold":"resume", "resume":"recover"}.get(action, "none"),
                          lease=None, tombstone=action in ("withdraw", "cancel"), committed=False, artifact=None)
        return self.purge(rec) if rec["tombstone"] else dict(job=jid, state=target)

    def purge(self, rec):
        """Only exact generated bytes. Preserve user changes and unrelated files. Re-entrant after STOP."""
        jid, name = rec["job"], rec["spec"]["recipe"]
        require(rec.get("tombstone") and name in doc.SOURCES, "wrong cleanup scope")
        source = self.home / ("inputs-" + name)
        known = {source / pan.input_name(i): pin for i,pin in enumerate(rec["payloads"], 1)}
        for folder, members in rec.get("stages", {}).items():
            require(re.fullmatch("files-[a-f0-9]{16}", folder), "unknown stage")
            for filename, pin in members.items():
                require(filename in doc.FILES, "unknown report")
                known[self.home / folder / "source" / filename] = pin
                known[self.home / jid / "saved" / filename] = pin
        known.update({p.with_name("pending-" + pin):pin for p,pin in known.items()})
        removed, preserved = [], []
        for path, pin in known.items():
            if not os.path.lexists(path):
                continue
            if sha(read(path)) != pin:
                preserved.append(path.name)
                continue
            self.allow("withdraw", path, rec["spec"]["intent"])
            require(sha(read(path)) == pin, "modified during withdrawal")
            path.unlink()
            removed.append(path.name)
        return dict(job=jid, state=rec["state"], removed=removed, preserved=preserved)

    def healthy(self, rec):
        self.guard()
        require(rec["spec"] == plan(rec["spec"]["recipe"]), "workflow or capability version changed")
        require(rec["spec"]["scope"] == CONSENT and not rec.get("tombstone"), "consent withdrawn")
        jid = rec["job"]
        db = self.home / jid / "dbos.sqlite"
        info = db.lstat()
        require([info.st_dev, info.st_ino] == rec["database"] and info.st_nlink == 1 and db.resolve() == db,
                "DBOS identity changed")
        status = self.view(jid)
        require(status["bound"] and not status["stale"] and status["state"] != "BLOCKED"
                and not any(status["controls"][k] for k in ("held_pause", "stop_file", "supervisor_pause"))
                and status["controls"]["desired_state"] == "RUNNING", "Pantheon stopped or blocked")
        return status

    def claim(self, rec):
        self.healthy(rec)
        require(rec["state"] in BUSY | {"QUEUED"} and time.time() < rec["deadline"], "job unavailable or expired")
        if rec["attempt"] >= 3:
            self.update(rec, "PARKED", "reconcile exhausted recoveries", lease=None)
            raise ValueError("recovery attempts exhausted")
        generation = rec["generation"] + 1
        lease = dict(owner=secrets.token_hex(16), generation=generation, until=time.monotonic()+WORKER_SECONDS+5,
                     wall_until=time.time()+WORKER_SECONDS+5)
        return self.update(rec, "CLAIMED", "continue DBOS", lease=lease, generation=generation, attempt=rec["attempt"]+1)

    def fence(self, ticket):
        rec = self.get(ticket["job"])
        require(rec["lease"] and rec["lease"] == ticket["lease"] and rec["spec"] == ticket["spec"]
                and rec["state"] in BUSY and rec["generation"] == ticket["generation"]
                and time.monotonic() < rec["lease"]["until"]
                and time.time() < min(rec["deadline"], rec["lease"]["wall_until"])
                and not rec.get("tombstone"), "stale lease or control")
        return rec


    def permit(self, ticket, operation, path):
        self.fence(ticket)
        self.allow(operation, path, ticket["spec"]["intent"])
        return self.fence(ticket)

    def summary(self, jid):
        rec = self.get(jid)
        return dict(job=jid, recipe=rec["spec"]["recipe"], state=rec["state"], action=rec["next_action"],
                    attempts=rec["attempt"], generation=rec["generation"], committed=rec["committed"],
                    digest=rec["artifact"], reason=rec.get("error"), step=self.view(jid)["cursor"])

    def accepted(self, rec):
        """Require native acceptance. A VERIFIED executor state alone never authorizes an output."""
        jid, name = rec["job"], rec["spec"]["recipe"]
        view = self.view(jid, full=True)
        require(view["bound"] and view["binding"]["intent_id"] == rec["spec"]["intent"]
                and view["canonical"]["state"] == "VERIFIED" and view["canonical"]["cursor"] == 2
                and not view["stale"] and not view["problems"] and view["acceptance"]["met"]
                and view["acceptance"]["verified"] and view["result"], "S05 acceptance unavailable")
        checks = view["verification"]["checks"]
        require(len(checks) == 2 and all(c["verifier"] == doc.CHECK and c["status"] == "valid"
                and c["outcome"] == "accepted" for c in checks), "S05 verdict unavailable")
        job = work_orders.inspect(self.state, jid)
        envs, gates = [], []
        for step, obs, effect in zip(job["steps"], view["steps"], view["effects"], strict=True):
            gate = effect["gate"]
            require(gate["ready"] and gate["policy_receipt"] == gate["expected_policy_receipt"]
                    and gate["decision"] == "allow" and obs["observation_ok"] and obs["verified_on_disk"],
                    "unauthorized observation")
            path = Path(step["accepted"])
            require(path.is_relative_to(self.state) and path.name == "envelope.json", "unexpected envelope")
            raw = read(path)
            require(sha(raw) == step["output_manifest"]["envelope.json"], "envelope drift")
            envs.append(json.loads(raw))
            gates.append(gate["policy_receipt"])
        with closing(Store(self.state)) as store:
            result = store.read_artifact(view["result"]["ref"])
            require(result["job_id"] == jid and result["binding_digest"] == view["binding"]["digest"]
                    and result["verification"] == checks and result["acceptance"] == view["acceptance"]
                    and sum(e["event_type"] == "pantheon.result_recorded" for e in store.iter_events(jid)) == 1,
                    "result integrity")
        return doc.passages(name, envs), dict(result=view["result"]["sha256"], permissions=gates,
                                                verdicts=[c["receipt_id"] for c in checks])

    def rank(self, ticket, number):
        cursor = self.healthy(ticket)["cursor"]
        jid = ticket["job"]
        self.permit(ticket, "lexrank", self.home / jid)
        if cursor < number:
            require(cursor == number-1, "unexpected step order")
            with self.store() as s:
                answer = pan.run(s, jid, max_steps=1)
            require(answer["run"]["advanced_steps"] == 1 and answer["run"]["model_calls"] == 0,
                    "native ranking unavailable " + str(answer["canonical"]["blocker"]))
            require(not answer["run"]["verification_errors"], "S05 unavailable")
        view = answer if cursor < number else self.view(jid, full=True)
        check = view["verification"]["checks"][number-1]
        require(check["status"] == "valid" and check["outcome"] == "accepted", "S05 refused ranking")
        rec = self.fence(ticket)
        self.update(rec, "CLAIMED", "rank" if number == 1 else "make", checkpoint="ranked-" + str(number))
        return check["receipt_id"]

    def stage(self, ticket, fault):
        jid, name = ticket["job"], ticket["spec"]["recipe"]
        rows, attestation = self.accepted(ticket)
        members = doc.render(name, jid, rows)
        scope = self.home / ("files-" + secrets.token_hex(8))
        folder = scope / "source"
        gate = lambda: self.permit(ticket, "stage", folder)
        rec = gate()
        self.update(rec, "CLAIMED", "make", stages={**rec.get("stages", {}),
                    scope.name:{n:sha(v) for n,v in members.items()}})
        gate()
        folder.mkdir(parents=True)
        if fault == "invalid":
            members["report.html"] += b"<script/>"
        for filename, raw in members.items():
            if fault == "disk" and filename == "report.html":
                raise OSError(28, "injected disk full")
            create(folder / filename, raw, gate)
        checked = {n:read(folder/n) for n in doc.FILES}
        require(doc.verify(name, jid, checked) == rows, "staged data mismatch")
        manifest = tuple((n, sha(checked[n])) for n in doc.FILES)
        request = dict(work_id="HX-W28", operation="file_pack", capability="HIVE-023", argument="")
        token = files.input_digest(scope, manifest, request)
        grant = stage.Grant("HX-W28", "file_pack", scope / "result", token, time.time_ns()+10_000_000_000)
        gate()
        result = self.host.bind_files(directory=scope, grant=grant, manifest=manifest)(request)
        require(isinstance(result, files.Result) and dict(files._unpack(result.value)) == checked, "pack refused")
        receipt = dict(work_id=jid, status="PASS", scope="project fixture", verdict=attestation,
                       routes_used=[doc.TOOL, "HIVE-049", "HIVE-023"], input_digest=ticket["spec"]["intent"],
                       artifact=sha(result.value), members=dict(manifest), application=ticket["spec"]["application"],
                       usage=dict(model_calls=0, paid_usd=0, input_tokens=None, output_tokens=None,
                                  unknowns=["registered subprocess does not meter tokens"]))
        gate()
        receipt_effect.write_once(folder / "receipt.json", receipt)
        proposal = dict(folder=scope.name, digest=sha(read(folder / "receipt.json")), artifact=receipt["artifact"])
        self.update(gate(), "STAGED", "publish", checkpoint="sealed", proposal=proposal)
        return proposal

    def inspect(self, rec, path, proposal):
        require(sorted(p.name for p in path.iterdir()) == sorted((*doc.FILES, "receipt.json")), "manifest changed")
        raw = read(path / "receipt.json")
        require(sha(raw) == proposal["digest"], "receipt changed")
        ok, _, receipt = receipt_effect.validate_text(raw.decode(), rec["job"])
        require(ok and receipt["status"] == "PASS" and receipt["input_digest"] == rec["spec"]["intent"]
                and receipt["application"] == rec["spec"]["application"], "wrong receipt")
        rows, attestation = self.accepted(rec)
        members = {n:read(path/n) for n in doc.FILES}
        require(receipt["verdict"] == attestation and receipt["members"] == {n:sha(v) for n,v in members.items()}
                and receipt["artifact"] == proposal["artifact"] == sha(files._pack(tuple(members.items())))
                and doc.verify(rec["spec"]["recipe"], rec["job"], members) == rows, "export drift")
        return rows, receipt

    def commit(self, ticket, proposal, fault):
        jid = ticket["job"]
        target = self.home / jid / "saved"
        rec = self.fence(ticket)
        require(proposal == rec["proposal"] and re.fullmatch("files-[a-f0-9]{16}", proposal["folder"]),
                "checkpoint mismatch")
        self.healthy(rec)
        if rec["state"] == "CLAIMED":
            rec = self.update(rec, "STAGED", "reconcile", checkpoint="recovered-seal")
        source = self.home / proposal["folder"] / "source"
        if not target.exists():
            self.inspect(rec, source, proposal)
            if fault == "before":
                os._exit(83)
            if fault == "stale":
                self.update(rec, "HELD", "resume", lease=None)
            publish(source, target, lambda: self.permit(ticket, "publish", target))
            if fault == "after":
                os._exit(84)
        self.permit(ticket, "reconcile", target)
        self.inspect(rec, target, proposal)
        return proposal["artifact"]

    def reopen(self, jid):
        rec = self.get(jid)
        require(rec["committed"] and rec["state"] == "ACCEPTED", "output unavailable " + rec["state"])
        self.healthy(rec)
        target = self.home / jid / "saved"
        self.allow("reopen", target, rec["spec"]["intent"])
        rows, receipt = self.inspect(rec, target, rec["proposal"])
        require(receipt["artifact"] == rec["artifact"] and self.get(jid) == rec, "changed while opening")
        return dict(job=jid, artifact=rec["artifact"], path=str(target), passages=rows, verdict=receipt["verdict"])


def execute(journey, ticket, fault):
    """One isolated DBOS owner per job. Tokens and current generation are never replayed as workflow inputs."""
    from dbos import DBOS, SetWorkflowID
    from dbos._serialization import DBOSPortableJSON
    jid = ticket["job"]
    folder = journey.home / jid
    journey.healthy(ticket)
    journey.permit(ticket, "workflow", folder)
    if fault == "pressure":
        raise ValueError("insufficient headroom")
    import psutil
    from scaffold.runner.resource_window import FLOORS, CEILINGS
    require(psutil.virtual_memory().available >= FLOORS["ram_free"]
            and psutil.disk_usage(str(folder)).free >= FLOORS["disk_free"]
            and psutil.cpu_percent(.2) < CEILINGS["cpu"], "insufficient CPU, RAM or disk headroom")
    if fault == "verifier":
        import sys
        def deny(event, args):
            if event == "open" and str(args[0]).endswith("pantheon-verifiers.yaml"):
                raise PermissionError("S05 verifier unavailable")
        sys.addaudithook(deny)

    DBOS(config=dict(name="genie-w28", application_version=ticket["spec"]["application"],
                     serializer=DBOSPortableJSON, enable_otlp=False, max_executor_threads=4,
                     system_database_url="sqlite:///" + (folder / "dbos.sqlite").as_posix()))

    @DBOS.step()
    def rank(number):
        with journey.store():
            return journey.rank(ticket, number)

    @DBOS.step()
    def seal():
        with journey.store():
            return journey.stage(ticket, fault)

    @DBOS.step()
    def deliver(proposal):
        with journey.store():
            return journey.commit(ticket, proposal, fault)

    @DBOS.workflow(max_recovery_attempts=2)
    def research(job_id, intent):
        require(job_id == jid and intent == ticket["spec"]["intent"], "wrong DBOS submission")
        rank(1)
        rank(2)
        return deliver(seal())

    DBOS.launch()
    try:
        workflows = DBOS.list_workflows()
        if not workflows:
            with SetWorkflowID(jid):
                handle = DBOS.start_workflow(research, jid, ticket["spec"]["intent"])
        else:
            require([w.workflow_id for w in workflows] == [jid], "foreign DBOS work")
            require(workflows[0].status not in ("ERROR", "CANCELLED", "MAX_RECOVERY_ATTEMPTS_EXCEEDED"),
                    "DBOS dead letter, review dependency")
            handle = DBOS.retrieve_workflow(jid)
        artifact = handle.get_result()
        rec = journey.fence(ticket)
        require(rec["proposal"]["artifact"] == artifact, "wrong DBOS result")
        journey.inspect(rec, folder / "saved", rec["proposal"])
        if rec["state"] == "CLAIMED":
            rec = journey.update(rec, "STAGED", "reconcile", checkpoint="DBOS complete")
        journey.permit(ticket, "accept", folder / "saved")
        journey.update(rec, "ACCEPTED", "open", checkpoint="committed", committed=True,
                       artifact=artifact, lease=None, error=None)
    finally:
        DBOS.destroy()
