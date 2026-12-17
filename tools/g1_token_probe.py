"""EXTEND g1_upstream. Offline G1 vocabulary-only regression and Notes rendering.

No model weights, providers, credentials or executable upstream templates.
The native tokenizer sees a disposable zero-tensor file, never a model path.
Optional --populate uses only the seven pinned public upstream metadata files.
"""
import argparse
from datetime import date
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import g1_upstream as upstream
from ops import g1_cpu_preflight as preflight, g1_journey as journey, g1_token_gate as gate
from ops.g1_token_gate import require
from scaffold.runner import genie_notes

DAY = date(2026, 12, 17)
ARCHIVE = Path("D:/Plans/hexGenieOS/runtime/downloads/llama-b12977-bin-win-cuda-13.5-x64.zip")
BIN_SHA = "9498ee96fc0f1864422d0d9cc82edb0d5e604e3dc1b4dc80560d356a5d623a6e"
CPU_FILES = ("llama-tokenize.exe", "llama.dll", "ggml.dll", "ggml-base.dll",
             "ggml-cpu-x64.dll", "llama-common.dll", "libomp.dll")
HEADERS = {
    "nanbeige": (3955676, "f7ec5a5d3dac9354a1c9f4a840e2dc8c417dd5f813b7b04899cf14b4763d0c8e"),
    "incumbent": (12979388, "b9e31b9d6b9a7484e04466d646e6a7d163c21116c93afeaef9ab27563b99654b"),
}


def digest(data):
    return sha256(data).hexdigest()


def fingerprint(ids):
    return digest(journey.encode(ids))


def metadata(name, record, folder, populate=False):
    repo = record["repository"]
    revision, files = upstream.PINS[repo]
    require(revision == record["revision"] and record["upstream_files"] == {
        k: dict(bytes=size, sha256=sha) for k, (size, sha) in files.items()
    }, "upstream pin set")
    root = folder / name
    if populate:
        root.mkdir(parents=True, exist_ok=True)
    result = {}
    for filename, (size, sha) in files.items():
        path = root / filename
        if populate and not path.exists():
            data = upstream.get_bytes(repo, filename)
            with path.open("xb") as f:
                f.write(data)
        with path.open("rb") as f:
            raw = f.read(size + 1)
        require(len(raw) == size and digest(raw) == sha, "changed upstream file")
        result[filename] = raw
    return result


def vocabulary_only(name, record):
    import io
    path = Path(record["path"])
    size, sha = HEADERS[name]
    require(path.stat().st_size == record["size_bytes"], "GGUF file size")
    with path.open("rb", buffering=0) as f:
        header = f.read(size)
    require(len(header) == size and digest(header) == sha, "GGUF header pin")
    stream = io.BytesIO(header)
    kv, token_sha = upstream.read_metadata(stream)
    require(stream.tell() == size and token_sha == record["tokenizer_metadata_sha256"]
            and digest(kv["tokenizer.chat_template"]) == record["template_sha256"], "metadata boundary")
    upstream.verify_header(kv, record)
    # GGUF v3 tensor count is a uint64 at offset eight. Only the KV directory
    # survives. No tensor descriptors, alignment gap or data come from the model.
    return kv, header[:8] + bytes(8) + header[16:] + bytes(-size % 32)


def unused_slots(name, kv, vocabulary):
    tokens = kv["tokenizer.ggml.tokens"]
    kinds = kv["tokenizer.ggml.token_type"]
    limit = gate.LIMITS[name]
    require(len(tokens) == len(kinds) > limit == len(vocabulary), "vocabulary sizes")
    require(all(i in vocabulary and tokens[i] == vocabulary[i].encode() and kinds[i] != 5
                for i in range(limit)), "explicit ID mismatch")
    markers = []
    for i in range(limit, len(tokens)):
        expected = "[PAD%d]" % i
        require(kinds[i] == 5 and tokens[i] == expected.encode("ascii"), "unexpected unused ID")
        markers.append(expected)
    return markers


def cpu_tools(folder):
    with ARCHIVE.open("rb") as f:
        require(file_digest(f, "sha256").hexdigest() == BIN_SHA, "runtime zip pin")
        f.seek(0)
        with ZipFile(f) as z:
            for name in CPU_FILES:
                with (folder / name).open("xb") as out:
                    out.write(z.read(name))


def native(folder, name, text, auto=False):
    system = os.environ["SystemRoot"]
    env = {"SystemRoot": system, "PATH": str(folder) + ";" + system + "\\System32",
           "CUDA_VISIBLE_DEVICES": "-1"}
    args = [str(folder / "llama-tokenize.exe"), "--offline", "--ids", "--stdin",
            "-m", name + ".gguf"]
    if not auto:
        args.append("--no-bos")
    result = subprocess.run(args, input=text.encode(), capture_output=True, timeout=20,
                            check=True, env=env, cwd=folder)
    return json.loads(result.stdout)


