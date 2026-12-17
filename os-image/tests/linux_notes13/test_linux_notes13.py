"""Controller tests on synthetic bytes and in-memory SQLite only."""
from contextlib import closing, nullcontext
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as c
import recovery as r


JID = "wo-" + "a" * 16
INTENT, VERSION = "b" * 64, "c" * 64
SEALS = [str(i) * 64 for i in range(1, 5)]
START = dict(job=JID, intent=INTENT, version=VERSION)
ARGS = json.dumps({"namedArgs": {}, "positionalArgs": [JID, INTENT]}, separators=(",", ":"))


def fixture_db(done=False):
    db = sqlite3.connect(":memory:")
    db.executescript("""
      CREATE TABLE workflow_status(workflow_uuid, name, application_version, application_name, serialization,
         status, executor_id, recovery_attempts, inputs, output, error, queue_name, parent_workflow_id,
         class_name, config_name);
      CREATE TABLE workflow_input(workflow_uuid, inputs);
      CREATE TABLE workflow_output(workflow_uuid, output, error);
      CREATE TABLE operation_outputs(workflow_uuid, function_id, function_name, serialization,
         output, error, child_workflow_id, application_name);
    """)
    db.execute("INSERT INTO workflow_status VALUES(?,?,?,?,?,?,?,?,NULL,NULL,NULL,NULL,NULL,NULL,NULL)",
               (JID, c.FLOW, VERSION, c.APP, "portable_json", "SUCCESS" if done else "PENDING",
                "local", 2 if done else 1))
    if done:
        db.execute("UPDATE workflow_status SET queue_name='_dbos_internal_queue'")
    db.execute("INSERT INTO workflow_input VALUES(?,?)", (JID, ARGS))
    for n, op in enumerate(c.OPS[:4 if done else 3]):
        db.execute("INSERT INTO operation_outputs VALUES(?,?,?,?,?,NULL,NULL,?)",
                   (JID, n + 1, op, "portable_json", json.dumps(SEALS[n]), c.APP))
    if done:
        db.execute("INSERT INTO workflow_output VALUES(?,?,NULL)", (JID, json.dumps(SEALS[3])))
    db.commit()
    return db


class Wire(unittest.TestCase):
    def test_packet(self):
        data = c.encode(START)
        self.assertEqual(c.read(BytesIO(data)), START)
        self.assertEqual(c.start(START), START)
        self.assertEqual(c.encode({**START}), data)

    def test_hostile_framing(self):
        for raw in (b"{}", b"", b"1\n", b'{"n":NaN}\n', b'{"x":1,"x":2}\n',
                    b'{"y":2, "x":1}\n', b'{"x":"\xff"}\n', b"[" * 9000 + b"\n"):
            with self.subTest(data=raw[:10]), self.assertRaises(ValueError):
                c.read(BytesIO(raw))

    def test_unknown_request(self):
        for key, value in (("job", "../x"), ("job", "wo-" + "A"*16), ("version", 1),
                           ("intent", None), ("command", "unused"), ("scope", "home")):
            with self.assertRaises(ValueError):
                c.start({**START, key: value})
        for value in ("compare", "checklist"):
            self.assertEqual(c.recipe(value), value)
        for value in ("compare\n", "", "../compare", "shell", True, [], None):
            with self.assertRaises(ValueError):
                c.recipe(value)

    def test_strict_steps(self):
        self.assertEqual(c.action({"step": "rank1"}, "rank1", None), "rank1")
        self.assertEqual(c.action({"step": "deliver", "proposal": SEALS[2]}, "deliver", SEALS[2]), "deliver")
        for packet in ({"step": "seal"}, {"step": "rank1", "path": "/"}, {"step": False},
                       {"step": "deliver", "proposal": SEALS[1]}):
            with self.assertRaises(ValueError):
                c.action(packet, "deliver", SEALS[2])


