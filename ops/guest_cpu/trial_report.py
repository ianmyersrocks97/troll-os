"""Replay W14 trials1 without opening a socket, loading weights or writing a seat."""
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "os-image/scripts")]
from a2_guest_pair import collect, digest, require
from capacity import recommend
from trials import CASES

REVISION = "c643950334ccc5b288089cad38d16b93c48284d9"
OBSERVATION = "836b8f61296dc0bdac4c75ff405c686019e468fcfdd37435b4e0a4a56f447209"
PAYLOAD = "046b334bd55bf04587c38542217cbf8fb73932f23ce10335a7057e1fc266c2ef"
CAPACITY = "49d658eb1ed5f89a4ab967be36bc2bbe5be77ce6224656150114632dc5992f9c"
BASE = "97c0e9751291a5a060d283e93a54716ad94a7cd6c9b234c2c9fc0c86bab82d71"


def score(checks):
    for flag in ("offline", "clean_env", "file_denied", "url_denied", "auth_denied",
                 "no_gpu", "hashes", "official_tokens_equal", "slot_tokens_equal",
                 "template_match", "answer_equal", "disabled_refused", "slot_erased", "success"):
        require(checks[flag] is True)
    require(checks["fixed_ids"] is False and checks["worker_exit"] == 0)
    require(checks["ctx"] == 4096 and checks["parallel"] == 1 and checks["stage"] == 11)
    require(checks["trial_count"] == len(CASES) == 10)
    mask = checks["trial_mask"]
    require(type(mask) is int and 0 <= mask < 1 << len(CASES) and mask.bit_count() == checks["trial_pass"])
    require(0 < checks["first_p50_us"] <= checks["first_p95_us"] <= checks["duration_p95_us"])
    require(0 < checks["trial_outputs"] <= 80 and 0 < checks["trial_inputs"] <= 20480)
    return dict(status="GUEST_DIAGNOSTIC", verifier="exact-digit-v1", pass_rate=mask.bit_count()/len(CASES),
                warm_n=len(CASES), warm_pass_mask=mask, warm_total_us=checks["trial_us"],
                warm_ttft_us=[checks["first_p50_us"], checks["first_p95_us"]],
                warm_latency_us=[checks["duration_p50_us"], checks["duration_p95_us"]],
                quantiles=["p50", "p95"], output_tokens=checks["trial_outputs"], input_tokens=checks["trial_inputs"],
                end_to_end_tokens_per_second=round(checks["trial_outputs"]*1e6/checks["trial_us"], 4),
                decode_only_tokens_per_second=None, first_known_chat_ms=checks["elapsed_ms"],
                peak_worker_rss_kib=checks["peak_rss_kib"], vram_peak_mib=None,
                explicit_zero_offload_log=checks["zero_offload_log"])


def replay():
    require(Path.cwd() == ROOT)
    observation = ROOT.parent / "14/guests/trials1/host-observed.json"
    payload = ROOT.parent / "05/artifacts/cpu-trials.tar"
    capacity = ROOT / "artifacts/pantheon-capacity.json"
    baseline = ROOT / "ledger/overseer/packets/HX-MASTER/a2/admission-a.json"
    require(digest(observation) == OBSERVATION and digest(payload) == PAYLOAD)
    require(digest(capacity) == CAPACITY and digest(baseline) == BASE)
    run = collect(observation, REVISION)
    require(run["mode"] == "nanbeige" and run["payload_exit"] == 0 and run["payload_sha256"] == PAYLOAD)
    with tarfile.open(payload, "r:") as archive:
        for name in ("probe.py", "trials.py"):
            require(archive.extractfile(name).read() == (HERE / name).read_bytes().replace(b"\r\n", b"\n"))
    host = json.loads(capacity.read_bytes())
    fields = ("free_mib", "total_mib", "free_ram_mib", "temp_c", "peak_mib",
              "unallocated_mib", "lease_held", "obs_open")
    decision = recommend(**{k:host[k] for k in fields})
    guest = json.loads(observation.read_bytes())
    pins = json.loads((HERE / "pins.yaml").read_bytes())
    require(guest["model"] == pins["media_sha256"])
    models = json.loads(baseline.read_bytes())["models"]
    require(models["nanbeige"]["sha256"] == pins["model_sha256"])
    rows = []
    for key, name, quant, reason in (
            ("nanbeige", "Nanbeige4.3-3B", "Q4_K_M", None),
            ("incumbent", "gpt-oss-20b", "MXFP4", "TEMPLATE_DIFFERENCE"),
            ("older", "Nanbeige4.2-3B", None, "NO_ADMITTED_VARIANT"),
            ("loop", "SenseNova-Loop-9B", None, "NO_ADMITTED_VARIANT")):
        info = models.get(key, {})
        row = dict(model=name, digest=info.get("sha256"), quantization=quant,
                   bytes_at_admission=info.get("size_bytes"), bytes_freed=0, promotion=False)
        row.update(dict(status="HOLD", reason=reason, pass_rate=None, vram_peak_mib=None,
                        warm_latency_us=None, verifier=None) if reason else score(guest["guest"]["payload"]["checks"]))
        rows.append(row)
    return dict(work=["Pantheon/WO-01", "Pantheon/WO-03", "Pantheon/WO-14"],
                scope="Fedora 44 offline direct llama.cpp arithmetic fixture", evidence=run,
                capacity_sha256=CAPACITY, capacity_decision=decision, candidates=rows, chosen=None,
                hive_gateway="UNPROVEN", alternate="NO_ADMITTED_COMPARISON", gpu_run=False,
                replay_model_calls=0, signed_or_promoted=False)


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2, sort_keys=True))
