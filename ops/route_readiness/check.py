"""Offline evidence crosswalk. No grants, model reads, configuration changes or verdict updates."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
PY = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
GIT = Path("C:/Program Files/Git/cmd/git.exe")
CACHE = Path("D:/hive-work/genesis-checks-1217/metadata")
P = "ledger/overseer/packets/"
M = P + "HX-MASTER/a2/"
F = P + "HX-MASTER/a1/fixtures/"
R = "receipts/"
DONE = ("W07-PROFILE", "W07-PREFLIGHT", "W28", "W28-NOTES", "W28-REC", "W31-BOX", "W31-FAULTS")
EXTERNAL = ("HI-03", "HI-04", "HI-05", "HI-06", "HI-08")
NAMES = ("nanbeige", "incumbent")
PAIRS = ("harbor", "orchard")
TRIALS = {"harbor": R+"g1_harbor_primary.json", "orchard": R+"g1_orchard_failover.json"}
STATIC, VIEW, TRIAL = "ops/g1_cpu_preflight.py", "ops/g1_journey_view.py", "ops/g1_trial_evidence.py"
SCOPE = ("ledger/overseer/QUEUE.json", M+"scope-v3.json", M+"dependencies-final.json",
         M+"owner-inputs.md", P+"HX-MASTER/a1/thresholds.json", P+"W28/a1/evaluation-freeze.json",
         "decisions/OWNER_2026-12-12.md", "decisions/OWNER_2026-12-13_full_access.md",
         "decisions/D16.md", "workorders/S0-04.md", "workorders/S0-05.md",
         R+"MASTER-session15.md", R+"release-readiness-session15.json",
         *(P+name+"/a1/integration.json" for name in DONE))
HISTORY = (M+"faults-after.jsonl", M+"supervisor-a.json", M+"exposure-check.json",
           M+"cross-verify-b.json", M+"saved-before15.json", M+"controller-c.json", M+"admission-a.json",
           "pins.yaml", R+"G1-upstream.json", R+"G1-static-review.json",
           R+"g1_token_probe.json", R+"g1_token_candidates.json", R+"g1_token_framed.json",
           R+"g1-notes-proof.json", R+"g1-notes-view.json", R+"g1-notes-recovery.json",
           R+"g1_model_views.json", R+"g1_sidecar_rehearsal.json", R+"g1_sidecar_rehearsal_v2.json", *TRIALS.values(),
           *(R+"g1_orchard_"+k+".json" for k in ("attempt1", "attempt2", "attempt3", "recovery1", "failure2")))
COMPUTATION = (STATIC, VIEW, TRIAL, "ops/check_s0_05_routes.py", "ops/g1_journey.py",
               "ops/g1_journey_trial.py", "scaffold/workspace/genie.py", "scaffold/runner/genie_notes.py",
               "scaffold/runner/genie_documents.py", "scaffold/runner/file_primitives.py",
               F+"manifest.json", *(F+n+"-v"+str(i)+".txt" for n in (*PAIRS, "atlas") for i in (1, 2)))
GROUPS = {"scope": SCOPE, "history": HISTORY, "computation": COMPUTATION}


def wire(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def sha(value):
    return sha256(value).hexdigest()


def digest(table):
    return sha(wire({name: sha(body) for name, body in table.items()}))


# Each pin covers compact sorted ASCII JSON mapping the listed names to raw
# SHA-256 digests. These are immutable historical observations, never policy.
PINS = {
    "scope": "9a2975a7a9cac9e6a77f28bbe17c025477c051e71943adfba60d43ccc60d1b86",
    "history": "4632d0624f2895ebe1ddb9bbf03ec1c239272dad2684c1da72b6c188d7eb396d",
    "computation": "365f7afc05dc2820ab6096d1a300457d0160076290bcdba9ee9059ee0b521c7f",
}
BINARIES = {PY: "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082",
            GIT: "7b7971dd13f0c3a284e538601f2f9770b3a87dfaccb5fb52d68141c67ed22364"}
RESULTS = {"static": "291fad37d4fbc9d4ab8910612a40a4195e8e4ce54fdc18af15a62014f53b6acc",
           "harbor": "c691ae64c9384db950975677384d68e231db81267b723e71f0a6c62c9486ca2a",
           "orchard": "f32c821bbdc1f06b3c381186572510ec73220cdbabd1ccbbeedb3d1f01871cf2"}
COMMANDS = {
    "static": (("-IB", "-S", STATIC), 2),
    "view": (("-IB", "-S", VIEW, "--check"), 0),
    "harbor": (("-IB", TRIAL, "--harbor", "--evidence"), 0),
    "orchard": (("-IB", TRIAL, "--orchard", "--evidence"), 0),
}
HOLD = dict(schema="route-readiness-v1", production_admission="BLOCKED", permanent_activation=False,
            release_gate="NOT_RUN", release_authorized=False, runtime_probe="NOT_RUN")


def need(condition):
    if not condition:
        raise ValueError("unverified evidence")


def same(a, b):
    need(wire(a) == wire(b))


def parse(raw):
    def unique(pairs):
        obj = dict(pairs)
        need(len(obj) == len(pairs))
        return obj
    obj = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
    wire(obj)  # Reject NaN, Infinity and out-of-range exponents.
    return obj


def guard():
    for folder in (ROOT, ROOT/"ledger/overseer", ROOT/"runtime", ROOT/"ops/route_readiness", CACHE):
        need(not os.path.lexists(folder/"STOP"))


def read(path, limit=524288):
    need(path.resolve(strict=True) == path)
    st = path.lstat()
    # The pinned Git for Windows installation shares its executable by hardlink.
    need(stat.S_ISREG(st.st_mode) and (path == GIT or st.st_nlink == 1) and 0 < st.st_size <= limit)
    with path.open("rb") as stream:
        need(os.path.samestat(st, os.fstat(stream.fileno())))
        data = stream.read(limit + 1)
    after = path.lstat()
    need(os.path.samestat(st, after) and len(data) == st.st_size == after.st_size
         and after.st_mtime_ns == st.st_mtime_ns)
    return data


def verify_groups(raw):
    need(set(raw) == {name for group in GROUPS.values() for name in group})
    for key, paths in GROUPS.items():
        need(digest({n: raw[n] for n in paths}) == PINS[key])


def snapshot():
    guard()
    need(Path(sys.executable) == PY and sys.flags.isolated and sys.flags.no_site
         and sys.dont_write_bytecode and not sys.flags.optimize)
    for binary, expected in BINARIES.items():
        need(sha(read(binary)) == expected)
    raw = {name: read(ROOT/name) for paths in GROUPS.values() for name in paths}
    verify_groups(raw)
    for pkg in ("ops", "tools", "scaffold", "scaffold/runner", "scaffold/durable"):
        need(not os.path.lexists(ROOT/pkg/"__init__.py"))
    upstream = parse(raw[R+"G1-upstream.json"])
    for name in NAMES:
        entries = upstream["models"][name]["upstream_files"]
        names = ("config.json", "tokenizer_config.json", "tokenizer.json")
        if name == "incumbent":
            names += ("chat_template.jinja",)
        need(set(entries) == set(names))
        for file in names:
            data = read(CACHE/name/file, 32 << 20)
            same(entries[file], dict(bytes=len(data), sha256=sha(data)))
    guard()
    return raw


def replay():
    """Only the four read-only entry points above. No inherited tokens, CLI paths or grants."""
    result = {}
    for name, (args, code) in COMMANDS.items():
        guard()
        proc = subprocess.run([str(PY), *args], cwd=ROOT, stdin=subprocess.DEVNULL,
                              env={"SYSTEMROOT": r"C:\Windows", "WINDIR": r"C:\Windows",
                                   "PATH": r"C:\Windows\System32"},
                              capture_output=True, timeout=90)
        need(proc.returncode == code and not proc.stderr and 0 < len(proc.stdout) < 32768)
        if name == "view":
            expected = b"PASS verified fixture projection " + sha(read(ROOT/(R+"g1-notes-view.json"))).encode()
            need(proc.stdout.splitlines() == [expected])
            continue
        result[name] = parse(proc.stdout)
        need(sha(wire(result[name])) == RESULTS[name])
    return result


def history(docs):
    queue = docs["ledger/overseer/QUEUE.json"]["tasks"]
    by_id = {x["id"]: x for x in queue}
    scope, closure = docs[M+"scope-v3.json"], docs[M+"dependencies-final.json"]
    need(len(by_id) == len(queue))
    same(closure["current"], dict(total=len(queue), states=dict(Counter(x["state"] for x in queue))))
    same(closure["current"]["states"], dict(DONE=120, BLOCKED_HARD=12, BLOCKED_OWNER=12))
    need(closure["source"] == "e0fd501e9ccb927f7fe24c951999bad8535c4101d25d466b36040cb07563aa2c")
    gate = scope["phases"]["G1"]
    need(gate["work_order"] == "W28 / W07 / W31" and gate["status"] == "OPEN"
         and gate["depends_on"] == ["P0"] and len(gate["acceptance"]) == 28)
    w31 = [item["line"] for item in scope["phases"]["P7"]["acceptance"] if "W31" in item["criterion"]]
    same(w31, [476, 477, 478, 479])
    need(by_id["W07"]["state"] == "BLOCKED_OWNER" and "W31" not in by_id
         and all(by_id[name]["state"] == "BLOCKED_HARD" for name in EXTERNAL))
    for name in DONE:
        record = docs[P+name+"/a1/integration.json"]
        need(by_id[name]["state"] == "DONE" and record["id"] == name
             and {"contract", "security", "test", "fallback"} <= record["after"].keys())
        for case in record["after"].values():
            need(case["revision"] == record["commit"])
            same(case["exit"], 0)
    frozen = docs[P+"W28/a1/evaluation-freeze.json"]
    need(frozen["release_credit"] is False and frozen["holdout_access"] == "NOT_GRANTED" and
         frozen["policies"]["S0-05"]["available"] == "NO_ALTERNATIVE")
    same([frozen["unseen_cases_received"], frozen["live_runs"]], [0, 0])
    release = docs[R+"release-readiness-session15.json"]
    need(release["production_base"] is release["release_url"] is None and release["status"] == "BLOCKED")
    outcomes = {row["id"]: row["release"]["status"] for row in release["gates"]}
    need(len(outcomes) == len(release["gates"]) == 20)
    same(dict(Counter(outcomes.values())), {"BLOCKED": 10, "UNRUN": 10})
    relevant = {name: outcomes[name] for name in ("L04", "L10", "L12", "L20")}
    need(set(relevant.values()) == {"BLOCKED"})
    return dict(queue=closure["current"], W07=by_id["W07"]["state"], G1=gate["status"],
                scoped_done=list(DONE), W31_master_lines=w31, external_orders=list(EXTERNAL),
                release=relevant, frozen_alternate=frozen["policies"]["S0-05"]["available"])


def provenance(docs, static):
    """Bind three distinct identities: base metadata, distributor GGUF and observed runtime."""
    admission, upstream = docs[M+"admission-a.json"], docs[R+"G1-upstream.json"]
    probe, framed = (docs[R+"g1_token_"+x+".json"] for x in ("probe", "framed"))
    choices = docs[R+"g1_token_candidates.json"]
    need(static["status"] == admission["decision"] == "BLOCKED" and
         static["activation"] is admission["active"] is False and static["failover"] == "NO_ALTERNATIVE")
    same(admission["requested"], dict(context=4096, input_limit=2048, output_limit=128, offload=0, parallel=1))
    need(probe["activation"] is framed["activation"] is choices["activation"] is False
         and probe["llama_cpp"] == admission["tools"]["llama.cpp"]["version"] == "b12977"
         and probe["runtime_zip_sha256"] == framed["runtime_zip_sha256"] == choices["runtime_zip_sha256"]
         and admission["tools"]["llama.cpp"]["publisher_digest"] == "sha256:" + probe["runtime_zip_sha256"])
    proof = {}
    for name, quant, slots, opening in (("nanbeige", "Q4_K_M", 37, [13, 166104, 13, 13]),
                                      ("incumbent", "MXFP4", 1069, [200005, 17196, 200008])):
        pin = docs["pins.yaml"]["models"][name]
        a, u, p, c, f = (doc["models"][name] for doc in (admission, upstream, probe, choices, framed))
        need(pin["status"] == "ADMITTED" and quant in pin["filename"] and p["eligible"] is False
             and static["models"][name]["eligible"] is False and u["activation"] == "BLOCKED")
        for field in ("sha256", "size_bytes", "revision", "license"):
            same(a[field], pin[field])
        need(a["revision"] == u["gguf_revision"] and a["base_model"] == u["repository"] == p["repository"]
             and u["revision"] == p["upstream_revision"] and a["template_sha256"] == a["publisher_template_sha256"]
             == u["gguf_template_sha256"] == p["gguf_template_sha256"]
             and p["upstream_template_sha256"] == u["template_sha256"]
             and u["upstream_files"]["tokenizer.json"]["sha256"] == p["tokenizer_sha256"] == c["tokenizer_sha256"])
        match = name == "nanbeige"
        need(u["template_equal"] is p["templates"]["byte_equal"] is match
             and (u["template_sha256"] == a["template_sha256"]) is match)
        if not match:
            same(p["templates"]["final_guard"], dict(upstream=True, gguf=False))
            need(p["templates"]["include_directive"] is False and len(p["templates"]["differing_sections"]) == 3)
        same(u["token_mismatch_count"], 0)
        same(p["unused_type5"], slots)
        same(u["unspecified_slots"], slots)
        same(p["first_unused_id"], p["explicit_tokens"])
        same(p["explicit_tokens"], u["explicit_token_count"])
        same(p["explicit_tokens"] + slots, a["token_count"])
        same(p["last_unused_id"] + 1, a["token_count"])
        same(f["opening_ids"], opening)
        same(f["eos"], a["ids"]["eos"])
        need(c["zero_tensor_sha256"] == p["zero_tensor_sha256"] == f["zero_tensor_sha256"])
        same([c["combinations"], f["distinct"], f["full_sequences"]], [54, 54, 162])
        need(len(p["notes"]) == 12 and p["notes"].keys() == f["recipes"].keys())
        for recipe, vector in p["notes"].items():
            same(vector["default_auto_tokens"] - vector["prompt_tokens"], 1 if match else 0)
            same(f["recipes"][recipe]["candidates"], 27 if recipe.endswith("-compare") else 9)
            need(0 < vector["prompt_tokens"] <= 2048 and 0 < f["recipes"][recipe]["tokens"] <= 128)
        proof[name] = dict(base_revision=u["revision"], gguf_revision=pin["revision"], quant=quant,
                           upstream_template_equal=match, first_denied_id=p["first_unused_id"], unused=slots,
                           framed_sequences=f["full_sequences"], artifact_record=pin["status"],
                           operational_eligibility="UNESTABLISHED")
    return proof


def delivery(job, recovered):
    same(job["model_calls"], 0)
    same(job["recoveries"], recovered)
    same(job["acceptances"], 1)
    same(job["dbos_steps"], ["rank", "rank", "seal", "deliver"])
    need(set(job["members"]) == {"report.md", "report.pdf", "report.html", "evidence.json"})


def fixtures(raw, docs):
    proof, view, recoveries = (docs[R+"g1-notes-"+name+".json"] for name in ("proof", "view", "recovery"))
    need(proof["model"] == "NOT_RUN" and view["truth"] == "verified-fixture"
         and proof["fixture_manifest"] == sha(raw[F+"manifest.json"])
         and proof["controller_sha256"] == sha(raw["scaffold/workspace/genie.py"]))
    same(view["model_calls"], 0)
    manifest = docs[F+"manifest.json"]
    need(manifest["fixture"] is True and set(manifest["pairs"]) == {*PAIRS, "atlas"})
    sources = {}
    for pair, records in manifest["pairs"].items():
        for version, file in enumerate(records, 1):
            name = pair+"-v"+str(version)+".txt"
            data = raw[F+name]
            same(file, dict(path=name, sha256=sha(data), bytes=len(data)))
            sources[name] = data
    seen, citations = set(), 0
    for pair, summary in zip(PAIRS, view["pairs"], strict=True):
        need(pair == summary["id"] and summary["checklist"]["selected"] == ["C1", "C3"])
        for key, job in zip(("compare", "checklist"), proof["jobs"][pair], strict=True):
            delivery(job, 0)
            need(job["artifact"] == summary[key]["artifact"] and job["job"] not in seen)
            seen.add(job["job"])
        for change in summary["compare"]["changes"]:
            for version, key in enumerate(("before", "after"), 1):
                ref = change[key]
                if ref is None:
                    continue
                name = pair+"-v"+str(version)+".txt"
                data = sources[name]
                start, size = ref["offset"], ref["length"]
                need(ref["file"] == name and sha(data) == ref["sha256"]
                     and type(start) is type(size) is int and start >= 0 and 0 < size <= len(data)-start
                     and ref["text"].encode("utf8") == data[start:start+size])
                same(ref["line"], 1 + data[:start].count(b"\n"))
                citations += 1
    need(citations == 8 and len(recoveries) == 2)
    for record in recoveries:
        need(record["controller_sha256"] == proof["controller_sha256"] and record["cpu_admission"] is False
             and record["model"] == record["backend_failover"] == "NOT_RUN"
             and record["deterministic"] == "PASS" and record["result"]["job"] not in seen)
        delivery(record["result"], 1)
        seen.add(record["result"]["job"])
    faults = docs[M+"faults-after.jsonl"]
    same([item["mode"] for item in faults], ["pressure", "disk", "invalid", "verifier", "locked"])
    for case in faults:
        need(case["pass_check"] is True and case["observed"]["committed"] is case["observed"]["saved"] is False)
    need(docs[M+"cross-verify-b.json"]["passed"] is True
         and docs[M+"supervisor-a.json"]["both_locks_released"] is docs[M+"supervisor-a.json"]["pass_check"] is True)
    same(docs[M+"exposure-check.json"]["canary_matches"], 0)
    same(docs[M+"saved-before15.json"]["citations"], 18)
    return dict(compare_and_checklist_exports=4, comparison_citations_checked=citations,
                recovery_observations=len(recoveries), model_calls=0, fixture_fault_records=len(faults))


def trial(pair, raw, docs, verified):
    record = docs[TRIALS[pair]]
    report = verified[pair]
    view, audit = report["projection"], report["evidence"]
    same(sha(wire(view)), audit["projection_sha256"])
    same(audit["trial_sha256"], sha(raw[TRIALS[pair]]))
    need(view["status"] == "VERIFIED" and view["fixture"] == record["fixture"] == pair
         and view["activation"] is record["permanent_activation"] is False
         and view["production_admission"] == record["production_admission"] == "BLOCKED"
         and view["release_gate"] == record["release_gate"] == "NOT_RUN")
    same(view["notes_model_calls"], 0)
    same(view["refused_controls"], 1)
    source = record["source"]
    delivery(source, 0)
    need(record["one_unchanged_delivery"] is True and source["artifact"] == audit["archive_sha256"]
         and source["job"] not in {row["job"] for row in docs[R+"g1-notes-proof.json"]["jobs"][pair]})
    disabled, *runs = record["routes"]
    need(disabled["model"] == "nanbeige" and disabled["status"] == "REFUSED"
         and disabled["mode"] == "disabled" and disabled["model_loaded"] is False)
    order = ["nanbeige"] if pair == "harbor" else ["incumbent", "nanbeige"]
    same([run["model"] for run in runs], order)
    same([view["verified_completions"], record["model_calls"]], [len(order)]*2)
    for run in runs:
        model = run["model"]
        pin = docs["pins.yaml"]["models"][model]
        need(run["mode"] == "complete" and run["classification"] == "VERIFIED"
             and run["constrained"] is run["framed"] is run["appcontainer"] is True
             and run["gpu_offload"] is False and run["artifact_sha256"] == pin["sha256"]
             and run["adopted_revision"] == pin["revision"] and run["request_id"] == disabled["request_id"])
        same([run[k] for k in ("context", "context_seq", "offload", "parallel", "output_limit",
                              "threads", "capabilities", "worker_connections", "classification_options")],
             [4096, 4096, 0, 1, 128, 1, 0, 0, 27])
        need(run["outside_read"] == run["outside_write"] == run["child_launch"] == "denied"
             and run["tcp_loopback"] == "WSAETIMEDOUT" and run["cleanup"] is True)
    for key in ("input_tokens", "output_tokens"):
        same(view[key], sum(run[key] for run in runs))
    if pair == "orchard":
        need(audit["restoration_sha256"] == sha(raw[R+"g1_orchard_attempt3.json"]))
        same([docs[R+"g1_orchard_attempt"+str(i)+".json"]["exit"] for i in (1, 2, 3)], [1, 1, 0])
        need(docs[R+"g1_orchard_recovery1.json"]["manual_restore"] is True
             and docs[R+"g1_orchard_failure2.json"]["receipt"] is False)
    return dict(completion_order=order, pre_load_refusals=1, input_tokens=view["input_tokens"],
                output_tokens=view["output_tokens"], classification_choices=27, notes_model_calls=0)


# Line 210's individual tests. Labels describe the weakest historical scope
# supported by the frozen material. None is a fresh admitted-path result.
FAULTS = {
    "duplicate": "fixture", "pre_commit_interrupt": "fixture", "post_commit_interrupt": "fixture",
    "stale_result": "fixture", "cancel": "fixture", "missing_verifier": "fixture",
    "permission_withdrawal": "fixture", "invalid_output": "fixture", "embedded_instruction": "fixture",
    "canary": "captured_files", "two_jobs_one_gpu": "unproven", "changed_workflow": "one_reviewed_version",
    "full_disk": "injected_only", "db_lock": "fixture", "torn_checkpoint": "fixture", "sleep": "unproven",
}


def assess(raw, verified):
    verify_groups(raw)
    need(set(verified) == set(RESULTS))
    for key, expected in RESULTS.items():
        need(sha(wire(verified[key])) == expected)
    docs = {name: parse(b) for name, b in raw.items() if name.endswith((".json", ".yaml"))}
    lines = M+"faults-after.jsonl"
    docs[lines] = [parse(line) for line in raw[lines].splitlines()]
    need(sha(raw[M+"scope-v3.json"]) == docs[M+"dependencies-final.json"]["source"])
    need(sha(raw["pins.yaml"]) == docs[M+"admission-a.json"]["source"]
         and sha(raw[M+"admission-a.json"]) == docs[R+"G1-upstream.json"]["source_sha256"])
    same(docs[R+"g1_model_views.json"], [verified[pair]["projection"] for pair in PAIRS])
    historical = history(docs)
    models = provenance(docs, verified["static"])
    fixture = fixtures(raw, docs)
    trials = {pair: trial(pair, raw, docs, verified) for pair in PAIRS}
    return dict(**HOLD, evidence="VERIFIED", frozen=historical, model_metadata=models,
                fixtures=fixture, constrained_trials=trials, historical_fault_scope=FAULTS.copy(),
                runtime=dict(admitted_path_faults="NOT_ESTABLISHED", live_primary_loss="NOT_ESTABLISHED",
                             eligible_routes_established=0, admitted_journey="NOT_ESTABLISHED"),
                quality=dict(independent_holdout="NOT_ESTABLISHED", activation_credit=False),
                next_evidence=["review_exact_model_and_template_scope", "isolate_and_admit_runtime",
                               "bind_inference_before_publication", "interrupt_disposable_primary",
                               "verify_job_faults_and_hardware", "independent_quality_evaluation"])


def check():
    raw = snapshot()
    result = assess(raw, replay())
    need(snapshot() == raw)
    return result


def main(args):
    try:
        need(not args)
        value = check()
    except Exception:
        value = dict(**HOLD, evidence="UNVERIFIED")
    print(wire(value).decode("ascii"))
    return 2 if value["evidence"] == "VERIFIED" else 3


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
