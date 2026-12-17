"""Offline negative, grant and response checks. No network or model process."""
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ops import g1_dispatch as api

class Dispatch(unittest.TestCase):
    def setUp(self):
        self.packet = api.journey.synthetic_request()
        self.rid = self.packet["request_id"]
        self.day = date(2026, 12, 17)
        self.model = "nanbeige"
        self.backend = api.sc.g1_backends(15401,15402)[0]
        self.route = api.routes.ALIASES[self.model]
        self.scope = (self.model,self.packet,self.rid,self.day,"complete","a"*64,"b"*64)
        self.release = {"base":"8"*40,"evidence_sha256":"c"*64,"rehearsal_sha256":"4"*64}
        self.manifest = dict(mode="complete", day=self.day.isoformat(), release=self.release,
                             model_sha256="a"*64, candidates_sha256="b"*64)
        self.decision = dict(alias=self.route, permitted=True, request_id=self.rid,token_count=152,
                             job="wo-"+"6"*16,endpoint="http://127.0.0.1:4030/v1",policy_sha256="7"*64,
                             decision_sha256="1"*64, artifacts_sha256=api.digest(self.manifest))
        self.grant = dict(expiry=time.monotonic()+60,decision=self.decision, manifest=self.manifest,
                          binding=(self.model,api.digest(self.packet),*self.scope[2:]), release=self.release,
                          decision_sha256=api.digest(self.decision))
        self.message = dict(model=self.backend.model, messages=self.packet["messages"],
                            temperature=0, max_tokens=128, stream=False)

    def tearDown(self):
        api.LOCAL.pending = None

    def test_deny_out_of_scope_before_touching_controller(self):
        with patch.object(api.trial,"load_cli") as start:
            for args in (("atlas","primary"),("orchard","any"),("outside","alternate")):
                with self.assertRaises(ValueError):
                    api.controlled(*args)
            start.assert_not_called()

    def test_precise_gateway_payload(self):
        def check(raw):
            api.exact_request(raw,self.packet,self.backend)
        good = api.journey.encode(self.message)
        check(good)
        for raw in (b"", b" "*8193, b"[]", b"{}", good+good, b'{"model":"other",'+good[1:]):
            with self.assertRaises(ValueError):
                check(raw)
        for edit in (dict(model="other"), dict(stream=True),dict(stream=0),dict(max_tokens=128.0),
                     dict(max_tokens=129),dict(temperature=False),dict(temperature=1),dict(messages=[]),
                     dict(tools=[]),dict(proxy="other")):
            with self.subTest(edit=edit),self.assertRaises(ValueError):
                check(api.journey.encode(self.message | edit))

    def test_reject_peer_not_in_job(self):
        import psutil
        here = ("127.0.0.1",15111)
        peer = ("127.0.0.1",15666)
        server = NS(gateway=NS(job=None,proc=NS(poll=lambda:None)),server_address=here)
        conn = NS(status=psutil.CONN_ESTABLISHED,laddr=peer,raddr=here,pid=101)
        with patch.object(api.sc,"job_pids",return_value=[101]),patch.object(psutil,"net_connections",return_value=[conn]):
            api.peer_allowed(server,peer)
            conn.pid = 102
            with self.assertRaises(ValueError):
                api.peer_allowed(server,peer)
            conn.pid = 101
            conn.raddr = (here[0],here[1]+1)
            with self.assertRaises(ValueError):
                api.peer_allowed(server,peer)
            with self.assertRaises(ValueError):
                api.peer_allowed(server,("192.0.2.1",15666))

    def test_hits_disabled_once(self):
        node = NS(backend=self.backend,gateway=NS(url="http://127.0.0.1:4030"),name=self.model,
                  slot=dict(day=self.day,packet=self.packet,decision=self.decision,mode="disabled",
                            expiry=time.monotonic()+90),hits=0,disabled=False)
        with patch.object(api.cpu,"complete") as complete,patch.object(api.cpu,"probe") as probe:
            with self.assertRaisesRegex(ValueError,"deliberately disabled"):
                api.Endpoint.run_once(node,api.journey.encode(self.message))
            self.assertTrue(node.disabled)
            self.assertEqual(node.hits,1)
            with self.assertRaisesRegex(ValueError,"no active request"):
                api.Endpoint.run_once(node,api.journey.encode(self.message))
            probe.assert_not_called()
            complete.assert_not_called()

    def test_no_grant_or_expired_or_mismatch(self):
        api.LOCAL.pending = None
        with self.assertRaises(ValueError):
            api.check_grant(*self.scope)
        api.LOCAL.pending = dict(self.grant,expiry=0)
        with self.assertRaises(ValueError):
            api.check_grant(*self.scope)
        for i,change in enumerate(("incumbent", {}, "9"*64, date(2026,12,18),"vocab","f"*64,"d"*64)):
            args = list(self.scope)
            args[i] = change
            api.LOCAL.pending = deepcopy(self.grant)
            with self.subTest(index=i), self.assertRaises(ValueError):
                api.check_grant(*args)
            self.assertIsNone(api.LOCAL.pending)
        for key in ("permitted","endpoint","decision_sha256","artifacts_sha256"):
            api.LOCAL.pending = deepcopy(self.grant)
            api.LOCAL.pending["decision"][key] = False
            with self.assertRaises(ValueError):
                api.check_grant(*self.scope)
            self.assertIsNone(api.LOCAL.pending)

    def test_live_files_must_still_match(self):
        api.LOCAL.pending = self.grant
        with patch.object(api,"verify_evidence",return_value="b"*64), \
             patch.object(api.scope,"checked_release",return_value={}):
            with self.assertRaisesRegex(ValueError,"changed launch"):
                api.check_grant(*self.scope)
            self.assertIsNone(api.LOCAL.pending)

    def test_launch_grant_once_and_bound_to_executable(self):
        api.LOCAL.pending = self.grant
        def decide(*args,**kwargs):
            self.assertEqual(args,(self.model,self.decision["job"],self.rid,152,self.decision["endpoint"]))
            binding = dict(**self.manifest,worker_sha256="e"*64,decision_sha256="1"*64)
            self.assertEqual(kwargs,dict(admitted=True,artifacts_sha256=api.digest(binding)))
            return dict(**self.decision | {"decision_sha256":"3"*64,"binding":"9"*64,
                                           "artifacts_sha256":api.digest(binding)})
        with patch.object(api,"verify_evidence",return_value="c"*64), \
             patch.object(api.scope,"checked_release",return_value=self.release), \
             patch.object(api.routes,"decide",side_effect=decide) as dispatch:
            self.assertTrue(api.check_grant(*self.scope))
            self.assertIsNotNone(api.LOCAL.pending)
            result = api.consume_grant(*self.scope,"e"*64)
            self.assertEqual(result["worker_sha256"],"e"*64)
            self.assertEqual(result["launch_decision_sha256"],"3"*64)
            with self.assertRaises(ValueError):
                api.consume_grant(*self.scope,"e"*64)
            dispatch.assert_called_once()

    def test_last_moment_denial(self):
        with patch.object(api,"verify_evidence",return_value="c"*64), \
             patch.object(api.scope,"checked_release",return_value=self.release), \
             patch.object(api.routes,"decide",return_value={"permitted":False}):
            for executable in ("e"*64, "", "z"*64):
                api.LOCAL.pending = deepcopy(self.grant)
                with self.assertRaises(ValueError):
                    api.consume_grant(*self.scope,executable)
                self.assertIsNone(api.LOCAL.pending)

    def test_receipt_changes_fail_before_launch(self):
        ok = dict(tree_gone=True,port_closed=True,scratch_removed=True,key_in_files=False)
        rows = {n:[dict(model=n,status=s,model_loaded=False,backend_requests=1,other_backend_requests=0,
                        unstarted_resets=0,response_sent=True)
                 for s in ("REFUSED","VOCAB_ONLY")] for n in ("nanbeige","incumbent")}
        revision = self.release["base"]
        ev = self.release["evidence_sha256"]
        receipt = dict(status="PASS",activation=False,model_calls=0,evidence_sha256=ev,identity={"test":1},
                       review_base=revision,teardown=ok,routes=rows)
        with TemporaryDirectory() as td, patch.object(api.scope,"inventory",return_value={"test":1}):
            target = Path(td)/"receipt.json"
            with patch.object(api.scope,"REHEARSAL",target):
                raw = api.journey.encode(receipt)
                target.write_bytes(raw)
                pin = sha256(raw).hexdigest()
                self.assertEqual(api.scope.verify_rehearsal(ev,pin,revision)["base"],revision)
                target.write_bytes(raw+b" ")
                with self.assertRaisesRegex(ValueError,"different rehearsal"):
                    api.scope.verify_rehearsal(ev,pin,revision)
                for edit in (dict(status="NOT_RUN"),dict(activation=True),dict(model_calls=1),
                             dict(teardown=ok | {"tree_gone":False}),dict(identity={"test":2})):
                    modified = api.journey.encode(receipt|edit)
                    target.write_bytes(modified)
                    with self.assertRaises(ValueError):
                        api.scope.verify_rehearsal(ev,sha256(modified).hexdigest(),revision)

    def test_malformed_boundary_and_one_read_record(self):
        _,record = api.worker.verify()
        self.assertEqual(set(record["models"]),{"nanbeige","incumbent"})
        data = b'{"models":{"nanbeige":1}}'
        with patch.object(Path,"read_bytes",side_effect=(data,b"{}")) as read:
            row = api.worker.pinned_json(api.worker.BASE,sha256(data).hexdigest())
            self.assertEqual(row,json.loads(data))
            read.assert_called_once()
        with self.assertRaises(ValueError):
            api.boundary({"appcontainer":False})

if __name__ == "__main__":
    unittest.main(verbosity=2)