def parse_template(raw):
    import jinja2
    from jinja2 import nodes
    require(jinja2.__version__ == "3.1.6", "Jinja version")
    # Parse syntax only. Never compile, render, import or follow includes.
    tree = jinja2.Environment(trim_blocks=True, lstrip_blocks=True).parse(raw.decode())
    require(not any(tree.find_all((nodes.Include, nodes.Extends, nodes.Import, nodes.FromImport))),
            "external template reference")
    return tree


def fixed_render(name, tree, content, local):
    """Read only literal text on the pinned, single-user path.

    Unknown expressions are never evaluated. All non-literal values below
    come from our single-user fixture, a fixed test date or pinned defaults.
    Line numbers are part of this exact-template proof, not a generic parser.
    """
    from jinja2 import nodes
    outputs = {s.lineno: s for s in tree.find_all(nodes.Output)}

    def literal_parts(line):
        return [v.value for v in outputs[line].find_all(nodes.Const)]

    if name == "nanbeige":
        intro, = literal_parts(61)
        start, role_key, empty, sep, end, tail = literal_parts(178)
        require((role_key, empty) == ("role", ""), "unexpected role lookup")
        assistant, = literal_parts(183)
        opening, = literal_parts(192)
        return intro + start + "user" + sep + content + end + tail + assistant + opening
    header, system, reasoning, channels, user, suffix = (
        (298, 260, 270, 287, 390, 396) if local else (229, 200, 206, 219, 324, 330))
    fields = {a.target.name: a.node.value for a in tree.find_all(nodes.Assign)
              if isinstance(a.target, nodes.Name) and isinstance(a.node, nodes.Const)}
    start, end = literal_parts(header)
    newline, cutoff, today, fmt, gap = literal_parts(system)
    require(fmt == "%Y-%m-%d", "date format")
    reason, space = literal_parts(reasoning)
    valid, = literal_parts(channels)
    prefix, stop = literal_parts(user)
    tail, = outputs[suffix].nodes
    require(isinstance(tail, nodes.TemplateData), "generation suffix")
    return (start + fields["model_identity"] + newline + cutoff + today + DAY.isoformat() + gap
            + reason + fields["reasoning_effort"] + space + valid + end + prefix + content + stop + tail.data)


def guard(tree, local):
    """Match the exact lookahead and both content/think branches as syntax."""
    from jinja2 import nodes
    guarded = not local
    blocks = {n.lineno: n for n in tree.find_all(nodes.If)}
    indices = (357, 359) if local else (291, 293)
    for field, index in zip(("content", "thinking"), indices):
        suffix = " and not future_final_message.found" if guarded else ""
        expected = parse_template(("{% if message." + field + suffix + " %}{% endif %}").encode())
        require(blocks[index].test.dump() == expected.body[0].test.dump(), "unexpected tool guard")
    lookahead = [n for n in tree.find_all(nodes.For) if getattr(n.target, "name", "") == "future_message"]
    require(len(lookahead) == int(guarded), "unexpected lookahead")
    if guarded:
        reference = parse_template(b"""
            {%- set future_final_message = namespace(found=false) %}
            {%- for future_message in loop_messages[loop.index:] %}
                {%- if future_message.role == 'assistant' and "tool_calls" not in future_message %}
                    {%- set future_final_message.found = true %}
                {%- endif %}
            {%- endfor %}""")
        branch = blocks[273].body
        require([n.dump() for n in branch[:2]] == [n.dump() for n in reference.body],
                "lookahead differs")
    return guarded


def test_template(name, official, embedded, record):
    require(digest(official) == record["template_sha256"]
            and digest(embedded) == record["gguf_template_sha256"], "template pin")
    a, b = parse_template(official), parse_template(embedded)
    require(len(a.body) == len(b.body), "unknown template structure")
    changed = [i for i, (x, y) in enumerate(zip(a.body, b.body)) if x.dump() != y.dump()]
    if name == "nanbeige":
        require(not changed and official == embedded, "unexpected Nanbeige template")
        return a, b, dict(byte_equal=True)
    require(changed == [1, 6, 8], "unexpected GPT-OSS template difference")
    return a, b, dict(byte_equal=False, differing_sections=[
        "tool parameter separator", "developer/tool spacing", "tool history final-message guard"],
        include_directive=False, final_guard=dict(upstream=guard(a, False), gguf=guard(b, True)))


def fixture(recipe):
    if recipe == "harbor-compare":
        return journey.synthetic_request()
    data = genie_notes.evidence(recipe, "handoff-test")
    return journey._build(data, "synthetic")


