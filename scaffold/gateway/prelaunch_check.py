"""Gate + fresh supply-chain recheck, run immediately before the gateway starts.

Fails closed: S0-02 fix verifier must be PASS and every file hash it lists must still match;
installed llama.cpp/llama-swap binaries must equal the pinned archives; fresh OSV query over the
exact 178 lock pins (with malware controls) must be clean; the LiteLLM image digest must verify
with the pinned cosign. Writes evidence/s0-03-builder/prelaunch-<ns>.json.
"""
import hashlib
import json
import re
import subprocess
import time
import urllib.request
import zipfile
from pathlib import Path

import gwenv

ROOT = gwenv.ROOT
EV = ROOT / "evidence" / "s0-03-builder"


def sha(p):
    with open(p, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def archive_member_hash(zip_path, member_name):
    with zipfile.ZipFile(zip_path) as z:
        hits = [i for i in z.infolist() if Path(i.filename).name == member_name and not i.is_dir()]
        assert len(hits) == 1, member_name
        with z.open(hits[0]) as f:
            return hashlib.file_digest(f, "sha256").hexdigest()


def run():
    out = {"at": time.time(), "checks": {}}
    v = json.loads((ROOT / "evidence/s0-02-fix-verifier/verdict.json").read_text(encoding="utf-8"))
    mismatches = [a["path"] for a in v["production_artifacts_for_parent_merge"] if sha(ROOT / a["path"]) != a["sha256"]]
    out["checks"]["verifier"] = {"status": v["status"], "verdict_sha256": sha(ROOT / "evidence/s0-02-fix-verifier/verdict.json"),
                                 "artifacts_listed": len(v["production_artifacts_for_parent_merge"]), "mismatches": mismatches}
    out["checks"]["pins_sha256"], out["checks"]["lock_sha256"] = sha(ROOT / "pins.yaml"), sha(ROOT / "requirements.lock")
    pins = json.loads((ROOT / "pins.yaml").read_text(encoding="utf-8"))
    dists = len(list((gwenv.RT / "python-no-build-s0-02-fix/Lib/site-packages").glob("*.dist-info")))
    out["checks"]["runtime_dist_infos"] = dists
    bins = {}
    for tool, exe, member in [("llama-swap", gwenv.SWAP, "llama-swap.exe"), ("llama.cpp", gwenv.LLAMA / "llama-server.exe", "llama-server.exe"),
                              ("llama.cpp", gwenv.LLAMA / "ggml-cuda.dll", "ggml-cuda.dll"),
                              ("llama.cpp-cudart", gwenv.CUDART / "cudart64_13.dll", "cudart64_13.dll")]:
        t = pins["tools"][tool]
        arc = ROOT / "runtime/downloads" / t["url"].rsplit("/", 1)[-1]
        bins[member] = {"archive_matches_pin": sha(arc) == t["sha256"], "installed_equals_archive_member": sha(exe) == archive_member_hash(arc, member), "sha256": sha(exe)}
    out["checks"]["binaries"] = bins
    lock = (ROOT / "requirements.lock").read_text(encoding="utf-8")
    pk = re.findall(r"^([A-Za-z0-9_.-]+)==([^\s;" + "\\\\" + r"]+)", lock, re.M)
    q = [{"package": {"name": n, "ecosystem": "PyPI"}, "version": x} for n, x in pk]
    ctrl = [{"package": {"name": "litellm", "ecosystem": "PyPI"}, "version": x} for x in ("1.82.7", "1.82.8", "1.107.0")]
    req = urllib.request.Request("https://api.osv.dev/v1/querybatch", data=json.dumps({"queries": q + ctrl}).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "hexGenieOS-S0-03"})
    with urllib.request.urlopen(req, timeout=60) as r:
        res = json.load(r)["results"]
    hits = [(a["package"]["name"], a["version"], [x["id"] for x in b["vulns"]]) for a, b in zip(q, res) if b.get("vulns")]
    out["checks"]["osv"] = {"packages": len(q), "active_hits": hits, "controls_positive": [bool(b.get("vulns")) for b in res[len(q):]]}
    exe = ROOT / "runtime/tools/cosign/3.1.6/cosign-windows-amd64.exe"
    out["checks"]["cosign_binary_matches_pin"] = sha(exe) == pins["tools"]["cosign"]["sha256"]
    cp = subprocess.run([str(exe), "verify", "--certificate-identity",
                         "https://github.com/BerriAI/project-releaser/.github/workflows/release.yml@refs/heads/main",
                         "--certificate-oidc-issuer", "https://token.actions.githubusercontent.com", pins["gateway"]["image"]],
                        capture_output=True, text=True, env=gwenv.cosign_env(), cwd=gwenv.GW / "cwd", timeout=120)
    signed = json.loads(cp.stdout) if cp.returncode == 0 else []
    out["checks"]["cosign_image"] = {"exit": cp.returncode, "digest_matches_pin": bool(signed) and all(
        s["critical"]["image"]["docker-manifest-digest"] == pins["gateway"]["digest"] for s in signed)}
    c = out["checks"]
    out["pass"] = (v["status"] == "PASS" and not mismatches and dists == 178 and not hits and all(c["osv"]["controls_positive"])
                   and all(b["archive_matches_pin"] and b["installed_equals_archive_member"] for b in bins.values())
                   and c["cosign_binary_matches_pin"] and c["cosign_image"]["digest_matches_pin"])
    EV.mkdir(parents=True, exist_ok=True)
    path = EV / f"prelaunch-{time.time_ns()}.json"
    with path.open("x", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    out["evidence"] = str(path)
    return out
