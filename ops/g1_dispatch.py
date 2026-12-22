"""One-turn local development trial. Only the fixed, already redacted Notes fixtures.

Trust stays with this controller. No request on the wire can choose a job, path,
model parameters, policy, template or candidate grammar. A short-lived server
accepts a single request from the verified LiteLLM job only. A controller restart
and another independent artifact read precede any use of the classification.
"""
from contextlib import contextmanager, ExitStack
from datetime import date, datetime, timezone
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.modules["ops.g1_dispatch"] = sys.modules[__name__]

from ops import g1_journey as journey, g1_journey_trial as trial, g1_trial_scope as scope
from ops import g1_sidecar as sc, g1_route_decision as routes
from ops import g1_token_gate as gate, g1_worker as worker, g1_worker_completion as cpu
from scaffold.runner import genie_notes as notes
from tools import admit_model

require = trial.require
digest = lambda value: sha256(journey.encode(value)).hexdigest()
LOCAL = threading.local()
PINS = {
    "receipts/g1_token_candidates.json": "717b04e2b591fb7d9314690a26d6aa5e94215b61310e387a079e64bbd15b9603",
    "receipts/g1_token_framed.json": "323f41336cc5bb99086e192e91a4161f879ac91b3aa9f1bb6a6f5cb3ae410e0e",
    "receipts/g1_token_probe.json": "3233b8001a5d32e06a3420035e87939de1925ad7f6e6b4760b384d3b940b6a93",
    "ops/g1_worker_framed.json": "fe5d91ca4305d2dd9eaf33d7cd5ea187e1c4d0bf3160f277e6e99e681319093d",
    "ops/g1_route_decision.py": "af8bb95f5ba55d250be5fd71d4d62266c20da14d033e313dd8aa6e9dc743fe47",
    "ops/g1_token_gate.py": "8be70d1a4b8ca35f2b13bb79954ae1dcaedd088f4e8857d66bd0849bab6d92ba",
    "ops/g1_journey.py": "fe9b56afd04b16e4ac2876e2457ba700660a9d1865be93a3ba721778aed4ab00",
}


def boundary(row):
    require(row["appcontainer"] is True and row["capabilities"] == 0 and row["worker_connections"] == 0
            and row["process_limit"] == 1 and row["cpu_rate_percent"] == 20
            and all(row[k] == "denied" for k in ("child_launch", "input_write", "outside_read", "outside_write")),
            "worker boundary incomplete")


def verify_evidence():
    trial.guard()
    worker.verify()
    for path, expected in PINS.items():
        source = ROOT / path
        require(source.resolve(strict=True) == source and worker.source_hash(source) == expected,
                "evidence changed: " + path)
    ev = worker.pinned_json(ROOT / "ops/g1_worker_framed.json", PINS["ops/g1_worker_framed.json"])
    for path, expected in ev["sha256_lf"].items():
        require(worker.source_hash(ROOT / path) == expected, "worker changed")
    require(ev["activation"] is False and ev["status"] == "SYNTHETIC_AND_FRAMED_VOCABULARY_ONLY",
            "unexpected prior activation")
    boundary(ev["synthetic"])
    frames = worker.pinned_json(ROOT / "receipts/g1_token_framed.json", PINS["receipts/g1_token_framed.json"])
    for name in routes.ALIASES:
        row = ev["vocab"][name]
        boundary(row)
        require(row["model_loaded"] is False and row["gpu_offload"] is False and row["cleanup"] is True
                and row["status"] == "VOCAB_ONLY" and row["artifact_sha256"] == cpu.ZERO[name]
                and frames["models"][name]["full_sequences"] == 162 and frames["status"] == "FRAMED_IDS_MATCH",
                "framed evidence incomplete")
    return digest([PINS,scope.inventory()])


