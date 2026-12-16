"""Check a fresh W14 witness with the existing boot verifier and a bound payload digest."""
from pathlib import Path
import hashlib
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os-image/scripts"))
from a2_guest_pair import collect, require

REVISION = "c643950334ccc5b288089cad38d16b93c48284d9"
GATEWAY_REVISION = "b26c1ae6d9b2006c65e051f1867660cb84221488"
GATEWAY_PAYLOAD = "c2ed68818e33243a8f0967f19fe125ad24dcd9b8260d25eff76460f56477e0fa"
HOME_REVISION = "04a0f2f00a3f627ce81ad62ac65b8ff5d934225e"
HOME_PAYLOAD = "d6ab64fe7f8da2d2095393548ba4c98985d257bc4494887548cb864efc381070"
MODEL = "14b98ff23dbc977cfb06a845235c267a9212ac48ad681b1de831c90a671c749b"


def verdict(checks):
    require(all(checks.get(k) is True for k in ("hashes", "offline", "no_gpu", "file_denied", "url_denied",
                                                "rootless", "image_verified", "direct_answer", "fallback_answer",
                                                "success")))
    require(checks["fallback_model"] is True and checks["proxy_exit"] == 0 and checks["models_http"] == 200)
    require(checks["stage"] == 12 and checks["disabled"] in range(500,600))
    require(checks["missing"] in (401,403) and checks["invalid"] in (401,403))
    require(checks["direct_http"] == checks["fallback_http"] == 200)
    require(checks["direct_tokens"] == checks["fallback_tokens"] == 36)
    return "GUEST_PROXY_DIAGNOSTIC"


def review(tag, digest):
    require(Path.cwd() == ROOT and re.fullmatch("gw[0-9]{1,2}", tag) and re.fullmatch("[0-9a-f]{64}", digest))
    archive = ROOT / "artifacts/pantheon-gateway" / (tag + ".tar")
    require(archive.resolve() == archive and archive.stat().st_nlink == 1)
    with archive.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == digest)
    path = ROOT.parent / "14/guests" / tag / "host-observed.json"
    if tag == "gw3":
        require(digest == GATEWAY_PAYLOAD)
    if tag == "gw4":
        require(digest == HOME_PAYLOAD)
    observation = collect(path, {"gw3": GATEWAY_REVISION, "gw4": HOME_REVISION}.get(tag, REVISION))
    if tag == "gw4":
        require(observation["observation_sha256"] == "10554ddf7aa3bd250904fcd276603c16e6c37b032a1d8caa6b1811b7669f2fa2")
    require(observation["payload_sha256"] == digest and observation["mode"] == "nanbeige")
    source = json.loads(path.read_bytes())
    require(source["model"] == MODEL)
    checks = source["guest"]["payload"]["checks"]
    result = "INCOMPLETE"
    if observation["payload_exit"] == 0:
        result = verdict(checks)
    return dict(result=result, observation=observation, checks=checks, hive_permission=False,
                alternate_model=False, promotion=False, real_data=False)


if __name__ == "__main__":
    print(json.dumps(review(*sys.argv[1:]), indent=2))
