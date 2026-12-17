"""Independent read-only verification of a specific, committed G1 trial.

The only external command reads fixed local Git blobs. No trial, model,
gateway, arbitrary receipt or authorization interface is exposed here.
"""
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from types import MappingProxyType

ROOT = Path(__file__).resolve().parents[1]
PY = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
GIT = Path("C:/Program Files/Git/cmd/git.exe")
COMMIT = "310ec8501f43201ce45618926b1a5d33b98cf7d5"
BASE = "2b1921fe1f29b4e3d1898f87d179ec9ccc7ccc14"
V2_REHEARSAL = "receipts/g1_sidecar_rehearsal_v2.json"
MODEL_FACTS = "ledger/overseer/packets/HX-MASTER/a2/admission-a.json"
MODEL_LOCK = "pins.yaml"
VIEW = "receipts/g1-notes-view.json"
ABI = "receipts/g1_abi.json"
FRAME, CANDIDATES, PROBE = ("receipts/g1_token_"+s+".json" for s in ("framed", "candidates", "probe"))
WORKER = "ops/g1_worker_framed.json"
EVIDENCE_FILES = (FRAME, CANDIDATES, PROBE, WORKER, "ops/g1_route_decision.py",
                  "ops/g1_token_gate.py", "ops/g1_journey.py")
SOURCES = (
    "ops/g1_dispatch.py", "ops/g1_sidecar.py", "ops/g1_trial_scope.py",
    "ops/g1_worker.py", "ops/g1_worker.cs", "ops/g1_worker_completion.py",
    "ops/g1_worker_completion.cs", "ops/g1_route_decision.py", "ops/g1_abi.py",
    "ops/g1_token_gate.py", "ops/g1_journey.py", "ops/g1_journey_trial.py",
    "tools/g1_token_probe.py", "tools/g1_token_candidates.py", "tools/g1_token_framed.py",
    "tools/windows_isolation.py", "tools/admit_model.py", "scaffold/gateway/gwenv.py",
    "scaffold/runner/genie_notes.py",
)
# Compare the live, computation-only import closure against the reviewed tree
# before importing. Historical broker/sidecar code is hashed, never executed.
IMPORTS = (
    "ops/check_s0_05_routes.py", "ops/g1_cpu_preflight.py", "ops/g1_journey.py",
    "ops/g1_route_decision.py", "ops/g1_token_gate.py", "ops/g1_worker.py",
    "ops/g1_worker_completion.py", "scaffold/durable/executor_bridge.py",
    "scaffold/durable/receipt_effect.py", "scaffold/runner/file_primitives.py",
    "scaffold/runner/genie_documents.py", "scaffold/runner/genie_notes.py",
    "scaffold/runner/stage_receipt.py", "tools/g1_token_candidates.py",
    "tools/g1_token_probe.py", "tools/g1_upstream.py", "tools/windows_isolation.py",
)
CLEAN = dict(exit=0, key_in_files=False, port_closed=True, scratch_removed=True, started=True, tree_gone=True)
NO_AUTH = dict(production_admission="BLOCKED", release_gate="NOT_RUN", activation=False)
SCHEMA = "g1-trial-view-v1"


@dataclass(frozen=True)
class Anchor:
    fixture: str
    sequence: str
    revision: str
    base: str
    trial: str | None
    trial_sha: str | None
    rehearsal: str
    rehearsal_sha: str
    v2: bool


HARBOR = Anchor("harbor", "primary", COMMIT, BASE, "receipts/g1_harbor_primary.json",
                "b3eecba9fafa27d460c577659324e6be66180df2a832bda965453e63ef5052a5",
                "receipts/g1_sidecar_rehearsal.json",
                "e92bf6139fc3879a76bc117733d4f234e60723f6036948f5ebc1870f73fa02ef", False)
# This evidence can never verify a trial. No trial or trial digest is present.
VOCAB_V2 = Anchor("synthetic", "vocabulary", "809e1c74e6ffb4d260d60cc50ec212543b67adb1",
                  "53ee4928e0794aa76ca3449a3bf07d04bf2dd04d", None, None, V2_REHEARSAL,
                  "81ecea97bd0c561b7c7f8b4a19b663d5f86a4c89d863d6d691d85082b19cf9eb", True)
