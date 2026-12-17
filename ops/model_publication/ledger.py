"""Single-delivery developer output, subordinate to a trusted controller. No model dispatch."""
from contextlib import closing, contextmanager, nullcontext
import os
from pathlib import Path
import sqlite3
import stat
import time

from .contracts import (Binding, Completion, Permit, Publication, Route, RECIPES, HOLD,
                        bind, canonical, checked_job, digest, need, route_inputs, sha,
                        source_inputs, valid_hash, verify_answer, verify_permit, wire)

ROOT = Path(__file__).resolve().parents[2]
SCRATCH = Path("D:/hive-work/genesis-checks-1217")
DATABASE = "g1-publication.sqlite3"
APP_ID = 0x47503146
TABLE = """CREATE TABLE publication (
    identity TEXT PRIMARY KEY,
    state TEXT NOT NULL CHECK(state IN ('staged', 'delivered', 'withdrawn')),
    body BLOB,
    markdown TEXT,
    receipt BLOB,
    CHECK((state='withdrawn' AND body IS NULL AND markdown IS NULL AND receipt IS NULL)
       OR (state!='withdrawn' AND body IS NOT NULL AND markdown IS NOT NULL
           AND ((state='staged' AND receipt IS NULL) OR (state='delivered' AND receipt IS NOT NULL))))
) STRICT, WITHOUT ROWID"""


def identity(job):
    return digest(["g1-publication-v1", checked_job(job)])


def _receipt(body, markdown):
    value = canonical(body, 8192)
    permit, binding = value["permission"], value["binding"]
    route = permit["route"]
    return wire(dict(schema="g1-developer-delivery-v1", stage_sha256=sha(body),
                     artifact_sha256=sha(markdown.encode("utf8")), acceptances=1,
                     job_sha256=identity(binding["job"]), binding_sha256=digest(binding),
                     source_sha256=binding["source_sha256"], notes_sha256=binding["notes_sha256"],
                     request_id=binding["request_id"], answer_sha256=value["answer_sha256"],
                     model_sha256=route["model_sha256"], worker_sha256=route["worker_sha256"],
                     decision_sha256=route["decision_sha256"], prompt_sha256=route["prompt_sha256"],
                     generation=permit["generation"], consent_sha256=permit["consent_sha256"],
                     stage_permit_sha256=digest(permit),
                     delivery_permit_sha256=digest(permit | {"action": "deliver"}), **HOLD))


def _body(binding, permit_inputs, answer, markdown):
    value = dict(binding=binding.inputs(), packet=binding.packet.decode("ascii"),
                 permission=permit_inputs, answer=answer.decode("ascii"),
                 answer_sha256=sha(answer), artifact_sha256=sha(markdown.encode("utf8")))
    body = wire(value)
    need(len(body) <= 8192, "stage size")
    return body


def _stored(row, job):
    """Read data only. The stored permission can never authorize a transition."""
    need(row is not None and row["state"] in ("staged", "delivered"), "absent or withdrawn")
    try:
        return _decode(row, job)
    except (KeyError, IndexError, TypeError, AttributeError, RecursionError, ValueError):
        raise ValueError("damaged publication") from None


def _decode(row, job):
    value = canonical(row["body"], 8192)
    info = value["binding"]
    need(info["job"] == job and info["recipe"] in RECIPES, "job scope")
    binding = Binding(job, info["recipe"], info["request_id"], info["notes_sha256"],
                      info["source_sha256"], value["packet"].encode("ascii"))
    need(info == binding.inputs() and binding.sha256 == value["permission"]["binding_sha256"]
         and value["permission"]["action"] == "stage" and value["permission"]["allowed"] is True
         and value["permission"]["withdrawn"] is False, "stored identity")
    need(value["artifact_sha256"] == sha(row["markdown"].encode("utf8"))
         and value["answer_sha256"] == sha(value["answer"].encode("ascii")), "staged digest")
    if row["state"] == "delivered":
        need(row["receipt"] == _receipt(row["body"], row["markdown"]), "delivery digest")
    return binding, value


