"""Volatile authority for one independently approved, disposable fixture trial.

Only the isolated host imports this after it has matched the reviewed inventory.
The Ledger, endpoint, responder and controller cannot create a usable lease.
No grants are reconstructed from a job, database, response or model text.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import re
import threading
import time

from ops.model_publication import contracts as c

need = c.need
STEPS = {"rehearse": ("start", "ready", "rehearse", "finished"),
         "complete": ("start", "ready", "invoke", "grant", "launch", "finished")}
ACTIVE = {}
LOCK = threading.RLock()


class Lease:
    """Opaque handle. Only handles in the issuing host's live registry work."""
    __slots__ = ()


def _day():
    return datetime.now(timezone.utc).date()


def _same(value, expected):
    need(type(value) is dict and c.wire(value) == c.wire(expected), "changed invocation scope")


def _clean(record):
    need(type(record) is dict and record.get("tree_gone") is True and record.get("port_closed") is True
         and record.get("scratch_removed") is True and record.get("key_in_files") is False,
         "incomplete teardown")


def validate(lease, phase, scope):
    with LOCK:
        need(type(lease) is Lease and lease in ACTIVE, "unissued or expired lease")
        return ACTIVE[lease]._advance(phase, scope)


class _Session:
    def __init__(self, approval, guard, *, binding, audit_sha256, release):
        self.owner = threading.current_thread()
        self.endpoint_worker = None
        self.lease, self._guard = Lease(), guard
        self.day = _day()
        self.mode = approval["mode"]
        self.sequence = STEPS[self.mode]
        self.approval = c.canonical(c.wire(approval), 2048)
        fields = {"mode", "review_sha256", "base", "source_sha256"}
        if self.mode == "complete":
            fields.update(("model", "recipe", "rehearsal_sha256"))
        need(self.approval.keys() == fields and callable(guard)
             and re.fullmatch("[0-9a-f]{40}", approval["base"])
             and c.valid_hash(approval["review_sha256"]) and c.valid_hash(approval["source_sha256"]),
             "invalid trial approval")
        self.binding = binding
        if self.mode == "complete":
            need(type(binding) is c.Binding and binding.recipe == approval["recipe"]
                 and binding.recipe in c.RECIPES and approval["model"] in c.MODELS
                 and c.valid_hash(audit_sha256) and c.valid_hash(approval["rehearsal_sha256"]),
                 "unreviewed job")
            c.checked_job(binding.job)
            _same(release, dict(base=approval["base"], evidence_sha256=approval["review_sha256"],
                                rehearsal_sha256=approval["rehearsal_sha256"]))
            self.invoke = dict(model=approval["model"], day=self.day.isoformat(), recipe=binding.recipe,
                               job=binding.job, binding_sha256=binding.sha256, request_id=binding.request_id,
                               audit_sha256=audit_sha256, release=c.canonical(c.wire(release), 512))
        else:
            need(binding is audit_sha256 is release is None, "rehearsal carried authority")
            self.invoke = None
        self.deadline = time.monotonic_ns() + (1800 if self.invoke else 1200) * 10**9
        self.scope = dict(mode=self.mode)
        self.consent = c.digest(dict(approval=self.approval, invocation=self.invoke,
                                     purpose="local synthetic fixture, one result, erase after readback",
                                     scope="g1-authority-v1"))
        self.phase, self.closed = None, False
        self.manifest = self.route = self.visible = None
        self.steps = []

    def _active(self):
        try:
            need(not self.closed and ACTIVE.get(self.lease) is self and _day() == self.day
                 and time.monotonic_ns() < self.deadline and self._guard() is True
                 and time.monotonic_ns() < self.deadline and _day() == self.day, "revoked, stopped or expired")
        except BaseException:
            self.closed = True
            raise

    def _host(self):
        need(self.owner is threading.current_thread(), "foreign controller")

    def _advance(self, phase, scope):
        # The registry lock serializes transitions with revocation and commit.
        try:
            self._active()
            i = len(self.steps)
            need(type(phase) is str and i < len(self.sequence) and phase == self.sequence[i],
                 "out of sequence")
            if phase in ("grant", "launch"):
                current = threading.current_thread()
                need(current is not self.owner, "grant on controller thread")
                if phase == "grant":
                    self.endpoint_worker = current
                need(current is self.endpoint_worker, "changed endpoint worker")
            else:
                self._host()
            expected = dict(self.scope)
            if phase == "ready":
                endpoint = scope.get("endpoint")
                need(type(endpoint) is str and re.fullmatch(r"http://127\.0\.0\.1:40[1-9][0-9]/v1", endpoint),
                     "nonlocal gateway")
                expected["endpoint"] = endpoint
            elif phase == "invoke":
                need(self.manifest is not None, "unbound trial")
                expected.update(self.invoke)
            elif phase == "grant":
                decision = scope.get("decision_sha256")
                need(c.valid_hash(decision), "invalid decision")
                expected.update(manifest_sha256=self.manifest, decision_sha256=decision)
            elif phase == "launch":
                need(self.route is not None, "missing verified launch observation")
                expected.update(worker_sha256=self.route.worker_sha256,
                                launch_decision_sha256=self.route.decision_sha256)
            _same(scope, expected)
            self.scope, self.phase = expected, phase
            self.steps.append([phase, c.digest(expected)])
            return True
        except BaseException:
            self.closed = True
            raise

    def bind(self, trial):
        from ops.g1_publication_trial.adapter import Trial
        with LOCK:
            self._active()
            self._host()
            need(self.mode == "complete" and type(trial) is Trial and self.phase == "ready"
                 and self.manifest is None and trial.binding == self.binding and trial._day == self.day
                 and trial._endpoint == self.scope["endpoint"] and trial._model == self.invoke["model"]
                 and trial._endorse == self.endorse and trial._manifest["mode"] == "complete"
                 and trial._manifest["model_sha256"] == c.MODELS[trial._model], "unapproved trial")
            _same(trial._manifest["release"], self.invoke["release"])
            self.manifest = c.digest(trial._manifest)

    def endorse(self, binding, route):
        with LOCK:
            self._active()
            need(threading.current_thread() is self.endpoint_worker and self.phase == "grant"
                 and self.route is None and type(binding) is c.Binding and binding == self.binding
                 and type(route) is c.Route and route.model == self.invoke["model"] and route.day == self.day
                 and route == c.Route(**c.route_inputs(binding, route.model, route.worker_sha256,
                                                       route.decision_sha256, self.day)),
                 "wrong launch observation")
            self.route = route
            return self.authority("stage", binding)

    def authority(self, action, binding):
        with LOCK:
            self._active()
            need(type(binding) is c.Binding and binding == self.binding and self.route is not None
                 and type(action) is str, "unbound publication")
            if action == "stage":
                need(self.visible is None and
                     ((self.phase == "grant" and threading.current_thread() is self.endpoint_worker)
                      or (self.phase == "finished" and threading.current_thread() is self.owner)),
                     "unverified staging")
            else:
                self._host()
                need(self.phase == "finished" and self.visible == action and action in ("read","withdraw","deliver"),
                     "no live publication authority")
            return c.Permit(action, binding.sha256, self.route, 1, self.deadline, self.consent,
                            True, action == "withdraw")

    @contextmanager
    def fence(self, job):
        with LOCK:
            self._active()
            self._host()
            need(self.binding is not None and job == self.binding.job and self.phase == "finished", "wrong job")
            yield

    def allow_delivery(self, stage, trace, teardown):
        with LOCK:
            self._active()
            self._host()
            _clean(teardown)
            need(self.visible is None and self.mode == "complete" and self.phase == "finished" and
                 self.route is not None and stage["binding_sha256"] == self.binding.sha256
                 and stage["manifest_sha256"] == self.manifest
                 and stage["decision_sha256"] == self.scope["decision_sha256"]
                 and stage["launch_decision_sha256"] == self.route.decision_sha256
                 and stage["worker_sha256"] == self.route.worker_sha256
                 and stage["trace_sha256"] == c.digest(trace) and c.valid_hash(stage["stage_sha256"])
                 and stage["stage_permit_sha256"] == self.authority("stage", self.binding).sha256
                 and stage["release_sha256"] == c.digest(self.invoke["release"])
                 and stage["model_sha256"] == self.route.model_sha256 == trace["artifact_sha256"]
                 and all(c.valid_hash(stage[k]) and trace[k] == stage[k]
                         for k in ("answer_sha256", "input_sha256", "output_sha256"))
                 and c.wire({k: stage[k] for k in c.HOLD}) == c.wire(c.HOLD), "stage identity")
            self.visible = "deliver"

    def next_permission(self, action):
        with LOCK:
            self._active()
            self._host()
            need((self.visible, action) in (("deliver", "read"), ("read", "withdraw"), ("withdraw", "erased")),
                 "wrong permission transition")
            self.visible = action

    def result(self):
        with LOCK:
            self._active()
            self._host()
            need(self.phase == "finished" and
                 (self.visible == "erased" if self.mode == "complete" else self.visible is None),
                 "incomplete authority lifecycle")
            return dict(scope_sha256=c.digest(self.scope), consent_sha256=self.consent,
                        steps=[x[:] for x in self.steps], erased=self.visible == "erased")


@contextmanager
def session(approval, guard, *, binding=None, audit_sha256=None, release=None):
    """One trusted host controller per interpreter. No IPC issuance API."""
    from ops import g1_publication_host as host
    need(host.attested(approval, guard) is True, "unreviewed host")
    live = _Session(approval, guard, binding=binding, audit_sha256=audit_sha256, release=release)
    with LOCK:
        need(not ACTIVE, "only one authority session")
        ACTIVE[live.lease] = live
    try:
        live._active()
        yield live
        live.result()
    finally:
        with LOCK:
            live.closed = True
            ACTIVE.pop(live.lease)
