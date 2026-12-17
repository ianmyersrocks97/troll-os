"""Run with the pinned Python -IB. Fixed committed inputs and memory-only mutations."""
from contextlib import redirect_stdout
from copy import deepcopy
from dataclasses import replace
from io import StringIO
import json
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ops import g1_trial_evidence as proof


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blobs,cls.sources = proof.fixed_inputs(proof.HARBOR)
        cls.v2_inputs = proof.fixed_inputs(proof.VOCAB_V2)
        cls.orchard_inputs = proof.fixed_inputs(proof.ORCHARD)
        if __name__ == "__main__":
            # No child process, file write, socket or weight access during replay.
            sys.addaudithook(proof._readonly)
        cls.audit = proof.Audit(proof.HARBOR,cls.blobs,cls.sources)
        cls.receipt = cls.audit.record
        cls.report = cls.audit.verify(cls.receipt)
        cls.orchard = proof.Audit(proof.ORCHARD,*cls.orchard_inputs)
        cls.failover = cls.orchard.verify(cls.orchard.record)

    def rejects(self, path, value):
        row = deepcopy(self.receipt)
        target = row
        for part in path[:-1]:
            target = target[part]
        target[path[-1]] = value
        with self.assertRaises((ValueError,KeyError,RuntimeError,TypeError)):
            self.audit.verify(row)

    def test_exact_public_projection(self):
        expected = dict(schema="g1-trial-view-v1",status="VERIFIED",fixture="harbor",sequence="primary",
                        model_calls=1,refused_controls=1,verified_completions=1,labels_per_completion=3,
                        candidate_count=27,input_tokens=152,output_tokens=21,notes_model_calls=0,paid_usd=0,
                        production_admission="BLOCKED",release_gate="NOT_RUN",activation=False)
        self.assertEqual(proof.encode(self.report["projection"]),proof.encode(expected))
        self.assertNotRegex(proof.encode(expected),rb"[a-f0-9]{40}|wo-|[/\\]|127\.0\.0\.1|tokenizer")
        evidence = self.report["evidence"]
        self.assertEqual(evidence["projection_sha256"],proof.digest(expected))
        self.assertEqual(evidence["projection_sha256"],"70023e6f62f8068fcfdb727b12b0a7b625d82c543955fa5564170a3f5e52a937")
        self.assertEqual(evidence["trial_sha256"],proof.HARBOR.trial_sha)
        self.assertEqual(evidence["archive_sha256"],self.receipt["source"]["artifact"])
        self.assertEqual(len(evidence["routes"]),2)
        for obj in [evidence,*evidence["routes"]]:
            for k,value in obj.items():
                if k != "routes":
                    self.assertTrue(k.endswith("_sha256"))
                    self.assertRegex(value,r"^[0-9a-f]{64}$")

    def test_each_control_and_launch_policy_digest_recomputes(self):
        source = self.receipt["source"]
        packet,_ = self.audit.archive(source)
        endpoints = set()
        for row in self.receipt["routes"]:
            manifest = row["manifest"]
            args = (row["model"],source["job"],packet["request_id"],row["token_count"])
            port,binding,decision = self.audit.decision(*args,proof.digest(manifest),row["policy_sha256"])
            endpoints.add(port)
            self.assertEqual(binding,row["input_digest"])
            self.assertEqual(decision,row["decision_sha256"])
            if row["mode"]=="complete":
                launch = dict(**manifest,worker_sha256=row["worker_sha256"],decision_sha256=decision)
                observed = self.audit.decision(*args,proof.digest(launch),row["policy_sha256"])
                self.assertEqual(observed,(port,row["launch_binding"],row["launch_decision_sha256"]))
        self.assertEqual(len(endpoints),1)

    def test_orchard_verified_projection_is_redacted_and_stable(self):
        expected = dict(self.report["projection"],fixture="orchard",sequence="failover",
                        model_calls=2,verified_completions=2,input_tokens=320,output_tokens=41)
        self.assertEqual(proof.encode(self.failover["projection"]),proof.encode(expected))
        self.assertNotRegex(proof.encode(expected),rb"[a-f0-9]{40}|wo-|[/\\]|127\.0\.0\.1|tokenizer")
        evidence = self.failover["evidence"]
        self.assertEqual(evidence["projection_sha256"],"f75f17222665a4841f00ac64e35cb6b1313c9a4bea1bb1a8e7e143455392cdd5")
        self.assertEqual(evidence["restoration_sha256"],proof.RESTORATION[proof.ATTEMPT3])
        self.assertEqual(evidence["trial_sha256"],proof.ORCHARD.trial_sha)
        self.assertEqual(evidence["rehearsal_sha256"],proof.VOCAB_V2.rehearsal_sha)
        self.assertEqual(len(evidence["routes"]),3)
        for obj in [evidence,*evidence["routes"]]:
            for key,value in obj.items():
                if key != "routes":
                    self.assertTrue(key.endswith("_sha256"))
                    self.assertRegex(value,r"^[0-9a-f]{64}$")
        denied, alternate, restored = self.orchard.record["routes"]
        self.assertEqual(denied["model"],restored["model"])
        self.assertNotEqual(alternate["model"],restored["model"])
        self.assertEqual(alternate["answer_sha256"],restored["answer_sha256"])
        self.assertNotEqual(alternate["output_sha256"],restored["output_sha256"])
        self.assertEqual({r["request_id"] for r in (denied,alternate,restored)},{denied["request_id"]})

    def test_orchard_cannot_skip_control_restore_or_original_export(self):
        original = self.orchard.record
        controls = original["routes"]
        for route_set in (controls[1:],controls[:2],controls[::-1],[controls[0],controls[1],controls[1]],
                          [controls[0],controls[2],controls[1]],self.receipt["routes"]):
            with self.assertRaises((ValueError,KeyError)):
                self.orchard.verify(dict(original,routes=route_set))
        for field, value in dict(production_admission="ACTIVE",release_gate="PASS",permanent_activation=True,
                                 one_unchanged_delivery=False,model_calls=3,source=self.receipt["source"],
                                 release=self.receipt["release"],sequence="primary",paid_usd=True).items():
            with self.subTest(field=field),self.assertRaises((ValueError,KeyError,RuntimeError)):
                self.orchard.verify(dict(original,**{field:value}))
        for index in (1,2):
            for field,value in dict(answer_sha256="0"*64,output_sha256="0"*64,launch_binding="0"*64,
                    launch_decision_sha256="0"*64,input_digest="0"*64,worker_sha256="0"*64,
                    classification="WITHHELD",response_sent=False,other_backend_requests=1,
                    gpu_offload=True,unstarted_resets=-1,closed_catalogues_total=3).items():
                changed = deepcopy(original)
                changed["routes"][index][field] = value
                with self.subTest(route=index,field=field),self.assertRaises((ValueError,KeyError)):
                    self.orchard.verify(changed)

    def test_restoration_is_a_separate_closed_chain(self):
        audit = self.orchard
        saved = audit.restore_records
        checks = {
            proof.ATTEMPT1: dict(exit=0,restored=True,temporary_unload=False),
            proof.RECOVERY: dict(committed_outputs=1,manual_restore=False,automatic_restore=True,
                original_listener_pids=False,runtime_flags_equal=False,original_receipt_sha256="0"*64,
                activation=True,trial_status="PASS",restored=False,checked=saved[proof.ATTEMPT1]["started"]),
            proof.ATTEMPT2: dict(restored=False,exit=0,prior_failure="0"*64,observer_sha256="0"*64),
            proof.FAILURE: dict(receipt=True,trial="PASS",automatic_retry=True,completed_checks=["VERIFIED"]),
            proof.ATTEMPT3: dict(exit=False,review_base=proof.REVIEW_V1,anchor=proof.V1_RELEASE,
                prior_diagnostic="0"*64,prior_restored="0"*64,prior_failure="0"*64,settings={},
                observer_sha256=proof.OLD_OBSERVER,model="changed",trial_available=0,
                started=audit.record["started"],finished=audit.record["finished"],restored=1,
                temporary_unload=False,after_available=saved[proof.ATTEMPT3]["after_available"] + 1),
        }
        try:
            for name, mutations in checks.items():
                for field,value in mutations.items():
                    audit.restore_records = deepcopy(saved)
                    audit.restore_records[name][field] = value
                    with self.subTest(receipt=name,field=field),self.assertRaises(ValueError):
                        audit.restoration(audit.record)
            with self.assertRaises(ValueError):
                audit.verify(audit.record)
        finally:
            audit.restore_records = saved

    def test_no_alternate_authority_from_a_replaced_pin_or_old_gate(self):
        originals, sources = self.orchard_inputs
        for name in (*proof.SUPPORT,proof.RELEASE,proof.ORCHARD.trial,proof.ORCHARD.rehearsal):
            with self.subTest(name=name),self.assertRaises(ValueError):
                proof.Audit(proof.ORCHARD,{**originals,name:originals[name] + b" "},sources)
        with self.assertRaises(ValueError):
            proof.fixed_inputs(replace(proof.ORCHARD,revision=proof.HARBOR.revision))
        with self.assertRaises(TypeError):
            proof.ANCHORS["orchard"] = proof.HARBOR

    def test_trial_cannot_elevate_its_authority(self):
        for k,v in dict(status="WITHHELD",fixture="orchard",sequence="failover",model_calls=True,
                        permanent_activation=True,release_gate="PASS",production_admission="ACTIVE",
                        one_unchanged_delivery=1,paid_usd=False,extra="injected").items():
            with self.subTest(k=k):
                self.rejects((k,),v)
        for path,value in [(("teardown","tree_gone"),False),(("teardown","key_in_files"),True),
                           (("loopback_audit","non_loopback"),["unexpected"]),
                           (("release","rehearsal_sha256"),"0"*64),
                           (("release","base"),"1"*40),(("release","evidence_sha256"),"0"*64)]:
            self.rejects(path,value)

    def test_stale_duplicate_or_unbound_sources(self):
        for k,v in dict(job="wo-"+"0"*16,recipe="custom",workflow="f"*64,receipt_sha256="0"*64,
                        recoveries=1,artifact="f"*64,acceptances=2,model_calls=False,
                        dbos_steps=["rank","seal","deliver"]).items():
            with self.subTest(k=k):
                self.rejects(("source",k),v)
        for name in self.receipt["source"]["members"]:
            self.rejects(("source","members",name),"f"*64)

    def test_every_token_label_or_model_binding_is_checked(self):
        for k in ("input_sha256","output_sha256","answer_sha256","artifact_sha256","candidates_sha256",
                  "input_digest","policy_sha256","worker_sha256","artifacts_sha256","launch_binding",
                  "launch_artifacts_sha256","launch_decision_sha256","decision_sha256","request_id"):
            with self.subTest(k=k):
                self.rejects(("routes",1,k),"f"*64)
        for k in ("mode","tokenizer_sha256","native_input_sha256","candidates_sha256","model_sha256",
                  "evidence_sha256","day","release"):
            self.rejects(("routes",1,"manifest",k),"untrusted")
        for k,v in dict(output_tokens=20,input_tokens=0,classification_options=1,token_count=1,
                        classification="WITHHELD",other_backend_requests=1,backend_requests=2,
                        answer="injected",input_ids=[123],model="incumbent",alias="unapproved").items():
            self.rejects(("routes",1,k),v)
        self.rejects(("routes",0,"status"),"CONSTRAINED_COMPLETION")
        self.rejects(("routes",0,"model_loaded"),True)
        self.rejects(("routes",0,"manifest","release"),self.receipt["release"])
        self.rejects(("routes",),list(reversed(self.receipt["routes"])))

    def test_measured_boundary_and_strict_types(self):
        for k,v in dict(cleanup=False,appcontainer=False,capabilities=True,worker_connections=1,peak_bytes=10,
                        process_limit=2,cpu_rate_percent=21,elapsed_s=0.001,offload=1,
                        context=1024,parallel=2,input_write="allowed",gpu_offload=0,
                        outside_read="allowed",tcp_loopback="connected").items():
            self.rejects(("routes",1,k),v)
        self.rejects(("routes",1,"configured","offload_ops"),True)
        self.rejects(("routes",1,"configured","check_tensors"),0)

    def test_strict_json_and_committed_byte_pins(self):
        for raw in (b'{"a":1,"a":1}',b'{"outer":{"x":1,"x":2}}',b'[]',b'{"x":NaN}',
                    b'{"x":Infinity}',b'{"x":1e9999}',b' '*262145,b'{} trailing'):
            with self.assertRaises(ValueError):
                proof.load(raw)
        for path in (proof.HARBOR.trial,proof.HARBOR.rehearsal):
            changed = dict(self.blobs)
            changed[path] += b" "
            with self.assertRaises(ValueError):
                proof.Audit(proof.HARBOR,changed,self.sources)
        with self.assertRaises(ValueError):
            proof.fixed_inputs(replace(proof.HARBOR,trial_sha="f"*64))

    def test_changed_rehearsal_and_source_identity(self):
        audit = self.audit
        old = audit.rehearsal
        try:
            for k,value in dict(activation=True,status="FAIL",model_calls=1,review_base="0"*40).items():
                audit.rehearsal = dict(old,**{k:value})
                with self.assertRaises(ValueError):
                    audit.replay_rehearsal()
            audit.rehearsal = deepcopy(old)
            audit.rehearsal["routes"]["incumbent"][1]["model_loaded"] = True
            with self.assertRaises(ValueError):
                audit.replay_rehearsal()
        finally:
            audit.rehearsal = old
        altered = dict(self.sources)
        altered["ops/g1_dispatch.py"] = "f"*64
        with self.assertRaises(ValueError):
            proof.Audit(proof.HARBOR,self.blobs,altered)

    def test_v2_scope_needs_a_committed_anchor_even_if_controls_look_valid(self):
        audit = self.audit
        fake = replace(proof.HARBOR,fixture="orchard",sequence="failover",v2=True,rehearsal=proof.V2_REHEARSAL)
        with self.assertRaises(ValueError):
            proof.fixed_inputs(fake)
        packet = audit.journey.synthetic_request()
        job = "wo-"+proof.digest(["public rehearsal",packet])[:16]
        control = dict(audit.rehearsal["routes"]["nanbeige"][0],response_sent=True,unstarted_resets=2,
                       denied_catalogues_total=3,closed_catalogues_total=1)
        try:
            audit.anchor = fake
            counters = {"incumbent":(5,4)}
            def inspect(row):
                return audit.trace(row,"nanbeige","disabled",job,packet,"harbor-compare",counters=counters)
            self.assertIn(inspect(control),range(4010,4100))
            self.assertEqual(counters,{"incumbent":(5,4),"nanbeige":(3,1)})
            for k,v in [("response_sent",False),("response_sent",1),("unstarted_resets",-1),("unstarted_resets",True),
                        ("denied_catalogues_total",2),("closed_catalogues_total",0),
                        ("closed_catalogues_total",4),("denied_catalogues_total",True)]:
                with self.assertRaises(ValueError):
                    inspect(dict(control,**{k:v}))
            inspect(dict(control,denied_catalogues_total=4,closed_catalogues_total=3))
            self.assertEqual(counters["nanbeige"],(4,3))
            with self.assertRaises(ValueError):
                audit.verify(self.receipt)
        finally:
            audit.anchor = proof.HARBOR

    def test_v2_catalogue_counts_are_cumulative_per_backend_only(self):
        row = dict(response_sent=True,unstarted_resets=0,denied_catalogues_total=4,closed_catalogues_total=2)
        self.assertEqual(proof.transport(row,(4,2)),row)
        self.assertEqual(proof.transport(row,(3,1)),row)
        for denied,closed in [(-1,0),(0,-1),(0,1),(False,0),(0,False),(0,0.0)]:
            with self.assertRaises(ValueError):
                proof.transport(dict(row,denied_catalogues_total=denied,closed_catalogues_total=closed),(0,0))
        for previous in [(5,0),(4,3)]:
            with self.assertRaises(ValueError):
                proof.transport(row,previous)

    def test_orchard_fixture_rebuilds_both_token_tables_without_a_trial(self):
        # Plain, in-memory text and archive data. This does not synthesize a
        # passing trial, consult a worker, or grant admission to any route.
        audit = self.audit
        job, recipe = "wo-" + "0"*16, "orchard-compare"
        fixture = audit.notes.evidence(recipe,job)
        files = audit.notes.render(recipe,job,fixture["citations"])
        source = dict(self.receipt["source"],job=job,receipt_sha256="0"*64,
                      artifact=proof.raw_sha(audit.pack(tuple((k,files[k]) for k in audit.notes.FILES))),
                      members={k:proof.raw_sha(v) for k,v in files.items()})
        try:
            audit.anchor = replace(proof.VOCAB_V2,fixture="orchard",sequence="failover")
            packet,expected = audit.archive(source)
            stamp = proof.date.fromisoformat(audit.probe["date_fixture"])
            for model in ("nanbeige","incumbent"):
                ids,paths,fingerprint = audit.prepare(model,packet,stamp,recipe)
                self.assertEqual(len(paths),27)
                self.assertEqual(list(paths.values()).count(expected),1)
                self.assertEqual(len(ids),audit.probe["models"][model]["notes"][recipe]["prompt_tokens"])
                self.assertRegex(fingerprint,r"^[0-9a-f]{64}$")
            with self.assertRaises(ValueError):
                proof.trusted(audit.anchor)
        finally:
            audit.anchor = proof.HARBOR

    def test_committed_v2_rehearsal_verifies_without_certifying_a_trial(self):
        audit = proof.Audit(proof.VOCAB_V2,*self.v2_inputs)
        self.assertIsNone(audit.record)
        self.assertEqual(audit.rehearsal["model_calls"],0)
        self.assertNotIn("synthetic",proof.ANCHORS)
        self.assertEqual(audit.release["rehearsal_sha256"],proof.VOCAB_V2.rehearsal_sha)
        with self.assertRaises(ValueError):
            audit.verify(self.receipt)
        for model,rows in audit.rehearsal["routes"].items():
            with self.subTest(model=model):
                self.assertEqual([r["status"] for r in rows],["REFUSED","VOCAB_ONLY"])
                self.assertEqual([r["denied_catalogues_total"] for r in rows],[1,1])
                self.assertTrue(all(r["response_sent"] and not r["model_loaded"] for r in rows))
        audit.rehearsal["routes"]["incumbent"][1]["denied_catalogues_total"] = 0
        with self.assertRaises(ValueError):
            audit.replay_rehearsal()

    def test_invalid_requests_have_one_redacted_negative_projection(self):
        invalid = [["--file","private"],["--approve"],["--evidence","--harbor","untrusted"]]
        invalid.extend([["--orchard","--harbor"],["--orchard","--file"],["--orchard","--approve"]])
        for args in invalid:
            output = StringIO()
            with redirect_stdout(output):
                self.assertEqual(proof.main(args),2)
            self.assertEqual(json.loads(output.getvalue()),dict(schema=proof.SCHEMA,status="UNVERIFIED",
                             production_admission="BLOCKED",release_gate="NOT_RUN",activation=False))

    def test_replay_guard_forbids_io_and_weight_access(self):
        for event,args in [("open",("x.gguf","r",os.O_RDONLY)),("open",("x","w",os.O_WRONLY)),
                           ("socket.connect",()),("os.system",()),("subprocess.Popen",()),("os.mkdir",())]:
            with self.assertRaises(PermissionError):
                proof._readonly(event,args)


if __name__=="__main__":
    unittest.main()