class Limits(unittest.TestCase):
    def test_guards(self):
        self.assertEqual(c.budget(2 << 30, 1 << 30, 84, 100)["cpu_busy"], 84)
        for args in ((1 << 30, 1 << 30, 10, 100), (2 << 30, (1 << 30)-1, 20, 100),
                     (2 << 30, 1 << 30, 85, 100), (2 << 30, 1 << 30, -1, 100),
                     (2 << 30, 1 << 30, 0, 0), (2 << 30, 1 << 30, False, 1)):
            with self.assertRaises(ValueError):
                c.budget(*args)

    def test_linux_sample(self):
        self.assertEqual(c.cpu("cpu  6 3 4 12 2 4 5 1 0 0\ncpu0 2 2 2 2"), (37, 14))
        for line in ("cpu0 1 2 3 4", "cpu -1 0 1 2 3 4 5 6", "cpu 1 z 3 4 5 6 7 8"):
            with self.assertRaises(ValueError):
                c.cpu(line)
        self.assertEqual(c.memory("Other: 3\nMemAvailable:   100 kB\n"), 102400)
        for text in ("MemFree: 1 kB", "MemAvailable: 2 kB\nMemAvailable: 2 kB", "MemAvailable: -1 kB"):
            with self.assertRaises(ValueError):
                c.memory(text)


class Restart(unittest.TestCase):
    def test_valid(self):
        for done in (False, True):
            with closing(fixture_db(done)) as db:
                self.assertEqual(r.inspect(db, START, SEALS, done), 2 if done else 1)
                with self.assertRaises(sqlite3.OperationalError):
                    db.execute("DELETE FROM workflow_status")

    def test_reject_untrusted_rows(self):
        mutations = (
            "UPDATE workflow_status SET serialization='pickle'",
            "UPDATE workflow_status SET status='ERROR'",
            "UPDATE workflow_status SET application_version='wrong'",
            "UPDATE workflow_status SET queue_name='remote'",
            "UPDATE workflow_status SET workflow_uuid='other'",
            "UPDATE workflow_status SET recovery_attempts=6",
            "UPDATE workflow_status SET inputs='{}'",
            "UPDATE workflow_status SET executor_id='rogue'",
            "INSERT INTO workflow_status SELECT * FROM workflow_status",
            "DELETE FROM workflow_input",
            "UPDATE workflow_input SET inputs='{}'",
            "INSERT INTO workflow_output VALUES('rogue','bad',NULL)",
            "UPDATE operation_outputs SET output='false' WHERE function_id=2",
            "UPDATE operation_outputs SET function_name='seal' WHERE function_id=1",
            "UPDATE operation_outputs SET child_workflow_id='other' WHERE function_id=2",
            "UPDATE operation_outputs SET serialization='pickle'",
            "UPDATE operation_outputs SET error='broken'",
            "DELETE FROM operation_outputs WHERE function_id=2",
            "INSERT INTO operation_outputs SELECT * FROM operation_outputs LIMIT 1",
        )
        for mutation in mutations:
            with self.subTest(mutation=mutation), closing(fixture_db()) as db:
                db.execute(mutation)
                db.commit()
                with self.assertRaises(ValueError):
                    r.inspect(db, START, SEALS, False)

    def test_completed_identity(self):
        for sql in ("DELETE FROM workflow_output", "UPDATE workflow_output SET output='wrong'",
                    "UPDATE workflow_status SET status='PENDING'", "UPDATE workflow_output SET error='oops'",
                    "UPDATE workflow_status SET queue_name=NULL", "UPDATE workflow_status SET queue_name='other'"):
            with self.subTest(change=sql), closing(fixture_db(True)) as db:
                db.execute(sql)
                with self.assertRaises(ValueError):
                    r.inspect(db, START, SEALS, True)


class FakeEngine:
    """A test double for decorators only. Never represents a DBOS run."""
    def __init__(self, prior=None):
        self.stored = dict(prior or {})

    def workflow(self, **kwargs):
        if kwargs != dict(name=c.FLOW, max_recovery_attempts=2):
            raise AssertionError("registration")
        return lambda fn: fn

    def step(self, *, name):
        if name not in c.OPS:
            raise AssertionError("unexpected step")

        def wrap(fn):
            def call(*args):
                if name not in self.stored:
                    self.stored[name] = fn(*args)
                return self.stored[name]
            return call
        return wrap