class ModelPins:
    """Read the pinned document as one verified buffer for the legacy admission API."""
    parent = ROOT

    def read_text(self, *, encoding):
        path = ROOT / "pins.yaml"
        require(path.resolve(strict=True) == path, "wrong model pin source")
        text = path.read_bytes().decode(encoding)
        # What admit_model reads for the two approved names: their entries and the budget path.
        try:
            pins = json.loads(text)
            used = {"models": {n: pins["models"][n] for n in routes.ALIASES},
                    "storage_budget": pins["storage_budget"]}
        except (ValueError, KeyError, TypeError):
            raise ValueError("model pins changed") from None
        used = json.dumps(used, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        require(sha256(used).hexdigest() == "d7c72abb7976c8da2d2d94ca535c0d2ed328e89e8ad7bb6a3f7d38b1a48ce6bf",
                "model pins changed")
        return text


def admit(name):
    verify_evidence()
    require(name in routes.ALIASES, "unapproved name")
    _, record = worker.verify()
    # This historical record identifies files only. Its production hold remains in force.
    require(record["active"] is False and record["decision"] == "BLOCKED" and len(record["missing"]) == 4,
            "unexpected change to the production hold")
    row = record["models"][name]
    result = admit_model.admit(Path(row["path"]), ModelPins(), model_id=name)
    require(result["model"] == name and all(result[k] == row[k] for k in
            ("sha256", "size_bytes", "license", "revision")), "artifact differs from reviewed GGUF")
    return {k:v for k,v in result.items() if k != "path"}


def validate_grant(grant, name, packet, request_id, day, mode, model_sha, candidate_sha):
    require(grant and type(day) is date and time.monotonic() < grant["expiry"], "expired or missing grant")
    require(mode == "complete" and (name, digest(packet), request_id, day, mode, model_sha, candidate_sha)
            == grant["binding"], "grant scope mismatch")
    decision = grant["decision"]
    require(grant["decision_sha256"] == digest(decision) and decision["permitted"] is True
            and decision["request_id"] == request_id and decision["alias"] == routes.ALIASES[name]
            and decision["artifacts_sha256"] == digest(grant["manifest"]), "unbound policy")
    gate.checked_message(packet, request_id)
    require(grant["release"] == scope.checked_release(verify_evidence()), "changed launch identity")


def check_grant(*parameters):
    """Check before opening a model. A failed check always removes this thread's permit."""
    try:
        validate_grant(getattr(LOCAL, "pending", None), *parameters)
    except BaseException:
        LOCAL.pending = None
        raise
    return True


def consume_grant(name, packet, request_id, day, mode, model_sha, candidate_sha, worker_sha):
    """Issue one final HIVE decision binding the per-build executable on the locked-handle path."""
    grant = getattr(LOCAL, "pending", None)
    LOCAL.pending = None
    validate_grant(grant, name, packet, request_id, day, mode, model_sha, candidate_sha)
    require(type(worker_sha) is str and len(worker_sha) == 64 and
            all(c in "0123456789abcdef" for c in worker_sha), "invalid executable digest")
    first = grant["decision"]
    envelope = dict(**grant["manifest"], worker_sha256=worker_sha, decision_sha256=first["decision_sha256"])
    authorized = routes.decide(name, first["job"], request_id, first["token_count"], first["endpoint"],
                               admitted=True, artifacts_sha256=digest(envelope))
    require(authorized["permitted"] is True and authorized["alias"] == first["alias"] and
            authorized["policy_sha256"] == first["policy_sha256"] and
            authorized["artifacts_sha256"] == digest(envelope) and time.monotonic() < grant["expiry"],
            "final route decision denied")
    return dict(worker_sha256=worker_sha, launch_decision_sha256=authorized["decision_sha256"],
                launch_artifacts_sha256=authorized["artifacts_sha256"], launch_binding=authorized["binding"])


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate key")
    return result


def exact_request(payload, packet, backend):
    require(0 < len(payload) <= 8192, "body size")
    data = json.loads(payload, object_pairs_hook=unique)
    require(type(data) is dict and set(data) <= {"messages", "model", "temperature", "max_tokens", "stream"},
            "unexpected request fields")
    require(data.get("model") == backend.model and data.get("messages") == packet["messages"]
            and type(data.get("max_tokens")) is int and data["max_tokens"] == 128
            and data.get("stream", False) is False
            and type(data.get("temperature", 0)) in (int, float) and data.get("temperature", 0) == 0,
            "gateway altered approved request")


def peer_allowed(server, peer):
    # Check both ends of this exact established connection, not just loopback.
    import psutil
    require(peer[0] == sc.LOOPBACK and server.gateway.proc.poll() is None, "inactive gateway")
    pids = set(sc.job_pids(server.gateway.job))
    matches = {c.pid for c in psutil.net_connections(kind="tcp4") if c.status == psutil.CONN_ESTABLISHED
               and c.laddr == peer and c.raddr == server.server_address}
    require(len(matches) == 1 and matches <= pids, "client is not the nominated gateway")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_error(self, code, message=None, explain=None):
        # A malformed request line or unsupported method is always a protocol error.
        self.server.fault = "rejected HTTP request"
        return super().send_error(code, message, explain)

    def do_GET(self):
        # LiteLLM polls even OpenAI-compatible backends for a catalogue. Reject
        # just that empty probe without touching a request slot or publishing data.
        # It may have disconnected while this serial server ran a long completion.
        if not (self.path == "/v1/models" and not self.headers.get_all("Transfer-Encoding")
                and not self.headers.get_all("Expect")
                and self.headers.get_all("Content-Length", []) in ([], ["0"])):
            self.send_error(404)
            return
        self.close_connection = True
        self.server.denied_catalogues += 1
        try:
            self.send_response_only(404)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            self.server.closed_catalogues += 1

    def do_POST(self):
        server = self.server
        validated = False
        try:
            peer_allowed(server, self.client_address)
            require(self.path == "/v1/chat/completions" and not self.headers.get_all("Transfer-Encoding")
                    and self.headers.get_content_type() == "application/json"
                    and len(self.headers.get_all("Content-Length", [])) == 1, "unsupported request")
            n = int(self.headers["Content-Length"])
            require(0 < n <= 8192, "oversize request")
            data = self.rfile.read(n)
            require(len(data) == n, "short read")
            validated = True
            reply = server.run_once(data)
        except Exception as exc:
            if not validated:
                server.fault = "unverified HTTP request"
            server.error = str(exc)[:120] if type(exc) is ValueError else type(exc).__name__
            self.reply(503, {"error":{"message":"No eligible completion", "type":"unavailable"}})
            return
        self.reply(200, reply)

    def reply(self, status, payload):
        data = journey.encode(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        require(self.wfile.write(data) == len(data), "short response")
        self.wfile.flush()
        self.server.written = True


class Endpoint(HTTPServer):
    allow_reuse_address = False
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # Use TCPServer's numeric bind, avoiding FQDN / DNS lookup.
        super(HTTPServer, self).server_bind()

    def get_request(self):
        sock, peer = super().get_request()
        sock.settimeout(3)
        return sock, peer

    def finish_request(self, request, client_address):
        # TCP-only startup checks and abandoned connections carry no HTTP grant.
        # Peek before constructing a handler. Once a request starts, only a
        # rejected, empty catalogue probe may disconnect without failing the trial.
        try:
            first = request.recv(1, socket.MSG_PEEK)
        except (ConnectionResetError, ConnectionAbortedError):
            self.unstarted_resets += 1
            return
        if not first:
            return
        self.written = False
        super().finish_request(request, client_address)
        if self.written:
            self.sent.set()

    def handle_error(self, request, client_address):
        self.error = "connection ended"
        self.fault = "connection ended"

    def run_once(self, data):
        slot, self.slot = self.slot, None
        self.hits += 1
        require(slot is not None and time.monotonic() < slot["expiry"], "no active request")
        packet, day, decision = slot["packet"], slot["day"], slot["decision"]
        name = self.name
        require(self.backend.alias == decision["alias"] == routes.ALIASES[name]
                and decision["endpoint"] == self.gateway.url + "/v1", "route binding differs")
        exact_request(data, packet, self.backend)
        expected_id = decision["request_id"]
        gate.checked_message(packet, expected_id)
        if slot["mode"] == "disabled":
            self.disabled = True
            raise ValueError("backend deliberately disabled")
        require(slot["mode"] in ("smoke", "complete") and decision["permitted"] is True,
                "request denied")
        # A rehearsal executes only the inert vocabulary probe. Its fixed reply
        # cannot be confused with a classification or passed to checked_answer.
        if slot["mode"] == "smoke":
            require(packet == journey.synthetic_request(), "only the rehearsal fixture may use the probe")
            result = cpu.probe(name, day)
            require(result["model_loaded"] is False, "unexpected inference in rehearsal")
            answer = "VOCABULARY_ONLY"
            count = 0
        else:
            require(slot["admission"]["model"] == name, "wrong model")
            manifest = slot["manifest"]
            release = scope.checked_release(verify_evidence())
            require(release == manifest["release"] and manifest["mode"] == "complete"
                    and manifest["model_sha256"] == slot["admission"]["sha256"]
                    and manifest["day"] == day.isoformat(), "changed manifest")
            LOCAL.pending = dict(expiry=time.monotonic()+360, manifest=manifest, release=release,
                                 decision=decision, decision_sha256=digest(decision),
                                 binding=(name, digest(packet), expected_id, day, "complete",
                                          manifest["model_sha256"], manifest["candidates_sha256"]))
            try:
                result = cpu.complete(name, packet, expected_id, day)
            finally:
                LOCAL.pending = None
            require(result["status"] == "CONSTRAINED_COMPLETION" and result["framed"] is True
                    and result["artifact_sha256"] == slot["admission"]["sha256"]
                    and result["context"] == 4096 and result["offload"] == 0 and result["parallel"] == 1
                    and result["threads"] == 1 and result["batch_threads"] == 1, "runtime mismatch")
            gate.verify_output_ids(name, result["output_ids"])
            answer, count = result["answer"], len(result["output_ids"])
        boundary(result)
        require(result["cleanup"] is True and result["gpu_offload"] is False, "unverified worker cleanup or CPU")
        vocab = (cpu.METADATA / name / "tokenizer.json").read_bytes()
        input_count = gate.verify_worker_ids(name, packet, expected_id, day, vocab, result["input_ids"])
        require(input_count == decision["token_count"], "unbound token count")
        self.result = {k:v for k,v in result.items() if k not in ("input_ids","output_ids","answer")}
        self.result.update(input_tokens=input_count, output_tokens=count,
                           input_sha256=digest(result["input_ids"]), answer_sha256=sha256(answer.encode()).hexdigest())
        if count:
            self.result["output_sha256"] = digest(result["output_ids"])
        return {"id":"g1-"+expected_id[:20], "object":"chat.completion", "created":int(time.time()),
                "model":self.backend.model, "choices":[{"index":0,"finish_reason":"stop",
                "message":{"role":"assistant","content":answer}}],
                "usage":{"prompt_tokens":input_count,"completion_tokens":count,"total_tokens":input_count+count}}


@contextmanager
def service():
    with ExitStack() as stack:
        nodes = {}
        for name in ("nanbeige","incumbent"):
            node = stack.enter_context(Endpoint((sc.LOOPBACK,0),Handler))
            node.name, node.slot, node.hits, node.error = name, None, 0, None
            node.fault, node.unstarted_resets, node.sent = None, 0, threading.Event()
            node.denied_catalogues = node.closed_catalogues = 0
            nodes[name] = node
        backends = sc.g1_backends(*(node.server_port if hasattr(node,'server_port') else node.server_address[1]
                                  for node in nodes.values()))
        gateway = sc.Sidecar(backends)
        for node, backend in zip(nodes.values(),backends):
            node.gateway, node.backend = gateway, backend
            thread = threading.Thread(target=node.serve_forever, args=(.1,), daemon=False)
            thread.start()
            stack.callback(thread.join)
            stack.callback(node.shutdown)
        stack.enter_context(gateway)
        require(gateway.audit_network()["ok"], "nonlocal gateway socket")
        yield nodes, gateway


def invoke(nodes, gateway, name, job, packet, mode, *, controller=None):
    require(mode in ("disabled", "smoke", "complete"), "bad mode")
    evidence = verify_evidence()
    release = scope.checked_release(evidence) if mode == "complete" else None
    day = datetime.now(timezone.utc).date()
    trusted = packet["request_id"]
    prepped = cpu.prepare(name, packet, trusted, day)
    count = len(prepped[1])
    if mode == "complete":
        require(type(controller) is LiveNotes and controller.current() == packet and controller.job == job,
                "controller did not authorize this request")
        cpu.headroom(cpu.MEMORY[name])
    admission = admit(name)
    require(admission["model"] == name, "no artifact admission")
    manifest = dict(mode=mode, model_sha256=admission["sha256"], candidates_sha256=prepped[3].hex(),
                    day=day.isoformat(), evidence_sha256=evidence, release=release,
                    tokenizer_sha256=gate.TOKENIZER[name][1], native_input_sha256=digest(prepped[1]))
    decision = routes.decide(name,job,trusted,count,gateway.url+"/v1",admitted=True,
                             artifacts_sha256=digest(manifest))
    require(decision["permitted"] is True and decision["alias"] == routes.ALIASES[name]
            and decision["artifacts_sha256"] == digest(manifest), "HIVE refuted route")
    node = nodes[name]
    before = {n:s.hits for n,s in nodes.items()}
    require(node.slot is None and gateway.audit_network()["ok"], "occupied or nonlocal")
    require(all(s.fault is None for s in nodes.values()), "prior transport fault")
    initial_resets = node.unstarted_resets
    node.sent.clear()
    node.result = node.error = None
    node.disabled = False
    node.slot = dict(mode=mode, packet=packet, day=day, expiry=time.monotonic()+30,
                     decision=decision, admission=admission, manifest=manifest)
    trace = dict(model=name, alias=decision["alias"], mode=mode, adopted_revision=admission["revision"],
                 request_id=trusted, day=day.isoformat(), token_count=count,
                 input_digest=decision["binding"], policy_sha256=decision["policy_sha256"],
                 decision_sha256=decision["decision_sha256"], artifacts_sha256=digest(manifest),
                 manifest=manifest)
    start = time.monotonic()
    try:
        reply = gateway.complete(decision["alias"], packet["messages"], max_tokens=128, timeout=590)
    except sc.SidecarError as exc:
        if not (mode == "disabled" and node.disabled and node.result is None):
            raise ValueError("Gateway failed: "+str(exc)+" / "+str(node.error)) from None
        reply = None
    finally:
        node.slot = None
    require(node.sent.wait(3) and gateway.audit_network()["ok"] and
            all(s.fault is None and s.hits == before[n]+int(n == name) for n,s in nodes.items()),
            "incomplete response, transport fault or route escaped or retried")
    trace.update(elapsed_s=round(time.monotonic()-start,3), backend_requests=1, other_backend_requests=0,
                 unstarted_resets=node.unstarted_resets-initial_resets, response_sent=True,
                 denied_catalogues_total=node.denied_catalogues, closed_catalogues_total=node.closed_catalogues)
    if mode == "disabled":
        require(reply is None and node.disabled and node.error == "backend deliberately disabled",
                "disabled backend succeeded or had an unexpected failure")
        trace.update(status="REFUSED",model_loaded=False)
        return trace,None
    result = node.result
    require(node.error is None and result is not None and reply["finish_reason"] == "stop"
            and result["answer_sha256"] == sha256(reply["text"].encode()).hexdigest()
            and reply["usage"] == {"prompt_tokens":count,"completion_tokens":result["output_tokens"]},
            "gateway reply mismatch")
    trace.update(result)
    if mode == "smoke":
        require(reply["text"] == "VOCABULARY_ONLY", "wrong rehearsal result")
        return trace,None
    return trace,reply["text"].encode("ascii")


def rehearse():
    # Gate the real broker against a harmless synthetic packet. No model authority.
    review_base = subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT, text=True).strip()
    subprocess.run(["git","diff","--quiet",review_base,"--",*scope.SOURCES],cwd=ROOT,check=True)
    subprocess.run(["git","ls-files","--error-unmatch","--",*scope.SOURCES],cwd=ROOT,
                   stdout=subprocess.DEVNULL,check=True)
    identity = scope.inventory()
    evidence = verify_evidence()
    packet = journey.synthetic_request()
    job = "wo-" + digest(["public rehearsal",packet])[:16]
    with service() as (nodes,gateway):
        results = {}
        for name in ("nanbeige", "incumbent"):
            off,_ = invoke(nodes,gateway,name,job,packet,"disabled")
            smoke,_ = invoke(nodes,gateway,name,job,packet,"smoke")
            results[name] = [off, smoke]
    require(verify_evidence() == evidence and identity == scope.inventory(), "rehearsal evidence changed")
    return dict(scope="synthetic vocabulary only", activation=False, routes=results,
                teardown=cleanup(gateway), identity=identity, evidence_sha256=evidence,
                status="PASS", model_calls=0, review_base=review_base)


def cleanup(gateway):
    result = gateway.evidence
    require(result["tree_gone"] and result["port_closed"] and result["scratch_removed"]
            and not result["key_in_files"], "gateway cleanup failed")
    return result


class LiveNotes:
    """Create a new private trial under the released controller. No imported jobs."""
    def __init__(self, home, cli, pair):
        require(pair in ("harbor","orchard"), "unknown fixture")
        self.home,self.cli,self.recipe = home,cli,pair+"-compare"
        new = self.call("ask",pair,notes.QUESTION)
        require(new["duplicate"] is False, "expected fresh comparison")
        self.job = new["job"]
        row, = self.call("drain")
        require(row["job"] == self.job and row["state"] == "ACCEPTED", "job not delivered")
        initial = self.open(self.job)
        self.record = trial.inspect(home,self.job,initial,recoveries=0)
        self.packet = journey.request(self.job,self.recipe,initial)

    def call(self,*args):
        trial.guard()
        return self.cli.invoke(self.home,*args)

    def open(self,job):
        require(job==self.job, "wrong job")
        return self.call("open",job)

    def current(self):
        opened = self.open(self.job)
        require(self.record == trial.inspect(self.home,self.job,opened,recoveries=0),
                "job or archive changed")
        return journey.request(self.job,self.recipe,opened)

    def restart(self):
        row, = self.call("restart")
        require(row["job"] == self.job and row["state"] == "ACCEPTED" and row["attempts"] == 1,
                "unexpected restart")
        require(self.current() == self.packet, "job changed on restart")

    def accept(self,answer):
        return journey.resolve(self.job,self.recipe,self.packet["request_id"],answer,reopen=self.open)


def controlled(pair,sequence):
    require(pair in ("harbor","orchard") and sequence in ("primary","alternate","failover"), "unapproved trial")
    release = scope.checked_release(verify_evidence())
    first = "incumbent" if sequence=="alternate" else "nanbeige"
    trace = dict(work_id="G1-controlled-notes", scope="single-turn constrained classification",
                 fixture=pair, sequence=sequence, started=datetime.now(timezone.utc).isoformat(),
                 evidence_sha256=verify_evidence(), release=release, routes=[], permanent_activation=False,
                 paid_usd=0, release_gate="NOT_RUN", production_admission="BLOCKED",
                 sequence_detail={"primary":"refuse primary, run primary",
                                  "alternate":"refuse alternate, run alternate",
                                  "failover":"refuse primary, run alternate, restore primary"}[sequence])
    cli = trial.load_cli()
    with cli.profile() as home:
        live = LiveNotes(home,cli,pair)
        trace["source"] = live.record
        # The original HIVE document and its receipt remain immutable. The
        # classifier is an independently verified projection of that artifact.
        with service() as (nodes,gateway):
            off,none = invoke(nodes,gateway,first,live.job,live.packet,"disabled")
            trace["routes"].append(off)
            require(none is None and live.accept(None)["notice"] == notes.NOTICE, "disabled fallback")
            modes = ["incumbent","nanbeige"] if sequence=="failover" else [first]
            responses = []
            for name in modes:
                observed,answer = invoke(nodes,gateway,name,live.job,live.packet,"complete",controller=live)
                try:
                    checked = live.accept(answer)
                except ValueError as exc:
                    if str(exc) != "unexpected answer":
                        raise
                    observed["classification"] = "WITHHELD"
                    checked = None
                else:
                    require(checked["artifact"] == live.record["artifact"], "artifact mismatch")
                    observed["classification"] = "VERIFIED"
                responses.append((answer,checked))
                trace["routes"].append(observed)
            trace["loopback_audit"] = gateway.audit_network()
            require(trace["loopback_audit"]["ok"], "unexpected gateway traffic")
        trace["teardown"] = cleanup(gateway)
        live.restart()
        for answer,valid in responses:
            if valid is not None:
                require(valid == live.accept(answer), "classification changed after restart")
            else:
                require(live.accept(None)["labels"] is None, "withheld answer used")
        trace["one_unchanged_delivery"] = True
        trace["status"] = "PASS" if all(r is not None for _,r in responses) else "WITHHELD"
        trace["model_calls"] = len(responses)
        trace["finished"] = datetime.now(timezone.utc).isoformat()
    require(not home.exists(), "project leaked")
    return trace


if __name__ == "__main__":
    if sys.argv[1:] == ["--rehearse"]:
        print(json.dumps(rehearse(),sort_keys=True))
    elif sys.argv[1:] == ["--check"]:
        print(verify_evidence())
    elif len(sys.argv)==4 and sys.argv[1]=="--controlled":
        result = controlled(sys.argv[2],sys.argv[3])
        print("G1_RESULT "+json.dumps(result,sort_keys=True),flush=True)
        sys.exit(0 if result["status"]=="PASS" else 2)
    else:
        raise SystemExit("Expected --rehearse, --check or --controlled <fixture> <sequence>")