def probe(name, local, record, cache, folder):
    import tokenizers
    require(tokenizers.__version__ == "0.23.3", "tokenizers version")
    kv, blob = vocabulary_only(name, local)
    with (folder / (name + ".gguf")).open("xb") as f:
        f.write(blob)
    source = cache["tokenizer.json"]
    tokenizer = json.loads(source)
    vocab = upstream.explicit_tokens(tokenizer, record["vocab_size"])
    markers = unused_slots(name, kv, vocab)
    require(len(markers) == record["unspecified_slots"], "unexpected slot count")
    reference = tokenizers.Tokenizer.from_buffer(source)
    require(reference.get_vocab_size() == len(vocab), "upstream vocabulary size")
    require(all(reference.id_to_token(i) is None and reference.token_to_id(m) is None
                for i, m in enumerate(markers, len(vocab))), "upstream marker collision")
    controls = [a["content"] for a in tokenizer["added_tokens"]]
    vectors = {"unused_spellings": " | ".join(markers), "controls": " ".join(controls),
               "consecutive_controls": "".join(controls), "plain": "Hello, Genie!",
               "multilingual": "test 日本 ❤️ 😀 βα é e\u0301", "whitespace": "  x    y   ",
               "lines": "alpha\nbeta\n\ngamma", "code": "(x) => x + 42; // yes?\n\t  x = y * 7"}
    checks = {}
    for label, text in vectors.items():
        ids = reference.encode(text, add_special_tokens=False).ids
        actual = native(folder, name, text)
        # These vocabulary stress strings are never model inputs.
        gate.check_ids(name, actual, 65536)
        require(actual == ids, "different tokenization for " + label)
        checks[label] = dict(count=len(ids), ids_sha256=fingerprint(ids))
    official = (cache["chat_template.jinja"] if "chat_template.jinja" in cache else
                json.loads(cache["tokenizer_config.json"])["chat_template"].encode())
    a, b, templates = test_template(name, official, kv["tokenizer.chat_template"], record)
    packets = {}
    for recipe, expected in gate.MESSAGES.items():
        packet = fixture(recipe)
        require(digest(journey.encode(packet["messages"])) == expected, "recipe message changed")
        request_id = packet["request_id"]
        text = gate.prompt(name, packet, request_id, DAY)
        content = packet["messages"][0]["content"]
        require(text == fixed_render(name, a, content, False) == fixed_render(name, b, content, True),
                "single-turn projection differs")
        observed = native(folder, name, text)
        count = gate.verify_worker_ids(name, packet, request_id, DAY, source, observed)
        default = native(folder, name, text, auto=True)
        require(default == reference.encode(text, add_special_tokens=True).ids, "default BOS disagreement")
        require(default == ([record["ids"]["bos"]] + observed if name == "nanbeige" else observed),
                "unexpected automatic BOS behavior")
        packets[recipe] = dict(request_sha256=digest(journey.encode(packet)),
                               prompt_sha256=digest(text.encode()), ids_sha256=fingerprint(observed),
                               prompt_tokens=count, default_auto_tokens=len(default))
    return dict(repository=record["repository"], upstream_revision=record["revision"],
                gguf_header_sha256=HEADERS[name][1], tokenizer_sha256=digest(source),
                upstream_template_sha256=digest(official), gguf_template_sha256=digest(kv["tokenizer.chat_template"]),
                zero_tensor_sha256=digest(blob), explicit_tokens=len(vocab), unused_type5=len(markers),
                first_unused_id=len(vocab), last_unused_id=record["vocab_size"] - 1,
                vectors=checks, templates=templates, notes=packets, eligible=False)


def audit(cache, populate=False):
    inputs = preflight.inputs()
    preflight.audit(*inputs)
    base = json.loads(inputs[0])["models"]
    records = json.loads(inputs[2])["models"]
    with TemporaryDirectory(prefix="g1-token-") as tmp:
        folder = Path(tmp)
        cpu_tools(folder)
        results = {k: probe(k, base[k], r, metadata(k, r, cache, populate), folder)
                   for k, r in records.items()}
    return dict(work_id="G1-TOKEN-PROBE", disposition="EXTEND", status="FIXTURE_TOKENS_MATCH",
                activation=False, evidence_sha256=preflight.UPSTREAM, runtime_zip_sha256=BIN_SHA,
                llama_cpp="b12977", tokenizers="0.23.3", jinja_syntax_only="3.1.6",
                date_fixture=DAY.isoformat(), models=results, limits=[
                    "Zero tensors. No inference, runtime permission, worker isolation or failover tested.",
                    "Template literals projected for a single allowlisted user turn. No dynamic execution.",
                    "Reject tools, history, system/developer messages, unused IDs and automatic extra BOS.",
                    "Gate actual worker token IDs and output IDs before use. No general tokenizer equivalence claim."])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--populate", action="store_true", help="Fetch missing pinned metadata by anonymous HTTPS")
    parser.add_argument("--check", action="store_true", help="Compare with the local fixture receipt")
    args = parser.parse_args()
    try:
        result = audit(args.cache, args.populate)
        if args.check:
            stored = (ROOT / "receipts/g1_token_probe.json").read_text(encoding="utf-8")
            require(stored == json.dumps(result, indent=2) + "\n", "fixture receipt mismatch")
    except Exception as exc:
        print(json.dumps(dict(status="EVIDENCE_REJECTED", activation=False, error=type(exc).__name__)))
        return 3
    if args.check:
        print("PASS fixture receipt | 2 zero-tensor vocabularies | 24 Notes prompts | no activation")
    else:
        print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