class Decorators(unittest.TestCase):
    def test_interrupted_delivery(self):
        import workflow
        events = []

        def invoke(step, pin=None):
            events.append(c.action({"step": step, **({"proposal": pin} if pin else {})}, step, SEALS[2]))
            if step == "deliver":
                raise InterruptedError
            return SEALS[c.OPS.index(step)]

        engine = FakeEngine()
        call = workflow.register(engine, START, invoke)
        with self.assertRaises(InterruptedError):
            call(JID, INTENT)
        self.assertEqual(events, list(c.OPS))
        self.assertEqual(list(engine.stored), list(c.OPS[:3]))
        second = FakeEngine(engine.stored)
        replay = []
        run = workflow.register(second, START, lambda step, pin: replay.append((step, pin)) or SEALS[3])
        self.assertEqual(run(JID, INTENT), SEALS[3])
        self.assertEqual(replay, [("deliver", SEALS[2])])
        self.assertEqual(run(JID, INTENT), SEALS[3])
        self.assertEqual(len(replay), 1)

    def test_foreign_work_denied_before_callback(self):
        import workflow
        run = workflow.register(FakeEngine(), START, lambda *_: self.fail("should not call RPC"))
        for args in ((JID + "x", INTENT), (JID, "d" * 64)):
            with self.assertRaises(ValueError):
                run(*args)

    def test_wrong_proposal_denied(self):
        import workflow
        engine = FakeEngine(dict(rank1=SEALS[0], rank2=SEALS[1], seal="unknown"))
        run = workflow.register(engine, START, lambda *_: self.fail("should not call RPC"))
        with self.assertRaises(ValueError):
            run(JID, INTENT)


class Binding(unittest.TestCase):
    def setUp(self):
        self.spec = dict(recipe="compare", scope=c.SCOPE, inputs=c.NOTES.copy(), application=c.PAYLOAD, intent=INTENT)
        self.record = dict(job=JID, spec=self.spec, state="QUEUED")

    def test_exact_pair(self):
        import hive_phase as hp
        header = hp.binding(self.record, "compare", VERSION)
        self.assertEqual(header, dict(job=JID, intent=INTENT, version=c.version(VERSION)))
        for key, value in (("recipe", "checklist"), ("scope", "user"), ("application", INTENT),
                           ("inputs", {}), ("inputs", {**c.NOTES, "foreign": INTENT})):
            changed = dict(self.record, spec={**self.spec, key: value})
            with self.assertRaises(ValueError):
                hp.binding(changed, "compare", VERSION)
        with self.assertRaises(ValueError):
            hp.binding(dict(self.record, tombstone=True), "compare", VERSION)

    def test_native_verdict(self):
        import hive_phase as hp
        self.assertEqual(hp.verdict("hive:verdict:" + INTENT), INTENT)
        for bad in ("result", INTENT, "hive:verdict:" + INTENT + "x", 1):
            with self.assertRaises(ValueError):
                hp.verdict(bad)

    def test_database_header_only(self):
        import workflow
        packet = dict(phase="interrupt", identity=[31, 78], submission=dict(START, version=c.version(VERSION)), prior=[])
        self.assertEqual(workflow.validate(packet, VERSION), packet["submission"])
        for key, bad in (("phase", "other"), ("identity", [False, 2]), ("prior", SEALS),
                         ("submission", START), ("prompt", "not allowed")):
            with self.assertRaises(ValueError):
                workflow.validate({**packet, key: bad}, VERSION)