class Ledger:
    """The host supplies trusted callables, never model-controlled instructions."""

    def __init__(self, profile, *, reopen, authority, fence=None):
        need(isinstance(profile, Path) and profile.is_absolute() and profile.is_relative_to(SCRATCH)
             and profile != SCRATCH and callable(reopen) and callable(authority)
             and (fence is None or callable(fence)), "isolated profile")
        self.fence = fence if fence is not None else lambda _job: nullcontext()
        self.home = profile
        self.db = profile / DATABASE
        self.open_notes, self.authority = reopen, authority
        self.origin, self.file = self.home.lstat(), None
        with self._transaction(initialize=True):
            pass

    def _guard(self):
        need(self.home.resolve(strict=True) == self.home and stat.S_ISDIR(self.origin.st_mode)
             and os.path.samestat(self.origin, self.home.lstat()), "profile replaced")
        for folder in (ROOT, ROOT/"ledger/overseer", ROOT/"runtime", Path(__file__).resolve().parent,
                       SCRATCH, self.home.parent, self.home):
            need(not os.path.lexists(folder/"STOP"), "STOP")
        for name in (DATABASE, DATABASE+"-journal", DATABASE+"-wal", DATABASE+"-shm"):
            target = self.home/name
            if os.path.lexists(target):
                try:
                    st = target.lstat()
                    need(name in (DATABASE, DATABASE+"-journal") and stat.S_ISREG(st.st_mode)
                         and st.st_nlink == 1 and target.resolve(strict=True) == target
                         and st.st_size <= 4 << 20, "database boundary")
                except FileNotFoundError:
                    # A peer can finish its COMMIT between the directory and
                    # identity checks. Only the rollback journal is transient.
                    need(name == DATABASE+"-journal" and not os.path.lexists(target), "profile changed")
        if self.file is not None:
            need(os.path.samestat(self.file, self.db.lstat()), "database replaced")

    @contextmanager
    def _transaction(self, initialize=False):
        self._guard()
        with closing(sqlite3.connect(self.db, timeout=5, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("PRAGMA synchronous=FULL")
            need(db.execute("PRAGMA journal_mode").fetchone()[0] == "delete", "rollback journal required")
            db.execute("BEGIN IMMEDIATE")
            try:
                self._guard()
                app = db.execute("PRAGMA application_id").fetchone()[0]
                schema = list(db.execute("SELECT type,name,sql FROM sqlite_schema"))
                if initialize and app == 0 and not schema:
                    db.execute(TABLE)
                    db.execute(f"PRAGMA application_id={APP_ID}")
                else:
                    need(app == APP_ID and [tuple(x) for x in schema] == [("table", "publication", TABLE)],
                         "unexpected database")
                if initialize:
                    self.file = self.db.lstat()
                yield db
                if initialize:
                    self._guard()
                    db.commit()
                elif db.in_transaction:
                    # A read-only operation can return without a fence. No
                    # publication write is ever implicitly committed here.
                    need(db.total_changes == 0, "unfenced transition")
                    self._guard()
            finally:
                if db.in_transaction:
                    db.rollback()

    @staticmethod
    def _row(db, job):
        return db.execute("SELECT * FROM publication WHERE identity=?", (identity(job),)).fetchone()

    def _permit(self, action, binding):
        self._guard()
        response = self.authority(action, binding)
        return verify_permit(action, binding, response, time.monotonic_ns())

    def _refresh(self, binding):
        opened = self.open_notes(binding.job)
        need(bind(binding.job, binding.recipe, opened) == binding, "stale input")
        return opened

    def _commit(self, db, binding, permit):
        # The host must serialize lease and consent changes with this fence.
        # Never use the database as a substitute for a current authority check.
        committed = False
        with self.fence(binding.job):
            if permit.action != "withdraw":
                self._refresh(binding)
            need(self._permit(permit.action, binding) == permit, "changed authority")
            self._guard()
            need(time.monotonic_ns() < permit.deadline_ns, "lost lease")
            db.commit()
            committed = True
        need(committed, "suppressed commit error")

    def prepare(self, job, recipe):
        checked_job(job)
        need(type(recipe) is str and recipe in RECIPES, "unsupported fixture")
        with self._transaction() as db:
            row = self._row(db, job)
            need(row is None or row["state"] != "withdrawn", "withdrawn")
            # The controller owns permission to open the underlying Notes artifact.
            binding = bind(job, recipe, self.open_notes(job))
            if row is not None:
                need(_stored(row, job)[0] == binding, "job changed")
        return binding

    def stage(self, binding, completion):
        """Verify in full, persist privately and return only the stage digest."""
        need(type(binding) is Binding and type(completion) is Completion, "typed host completion")
        checked_job(binding.job)
        need(binding.recipe in RECIPES and type(completion.generation) is int
             and valid_hash(completion.request_id) and valid_hash(completion.decision_sha256)
             and valid_hash(completion.stage_permit_sha256), "completion fields")
        with self._transaction() as db:
            row = self._row(db, binding.job)
            need(row is None or row["state"] != "withdrawn", "withdrawn")
            permit = self._permit("stage", binding)
            need(completion.request_id == binding.request_id and completion.generation == permit.generation
                 and completion.decision_sha256 == permit.route.decision_sha256
                 and completion.stage_permit_sha256 == permit.sha256, "stale or foreign completion")
            opened = self._refresh(binding)
            markdown = verify_answer(binding, opened, completion.answer)
            body = _body(binding, permit.inputs(), completion.answer, markdown)
            key = identity(binding.job)
            if row is None:
                db.execute("INSERT INTO publication VALUES(?,'staged',?,?,NULL)", (key, body, markdown))
            else:
                old, record = _stored(row, binding.job)
                prior = record["permission"]
                need(old == binding and prior["consent_sha256"] == permit.consent_sha256, "changed scope")
                if row["body"] != body or row["markdown"] != markdown:
                    need(row["state"] == "staged" and type(prior["generation"]) is int and
                         prior["generation"] < permit.generation, "conflicting attempt")
                    db.execute("UPDATE publication SET body=?,markdown=? WHERE identity=?", (body, markdown, key))
            self._commit(db, binding, permit)
        return sha(body)

    def _result(self, job, action, expected_stage=None):
        need(action in ("deliver", "read"), "unsupported publication action")
        checked_job(job)
        with self._transaction() as db:
            row = self._row(db, job)
            binding, stored = _stored(row, job)
            if expected_stage is not None:
                need(sha(row["body"]) == expected_stage, "stage superseded")
            if action == "read":
                need(row["state"] == "delivered", "not delivered")
            permit = self._permit(action, binding)
            original = permit.inputs() | {"action": "stage"}
            if action == "read":
                # A new read grant can outlive the write lease, with the same scope.
                original["deadline_ns"] = stored["permission"]["deadline_ns"]
            need(wire(original) == wire(stored["permission"]), "different permission or lease")
            answer = stored["answer"].encode("ascii")
            markdown = verify_answer(binding, self._refresh(binding), answer)
            need(row["markdown"] == markdown and row["body"] == _body(binding, original, answer, markdown),
                 "publication differs")
            receipt = _receipt(row["body"], markdown)
            new = row["state"] == "staged"
            if new:
                need(action == "deliver", "private stage")
                changed = db.execute("UPDATE publication SET state='delivered',receipt=? "
                                     "WHERE identity=? AND state='staged'", (receipt, identity(job)))
                need(changed.rowcount == 1, "delivery conflict")
            self._commit(db, binding, permit)
        return Publication(markdown, receipt, new)

    def deliver(self, job):
        return self._result(job, "deliver")

    def publish(self, binding, completion):
        stage_sha = self.stage(binding, completion)
        return self._result(binding.job, "deliver", stage_sha)

    def reopen(self, job):
        return self._result(job, "read")

    def withdraw(self, job):
        """After an authorized withdrawal, keep only an irreversible job-hash tombstone."""
        checked_job(job)
        with self._transaction() as db:
            row = self._row(db, job)
            if row is not None and row["state"] == "withdrawn":
                return False
            binding, stored = _stored(row, job)
            permit = self._permit("withdraw", binding)
            previous = stored["permission"]
            need(permit.consent_sha256 == previous["consent_sha256"]
                 and permit.generation >= previous["generation"]
                 and permit.route.inputs() == previous["route"], "withdrawal scope")
            db.execute("UPDATE publication SET state='withdrawn',body=NULL,markdown=NULL,receipt=NULL "
                       "WHERE identity=?", (identity(job),))
            self._commit(db, binding, permit)
        return True
