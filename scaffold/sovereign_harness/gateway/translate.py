"""Minimal Anthropic Messages <-> OpenAI chat-completions translation for local fallback."""
from __future__ import annotations

from typing import Any, Mapping


class TranslationError(ValueError):
    pass


FINISH_TO_STOP = {"stop": "end_turn", "length": "max_tokens", "content_filter": "refusal",
                  "tool_calls": "tool_use"}


def _flatten(content: Any, label: str) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if not isinstance(block, Mapping):
                raise TranslationError(f"{label}: content blocks must be objects")
            if block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "\n".join(parts)
    raise TranslationError(f"{label}: unsupported content type {type(content).__name__}")


def anthropic_to_openai_request(body: Mapping, local_model: str | None) -> dict:
    messages: list[dict] = []
    if body.get("system"):
        messages.append({"role": "system", "content": _flatten(body["system"], "system")})
    raw_messages = body.get("messages")
    if not isinstance(raw_messages, list) or not raw_messages:
        raise TranslationError("messages must be a non-empty list")
    for i, msg in enumerate(raw_messages):
        if not isinstance(msg, Mapping) or msg.get("role") not in ("user", "assistant"):
            raise TranslationError(f"messages[{i}] must have role user|assistant")
        messages.append({"role": msg["role"],
                         "content": _flatten(msg.get("content", ""), f"messages[{i}]")})
    out: dict = {"model": local_model or body.get("model"), "messages": messages, "stream": False}
    if isinstance(body.get("max_tokens"), int):
        out["max_tokens"] = body["max_tokens"]
    for key in ("temperature", "top_p"):
        if isinstance(body.get(key), (int, float)):
            out[key] = body[key]
    if isinstance(body.get("stop_sequences"), list):
        out["stop"] = body["stop_sequences"]
    return out


def openai_to_anthropic_response(resp: Any, local_model: str | None) -> dict:
    if not isinstance(resp, Mapping):
        raise TranslationError("local response must be an object")
    choices = resp.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], Mapping):
        raise TranslationError("local response has no choices")
    choice = choices[0]
    msg = choice.get("message") if isinstance(choice.get("message"), Mapping) else {}
    usage = resp.get("usage") if isinstance(resp.get("usage"), Mapping) else {}
    return {
        "id": f"msg_local_{resp.get('id', 'unknown')}",
        "type": "message",
        "role": "assistant",
        "model": str(resp.get("model") or local_model or "local"),
        "content": [{"type": "text", "text": str(msg.get("content") or "")}],
        "stop_reason": FINISH_TO_STOP.get(choice.get("finish_reason"), "end_turn"),
        "stop_sequence": None,
        "usage": {"input_tokens": int(usage.get("prompt_tokens") or 0),
                  "output_tokens": int(usage.get("completion_tokens") or 0)},
    }