class Supervisor(unittest.TestCase):
    def setUp(self):
        self.good = dict(job=JID, intent=INTENT, hashes=SEALS, database=[2, 9],
                         members={name: [VERSION, 2, i+4, 444] for i, name in enumerate(
                             ("report.md", "report.html", "receipt.json", "evidence.json"))})
        self.packet = dict(phase="interrupt", recipe="compare", result=self.good,
                           budget=c.budget(3 << 30, 1 << 30, 1, 7), yaml="6.0.3")

    def test_bound_record(self):
        import guest_test as supervisor
        self.assertEqual(supervisor.record(self.packet, "interrupt", "compare", None), self.good)
        recovered = {**self.packet, "phase": "recover"}
        self.assertEqual(supervisor.record(recovered, "recover", "compare", self.good), self.good)
        for key, value in (("recipe", "checklist"), ("phase", "interrupt"), ("yaml", "6.0.4"),
                           ("budget", None), ("source", "unused")):
            with self.assertRaises(ValueError):
                supervisor.record({**recovered, key: value}, "recover", "compare", self.good)
        missing = dict(self.good, members={})
        with self.assertRaises(ValueError):
            supervisor.record({**self.packet, "result": missing}, "interrupt", "compare", None)

    def test_same_bytes_replaced_is_refused(self):
        import guest_test as supervisor
        changed = {k: list(v) for k, v in self.good["members"].items()}
        changed["report.html"][2] += 41
        packet = dict(self.packet, phase="reopen", budget=None, result=dict(self.good, members=changed))
        with self.assertRaises(ValueError):
            supervisor.record(packet, "reopen", "compare", self.good)

    def test_refuse_arbitrary_guest_on_host(self):
        import guest_env
        with self.assertRaises(ValueError):
            guest_env.bootstrap("guest_test.py", False)
        with self.assertRaises(ValueError):
            guest_env.spawn("unknown.py", Path("/tmp"))


class NativeEffects(unittest.TestCase):
    def setUp(self):
        import hive_phase as hp
        self.hp = hp
        self.book = Mock(home=Path("/tmp/unused"), ticket=None)
        self.book.store.side_effect = lambda: nullcontext()
        self.ticket = dict(job=JID)
        self.proposal = dict(folder="files-" + JID[3:], artifact=SEALS[3], digest=INTENT)
        self.book.fence.return_value = {"proposal": self.proposal}
        self.book.stage.return_value = self.proposal
        self.book.commit.return_value = SEALS[3]
        self.book.accepted.return_value = (["test"], {"verdicts": []})
        self.guard = patch.object(c, "stop")
        self.guard.start()
        self.addCleanup(self.guard.stop)

    def test_rank_ticket_lifetime_and_refusal(self):
        def active(ticket, number):
            self.assertIs(self.book.ticket, self.ticket)
            self.assertIs(ticket, self.ticket)
            if number == 2:
                raise PermissionError("native refusal")
            return "hive:verdict:" + INTENT

        self.book.rank.side_effect = active
        self.assertEqual(self.hp.effect(self.book, self.ticket, "rank1"), INTENT)
        self.assertIsNone(self.book.ticket)
        with self.assertRaises(PermissionError):
            self.hp.effect(self.book, self.ticket, "rank2")
        self.assertIsNone(self.book.ticket)
        self.book.stage.assert_not_called()

    def test_seal_and_reconciliation(self):
        with patch.object(self.hp, "verify_sources") as sources:
            seal = self.hp.effect(self.book, self.ticket, "seal")
            sources.assert_called_once_with(["test"])
        self.assertEqual(seal, c.sha(c.encode(self.proposal)))
        self.book.stage.assert_called_once_with(self.ticket, None)
        self.book.update.assert_called_once()
        self.assertEqual(self.hp.effect(self.book, self.ticket, "deliver"), SEALS[3])
        self.book.commit.assert_called_once_with(self.ticket, self.proposal, None)
        self.book.fence.return_value = {"proposal": dict(self.proposal, folder="files-other")}
        with self.assertRaises(ValueError):
            self.hp.effect(self.book, self.ticket, "deliver")
        self.assertEqual(self.book.commit.call_count, 1)

    def test_lease_and_source_failures_abort(self):
        self.book.fence.side_effect = ValueError("stale")
        with self.assertRaisesRegex(ValueError, "stale"):
            self.hp.effect(self.book, self.ticket, "rank1")
        self.book.rank.assert_not_called()
        self.book.fence.side_effect = None
        with self.assertRaises(ValueError):
            self.hp.effect(self.book, self.ticket, "seal")
        self.book.update.assert_not_called()
        self.book.stage.assert_not_called()

    def test_actual_pinned_lines(self):
        import check
        docs, _ = check.expected("compare", JID)
        rows = json.loads(docs["evidence.json"])["citations"]

        def read_approved(path, digest):
            rel = path.relative_to(c.PRODUCT).as_posix()
            self.assertEqual(digest, c.NOTES[rel])
            data = (check.HERE.parents[2] / rel).read_bytes().replace(b"\r\n", b"\n")
            self.assertEqual(c.sha(data), digest)
            return data

        with patch.object(self.hp.env, "frozen", side_effect=read_approved):
            self.hp.verify_sources(rows)
            for key, value in (("offset", 0), ("text", "wrong"), ("line", 2), ("path", "../v1.md"),
                               ("length", -1), ("sha256", INTENT)):
                with self.assertRaises(ValueError):
                    self.hp.verify_sources([{**rows[0], key: value}, rows[1]])


