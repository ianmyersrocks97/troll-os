"""Read-only verification for the policy-bound CPU diagnostic, never seat admission."""
import hashlib
import json
from pathlib import Path
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import g1_job
from review import ROOT, MODEL, collect, require, verdict

MEDIA = Path("D:/hive-work/hexgenie-tasks/a2")
REVISION = "982b5406356ff31e8bb4aa7eb0681b02adccb973"
DIGEST = "ba1320f531848d43e43cbd01ce6679f09b14d0cea8da115bcac9d6d3aef2ac3d"


def validate(checks):
    verdict(checks)
    for key in ("policy_bound", "no_key", "duplicate_denied", "reopened", "direct_model"):
        require(checks.get(key) is True)
    for label, alias in (("direct", 3), ("fallback", 4)):
        model = checks[label + "_alias"]
        header = checks[label + "_header"]
        require(type(model) is int and type(header) is int)
        require(model in (1, 2, alias) and header in (0, 1, 2))
        require(model != alias or header in (1, 2))
        tokens = checks[label + "_output"]
        require(type(tokens) is int and 1 <= tokens <= 16)


def review():
    require(Path.cwd() == ROOT)
    archive = MEDIA / "integration/artifacts/pantheon-gateway/gw5.tar"
    require(archive.resolve() == archive and archive.stat().st_nlink == 1)
    with archive.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == DIGEST)
    with tarfile.open(archive, "r:") as tar:
        decision = json.load(tar.extractfile("decision.json"))
        require(decision["inputs_sha256"] == g1_job.DECISION and decision["outcome"] == "local-second")
    path = MEDIA / "14/guests/gw5/host-observed.json"
    obs = collect(path, REVISION)
    require(obs["payload_sha256"] == DIGEST and obs["mode"] == "nanbeige")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == obs["observation_sha256"])
    host = json.loads(raw)
    require(host["model"] == MODEL)
    checks = host["guest"]["payload"]["checks"]
    result = "FAIL"
    if obs["payload_exit"] == 0:
        validate(checks)
        result = "PASS"
    return dict(scope="W14 isolated synthetic CPU job", status=result, decision=decision,
                observation=obs, checks=checks, alias_codes=dict(enumerate(g1_job.ALIASES, 1)),
                admission=False, alternate_model=False, host_notes_inference=False, release=False)


if __name__ == "__main__":
    print(json.dumps(review(), indent=2))
