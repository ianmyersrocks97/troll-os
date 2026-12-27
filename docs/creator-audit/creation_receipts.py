"""Check the private guest's creation receipts separately from the shipped boot verdict."""
import argparse
import copy
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import proof_review

LABELS = ("draw", "game", "song", "movie", "example", "document")
SPEECH = {"Zira-2.wav": "exact editable draft", "Zira-20.wav": "exact editable draft",
          "Zira-25.wav": "refused"}


def phase(data, expected):
    if not isinstance(data, dict):
        data = {}
    raw = data.get("artifacts")
    rows = raw if isinstance(raw, dict) else {}
    valid = {k: row for k, row in rows.items() if k in LABELS and isinstance(row, dict)
             and set(row) == {"bytes", "sha256"} and type(row["bytes"]) is int
             and 0 < row["bytes"] <= (4 << 20) and isinstance(row["sha256"], str)
             and re.fullmatch("[0-9a-f]{64}", row["sha256"])}
    flag = (data.get("phase") == expected and data.get("guided_available") is True
            and data.get("pass") is True and data.get("errors") == {}
            and set(valid) == set(rows) == set(LABELS)
            and len({x["sha256"] for x in valid.values()}) == len(LABELS))
    return {"phase": expected, "complete": flag, "synthetic_speech_confirmed": data.get("synthetic") == SPEECH,
            "guest_pass": data.get("pass") is True, "artifacts": valid}


def compare(first, last):
    a, b = phase(first, "create"), phase(last, "reopen")
    same = [key for key in LABELS if key in a["artifacts"] and
            a["artifacts"][key] == b["artifacts"].get(key)]
    return {"create": a, "reopen": b, "unchanged": same,
            "creator_receipts_accepted": a["complete"] and b["complete"] and len(same) == len(LABELS),
            "synthetic_speech_both": a["synthetic_speech_confirmed"] and b["synthetic_speech_confirmed"]}


def controls():
    a = {"phase": "create", "pass": True, "errors": {}, "artifacts": {
        key: {"sha256": str(i)*64, "bytes": i*100} for i, key in enumerate(LABELS, 1)},
         "synthetic": dict(SPEECH), "guided_available": True}
    b = dict(copy.deepcopy(a), phase="reopen")
    baseline = compare(a, b)
    proof_review.need(baseline["creator_receipts_accepted"] and baseline["synthetic_speech_both"], "baseline")
    negatives = {
        "missing_reopen": None, "wrong_phase": a, "partial_status": dict(b, **{"pass": 1}),
        "guest_errors": dict(b, errors={"movie": "error"}), "missing_guide": dict(b, guided_available=False),
        "no_files": dict(b, artifacts={}), "extra_file": dict(b, artifacts=dict(b["artifacts"], other={})),
    }
    for name, update in (("different_bytes", {"bytes": 5}), ("different_hash", {"sha256": "f"*64}),
                         ("duplicate", b["artifacts"]["song"]), ("invalid_length", {"bytes": False}),
                         ("no_hash", {"sha256": ""})):
        changed = copy.deepcopy(b)
        changed["artifacts"]["movie"].update(update)
        negatives[name] = changed
    for name, changed in negatives.items():
        proof_review.need(compare(a, changed)["creator_receipts_accepted"] is False, name)
    no_speech = compare(a, dict(b, synthetic={}))
    proof_review.need(no_speech["creator_receipts_accepted"] and not no_speech["synthetic_speech_both"], "no speech")
    return {"rejected_changes": sorted(negatives), "missing_speech_reported_separately": True}


def review(path, commit, capture, firmware):
    report = proof_review.check(path, commit, capture, firmware=firmware)
    out = {"source": report["source"], "disk_sha256": report["disk_sha256"], "controls": controls(), "results": {}}
    for mode, info in report["firmware"].items():
        prefix = "focus6" if mode == "bios" else "focus19-uefi"
        def read(n):
            if n > len(info["boots"]):
                return None
            data = (path / f"{prefix}-boot{n}-console.log").read_bytes()
            proof_review.need(proof_review.sha(data) == info["boots"][n-1]["sha256"], "changed console")
            marker = proof_review.kvm.marker(data.decode(errors="replace"), f"HX_FOCUS6_BOOT{n}:") or {}
            return marker.get("creation_proof")
        pair = compare(read(1), read(3))
        pair["evidence_sha256"] = info["file_sha256"]
        pair["shipped_boot_accepted"] = info["accepted"]
        pair["rollback_sequence_observed"] = (len(info["boots"]) == 3 and not info["unexpected_boot_indices"]
               and info["canary_intact"] is True and info["wrong_key_rc"] not in (0, None)
               and info["bad_slot_install_rc"] == 0)
        out["results"][mode] = pair
    out["selected_pairs_accepted"] = all(p["rollback_sequence_observed"] and p["creator_receipts_accepted"]
                                         for p in out["results"].values())
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("commit")
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--firmware", choices=["bios", "uefi", "both"], default="both")
    arg = parser.parse_args()
    output = review(arg.folder, arg.commit, arg.capture, arg.firmware)
    print(json.dumps(output, indent=2))
    if not output["selected_pairs_accepted"]:
        raise SystemExit(1)