ORCHARD = Anchor("orchard", "failover", "d0eb13560b154d5aad8d38acfe328fd823a4716a",
                 VOCAB_V2.base, "receipts/g1_orchard_failover.json",
                 "5b77853f5b304b62043c5ad190837e2b7c8014f027aa72b171e8f92ef73805ed",
                 V2_REHEARSAL, VOCAB_V2.rehearsal_sha, True)
# No file discovery, environment overrides, receipt-supplied pins or HEAD lookup.
ANCHORS = MappingProxyType({"harbor": HARBOR, "orchard": ORCHARD})
REVIEW_V1 = "a59ba869d7e8136ca87960b6736747d36864f775"
RELEASE = "ops/g1_trial_release.py"
OBSERVER = "ops/g1_observe.py"
WRAPPER = "ops/g1_idle_trial.py"
OLD_OBSERVER = "2ee003804cb2123ef532e56144025d4b6fb3438bb57a6ca612c7d663575821f5"
V1_RELEASE = "cd2c46dd84d1b02a2c3597730e6d9bff462c227644e73c0415495dadabcd2803"
V2_RELEASE = "e745150f2d5014e139256dfaa02a197a8d7b6710be3bc31fd3f08245a8e16228"
ATTEMPT1, RECOVERY, ATTEMPT2, FAILURE, ATTEMPT3 = (
    "receipts/g1_orchard_" + suffix + ".json" for suffix in
    ("attempt1", "recovery1", "attempt2", "failure2", "attempt3"))
RESTORATION = MappingProxyType({
    ATTEMPT1: "9cba186697bf935674d038e7a8bb793a78891dffb546784b1778abd46e285fed",
    RECOVERY: "a7377115f3dbf7dcc9fd406485bf9a1bb4e09acf922cc395c199e647caccefb9",
    ATTEMPT2: "8dc6066c530e25af3eb4c49a6643eee8911a379dc2dc5b3e846d04aa8b8cbe02",
    FAILURE: "9193577a7bd64f6c12ab41cf65126e782e34f215a6c44a0e286fd9b4f00ee137",
    ATTEMPT3: "a027abfe3f33b243e57ad7f8ae44ff4701643702bfdae54ec66155b7863c1eb9",
})
SUPPORT = MappingProxyType({
    **RESTORATION,
    HARBOR.trial: HARBOR.trial_sha,
    OBSERVER: "811c1b58ec466fc2ebfce0796644644640b4198d2be54e5ff4c5117108955528",
    WRAPPER: "7869021b477c9a6b03cb64df6038affb971b0273d8f4e68caae44fbacf104de1",
})


def need(ok):
    if not ok:
        raise ValueError("trial evidence rejected")


def raw_sha(data):
    return sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def digest(value):
    return raw_sha(encode(value))


def same(actual, expected):
    # Unlike Python equality, canonical JSON distinguishes True, 1 and 1.0.
    need(encode(actual) == encode(expected))


def load(body):
    def unique(items):
        obj = dict(items)
        need(len(obj) == len(items))
        return obj

    def reject(_):
        raise ValueError("invalid number")

    need(type(body) is bytes and 0 < len(body) <= 262144)
    data = json.loads(body.decode("utf8"), object_pairs_hook=unique, parse_constant=reject)
    need(type(data) is dict)
    encode(data)
    return data


def sha_field(value):
    need(type(value) is str and re.fullmatch("[0-9a-f]{64}", value))
    return value


def integer(value, lo=0, hi=None):
    need(type(value) is int and lo <= value and (hi is None or value <= hi))
    return value


def utc(stamp):
    need(type(stamp) is str)
    value = datetime.fromisoformat(stamp)
    need(value.tzinfo == timezone.utc and value.isoformat() == stamp)
    return value


def transport(row, previous):
    """V2 distinguishes rejected catalogue probes from a completion or retry."""
    denied = integer(row["denied_catalogues_total"], previous[0])
    closed = integer(row["closed_catalogues_total"], previous[1], denied)
    return dict(response_sent=True,unstarted_resets=integer(row["unstarted_resets"]),
                denied_catalogues_total=denied,closed_catalogues_total=closed)


def trusted(anchor):
    need(anchor is HARBOR or anchor is ORCHARD or anchor is VOCAB_V2)


