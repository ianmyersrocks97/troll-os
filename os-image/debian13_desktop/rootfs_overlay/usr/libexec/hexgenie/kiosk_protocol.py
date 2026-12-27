"""Pure H1a protocol: capability, schema, allowlists, token refresh, resync.

No gi / WebKit imports. Host wiring lives in hexgenie-kiosk.py.
"""
from __future__ import annotations

import hmac
import json
import re
import secrets
from typing import Any, Callable
from urllib.parse import parse_qs, unquote

from kiosk_contract import (
    COMMITTED_URI,
    INSTALL_JS_BODY,
    MAX_JSON_DEPTH,
    PROTOCOL_VERSION,
    READ_GET_EXACT,
    READ_GET_QUERY,
    READ_GET_SEGMENT,
    READ_GET_SHAPES,
    REPLY_JS_BODY,
    REPLY_KEYS,
    REQUEST_KEYS,
    RESYNC_PATHS,
    RESYNC_STEPS,
    STAGEBEAT_EVENT,
    STAGEBEAT_EVENT_KEYS,
    SWAY_READ_OPS,
    SWAY_REQUEST_KEYS,
)

MAX_MESSAGE_BYTES = 65536
MAX_ID_LEN = 64
MAX_PATH_LEN = 512
_SEGMENT = re.compile(r"^" + READ_GET_SEGMENT + r"$")
_ENCODED_SEP = re.compile(r"%(?:2e|2f|5c)", re.IGNORECASE)


class ProtocolError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code
        self.detail = detail or code


def exact_committed_uri(uri: str | None, committed: str = COMMITTED_URI) -> bool:
    """True only for the exact committed URI. No prefix match, no about:blank."""
    return isinstance(uri, str) and uri == committed


def navigation_allowed(uri: str | None, committed: str = COMMITTED_URI) -> bool:
    return exact_committed_uri(uri, committed)


class DocumentSession:
    """Per-document capability. Mint on committed load; revoke on nav/recovery."""

    def __init__(self, committed_uri: str = COMMITTED_URI):
        self.committed_uri = committed_uri
        self.generation = 0
        self.capability: str | None = None
        self.document_uri: str | None = None
        self.top_frame = False

    def revoke(self) -> None:
        self.capability = None
        self.document_uri = None
        self.top_frame = False

    def mint(self, uri: str, *, top_frame: bool = True) -> str:
        if not exact_committed_uri(uri, self.committed_uri):
            self.revoke()
            raise ProtocolError("wrong_document", "committed URI is not the pinned page")
        if not top_frame:
            self.revoke()
            raise ProtocolError("subframe", "capability is minted for the top frame only")
        self.generation += 1
        self.capability = secrets.token_urlsafe(32)
        self.document_uri = uri
        self.top_frame = True
        return self.capability

    def recover(self) -> None:
        """Super+Z / renderer recovery: drop the live capability. Jobs/STOP untouched."""
        self.revoke()

    def check(self, cap: Any, *, uri: str | None = None, top_frame: bool = True) -> None:
        if not self.capability:
            raise ProtocolError("stale_capability", "no live document capability")
        if not top_frame or not self.top_frame:
            raise ProtocolError("subframe", "subframe messages are refused")
        if uri is not None and not exact_committed_uri(uri, self.committed_uri):
            raise ProtocolError("wrong_document", "request URI is not the pinned page")
        if self.document_uri != self.committed_uri:
            raise ProtocolError("wrong_document", "session is not bound to the pinned page")
        if not isinstance(cap, str) or not hmac.compare_digest(cap, self.capability):
            raise ProtocolError("stale_capability", "capability missing, wrong, or revoked")


def _closed(obj: Any, keys: frozenset[str]) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise ProtocolError("malformed", "message must be an object")
    got = frozenset(obj)
    if got != keys:
        extra = sorted(got - keys)
        missing = sorted(keys - got)
        raise ProtocolError("malformed", f"closed keys extra={extra} missing={missing}")
    return obj


