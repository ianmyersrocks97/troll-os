"""Verify the closed JSON response grammar, independently of inference.

All allowed labels are equally represented. The candidate generator sees
only the IDs from the approved user message. No answer keys or logits.
"""
import argparse
from itertools import product
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import g1_token_probe as probe
from ops.g1_token_gate import require


def keys(packet):
    content = probe.gate.checked_message(packet, packet["request_id"])
    rows = json.loads(content.split("Changes: ", 1)[1])
    names = tuple(sorted(row["id"] for row in rows))
    require(2 <= len(names) <= 3 and len(set(names)) == len(names)
            and set(names) <= {"C1", "C2", "C3"}, "unknown ID set")
    return names


def candidates(names):
    for choice in product(("added", "changed", "removed"), repeat=len(names)):
        yield probe.journey.encode(dict(zip(names, choice))).decode("ascii")


def check_distinct(sequences):
    ordered = sorted(sequences)
    require(ordered and ordered[0] and all(t[:len(s)] != s for s, t in zip(ordered, ordered[1:])),
            "empty, colliding or nonterminal candidate")


def audit(cache):
    import tokenizers
    require(tokenizers.__version__ == "0.23.3", "unexpected tokenizer version")
    inputs = probe.preflight.inputs()
    probe.preflight.audit(*inputs)
    base = json.loads(inputs[0])["models"]
    records = json.loads(inputs[2])["models"]
    sets = sorted({keys(probe.fixture(key)) for key in probe.gate.MESSAGES})
    require(len(sets) == 4, "incomplete fixture scope")
    results = {}
    with TemporaryDirectory(prefix="g1-label-check-") as tmp:
        folder = Path(tmp)
        probe.cpu_tools(folder)
        for name, record in records.items():
            _, blob = probe.vocabulary_only(name, base[name])
            with (folder / (name + ".gguf")).open("xb") as f:
                f.write(blob)
            vocab = probe.metadata(name, record, cache)["tokenizer.json"]
            tokenizer = tokenizers.Tokenizer.from_buffer(vocab)
            groups, all_ids = [], []
            for names in sets:
                encoded = []
                for raw in candidates(names):
                    ids = tokenizer.encode(raw, add_special_tokens=False).ids
                    probe.gate.verify_output_ids(name, ids)
                    require(not set(record["ids"].values()).intersection(ids), "unexpected BOS/EOS")
                    require(tokenizer.decode(ids, skip_special_tokens=False) == raw, "roundtrip mismatch")
                    require(len(ids) == len(names) * 5 + 1, "different answer length")
                    native = probe.native(folder, name, raw)
                    probe.gate.verify_output_ids(name, native)
                    require(ids == native, "different native token sequence")
                    encoded.append(ids)
                require(len(encoded) == 3 ** len(names), "missing combination")
                groups.append(dict(keys=names, candidates=len(encoded), tokens=len(encoded[0]),
                                   ids_sha256=probe.fingerprint(encoded)))
                all_ids.extend(encoded)
            check_distinct(all_ids)
            results[name] = dict(zero_tensor_sha256=probe.digest(blob), tokenizer_sha256=probe.digest(vocab),
                                 combinations=len(all_ids), groups=groups)
    return dict(work_id="G1-TOKEN-CANDIDATES", status="CANDIDATE_IDS_MATCH", activation=False,
                runtime_zip_sha256=probe.BIN_SHA, models=results,
                limits="Finite response grammar only. No weights, model scoring or completion.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    payload = json.dumps(audit(args.cache), indent=2) + "\n"
    if args.check:
        stored = (probe.ROOT / "receipts/g1_token_candidates.json").read_text(encoding="utf-8")
        require(payload == stored, "candidate receipt mismatch")
        print("PASS 108 zero-tensor candidate checks | exact IDs | round trip | no prefix terminals")
    else:
        print(payload, end="")
