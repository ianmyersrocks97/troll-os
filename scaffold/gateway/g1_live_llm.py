"""G1 free-text local LLM execution bridge.

Connects arbitrary non-fixture user goals to the canonical HIVE Store
(goal_runner.make_contract + Store + usage_ledger.UsageLedger) and to a
local OpenAI-compatible server (llama-swap http://127.0.0.1:8080/v1, or loopback
Strata :8081/v1 / LM Studio :1234/v1 / Ollama :11434/v1). Host LiteLLM (:4000) is
retired per Owner Ruling 3.1 and refused.

Zero fixture allowlists, no harbor/orchard hardcoding, no closed logit-trie.
Strict loopback-only endpoint validation, performed before any network or
store action. Strict $0 cost enforcement (D16): every model is priced at
$0.00, every invocation is recorded (including failures in a finally block),
the hash chain is verified and cost_usd is asserted to be 0.0.

The bearer api_key is never printed, logged, returned or persisted in the
Store or the ledger.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import mimetypes
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import gwenv  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import hive_root  # noqa: E402
from scaffold.harmonia.egress import check_egress  # noqa: E402
if str(hive_root.HIVE_SRC) not in sys.path:
    sys.path.insert(0, str(hive_root.HIVE_SRC))

from hive import goal_runner, storage, usage_ledger  # noqa: E402

DEFAULT_DELIVERABLE = "group_summary"
DEFAULT_ENDPOINT = "http://127.0.0.1:8080/v1"
LOOPBACK_HOSTNAMES = ("127.0.0.1", "localhost", "::1")
RETIRED_LITELLM_PORT = 4000  # Owner Ruling 3.1: refused, never a default
RECEIPT_PREFIX = "g1/live"
MAX_PROMPT_CHARS = 2000
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

PRICING: dict[str, dict[str, float]] = {
    "incumbent": {"fresh_input": 0.0, "cached_read": 0.0, "cache_write": 0.0, "output": 0.0},
    "local-second": {"fresh_input": 0.0, "cached_read": 0.0, "cache_write": 0.0, "output": 0.0},
    "hive-default": {"fresh_input": 0.0, "cached_read": 0.0, "cache_write": 0.0, "output": 0.0},
    "local-vlm": {"fresh_input": 0.0, "cached_read": 0.0, "cache_write": 0.0, "output": 0.0},
    "openai/gpt-oss-20b": {"fresh_input": 0.0, "cached_read": 0.0, "cache_write": 0.0, "output": 0.0},
    "nanbeige4.3-3b": {"fresh_input": 0.0, "cached_read": 0.0, "cache_write": 0.0, "output": 0.0},
    "qwen3.8-27b-vl": {"fresh_input": 0.0, "cached_read": 0.0, "cache_write": 0.0, "output": 0.0},
    "local-qwen4": {"fresh_input": 0.0, "cached_read": 0.0, "cache_write": 0.0, "output": 0.0},
    "qwen4-35b-a3b": {"fresh_input": 0.0, "cached_read": 0.0, "cache_write": 0.0, "output": 0.0},
    "strata-heavy": {"fresh_input": 0.0, "cached_read": 0.0, "cache_write": 0.0, "output": 0.0},
}


def validate_endpoint(endpoint: str) -> urllib.parse.ParseResult:
    """Strict loopback-only validation. Raises PermissionError before any network or store action."""
    parsed = urllib.parse.urlparse(endpoint)
    if parsed.scheme != "http":
        raise PermissionError("g1 bridge requires http scheme, got %r" % (parsed.scheme,))
    if parsed.hostname not in LOOPBACK_HOSTNAMES:
        raise PermissionError("g1 bridge is loopback-only; %r refused" % (parsed.hostname,))
    if parsed.port == RETIRED_LITELLM_PORT:
        raise PermissionError(
            "Host LiteLLM (:4000) retired per Owner Ruling 3.1; use llama-swap :8080 or Strata :8081"
        )
    return parsed


def resolve_api_key(parsed: urllib.parse.ParseResult, api_key: str | None) -> str | None:
    """Optional caller-supplied bearer token; direct loopback backends need none.

    Owner Ruling 3.1 retired the LiteLLM :4000 key path, so Credential Manager is never read here.
    Never printed, logged, returned or persisted in the Store or ledger.
    """
    return api_key


def image_part(image_path: str | Path) -> dict[str, Any]:
    """Encode an image file as a base64 image_url content part."""
    data = Path(image_path).read_bytes()
    mime = mimetypes.guess_type(str(image_path))[0] or "image/png"
    if mime not in ("image/png", "image/jpeg"):
        mime = "image/png"
    b64 = base64.b64encode(data).decode("ascii")
    return {"type": "image_url", "image_url": {"url": "data:%s;base64,%s" % (mime, b64)}}


def chat_completion(endpoint: str, body: dict[str, Any], key: str | None, timeout: int = 300) -> dict[str, Any]:
    """POST a chat completion to the local OpenAI-compatible gateway. Returns parsed JSON."""
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(endpoint + "/chat/completions", data=data, headers=headers, method="POST")
    with _NO_PROXY_OPENER.open(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw)


def _to_int(value: Any) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    return 0


def _persist(
    store_root: str | Path,
    run_id: str,
    model: str,
    endpoint: str,
    port: int | None,
    contract: dict[str, Any] | None,
    reply: dict[str, Any] | None,
    exc: BaseException | None,
    wall: float,
    data_class: str = "P0",
) -> tuple[str | None, str | None]:
    s = storage.Store(store_root)
    contract_ref: str | None = None
    reply_ref: str | None = None
    try:
        if contract is not None:
            contract_ref = s.put_artifact(contract)
        if reply is not None:
            reply_ref = s.put_artifact(reply)
        receipt: dict[str, Any] = {
            "schema": "g1/live-receipt-v1",
            "run_id": run_id,
            "model": model,
            "endpoint": endpoint,
            "port": port,
            "data_class": data_class,
            "status": "ok" if exc is None else "error",
            "error": str(exc)[:300] if exc else None,
            "contract_ref": contract_ref,
            "reply_ref": reply_ref,
            "contract_sha256": contract.get("goal_sha256") if contract else None,
            "reply_sha256": hashlib.sha256(json.dumps(reply, sort_keys=True).encode("utf-8")).hexdigest() if reply else None,
            "cost_usd": 0.0,
            "wall_seconds": round(wall, 3),
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        s.set("%s/%s" % (RECEIPT_PREFIX, run_id), receipt)
    finally:
        s.close()
    return contract_ref, reply_ref


def _record_usage(
    ledger_path: str | Path,
    run_id: str,
    model: str,
    usage: dict[str, Any],
    measured: bool,
    wall: float,
) -> usage_ledger.UsageRecord:
    ledger = usage_ledger.UsageLedger(ledger_path, PRICING)
    pt = usage.get("prompt_tokens")
    ptd = usage.get("prompt_tokens_details")
    cached = ptd.get("cached_tokens") if isinstance(ptd, dict) else None
    rec = usage_ledger.UsageRecord(
        run_id=run_id,
        parent_run_id=None,
        task_id=run_id,
        model=model,
        fresh_input_tokens=_to_int(pt),
        cached_read_tokens=_to_int(cached),
        cache_write_tokens=0,
        output_tokens=_to_int(usage.get("completion_tokens")),
        wall_seconds=round(wall, 3),
        measured=measured,
        source="g1_live_llm",
    )
    with ledger.locked():
        ledger.record(rec)
    if not ledger.verify_chain():
        raise AssertionError("usage ledger hash chain is broken")
    if ledger.cost_usd(rec) != 0.0:
        raise AssertionError("non-zero ledger cost: %s" % ledger.cost_usd(rec))
    return rec


def run_live_llm(
    store_root: str | Path,
    ledger_path: str | Path,
    model: str,
    prompt: str,
    *,
    image_path: str | Path | None = None,
    endpoint: str = DEFAULT_ENDPOINT,
    api_key: str | None = None,
    max_tokens: int = 256,
    temperature: float = 0,
    tools: list[dict[str, Any]] | None = None,
    response_format: dict[str, Any] | None = None,
    timeout: int = 300,
    deliverable: str | None = None,
    data_class: str | None = None,
) -> dict[str, Any]:
    """Run one free-text goal through the local gateway and HIVE Store.

    Returns a result dict that deliberately never contains the api_key.
    """
    if model not in PRICING:
        raise ValueError(
            "unknown model %r; supported: %s" % (model, ", ".join(sorted(PRICING)))
        )
    rates = PRICING[model]
    if any(float(v) != 0.0 for v in rates.values()):
        raise PermissionError("D16: refusing non-$0 model %r (rates=%r)" % (model, rates))
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT_CHARS:
        raise ValueError("a prompt of 1 to %d characters is required" % MAX_PROMPT_CHARS)

    parsed = validate_endpoint(endpoint)  # PermissionError before any network/store action
    checked_class = check_egress(model, data_class, is_local=True)

    run_id = "g1-" + uuid.uuid4().hex[:16]
    t0 = time.monotonic()
    exc: BaseException | None = None
    contract: dict[str, Any] | None = None
    reply: dict[str, Any] | None = None
    usage: dict[str, Any] = {}
    measured = False
    served_model = model
    content = ""
    contract_ref: str | None = None
    reply_ref: str | None = None

    try:
        key = resolve_api_key(parsed, api_key)
        inputs = [("prompt.json", "file", prompt.encode("utf-8"))]
        contract = goal_runner.make_contract(
            goal_text=prompt,
            inputs=inputs,
            deliverable=deliverable or DEFAULT_DELIVERABLE,
            budget={},
        )
        message: dict[str, Any] = {
            "role": "user",
            "content": [{"type": "text", "text": prompt}],
        }
        if image_path:
            message["content"].append(image_part(image_path))
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [message],
            "metadata": {"work_id": "G1", "lane": "B"},
        }
        if tools:
            body["tools"] = tools
        if response_format:
            body["response_format"] = response_format
        raw = chat_completion(endpoint, body, key, timeout)
        choice = raw["choices"][0]
        message_out = choice.get("message") or {}
        content = message_out.get("content") or ""
        served_model = raw.get("model") or model
        usage = raw.get("usage") or {}
        measured = bool(usage)
        reply = {
            "schema": "g1/live-reply-v1",
            "run_id": run_id,
            "model": served_model,
            "content": content,
            "finish_reason": choice.get("finish_reason"),
            "usage": usage,
        }
    except Exception as e:
        exc = e
    finally:
        wall = time.monotonic() - t0
        try:
            contract_ref, reply_ref = _persist(
                store_root, run_id, model, endpoint, parsed.port, contract, reply, exc, wall, checked_class
            )
        finally:
            _record_usage(ledger_path, run_id, model, usage, measured, wall)
        if exc is not None:
            raise exc

    return {
        "run_id": run_id,
        "model": model,
        "served_model": served_model,
        "endpoint": endpoint,
        "data_class": checked_class,
        "content": content,
        "contract_ref": contract_ref,
        "reply_ref": reply_ref,
        "cost_usd": 0.0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scaffold.gateway.g1_live_llm")
    parser.add_argument("--store", required=True, help="HIVE Store root directory")
    parser.add_argument("--ledger", required=True, help="UsageLedger JSONL path")
    parser.add_argument("--model", required=True, help="Model alias (incumbent, local-second, ...)")
    parser.add_argument("--prompt", required=True, help="Free-text user goal")
    parser.add_argument("--image", default=None, help="Optional image path (png/jpeg)")
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT, help="Loopback gateway base URL")
    parser.add_argument("--max-tokens", type=int, default=256)
    parser.add_argument("--data-class", default=None, help="Harmonia data class (P0/P1/P2; untagged=P0)")
    args = parser.parse_args(argv)
    result = run_live_llm(
        store_root=args.store,
        ledger_path=args.ledger,
        model=args.model,
        prompt=args.prompt,
        image_path=args.image,
        endpoint=args.endpoint,
        max_tokens=args.max_tokens,
        data_class=args.data_class,
    )
    print(json.dumps({k: v for k, v in result.items() if k != "api_key"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
