"""Identity of the limited two-fixture developer path. No model authority here."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "ops/g1_dispatch.py", "ops/g1_sidecar.py", "ops/g1_trial_scope.py",
    "ops/g1_worker.py", "ops/g1_worker.cs", "ops/g1_worker_completion.py",
    "ops/g1_worker_completion.cs", "ops/g1_route_decision.py", "ops/g1_abi.py",
    "ops/g1_token_gate.py", "ops/g1_journey.py", "ops/g1_journey_trial.py",
    "tools/g1_token_probe.py", "tools/g1_token_candidates.py", "tools/g1_token_framed.py",
    "tools/windows_isolation.py", "tools/admit_model.py", "scaffold/gateway/gwenv.py",
    "scaffold/runner/genie_notes.py",
)
REHEARSAL = ROOT / "receipts/g1_sidecar_rehearsal_v2.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def file_hash(path):
    require(path.is_file() and path.resolve(strict=True) == path, "indirect or absent code")
    return sha256(path.read_bytes()).hexdigest()


def runtime_hashes():
    base = Path(sys._base_executable).parent
    venv = Path(sys.prefix)
    site = venv / "Lib/site-packages"
    files = {"python.exe":base/"python.exe", "python3.dll":base/"python3.dll", "python311.dll":base/"python311.dll",
             "venv":venv/"pyvenv.cfg", "launcher":Path(sys.executable)}
    for pattern in ("*.pth", "sitecustomize.*", "usercustomize.*"):
        for item in site.glob(pattern):
            files["site/"+item.name] = item
    require(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and
            "sitecustomize" not in sys.modules and "usercustomize" not in sys.modules, "startup changed")
    return {key:file_hash(p) for key,p in files.items()}


def inventory():
    from ops import g1_abi
    proof = g1_abi.check()
    require(proof["verdict"] == "PASS" and proof["build"] == "b12977", "native ABI not verified")
    return dict(source_sha256={p:file_hash(ROOT / p) for p in SOURCES},
                runtime_sha256=runtime_hashes(), abi_sha256=proof["proof_sha256"])


def verify_rehearsal(expected, sha, revision):
    require(REHEARSAL.resolve(strict=True) == REHEARSAL, "indirect rehearsal")
    data = REHEARSAL.read_bytes()
    require(sha256(data).hexdigest() == sha, "different rehearsal")
    row = json.loads(data)
    require(row["status"] == "PASS" and row["activation"] is False and row["model_calls"] == 0
            and row["evidence_sha256"] == expected and row["identity"] == inventory()
            and row["review_base"] == revision and re.fullmatch("[0-9a-f]{40}",revision),
            "reviewed rehearsal does not match the code or evidence")
    for name in ("nanbeige","incumbent"):
        off, test = row["routes"][name]
        require(off["status"] == "REFUSED" and test["status"] == "VOCAB_ONLY"
                and all(part["model"] == name and part["model_loaded"] is False
                        and part["backend_requests"] == 1 and part["other_backend_requests"] == 0
                        and part["response_sent"] is True and type(part["unstarted_resets"]) is int
                        and part["unstarted_resets"] >= 0
                        for part in (off, test)), "missing negative control or vocabulary result")
    exit_status = row["teardown"]
    require(exit_status["tree_gone"] and exit_status["port_closed"] and exit_status["scratch_removed"]
            and not exit_status["key_in_files"], "unverified gateway shutdown")
    return dict(base=revision, rehearsal_sha256=sha, evidence_sha256=expected)


def checked_release(evidence_sha256):
    # This external anchor is set only after an independent snapshot review.
    from ops.g1_trial_release import REHEARSAL_SHA256, SOURCE_COMMIT
    return verify_rehearsal(evidence_sha256, REHEARSAL_SHA256, SOURCE_COMMIT)