class Handoff(unittest.TestCase):
    def test_reproducible_media(self):
        import bundle
        raw, doc = bundle.build()
        self.assertEqual(doc, json.loads(bundle.LOCK.read_bytes()))
        self.assertEqual((raw, doc), bundle.build())
        bundle.check(raw, doc)
        bad = raw[:1024] + bytes([raw[1024] ^ 1]) + raw[1025:]
        for value in (raw + b"\0", raw[:-1], bad):
            with self.assertRaises(ValueError):
                bundle.check(value, doc)
        with self.assertRaises(ValueError):
            bundle.check(bad, dict(doc, media_sha256=c.sha(bad)))

    def test_host_result(self):
        import check
        packet = check_trial()
        self.assertEqual(check.validate(c.encode(packet))["results"][1]["recipe"], "checklist")
        for key, value in (("paid_usd", True), ("code", VERSION), ("dbos_yaml", "6.0.3"),
                           ("status", "unknown"), ("untrusted", 1)):
            with self.assertRaises(ValueError):
                check.validate(c.encode({**packet, key: value}))
        for key, value in (("artifact", INTENT), ("publication_unchanged", 1), ("reopened", None),
                           ("job", "wo-0000000000000000"), ("seal", INTENT), ("dbos_attempts", 1)):
            packet = check_trial()
            packet["results"][0][key] = value
            with self.assertRaises(ValueError):
                check.validate(c.encode(packet))
        for key in ("evidence.json", "report.html", "report.md", "receipt.json"):
            packet = check_trial()
            packet["results"][1]["members"][key] = VERSION
            with self.assertRaises(ValueError):
                check.validate(c.encode(packet))

    def test_fixture_anchors(self):
        import check
        docs, packed = check.expected("compare", JID)
        self.assertEqual(set(docs), {"report.md", "report.html", "evidence.json"})
        self.assertIn(b"Friday at 17:00", docs["report.md"])
        self.assertIn(b"Thursday at 12:00", docs["report.html"])
        self.assertEqual([r["line"] for r in json.loads(docs["evidence.json"])["citations"]], [3, 3])
        self.assertNotEqual(packed, check.expected("checklist", JID)[1])
        for recipe, job in (("../home", JID), ("compare", "wo-foreign"), ("compare", JID + "\n")):
            with self.assertRaises(ValueError):
                check.expected(recipe, job)


def check_trial():
    import check
    lock = check.lock()
    results = []
    for i, recipe in enumerate(c.RECIPES):
        jid = "wo-" + str(i + 1) * 16
        docs, artifact = check.expected(recipe, jid)
        members = {k: c.sha(v) for k, v in docs.items()}
        members["receipt.json"] = INTENT
        seal = c.sha(c.encode(dict(folder="files-" + jid[3:], artifact=artifact, digest=INTENT)))
        results.append(dict(recipe=recipe, job=jid, intent=SEALS[i], artifact=artifact, seal=seal, members=members,
                            verdicts=SEALS[2:], dbos_attempts=2, dbos_steps=4, hive_acceptances=1,
                            reopened=True, publication_unchanged=True, budgets=[c.budget(3 << 30, 1 << 30, 1, 2)] * 2))
    return dict(schema="hexgenie-linux-notes13-v1", status="PASS", payload=c.PAYLOAD, inventory=c.INVENTORY,
                code=lock["code"], application=lock["application"], hive_yaml="6.0.3", dbos_yaml="6.0.4",
                dbos="3.7.0", accounting="fixture", model_calls=0, paid_usd=0, results=results)


if __name__ == "__main__":
    unittest.main()
