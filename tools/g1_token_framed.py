"""Check closed response framing in full prompt context, without model weights."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import g1_token_candidates as grammar
from g1_token_probe import require
from g1_token_candidates import probe


def frame(name, tree, local):
    """Extract the empty reasoning / final-answer production up to EOS."""
    from jinja2 import nodes
    outputs = {s.lineno: s for s in tree.find_all(nodes.Output)}

    def literals(line):
        return [node.value for node in outputs[line].find_all(nodes.Const)]

    if name == "nanbeige":
        start, key, fallback, empty_reasoning, prefix = literals(102)
        assistant, = literals(183)
        think, = literals(192)
        stop, = literals(165)
        require(key == "role" and not fallback and start + "assistant" + empty_reasoning == assistant + think
                and stop == "<|im_end|>\n", "Nanbeige assistant framing")
        return prefix, stop[:-1]  # Do not generate a message separator past EOS.
    require(name == "incumbent", "unknown framing")
    start, eos = literals(377 if local else 311)
    opening, = outputs[396 if local else 330].nodes
    require(start.startswith(opening.data), "GPT assistant framing")
    return start[len(opening.data):], eos


def audit(cache):
    import tokenizers
    require(tokenizers.__version__ == "0.23.3", "unexpected tokenizer version")
    inputs = probe.preflight.inputs()
    probe.preflight.audit(*inputs)
    base = json.loads(inputs[0])["models"]
    records = json.loads(inputs[2])["models"]
    results = {}
    with TemporaryDirectory(prefix="g1-frames-") as temp:
        folder = Path(temp)
        probe.cpu_tools(folder)
        for name, record in records.items():
            files = probe.metadata(name, record, cache)
            kv, blob = probe.vocabulary_only(name, base[name])
            with (folder / (name + ".gguf")).open("xb") as f:
                f.write(blob)
            official = (files["chat_template.jinja"] if "chat_template.jinja" in files else
                        json.loads(files["tokenizer_config.json"])["chat_template"].encode())
            a, b, _ = probe.test_template(name, official, kv["tokenizer.chat_template"], record)
            prefix, stop = frame(name, a, False)
            expected = (("\n</think>\n\n", "<|im_end|>") if name == "nanbeige" else
                        ("<|channel|>final<|message|>", "<|return|>"))
            require((prefix, stop) == frame(name, b, True) == expected, "framing mismatch")
            t = tokenizers.Tokenizer.from_buffer(files["tokenizer.json"])
            opening = [13, 166104, 13, 13] if name == "nanbeige" else [200005, 17196, 200008]
            end = record["ids"]["eos"]
            unique, trials = {}, {}
            for recipe in probe.gate.MESSAGES:
                packet = probe.fixture(recipe)
                prompt = probe.gate.prompt(name, packet, packet["request_id"], probe.DAY)
                prompt_ids = t.encode(prompt, add_special_tokens=False).ids
                keys = grammar.keys(packet)
                branches = []
                for body in grammar.candidates(keys):
                    response = prefix + body + stop
                    all_ids = t.encode(prompt + response, add_special_tokens=False).ids
                    observed = probe.native(folder, name, prompt + response)
                    require(observed == all_ids and all_ids[:len(prompt_ids)] == prompt_ids,
                            "native or prompt prefix drift")
                    tail = all_ids[len(prompt_ids):]
                    probe.gate.verify_output_ids(name, tail)
                    require(tail[:len(opening)] == opening and tail[-1] == end
                            and tail.count(end) == 1, "assistant envelope")
                    require(t.decode(tail, skip_special_tokens=False) == response, "framed answer roundtrip")
                    require(unique.setdefault(body, tail) == tail, "response changed with fixture")
                    branches.append(tail)
                sizes = set(map(len, branches))
                require(len(sizes) == 1 and len(branches) == 3 ** len(keys), "unexpected choice set")
                trials[recipe] = dict(candidates=len(branches), tokens=sizes.pop(),
                                      ids_sha256=probe.fingerprint(branches))
            grammar.check_distinct(unique.values())
            require(len(unique) == 54, "incomplete response grammar")
            results[name] = dict(zero_tensor_sha256=probe.digest(blob), opening_ids=opening, eos=end,
                                 distinct=len(unique), full_sequences=sum(t["candidates"] for t in trials.values()),
                                 recipes=trials)
    return dict(work_id="G1-TOKEN-FRAMED", status="FRAMED_IDS_MATCH", activation=False,
                runtime_zip_sha256=probe.BIN_SHA, date_fixture=probe.DAY.isoformat(), models=results,
                limits="Finite vocabulary-only checks. No weights, scoring, generation or activation.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    payload = json.dumps(audit(args.cache), indent=2) + "\n"
    if args.check:
        stored = (probe.ROOT / "receipts/g1_token_framed.json").read_text(encoding="utf-8")
        require(payload == stored, "framed receipt mismatch")
        print("PASS all 324 framed Notes tokenizations | prefix stable | terminal EOS")
    else:
        print(payload, end="")