def _utf8_len(text: str) -> int:
    try:
        return len(text.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise ProtocolError("malformed", "message is not utf-8") from exc


def json_nesting_depth(text: str) -> int:
    depth = 0
    max_depth = 0
    in_str = False
    escape = False
    for ch in text:
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
            if depth > max_depth:
                max_depth = depth
        elif ch in "}]":
            depth = max(0, depth - 1)
    return max_depth


def _walk_depth(obj: Any, depth: int = 1) -> int:
    if depth > MAX_JSON_DEPTH:
        raise ProtocolError("malformed", "JSON nesting too deep")
    if isinstance(obj, dict):
        deepest = depth
        for value in obj.values():
            deepest = max(deepest, _walk_depth(value, depth + 1))
        return deepest
    if isinstance(obj, list):
        deepest = depth
        for value in obj:
            deepest = max(deepest, _walk_depth(value, depth + 1))
        return deepest
    if isinstance(obj, str):
        _utf8_len(obj)
    return depth


def parse_message(raw: Any) -> dict[str, Any]:
    try:
        if isinstance(raw, (bytes, bytearray)):
            if len(raw) > MAX_MESSAGE_BYTES:
                raise ProtocolError("malformed", "message too large")
            try:
                raw = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ProtocolError("malformed", "message is not utf-8") from exc
        if isinstance(raw, str):
            if _utf8_len(raw) > MAX_MESSAGE_BYTES:
                raise ProtocolError("malformed", "message too large")
            if json_nesting_depth(raw) > MAX_JSON_DEPTH:
                raise ProtocolError("malformed", "JSON nesting too deep")
            try:
                raw = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ProtocolError("malformed", "message is not JSON") from exc
            except RecursionError as exc:
                raise ProtocolError("malformed", "JSON nesting too deep") from exc
        if not isinstance(raw, dict):
            raise ProtocolError("malformed", "message must be an object")
        _walk_depth(raw)
        return raw
    except ProtocolError:
        raise
    except (UnicodeEncodeError, RecursionError, ValueError, TypeError) as exc:
        raise ProtocolError("malformed", "message is not JSON") from exc


def _require_version(value: Any) -> None:
    if type(value) is not int or value != PROTOCOL_VERSION:
        raise ProtocolError("malformed", "unsupported protocol version")


def parse_coord_request(raw: Any) -> dict[str, Any]:
    msg = _closed(parse_message(raw), REQUEST_KEYS)
    _require_version(msg["v"])
    if not isinstance(msg["id"], str) or not msg["id"] or len(msg["id"]) > MAX_ID_LEN:
        raise ProtocolError("malformed", "id must be a short string")
    if not isinstance(msg["cap"], str) or not msg["cap"]:
        raise ProtocolError("malformed", "cap must be a string")
    if not isinstance(msg["method"], str) or not isinstance(msg["path"], str):
        raise ProtocolError("malformed", "method and path must be strings")
    if len(msg["path"]) > MAX_PATH_LEN:
        raise ProtocolError("malformed", "path too long")
    if msg["body"] is not None and not isinstance(msg["body"], (dict, list)):
        raise ProtocolError("malformed", "body must be object, array, or null")
    return msg


def parse_sway_request(raw: Any) -> dict[str, Any]:
    msg = _closed(parse_message(raw), SWAY_REQUEST_KEYS)
    _require_version(msg["v"])
    if not isinstance(msg["id"], str) or not msg["id"] or len(msg["id"]) > MAX_ID_LEN:
        raise ProtocolError("malformed", "id must be a short string")
    if not isinstance(msg["cap"], str) or not msg["cap"]:
        raise ProtocolError("malformed", "cap must be a string")
    if not isinstance(msg["op"], str) or not msg["op"]:
        raise ProtocolError("malformed", "op must be a string")
    return msg


def peek_request_identity(raw: Any) -> tuple[str, str]:
    """Best-effort id/cap from a request. Unparseable input yields ('unknown', '')."""
    req_id, cap = "unknown", ""
    try:
        msg = raw
        if isinstance(msg, (bytes, bytearray)):
            msg = msg.decode("utf-8")
        if isinstance(msg, str):
            msg = json.loads(msg)
        if isinstance(msg, dict):
            if isinstance(msg.get("id"), str) and msg["id"]:
                req_id = msg["id"][:MAX_ID_LEN]
            if isinstance(msg.get("cap"), str):
                cap = msg["cap"]
    except Exception:
        return "unknown", ""
    return req_id, cap


def _has_control(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def canonicalize_path(path: str) -> tuple[str, str]:
    if not isinstance(path, str) or not path.startswith("/"):
        raise ProtocolError("forbidden_method", "path must be absolute")
    if len(path) > MAX_PATH_LEN:
        raise ProtocolError("malformed", "path too long")
    if _has_control(path) or "\\" in path or "://" in path or "//" in path:
        raise ProtocolError("forbidden_method", "path refused")
    if "?" in path:
        bare, query = path.split("?", 1)
        if "?" in query:
            raise ProtocolError("forbidden_method", "path refused")
    else:
        bare, query = path, ""
    if "%" in bare or _ENCODED_SEP.search(path):
        raise ProtocolError("forbidden_method", "path refused")
    if any(seg in (".", "..") for seg in bare.split("/")):
        raise ProtocolError("forbidden_method", "path refused")
    if bare != "/" and bare.endswith("/"):
        raise ProtocolError("forbidden_method", "path refused")
    decoded = unquote(bare)
    if decoded != bare or "\\" in decoded or "//" in decoded:
        raise ProtocolError("forbidden_method", "path refused")
    return bare, query


def _query_allowed(bare: str, query: str) -> bool:
    if not query:
        return True
    # The shared Create page reads the same four fixed catalog pages as the
    # companion. No renderer-controlled page sizes, other routes or writes.
    if bare == "/api/factory/catalog" and query in {
        "offset=0&limit=200", "offset=200&limit=200",
        "offset=400&limit=200", "offset=600&limit=200",
    }:
        return True
    allowed = READ_GET_QUERY.get(bare)
    if not allowed:
        return False
    if _has_control(query) or "\\" in query:
        return False
    parsed = parse_qs(query, keep_blank_values=True, strict_parsing=False)
    if not parsed or any(key not in allowed for key in parsed):
        return False
    return True


def _shape_match(bare: str) -> bool:
    parts = bare.split("/")
    for prefix in READ_GET_SHAPES:
        head = prefix.split("/")
        if len(parts) == len(head) + 1 and parts[: len(head)] == head and _SEGMENT.fullmatch(parts[-1] or ""):
            return True
    return False


def is_read_get(path: str) -> bool:
    try:
        bare, query = canonicalize_path(path)
    except ProtocolError:
        return False
    if not _query_allowed(bare, query):
        return False
    if bare in READ_GET_EXACT:
        return True
    return _shape_match(bare)


def is_effects_route(method: str, path: str) -> bool:
    if method != "GET":
        return True
    try:
        bare, _query = canonicalize_path(path)
    except ProtocolError:
        return False
    return bare == "/api/stop" or bare.startswith("/api/stop/")


def authorize_coord(method: str, path: str, body: Any) -> None:
    if method != "GET":
        raise ProtocolError("effects_refused", f"{method} {path} is closed until H4")
    if body is not None:
        raise ProtocolError("malformed", "GET body must be null")
    if is_effects_route(method, path):
        raise ProtocolError("effects_refused", f"{method} {path} is an effects route")
    if not is_read_get(path):
        raise ProtocolError("forbidden_method", f"{method} {path} is not on the read allowlist")


def reply_call_spec(payload: Any) -> tuple[str, dict[str, str]]:
    """Constant JS body plus argument dictionary. Payload never enters the body."""
    if not isinstance(payload, dict):
        raise ProtocolError("malformed", "reply must be an object")
    blob = json.dumps(payload, separators=(",", ":"), ensure_ascii=True)
    return REPLY_JS_BODY, {"replyJson": blob}


def install_call_spec(cap: str, generation: int) -> tuple[str, dict[str, str]]:
    """Constant JS body plus arguments for delivering a fresh capability to the adapter."""
    if not isinstance(cap, str) or not cap or type(generation) is not int or generation < 1:
        raise ProtocolError("malformed", "install needs a capability and a positive generation")
    return INSTALL_JS_BODY, {"cap": cap, "generation": str(generation)}


def isolated_world_missing(manager: Any, user_script: Any, view: Any) -> list[str]:
    missing = []
    if not hasattr(manager, "register_script_message_handler_in_world"):
        missing.append("register_script_message_handler_in_world")
    if not hasattr(user_script, "new_for_world"):
        missing.append("UserScript.new_for_world")
    if not hasattr(view, "call_async_javascript_function"):
        missing.append("call_async_javascript_function")
    return missing


def authorize_sway(op: str) -> None:
    if op not in SWAY_READ_OPS:
        raise ProtocolError("forbidden_method", f"Sway op {op!r} is not on the read allowlist")


def make_reply(req_id: str, cap: str, *, ok: bool, result: Any = None, error: str | None = None) -> dict[str, Any]:
    reply = {
        "v": PROTOCOL_VERSION,
        "id": req_id,
        "cap": cap,
        "ok": ok,
        "result": result if ok else None,
        "error": None if ok else (error or "error"),
    }
    if frozenset(reply) != REPLY_KEYS:
        raise ProtocolError("malformed", "reply keys drifted")
    return reply


def accept_reply(reply: Any, session: DocumentSession, *, uri: str | None = None) -> dict[str, Any]:
    msg = _closed(parse_message(reply), REPLY_KEYS)
    session.check(msg["cap"], uri=uri, top_frame=True)
    return msg


def make_stagebeat_event(seq: int, beat: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
        raise ProtocolError("malformed", "seq must be a non-negative int on the carrier")
    if not isinstance(beat, dict):
        raise ProtocolError("malformed", "beat must be an object")
    if "seq" in beat:
        raise ProtocolError("malformed", "seq belongs on the carrying event, not on the beat")
    event = {"type": STAGEBEAT_EVENT, "seq": seq, "beat": beat}
    if frozenset(event) != STAGEBEAT_EVENT_KEYS:
        raise ProtocolError("malformed", "carrier keys drifted")
    return event


def parse_stagebeat_event(raw: Any) -> dict[str, Any]:
    msg = _closed(parse_message(raw), STAGEBEAT_EVENT_KEYS)
    if msg["type"] != STAGEBEAT_EVENT:
        raise ProtocolError("malformed", "wrong carrier type")
    if not isinstance(msg["seq"], int) or isinstance(msg["seq"], bool) or msg["seq"] < 0:
        raise ProtocolError("malformed", "carrier seq invalid")
    if not isinstance(msg["beat"], dict) or "seq" in msg["beat"]:
        raise ProtocolError("malformed", "beat must not carry seq")
    return msg


class TokenStore:
    """Native coordinator token. Page never sees it. Refresh on rotation."""

    def __init__(self, ready_file: str, reader: Callable[[str], dict[str, Any]] | None = None):
        self.ready_file = ready_file
        self._reader = reader or _read_ready
        self.token: str | None = None
        self.uds: str | None = None
        self.base_url: str | None = None

    def load(self) -> str:
        info = self._reader(self.ready_file)
        token = info.get("token")
        if not isinstance(token, str) or not token:
            self.token = None
            raise ProtocolError("missing_token", "ready file has no token")
        self.token = token
        uds = info.get("uds")
        self.uds = uds if isinstance(uds, str) and uds else None
        base = info.get("baseUrl")
        self.base_url = base if isinstance(base, str) else None
        return token

    def refresh(self) -> str:
        return self.load()

    def current(self) -> str:
        if not self.token:
            return self.load()
        return self.token


def _read_ready(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ProtocolError("missing_token", "ready file is not an object")
    return data


def call_with_token_refresh(
    store: TokenStore,
    call: Callable[[str], tuple[int, Any]],
) -> Any:
    """Call coordinator. On missing/stale token (401), refresh ready file and retry once."""
    try:
        token = store.current()
    except (OSError, ProtocolError, json.JSONDecodeError, KeyError):
        token = store.refresh()
    status, body = call(token)
    if status == 401:
        token = store.refresh()
        status, body = call(token)
    if status == 401:
        raise ProtocolError("stale_token", "coordinator rejected token after refresh")
    if status >= 400:
        raise ProtocolError("coordinator_error", f"HTTP {status}")
    return body


def resync(
    fetch: Callable[[str], Any],
) -> dict[str, Any]:
    """Broker snapshot, then authorized task state. Order is part of the contract."""
    out: dict[str, Any] = {"steps": list(RESYNC_STEPS)}
    for step in RESYNC_STEPS:
        out[step] = fetch(RESYNC_PATHS[step])
    return out


def query_last_seq(path: str) -> int | None:
    _bare, query = canonicalize_path(path)
    vals = parse_qs(query).get("last_seq")
    if not vals:
        return None
    try:
        n = int(vals[0])
    except ValueError:
        return None
    return n if n >= 0 else None
