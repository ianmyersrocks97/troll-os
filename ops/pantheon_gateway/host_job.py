"""Reconcile only a verified guest result with one durable Windows HIVE receipt."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from review_job import ROOT, MEDIA, review, require, validate
from g1_job import JOB, QUESTION, DECISION
sys.path.insert(0, str(ROOT))
from scaffold.durable import receipt_effect

STORE = ROOT / "runtime/g1-cpu"
DEST = STORE / (JOB + ".json")


def guard():
    require(Path.cwd() == ROOT and STORE.resolve() == STORE and DEST.resolve() == DEST)
    for base in (ROOT, MEDIA / "14", MEDIA / "integration", STORE):
        for stop in ("STOP", "ledger/overseer/STOP", "guests/STOP"):
            require(not os.path.lexists(base / stop))


def build(result):
    require(result["status"] == "PASS" and result["decision"]["inputs_sha256"] == DECISION)
    c = result["checks"]
    validate(c)
    obs = result["observation"]
    identity = dict(job=JOB, input=QUESTION, payload=obs["payload_sha256"], decision=DECISION)
    digest = sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    return dict(work_id=JOB, status="PASS", input_digest=digest,
                routes_used=[dict(kind="gateway", model="local-second", backend="a2-nanbeige",
                                  scope="offline public CPU probe")],
                usage=dict(input_tokens=c["direct_tokens"], output_tokens=c["direct_output"],
                           latency_ms=c["direct_ms"]),
                verdict=dict(scope=result["scope"], answer_exact=c["direct_answer"],
                             observation_sha256=obs["observation_sha256"], boot_id=obs["boot_id"],
                             backend_disabled_http=c["disabled"], admission=False, production=False))


def main():
    guard()
    expected = build(review())
    guard()
    if sys.argv[1:] == ["open", JOB]:
        valid, _, saved = receipt_effect.validate_file(DEST, JOB)
        require(valid and receipt_effect.canonical(saved) == receipt_effect.canonical(expected))
        print(json.dumps(saved))
        return
    require(sys.argv[1:] == ["save"])
    effect = receipt_effect.write_once(DEST, expected)
    require(receipt_effect.write_once(DEST, expected) == "exists_identical")
    child = subprocess.check_output([sys.executable, "-IB", __file__, "open", JOB], timeout=60)
    require(json.loads(child) == expected)
    print(json.dumps(dict(effect=effect, replay="exists_identical", reopened=True, receipt=expected), indent=2))


if __name__ == "__main__":
    main()
