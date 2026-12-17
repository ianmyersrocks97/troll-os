"""G1 Notes token projection for the pinned single-user fixture route.

No provider access, Jinja evaluation, dispatch or permission. The caller must
independently authorize the job, match the actual worker token sequence and
apply the output token restriction before using an answer.
"""
from datetime import date
from hashlib import sha256
import json
import re


# The last 37/1069 IDs in the GGUF capacities have no upstream token.
# Never accept these IDs, even if a tokenizer silently drops them on decode.
LIMITS = {"nanbeige": 166107, "incumbent": 200019}
TOKENIZER = {
    "nanbeige": (18450979, "1d858a0fc007f22af6ae18bfa1ae52d30e398aa9cd1ea06e7777176869346a3f"),
    "incumbent": (27868174, "0614fe83cadab421296e664e1f48f4261fa8fef6e03e63bb75c20f38e37d07d3"),
}
MESSAGES = {
    "harbor-compare": "df80511886cc4d47a793c28e05448f4840188e3a74a44e1668cd8f6e44b72e1b",
    "harbor-checklist-c1-c2": "8cd4854fc44d9eb5a9e4abc49dd3749db081476cfd717442bb1a4a102d0ace36",
    "harbor-checklist-c1-c3": "d3c1ec0c76c1c927ee8c0c7a91e249ed6a565ec278b914ea1bc4ad9010463495",
    "harbor-checklist-c2-c3": "e09cb5f3ff4965dbfd853525c5847619d601c2d60ae600c6def685e1b1e91f85",
    "orchard-compare": "4fdc5bd2d8a39fe174b2a020cf12e7a2118c3fbb1522385b0e368566aacb0c59",
    "orchard-checklist-c1-c2": "f7e1833d536baf63ff63123265f2820300d3a8f3804ec5650979ff8ba23d4ecd",
    "orchard-checklist-c1-c3": "ba2b18c3e86b145a8d4cc044368a16e630505b0b040be25dc80f53d110cb1ad8",
    "orchard-checklist-c2-c3": "da3389c725d2904b63772c0778906a3c86f11ad777dd5c709a5e611bf82ff978",
    "atlas-compare": "c83ce564dcd33d8716e175e6572a9ecf4e37261ec083c9080e61e99a42b00f8e",
    "atlas-checklist-c1-c2": "2c3d2250290e3c954fd5c138f124045ebe77da99d9991386fcf8e123a0647cfc",
    "atlas-checklist-c1-c3": "62520bfd94280cb33dd085f90e9893df7a40d2327ede8715e2d45afbfcbb52a4",
    "atlas-checklist-c2-c3": "80df68d509d1d363cd3de9e59d14c2913f207bde56c752a3a576e7232071a201",
}
SETTINGS = dict(schema="g1-notes-input-v1", context=4096, input_limit=2048,
                output_limit=128, parallel=1, offload=0)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def checked_message(packet, expected_id):
    """expected_id must come from the trusted controller, never the wire."""
    require(type(packet) is dict and packet.keys() == SETTINGS.keys() | {"messages", "request_id"},
            "request fields")
    for key, value in SETTINGS.items():
        require(type(packet[key]) is type(value) and packet[key] == value, "request setting")
    require(type(expected_id) is str and re.fullmatch("[0-9a-f]{64}", expected_id)
            and type(packet["request_id"]) is str and packet["request_id"] == expected_id,
            "request correlation")
    messages = packet["messages"]
    require(type(messages) is list and len(messages) == 1, "single turn required")
    message, = messages
    require(type(message) is dict and message.keys() == {"role", "content"}
            and type(message["role"]) is str and message["role"] == "user"
            and type(message["content"]) is str and 0 < len(message["content"]) <= 2048,
            "plain user content required")
    raw = json.dumps(messages, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    require(sha256(raw).hexdigest() in MESSAGES.values(), "unreviewed fixture")
    return message["content"]


def prompt(name, packet, expected_id, day):
    """Pinned one-turn format. day is the trusted worker's effective date."""
    content = checked_message(packet, expected_id)
    require(type(day) is date and name in LIMITS, "template context")
    if name == "nanbeige":
        return ("<|im_start|>system\n你是南北阁，一款由BOSS直聘自主研发并训练的专业大语言模型。<|im_end|>\n"
                "<|im_start|>user\n" + content + "<|im_end|>\n<|im_start|>assistant\n<think>\n")
    return ("<|start|>system<|message|>You are ChatGPT, a large language model trained by OpenAI.\n"
            "Knowledge cutoff: 2024-06\nCurrent date: " + day.isoformat() + "\n\nReasoning: medium\n\n"
            "# Valid channels: analysis, commentary, final. Channel must be included for every message."
            "<|end|><|start|>user<|message|>" + content + "<|end|><|start|>assistant")


def check_ids(name, ids, limit):
    require(name in LIMITS and type(ids) is list and 0 < len(ids) <= limit
            and all(type(i) is int and 0 <= i < LIMITS[name] for i in ids),
            "invalid, unused or excessive token IDs")


def verify_output_ids(name, ids):
    check_ids(name, ids, SETTINGS["output_limit"])


def reference_ids(name, packet, expected_id, day, tokenizer_bytes):
    """Never auto-prepend another BOS to an already templated turn."""
    raw = prompt(name, packet, expected_id, day)
    size, digest = TOKENIZER[name]
    require(type(tokenizer_bytes) is bytes and len(tokenizer_bytes) == size
            and sha256(tokenizer_bytes).hexdigest() == digest, "tokenizer pin")
    import tokenizers
    require(tokenizers.__version__ == "0.23.3", "unexpected tokenizer runtime")
    ids = tokenizers.Tokenizer.from_buffer(tokenizer_bytes).encode(raw, add_special_tokens=False).ids
    check_ids(name, ids, SETTINGS["input_limit"])
    return ids


def verify_worker_ids(name, packet, expected_id, day, tokenizer_bytes, observed):
    """Compare every ID, including framing and special tokens. No dispatch."""
    check_ids(name, observed, SETTINGS["input_limit"])
    expected = reference_ids(name, packet, expected_id, day, tokenizer_bytes)
    require(observed == expected, "worker template or token sequence differs")
    return len(expected)
