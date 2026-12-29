"""Make tiny GGUF models that say nonsense, to test the model service without downloading a model. Never shipped.

  python3 -B make_tiny_gguf.py FOLDER     (chat, embed, rerank, and a slow chat model for STOP tests)
make_tiny_model.py makes the ONNX file for the text rules; llama.cpp cannot read that one.
"""
import random
import struct
import sys
from pathlib import Path

S = lambda t: struct.pack("<Q", len(t.encode())) + t.encode()  # noqa: E731
CHAT = "{% for m in messages %}{{ m['role'] }}: {{ m['content'] }}\n{% endfor %}assistant:"
TOKENS = ["<unk>", "<s>", "</s>", *(f"<0x{i:02X}>" for i in range(256)), "\u2581"]


def _value(v):
    if isinstance(v, str):
        return struct.pack("<I", 8) + S(v)
    if isinstance(v, bool):
        return struct.pack("<I?", 7, v)
    if isinstance(v, int):
        return struct.pack("<II", 4, v)
    if isinstance(v, float):
        return struct.pack("<If", 6, v)
    kind, items = v
    body = b"".join(map(S, items)) if kind == 8 else struct.pack(f"<{len(items)}{'f' if kind == 6 else 'i'}", *items)
    return struct.pack("<IIQ", 9, kind, len(items)) + body


def make(path, kind="chat", width=64, layers=2, name="Tiny test model"):
    """A random transformer. The same bytes every time."""
    arch, n, ff = "qwen3" if kind == "rerank" else "llama", len(TOKENS), width * 2
    head = 32
    heads = width // head
    meta = {"general.architecture": arch, "general.name": name, "general.type": "model",
            f"{arch}.context_length": 4096, f"{arch}.embedding_length": width, f"{arch}.block_count": layers,
            f"{arch}.feed_forward_length": ff, f"{arch}.attention.head_count": heads, f"{arch}.attention.head_count_kv": heads,
            f"{arch}.attention.key_length": head, f"{arch}.attention.value_length": head,
            f"{arch}.attention.layer_norm_rms_epsilon": 1e-5, f"{arch}.rope.dimension_count": head,
            "tokenizer.ggml.model": "llama", "tokenizer.ggml.tokens": (8, TOKENS),
            "tokenizer.ggml.scores": (6, [0.0] * n), "tokenizer.ggml.token_type": (5, [2, 3, 3, *[6] * 256, 1]),
            "tokenizer.ggml.bos_token_id": 1, "tokenizer.ggml.eos_token_id": 2, "tokenizer.ggml.unknown_token_id": 0,
            "tokenizer.ggml.add_bos_token": True, "tokenizer.chat_template": CHAT}
    if kind == "embed":
        meta[f"{arch}.pooling_type"] = 1
    if kind == "rerank":
        meta[f"{arch}.pooling_type"] = 4
        meta[f"{arch}.classifier.output_labels"] = (8, ["yes"])
        meta["tokenizer.chat_template.rerank"] = "{query}\n{document}"
    tensors = [("token_embd.weight", (width, n)), ("output_norm.weight", (width,)), ("output.weight", (width, n))]
    if kind == "rerank":
        tensors.append(("cls.output.weight", (width, 1)))
    for i in range(layers):
        b = f"blk.{i}."
        tensors += [(b + "attn_norm.weight", (width,)), (b + "ffn_norm.weight", (width,)),
                    *((b + f"attn_{x}.weight", (width, width)) for x in ("q", "k", "v", "output")),
                    (b + "ffn_gate.weight", (width, ff)), (b + "ffn_up.weight", (width, ff)), (b + "ffn_down.weight", (ff, width))]
        if arch == "qwen3":
            tensors += [(b + "attn_q_norm.weight", (head,)), (b + "attn_k_norm.weight", (head,))]
    rng = random.Random(7)
    noise = struct.pack("<65536f", *(rng.gauss(0, 0.08) for _ in range(65536)))
    infos, at, bodies = b"", 0, []
    for title, dims in tensors:
        count = 1
        for d in dims:
            count *= d
        infos += S(title) + struct.pack(f"<I{len(dims)}QIQ", len(dims), *dims, 0, at)
        turn = rng.randrange(65536) * 4   # the same noise from another place, so no two parts are alike
        bodies.append((count * 4, struct.pack("<f", 1.0) if len(dims) == 1 else noise[turn:] + noise[:turn],
                       width * 4 * 2 if title == "output.weight" else None))
        at += (count * 4 + 31) // 32 * 32
    header = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(meta)) + b"".join(S(k) + _value(v) for k, v in meta.items()) + infos
    with open(path, "wb") as f:
        f.write(header + bytes(-len(header) % 32))
        for size, block, quiet in bodies:
            start = f.tell()
            for _ in range(size // len(block)):
                f.write(block)
            f.write(block[:size % len(block)])
            if quiet is not None:   # the end-of-answer word never wins, so an answer runs to its limit
                f.seek(start + quiet)
                f.write(bytes(width * 4))
                f.seek(start + size)
            f.write(bytes(-size % 32))
    return Path(path)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for kind in ("chat", "embed", "rerank"):
        print(make(out / f"tiny-{kind}.gguf", kind))
    print(make(out / "slow-chat.gguf", "chat", 1024, 8, "Slow test model"))