def fixed_inputs(anchor):
    """Read exact immutable blobs in one local batch. No checkout or Git mutations."""
    trusted(anchor)
    review = VOCAB_V2.revision if anchor.v2 else REVIEW_V1
    paths = (anchor.trial, anchor.rehearsal, RELEASE, MODEL_FACTS, MODEL_LOCK, VIEW, ABI, *EVIDENCE_FILES, *IMPORTS)
    if anchor is ORCHARD:
        paths += tuple(SUPPORT)
    pairs = [(anchor.revision, name) for name in paths if name is not None]
    pairs += [(anchor.base, path) for path in SOURCES]
    pairs += [(review, name) for name in (anchor.rehearsal, RELEASE, *SOURCES)]
    if anchor is ORCHARD:
        pairs += [(HARBOR.revision, name) for name in
                  (ATTEMPT1, RECOVERY, ATTEMPT2, FAILURE, HARBOR.trial, OBSERVER, RELEASE)]
    pairs = list(dict.fromkeys(pairs))
    wire = "".join(rev+":"+name+"\n" for rev,name in pairs).encode("ascii")
    proc = subprocess.run([str(GIT), "--no-optional-locks", "--no-replace-objects", "--no-lazy-fetch",
                           "-c", "core.fsmonitor=false", "cat-file", "--batch"], cwd=ROOT,
                          env=dict(SYSTEMROOT=r"C:\Windows", WINDIR=r"C:\Windows", GIT_CONFIG_NOSYSTEM="1",
                                   GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0"),
                          input=wire, capture_output=True, timeout=12)
    need(proc.returncode == 0 and not proc.stderr and len(proc.stdout) < 4_000_000)
    data, pos = {}, 0
    for item in pairs:
        end = proc.stdout.index(b"\n", pos)
        head = proc.stdout[pos:end]
        need(re.fullmatch(rb"[0-9a-f]{40} blob [0-9]{1,6}", head))
        pos = end + 1
        end = pos + int(head.split()[-1])
        need(proc.stdout[end:end+1] == b"\n")
        data[item] = proc.stdout[pos:end]
        pos = end + 1
    need(pos == len(proc.stdout))
    blobs = {k:v for (rev,k),v in data.items() if rev == anchor.revision}
    need(all(data[review,path] == data[anchor.base,path] for path in SOURCES))
    need(blobs[anchor.rehearsal] == data[review,anchor.rehearsal] and blobs[RELEASE] == data[review,RELEASE])
    if anchor is ORCHARD:
        need(all(data[HARBOR.revision,path] == blobs[path]
                 for path in (ATTEMPT1,RECOVERY,ATTEMPT2,FAILURE,HARBOR.trial)))
        need(raw_sha(data[HARBOR.revision,OBSERVER]) == OLD_OBSERVER and
             raw_sha(data[HARBOR.revision,RELEASE]) == V1_RELEASE)
    need(raw_sha(blobs[anchor.rehearsal]) == anchor.rehearsal_sha)
    if anchor is not VOCAB_V2:
        need(raw_sha(blobs[anchor.trial]) == anchor.trial_sha)
    for path in IMPORTS:
        local = ROOT / path
        need(local.resolve(strict=True) == local and local.read_bytes() == blobs[path])
    for folder in ("ops", "tools", "scaffold", "scaffold/runner", "scaffold/durable"):
        need(not os.path.lexists(ROOT / folder / "__init__.py"))
    return blobs, {path:raw_sha(data[anchor.base,path]) for path in SOURCES}


def _readonly(event, args):
    if event == "open":
        if args[2] & (os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_RDWR | os.O_TRUNC):
            raise PermissionError("read-only")
        if str(args[0]).lower().endswith((".gguf", ".safetensors")):
            raise PermissionError("no weights")
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.system", "os.startfile", "os.putenv",
                         "os.posix_spawn", "os.remove", "os.mkdir", "os.rmdir", "os.link", "os.symlink", "os.rename",
                         "os.chmod", "os.truncate", "os.utime", "os.chdir", "os.fork", "os.kill")):
        raise PermissionError("offline")


