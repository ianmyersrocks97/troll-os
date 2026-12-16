"""Read-only G1 evidence audit. No sockets, model reads, secret lookup or dispatch.

Exit 2 = evidence verified, runtime blocked. Exit 3 = evidence rejected.
The offline comparison cannot issue an activation grant.
"""
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ops"))
from check_s0_05_routes import parse, require, same

PACKET = ROOT / "ledger/overseer/packets/HX-MASTER/a2"
BASE = "97c0e9751291a5a060d283e93a54716ad94a7cd6c9b234c2c9fc0c86bab82d71"
CONTROL = "c5ab000112c5ae34f4add20d32105daea5a79e7ac02287158a25d0f12e902de6"
UPSTREAM = "c15e2f082e1b38bbf8d0e17c259396613482ca870aaab379a43e5a92fc51b879"


def inputs():
    return ((PACKET / "admission-a.json").read_bytes(),
            (PACKET / "controller-c.json").read_bytes(),
            (ROOT / "receipts/G1-upstream.json").read_bytes())


def compare(row, local):
    require(row["activation"] == "BLOCKED", "static receipt attempted activation")
    for key, field in (("repository", "base_model"), ("gguf_revision", "revision"),
                       ("gguf_tokenizer_metadata_sha256", "tokenizer_metadata_sha256"),
                       ("gguf_template_sha256", "template_sha256"), ("ids", "ids"),
                       ("context", "context"), ("vocab_size", "token_count")):
        require(same(row[key], local[field]), "GGUF binding mismatch")
    require(all(row[k] is True for k in ("ids_equal", "capacity_equal", "context_equal"))
            and same(row["token_mismatch_count"], 0) and not row["first_mismatch_ids"],
            "tokenizer mismatch")
    slots = row["unspecified_slots"]
    explicit = row["explicit_token_count"]
    require(type(slots) is int and type(explicit) is int and slots >= 0 and explicit > 0
            and slots + explicit == local["token_count"], "vocabulary accounting")
    match = row["template_sha256"] == local["template_sha256"]
    require(row["template_equal"] is match, "inconsistent template claim")
    guard = row["future_final_message_guard"]
    holds = []
    if not match:
        holds.append("TEMPLATE_DIGEST_DIFFERS")
    if guard["upstream"] != guard["gguf"]:
        holds.append("FINAL_MESSAGE_GUARD_DIFFERS")
    if local["suspicious_strings"]:
        holds.append("STATIC_STRING_REVIEW")
    if slots:
        holds.append("UNSPECIFIED_TOKEN_SLOTS")
    return dict(explicit_tokens_equal=explicit, unspecified_slots=slots,
                template_equal=match, review=holds, eligible=False)


def audit(base_bytes, controller_bytes, upstream_bytes):
    require(sha256(base_bytes).hexdigest() == BASE and
            sha256(controller_bytes).hexdigest() == CONTROL, "historical pin")
    base, controller, upstream = map(parse, (base_bytes, controller_bytes, upstream_bytes))

    require(sha256(upstream_bytes).hexdigest() == UPSTREAM, "unreviewed upstream receipt")
    require(upstream["source_sha256"] == BASE and upstream["status"] == "STATIC_COMPARISON_ONLY"
            and upstream["models"].keys() == base["models"].keys() == {"nanbeige", "incumbent"},
            "invalid comparison scope")
    require(same(base["requested"], dict(context=4096, input_limit=2048, output_limit=128,
                                         offload=0, parallel=1)), "CPU request changed")
    call, = controller["calls"]
    require(call["exit"] == 1 and call["jobs"] == call["stores"] == 0, "controller evidence changed")
    models = {key: compare(row, base["models"][key]) for key, row in upstream["models"].items()}
    # W31-BOX verified a synthetic probe only. A prior refusal with no job is
    # neither a backend-disabled test nor a successful failover.
    return dict(work_id="G1-CPU-PREFLIGHT", status="BLOCKED", execution="NOT_RUN",
                models=models, controller="REFUSED_BEFORE_JOB", failover="NO_ALTERNATIVE",
                requested_only=base["requested"], activation=False, required_evidence=[
                    "Independent template review and tokenizer behavior on both artifacts",
                    "Credential exclusion on actual worker with file and URL canaries",
                    "CPU-only effective settings, fresh headroom and isolated local gateway route",
                    "HIVE permission, real completion, validation, save, restart and reopen",
                    "Disabled-backend failure and distinct eligible alternate with routing restored"])


def main():
    try:
        result = audit(*inputs())
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        print(json.dumps(dict(status="EVIDENCE_REJECTED", activation=False)))
        return 3
    print(json.dumps(result, indent=2))
    return 2


if __name__ == "__main__":
    sys.exit(main())
