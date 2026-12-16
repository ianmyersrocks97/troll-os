Ã¯Â»Â¿"""Check the local continuation without executing artifacts, opening the Store or launching a model."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "artifacts"


def require(test, detail):
    if not test:
        raise ValueError(detail)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify():
    current = json.loads((ART / "resume.json").read_bytes())
    linked = current.pop("pantheon")
    require(current == json.loads((ART / "resume-pre-pantheon.json").read_bytes()),
            "historical fields changed")
    require(linked["path"] == "pantheon.json", "unexpected report")
    path = ART / "pantheon.json"
    require(digest(path) == linked["sha256"], "report drift")
    receipt = json.loads(path.read_bytes())
    require(receipt["prior"] == digest(ART / "resume-pre-pantheon.json"), "previous receipt changed")
    require(linked["revision"] == receipt["source_revision"] and
            re.fullmatch("[0-9a-f]{40}", linked["revision"]), "revision")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    require(head == linked["revision"], "report describes a different checkout revision")
    previous = None
    chain = (ART / "chain.jsonl").read_bytes().splitlines()
    require(len(chain) >= receipt["prior_commands"], "truncated chain")
    for line in chain[:receipt["prior_commands"]]:
        entry = json.loads(line)
        name = entry["artifact"]
        require(re.fullmatch(r"[\w.-]+\.log", name), "unexpected log name")
        require(entry["previous"] == previous and digest(ART / name) == entry["sha256"], "chain drift "+name)
        previous = hashlib.sha256(line).hexdigest()
    require(previous == receipt["prior_tail"], "prior event head")
    rows = receipt["tracks"]
    require([r["id"] for r in rows] == [f"{i:02}" for i in range(1, 18)], "track coverage")
    require({order for row in rows for order in row["orders"]} ==
            {f"Pantheon/WO-{i:02}" for i in range(19)}, "order coverage")
    seen = set()
    for row in rows:
        require(row["revision"] == linked["revision"] and set(row["evidence"]) == set(row["sha256"]), "scope")
        for pointer, expected in row["sha256"].items():
            path = (ART / pointer).resolve(strict=True)
            require(any(path.is_relative_to(folder) for folder in (
                ART, ROOT / "ops", ROOT.parent / "14/guests")), "out-of-scope evidence")
            key = (path, expected)
            if key not in seen:
                require(digest(path) == expected, "evidence changed "+pointer)
                seen.add(key)
    proxy = json.loads((ART / "pantheon-gateway/gw4.json").read_bytes())
    require(proxy == receipt["guest_proxy"] and proxy["result"] == "GUEST_PROXY_DIAGNOSTIC" and
            proxy["observation"]["observation_sha256"] == digest(ROOT.parent / "14/guests/gw4/host-observed.json")
            and proxy["hive_permission"] is False and proxy["alternate_model"] is False, "guest scope")
    threshold = ROOT / "ledger/overseer/packets/HX-MASTER/a1/thresholds.json"
    require(digest(threshold) == receipt["thresholds"]["source_sha256"], "threshold revision")
    runs = [json.loads((ART / file).read_bytes()) for file in (
        "pantheon-resources.json", "pantheon-repeat2.json", "pantheon-repeat3.json")]
    require(len({run["forge"]["details"]["job"] for run in runs}) == 3, "duplicate run")
    for run in runs:
        require(run["forge"]["details"]["commit_count"] == 3 and
                run["notes"]["details"]["log"][-1].startswith("PASS W28 controls"), "partial run")
    for key in ("forge", "notes"):
        data = receipt[key]["process_samples"]
        times = [round(run[key]["elapsed_seconds"], 3) for run in runs]
        require(data["seconds"] == times and data["p50_seconds"] == sorted(times)[1] and
                data["peak_sampled_rss_bytes"] == max(run[key]["process_tree_rss_peak_bytes"] for run in runs),
                "measurement drift")
    batch = receipt["forge"]["batch"]
    results = batch["results"]
    require(batch["state"] == "FAILED" and len(results) == batch["cursor"] == 4 and
            [r.get("size") for r in results] == [[800,450], [450,800], [81,60], None] and
            not results[3]["ok"] and len({r["effect"] for r in results}) == 4, "Forge batch")
    require(receipt["forge"]["restored_pixels"] == results[0]["pixels"], "restore")
    notes = receipt["notes"]
    require(notes["verified_checklists"] == 1 and notes["verified_spans"] == 4 and
            notes["superseded"] == "CANCELLED" and notes["wrong_target_effects"] ==
            notes["duplicate_effects"] == 0, "Notes result")
    print(f"Verified {len(rows)} tracks, 19 orders, {len(seen)} evidence files and "
          f"{receipt['prior_commands']} earlier commands at {linked['revision'][:10]}.")
    print("Local consistency only. No production signature, independent verdict or release.")


if __name__ == "__main__":
    verify()