def load_dependencies():
    need(Path(sys.executable) == PY and sys.flags.isolated and sys.dont_write_bytecode and __debug__)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from ops import g1_journey as journey, g1_worker_completion as cpu, g1_route_decision as route
    from scaffold.runner import genie_notes as notes
    from scaffold.runner.file_primitives import _pack
    loaded = set()
    for module in tuple(sys.modules.values()):
        path = getattr(module, "__file__", None)
        if path and Path(path).is_relative_to(ROOT):
            relative = Path(path).relative_to(ROOT).as_posix()
            if relative in IMPORTS:
                loaded.add(relative)
    same(sorted(loaded),sorted(IMPORTS))
    return journey, cpu, route, notes, _pack


class Audit:
    """No code path constructs a grant or invokes an evaluation or dispatch."""
    def __init__(self, anchor, blobs, source_hashes):
        trusted(anchor)
        release = blobs[RELEASE]
        need(raw_sha(release) == (V2_RELEASE if anchor.v2 else V1_RELEASE))
        need(release.endswith(('REHEARSAL_SHA256 = "' + anchor.rehearsal_sha +
                               '"\nSOURCE_COMMIT = "' + anchor.base + '"\n').encode("ascii")))
        if anchor is ORCHARD:
            need(all(raw_sha(blobs[name]) == expected for name,expected in SUPPORT.items()))
            self.restore_records = {name:load(blobs[name]) for name in RESTORATION}
            self.restore_digest = digest(self.restore_records)
        need(raw_sha(blobs[anchor.rehearsal]) == anchor.rehearsal_sha)
        if anchor is not VOCAB_V2:
            need(raw_sha(blobs[anchor.trial]) == anchor.trial_sha)
        self.anchor = anchor
        self.journey,self.cpu,self.route,self.notes,self.pack = load_dependencies()
        self.record = None if anchor is VOCAB_V2 else load(blobs[anchor.trial])
        self.rehearsal = load(blobs[anchor.rehearsal])
        # Both original byte layouts are sealed by the raw pins above. Preserve
        # the reviewed content separately to detect edits during reconstruction.
        self.record_digest, self.rehearsal_digest = digest(self.record),digest(self.rehearsal)
        self.view = load(blobs[VIEW])
        self.frame, self.probe = load(blobs[FRAME]), load(blobs[PROBE])
        self.choices, worker = load(blobs[CANDIDATES]), load(blobs[WORKER])
        identity = self.rehearsal["identity"]
        same(identity["source_sha256"], source_hashes)
        for name in set(SOURCES) & set(IMPORTS):
            same(raw_sha(blobs[name]), source_hashes[name])
        runtime = identity["runtime_sha256"]
        same(raw_sha(PY.read_bytes()), runtime["launcher"])
        abi = load(blobs[ABI])
        proof = abi.pop("proof_sha256")
        need(proof == digest(abi) == identity["abi_sha256"] and abi["verdict"] == "PASS"
             and abi["build"] == "b12977" and abi["worker_entry_executed"] is False)
        for name in ("g1_worker.cs", "g1_worker_completion.cs"):
            same(abi["sources"][name], source_hashes["ops/"+name])
        pins = {name:raw_sha(blobs[name].replace(b"\r\n",b"\n")) for name in EVIDENCE_FILES}
        self.evidence = digest([pins, identity])
        same(self.rehearsal["evidence_sha256"], self.evidence)
        self.release = dict(base=anchor.base, evidence_sha256=self.evidence, rehearsal_sha256=anchor.rehearsal_sha)
        admission, lock = load(blobs[MODEL_FACTS]), load(blobs[MODEL_LOCK])
        need(admission["source"] == raw_sha(blobs[MODEL_LOCK]) and admission["active"] is False
             and admission["decision"] == "BLOCKED" and len(admission["missing"]) == 4)
        self.models = admission["models"]
        need(worker["status"] == "SYNTHETIC_AND_FRAMED_VOCABULARY_ONLY" and worker["activation"] is False)
        for path,pin in worker["sha256_lf"].items():
            same(source_hashes[path], pin)
        for row,status in ((self.frame,"FRAMED_IDS_MATCH"), (self.probe,"FIXTURE_TOKENS_MATCH"),
                           (self.choices,"CANDIDATE_IDS_MATCH")):
            need(row["activation"] is False and row["status"] == status)
        for name in ("nanbeige","incumbent"):
            model = self.models[name]
            for key in ("sha256","size_bytes","license","revision"):
                same(model[key],lock["models"][name][key])
            for row in (self.probe["models"][name],self.choices["models"][name]):
                need(row["tokenizer_sha256"] == self.cpu.gate.TOKENIZER[name][1]
                     and row["zero_tensor_sha256"] == self.cpu.ZERO[name])
            need(self.frame["models"][name]["full_sequences"] == 162 and
                 worker["vocab"][name]["artifact_sha256"] == self.cpu.ZERO[name]
                 and worker["vocab"][name]["model_loaded"] is False)
        self.cache = {}
        self.replay_rehearsal()

    def archive(self, source):
        job = source["job"]
        need(type(job) is str and re.fullmatch(r"wo-[a-f0-9]{16}",job))
        recipe = self.anchor.fixture+"-compare"
        data = self.notes.evidence(recipe,job)
        files = self.notes.render(recipe,job,data["citations"])
        self.notes.verify(recipe,job,files)
        archive = raw_sha(self.pack(tuple((key,files[key]) for key in self.notes.FILES)))
        members = {name:raw_sha(content) for name,content in files.items()}
        # The vendor receipt and runtime events are observations sealed by the
        # whole-trial pin. We can rebuild the document, not replay its delivery.
        same(source,dict(job=job,artifact=archive,members=members,acceptances=1,recoveries=0,
                         model_calls=0,dbos_steps=["rank","rank","seal","deliver"],
                         workflow="b262ce80e879b3d187d669695bd8ebee7dd323b0fc70558deab04470294c1c17",
                         receipt_sha256=sha_field(source["receipt_sha256"])))
        opened = dict(**data,passages=data["citations"],artifact=archive)
        packet = self.journey.request(job,recipe,opened)
        self.cpu.gate.checked_message(packet,packet["request_id"])
        expected = self.journey.encode({c["id"]:c["kind"].lower() for c in data["changes"]})
        answer = self.journey.checked_answer(job,recipe,opened,packet["request_id"],expected)
        need(len(answer["labels"]) == 3 and answer["answer_sha256"] == raw_sha(expected))
        need(self.view["schema"] == "g1-notes-view-v1" and self.view["truth"] == "verified-fixture")
        same(self.view["model_calls"],0)
        pair, = [p for p in self.view["pairs"] if p["id"] == self.anchor.fixture]
        def cite(ref):
            if ref is None:
                return None
            return dict(file=Path(ref["path"]).name, **{key:ref[key] for key in
                        ("line","offset","length","sha256","text")})
        same(pair["compare"]["changes"],[dict(id=c["id"],kind=c["kind"],before=cite(c["before"]),
                                               after=cite(c["after"])) for c in data["changes"]])
        same(pair["compare"]["markdown"],files["report.md"].decode().replace("\n"+job+"\n","\n"))
        return packet,expected.decode("ascii")

    def prepare(self, name, packet, day, recipe):
        # No native worker call. prepare loads only a size- and hash-pinned
        # tokenizer and derives the entire finite answer table.
        key = (name,digest(packet),day,recipe)
        if key not in self.cache:
            _, ids, candidates, fingerprint, _ = self.cpu.prepare(name,packet,packet["request_id"],day)
            need(len(candidates) == 27 and len(set(map(len,candidates))) == 1)
            same(self.frame["models"][name]["recipes"][recipe],
                 dict(candidates=27,tokens=len(next(iter(candidates))),ids_sha256=digest(list(candidates))))
            # Independent byte framing as used by the native worker.
            raw = b"".join(bytes([len(path)])+b"".join(i.to_bytes(4,"little",signed=True) for i in path)
                           for path in candidates)
            same(raw_sha(raw),fingerprint.hex())
            if day.isoformat() == self.probe["date_fixture"]:
                probe = self.probe["models"][name]["notes"][recipe]
                need(digest(ids) == probe["ids_sha256"] and len(ids) == probe["prompt_tokens"])
            self.cache[key] = (ids,candidates,fingerprint.hex())
        return self.cache[key]

    def decision(self, model, job, request_id, count, manifest_hash, policy_hash):
        # Reconstruct the historical payload only. _inputs is pure. Do not use
        # decide(), which evaluates live policy and creates a temporary home.
        matches = []
        for port in range(4010,4100):
            _, binding, payload = self.route._inputs(model,job,request_id,count,
                f"http://127.0.0.1:{port}/v1",True,manifest_hash)
            if binding["policy_sha256"] == policy_hash:
                matches.append((port,binding,payload))
        need(len(matches) == 1)
        port,binding,payload = matches[0]
        result = dict(schema_version="hive-decision-gateway-v1",kind="MODEL_ROUTE",
                      outcome=binding["alias"],evidence=[binding["alias"]],policy_version=1,
                      reasons=["lowest estimated cost $0.000000 among 1 eligible"],
                      inputs_sha256=digest(dict(kind="MODEL_ROUTE",payload=payload)))
        return port,payload["input_digest"],digest(result)

    def trace(self, actual, model, mode, job, packet, recipe, expected=None, *, counters=None):
        complete = mode=="complete"
        model_pin = self.models[model]
        stamp = date.fromisoformat(actual["day"])
        rid = packet["request_id"]
        ids, candidates, fingerprint = self.prepare(model,packet,stamp,recipe)
        manifest = dict(mode=mode,model_sha256=model_pin["sha256"],candidates_sha256=fingerprint,
                        day=stamp.isoformat(),evidence_sha256=self.evidence,release=self.release if complete else None,
                        tokenizer_sha256=self.cpu.gate.TOKENIZER[model][1],native_input_sha256=digest(ids))
        policy = sha_field(actual["policy_sha256"])
        args = (model,job,rid,len(ids))
        port,binding,decision = self.decision(*args,digest(manifest),policy)
        elapsed = actual["elapsed_s"]
        need(type(elapsed) is float and math.isfinite(elapsed) and elapsed > 0)
        row = dict(model=model,alias=self.route.ALIASES[model],mode=mode,adopted_revision=model_pin["revision"],
                   day=stamp.isoformat(),request_id=rid,token_count=len(ids),input_digest=binding,
                   policy_sha256=policy,decision_sha256=decision,artifacts_sha256=digest(manifest),
                   manifest=manifest,elapsed_s=elapsed,backend_requests=1,other_backend_requests=0,
                   model_loaded=complete)
        if self.anchor.v2:
            previous = counters.get(model,(0,0)) if counters is not None else (0,0)
            row.update(transport(actual,previous))
        if mode=="disabled":
            row.update(status="REFUSED")
        else:
            need(actual["tcp_loopback"] in self.cpu.NETWORK.values())
            row.update(appcontainer=True,capabilities=0,child_launch="denied",cleanup=True,
                       classification_options=len(candidates),candidates_sha256=fingerprint,
                       configured=dict(check_tensors=int(complete),gpu_layers=0,load=0,offload_kv=0,
                                       offload_ops=0,vocab_only=int(not complete)),
                       constrained=True,cpu_rate_percent=20,gpu_offload=False,input_sha256=digest(ids),
                       input_tokens=len(ids),input_write="denied",outside_read="denied",outside_write="denied",
                       process_limit=1,tcp_loopback=actual["tcp_loopback"],worker_connections=0,
                       peak_bytes=integer(actual["peak_bytes"],1,self.cpu.MEMORY[model] if complete else 768<<20))
            if complete:
                path, = [tokens for tokens,answer in candidates.items() if answer == expected]
                self.cpu.gate.verify_output_ids(model,list(path))
                worker = sha_field(actual["worker_sha256"])
                envelope = dict(**manifest,worker_sha256=worker,decision_sha256=decision)
                launch = self.decision(*args,digest(envelope),policy)
                same(launch[0],port)
                row.update(status="CONSTRAINED_COMPLETION",classification="VERIFIED",framed=True,
                           batch_threads=1,context=4096,context_seq=4096,offload=0,output_limit=128,
                           parallel=1,threads=1,output_tokens=len(path),output_sha256=digest(path),
                           answer_sha256=raw_sha(expected.encode("ascii")),artifact_sha256=model_pin["sha256"],
                           worker_sha256=worker,launch_artifacts_sha256=digest(envelope),
                           launch_binding=launch[1],launch_decision_sha256=launch[2])
            else:
                need(mode=="smoke")
                row.update(status="VOCAB_ONLY",activation=False,artifact_sha256=self.cpu.ZERO[model],
                           output_tokens=0,answer_sha256=raw_sha(b"VOCABULARY_ONLY"))
        same(actual,row)
        if self.anchor.v2 and counters is not None:
            counters[model] = row["denied_catalogues_total"],row["closed_catalogues_total"]
        return port

    def replay_rehearsal(self):
        current = self.rehearsal
        same(current,dict(activation=False,model_calls=0,status="PASS",scope="synthetic vocabulary only",
                          teardown=CLEAN,evidence_sha256=self.evidence,review_base=self.anchor.base,
                          identity=current["identity"],routes=current["routes"]))
        packet = self.journey.synthetic_request()
        job = "wo-"+digest(["public rehearsal",packet])[:16]
        need(set(current["routes"]) == {"nanbeige","incumbent"})
        endpoints,counters = set(),{}
        for model,rows in current["routes"].items():
            for row,mode in zip(rows,("disabled","smoke"),strict=True):
                endpoints.add(self.trace(row,model,mode,job,packet,"harbor-compare",counters=counters))
        need(len(endpoints) == 1 and digest(current) == self.rehearsal_digest)

    def restoration(self, trial):
        """Validate the two failed attempts, manual recovery and successful restoration.

        Runtime observations are sealed in the committed wrapper receipts. This
        reader never queries a live service, process table or model location.
        """
        need(self.anchor is ORCHARD)
        first, recovery, second, diagnostic, final = (self.restore_records[key] for key in
            (ATTEMPT1, RECOVERY, ATTEMPT2, FAILURE, ATTEMPT3))
        model, settings = first["model"],first["settings"]
        need(digest(model) == "5eda6972dfa1e5b23e38103a2d19ee8a587ef977dbb74588841e47c97b3b071d")
        need(digest(settings) == "4ed51cbcb3976a04d650c04d7d91e51fba39e88f845b1cbc41f429ae333c2940")

        def attempt(row, number):
            extras = {}
            if number > 1:
                extras.update(observer_sha256=OLD_OBSERVER if number == 2 else SUPPORT[OBSERVER],
                              prior_failure=RESTORATION[ATTEMPT1])
            if number == 3:
                extras.update(prior_diagnostic=RESTORATION[FAILURE],prior_restored=RESTORATION[ATTEMPT2])
            begin, finish = utc(row["started"]),utc(row["finished"])
            need(begin < finish)
            preferred = (23 << 30) + int(1.3 * (1 << 30))
            same(row,dict(review_base=VOCAB_V2.revision if number == 3 else REVIEW_V1,
                          anchor=V2_RELEASE if number == 3 else V1_RELEASE,model=model,settings=settings,
                          started=begin.isoformat(),finished=finish.isoformat(),temporary_unload=True,
                          restored=number > 1,exit=0 if number == 3 else 1,
                          before_available=integer(row["before_available"],1),
                          trial_available=integer(row["trial_available"],preferred + 1),
                          after_available=integer(row["after_available"],1),**extras))
            return begin,finish

        _, failed = attempt(first,1)
        checked = utc(recovery["checked"])
        same(recovery,dict(activation=False,automatic_restore=False,checked=checked.isoformat(),
             committed_outputs=0,manual_restore=True,model=model,original_listener_pids=True,
             original_receipt_sha256=RESTORATION[ATTEMPT1],reason="vLLM-only engine-config flag",
             restored=True,runtime_flags_equal=True,selected_variant=model+"@mxfp4",settings=settings,
             trial_reason="gateway reply mismatch",trial_status="FAILED"))
        second_start,second_end = attempt(second,2)
        # A transport failure with matching token counts is still a failed
        # attempt. It supplies neither a completion nor a retry authorization.
        alternate = trial["routes"][1]
        same(diagnostic,dict(automatic_retry=False,completed_checks=["REFUSED"],receipt=False,trial="FAILED",
             check=dict(completion=[alternate["output_tokens"]]*2,connection_ended=True,error_absent=False,
                        finish_stop=True,hits=1,prompt=[alternate["input_tokens"]]*2,result_present=True,
                        route="alternate",text_equal=True,usage_equal=True)))
        start,finish = attempt(final,3)
        need(failed < checked < second_start < second_end < start < utc(trial["started"])
             < utc(trial["finished"]) < finish)
        need(digest(self.restore_records) == self.restore_digest)
        return dict(restoration_sha256=RESTORATION[ATTEMPT3],restoration_chain_sha256=digest(dict(RESTORATION)),
                    wrapper_sha256=SUPPORT[WRAPPER],observer_sha256=SUPPORT[OBSERVER])

    def verify(self, record):
        need(self.anchor is not VOCAB_V2)
        primary = self.anchor.fixture=="harbor"
        need((self.anchor.fixture,self.anchor.sequence,self.anchor.v2)
             in {("harbor","primary",False),("orchard","failover",True)})
        plan = [("nanbeige","disabled")]
        if not primary:
            plan.append(("incumbent","complete"))
        plan.append(("nanbeige","complete"))
        detail = "refuse primary, run primary" if primary else "refuse primary, run alternate, restore primary"
        start,finish = [utc(record[k]) for k in ("started","finished")]
        need(start < finish)
        network = record["loopback_audit"]
        same(network,dict(non_loopback=[],ok=True,pids=integer(network["pids"],1),
                          sockets=integer(network["sockets"])))
        rows = record["routes"]
        need(type(rows) is list and len(rows)==len(plan))
        same(record,dict(work_id="G1-controlled-notes",scope="single-turn constrained classification",
                         fixture=self.anchor.fixture,sequence=self.anchor.sequence,started=start.isoformat(),
                         finished=finish.isoformat(),evidence_sha256=self.evidence,release=self.release,
                         routes=rows,permanent_activation=False,paid_usd=0,release_gate="NOT_RUN",
                         production_admission="BLOCKED",sequence_detail=detail,source=record["source"],
                         loopback_audit=network,teardown=CLEAN,one_unchanged_delivery=True,
                         model_calls=len(plan)-1,status="PASS"))
        source = record["source"]
        packet,answer = self.archive(source)
        endpoints,counters = set(),{}
        for row,(model,mode) in zip(rows,plan,strict=True):
            need(start.date() <= date.fromisoformat(row["day"]) <= finish.date())
            endpoints.add(self.trace(row,model,mode,source["job"],packet,self.anchor.fixture+"-compare",answer,
                                     counters=counters))
        need(len(endpoints)==1 and sum(r["elapsed_s"] for r in rows) <= (finish-start).total_seconds()+.01)
        restored = {} if primary else self.restoration(record)
        need(self.anchor is ANCHORS.get(self.anchor.fixture) and digest(record) == self.record_digest)
        completed = rows[1:]
        view = dict(schema=SCHEMA,status="VERIFIED",fixture=self.anchor.fixture,sequence=self.anchor.sequence,
                    model_calls=len(completed),refused_controls=1,verified_completions=len(completed),
                    labels_per_completion=3,candidate_count=27,notes_model_calls=0,paid_usd=0,
                    input_tokens=sum(r["input_tokens"] for r in completed),
                    output_tokens=sum(r["output_tokens"] for r in completed),**NO_AUTH)
        evidence = dict(**restored,trial_sha256=self.anchor.trial_sha,rehearsal_sha256=self.anchor.rehearsal_sha,
                        evidence_sha256=self.evidence,archive_sha256=source["artifact"],
                        members_sha256=digest(source["members"]),projection_sha256=digest(view),
                        routes=[{k:v for k,v in row.items() if k.endswith("_sha256")} |
                                {"input_binding_sha256":row["input_digest"]} |
                                ({"launch_binding_sha256":row["launch_binding"]} if "launch_binding" in row else {})
                                for row in rows])
        return dict(projection=view,evidence=evidence)


def check(fixture="harbor", *, _cli=False):
    """Verify an independently pinned trial. Fail closed if no release anchor exists."""
    need(type(fixture) is str and fixture in ANCHORS)
    anchor = ANCHORS[fixture]
    inputs = fixed_inputs(anchor)
    if _cli:
        sys.addaudithook(_readonly)
    audit = Audit(anchor,*inputs)
    return audit.verify(audit.record)


def main(args):
    try:
        need(args in ([],["--evidence"],["--harbor"],["--harbor","--evidence"],
                      ["--orchard"],["--orchard","--evidence"]))
        report = check("orchard" if "--orchard" in args else "harbor",_cli=True)
        result = report if "--evidence" in args else report["projection"]
    except Exception:
        print(encode(dict(schema=SCHEMA,status="UNVERIFIED",**NO_AUTH)).decode("ascii"))
        return 2
    print(encode(result).decode("ascii"))
    return 0


if __name__=="__main__":
    raise SystemExit(main(sys.argv[1:]))
