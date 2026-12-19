"""V4 A2UI 1.0 "show me" surfaces + Community Covers / Packs, extending workspace/genie_surface.py conventions.

Charter §12 annotations:
- Non-executable: the client owns every component and event; a payload may only name catalog components
  and their exact zero-argument events. No scripts, markup, handlers, URLs or network fetches.
- Strict JSON: size cap, duplicate keys refused, NaN/Infinity refused, unknown fields refused.
- Rule 2 Exemption (X51): covers/packs are installed only when the user asks (`user_initiated=True`);
  any FOMO timer, streak, numeric badge or unprompted push field or value is refused anywhere in the payload.
- CAPABILITY_LEDGER Rank 40: a cover's `private` setup is stored apart and never appears in an export.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, ValidationError, model_validator

from .tools_registry import PolicyGate, StopLatch, check_policy

HANDSFREE_LEVEL = "H0"  # visual surfaces only
DATA_CLASS_MAX = "P0"   # exportable covers are public; private setups stay P1 on this machine

LIMIT = 16 * 1024
MAX_DEPTH = 12
MAX_PACK_ID_LEN = 40
# catalogId -> component -> its single zero-argument event (research-v1 matches genie_surface.CATALOG).
CATALOGS: dict[str, dict[str, str]] = {
    "hexGenieOS:research-v1": {"Research": "", "Progress": "refresh", "Sources": "citations", "Actions": "inspect", "Preview": "open"},
    "hexGenieOS:showme-v1": {"ShowMe": "", "Explain": "explain", "Steps": "next", "Highlight": "point", "Compare": "swap"},
    "hexGenieOS:media-v1": {"Media": "", "Timeline": "scrub", "Thumbnail": "open", "Waveform": "play", "Info": "inspect"},
    "hexGenieOS:covers-v1": {"Cover": "", "Backdrop": "", "Title": "", "Accent": "", "Gallery": "browse"},
}
# Normalised (NFKC, zero-width stripped, lowercase, no _ or -) key fragments refused anywhere in a payload.
ENGAGEMENT_KEYS = (
    "expire", "expiry", "limitedtime", "countdown", "timer", "deadline", "lastchance", "streak",
    "badge", "unread", "notificationcount", "notify", "push", "reminder",
)
EXECUTABLE_KEYS = (
    "script", "onclick", "onload", "handler", "href", "src", "url", "uri", "fetch", "exec", "eval",
    "code", "html", "import", "endpoint", "webhook",
)
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad\u034f\u180e]")
EXECUTABLE_TEXT = re.compile(
    r"(?i)(<\s*/?\s*[a-z!]|(?<![a-z0-9])(javascript|vbscript|data|blob|file):|[a-z][a-z0-9+.-]*://|//\s*[a-z0-9]|"
    r"\bon[a-z]+\s*=|\beval\s*\(|\bfunction\s*\(|=>|\$\{|\{\{|\bimport\s*\(|\brequire\s*\(|\bfetch\s*\()"
)
ENGAGEMENT_TEXT = re.compile(
    r"(?i)(?:"
    r"\blast[\s-]*chances?\b|"
    r"\blimited[\s-]*times?\b|"
    r"\bact[\s-]*now\b|"
    r"\bdon'?t\s+miss\s+out\b|"
    r"\bexpir(?:e|es|ing|y)\s+(?:in|soon|today|tonight)\b|"
    r"\bcountdowns?\b|"
    r"\b\d+[\s-]*days?[\s-]*streaks?\b|"
    r"\b(?:daily|weekly|keep\s+your|maintain\s+your)\s+streaks?\b|"
    r"\bstreaks?\b|"
    r"\bunread[\s-]*(?:counts?|badges?|messages?|notifications?)\b|"
    r"\bnotification[\s-]*(?:badges?|counts?)\b|"
    r"\bpush[\s-]*(?:notifications?|alerts?|reminders?)\b|"
    r"\b(?:red|numeric|unread)[\s-]*badges?\b"
    r")"
)


class CoverError(ValueError):
    """Refused payload. The message is plain language."""


def _normalize_text(s: str) -> str:
    return _ZERO_WIDTH_RE.sub("", unicodedata.normalize("NFKC", s))


def _unique(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise CoverError("a property appears twice")
    return out


def _no_constants(name):
    raise CoverError(f"{name} is not allowed")


def parse_strict(raw: bytes) -> Any:
    if type(raw) is not bytes:
        raise CoverError("payload must be bytes")
    if len(raw) > LIMIT:
        raise CoverError(f"payload is larger than {LIMIT // 1024} KiB")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_no_constants)
    except CoverError:
        raise
    except (ValueError, RecursionError):
        raise CoverError("payload is not valid JSON") from None


def scan(value: Any, path: str = "$", depth: int = 0) -> None:
    """Refuse engagement mechanics and anything executable, at any depth, keys and values."""
    if depth > MAX_DEPTH:
        raise CoverError("payload is nested too deeply")
    if isinstance(value, dict):
        for k, v in value.items():
            norm_key = re.sub(r"[_\-\s]", "", _normalize_text(str(k)).lower())
            if any(f in norm_key for f in ENGAGEMENT_KEYS):
                raise CoverError(f"'{k}' at {path} looks like a timer, streak, badge or push trigger; covers can't have those")
            if any(f in norm_key for f in EXECUTABLE_KEYS):
                raise CoverError(f"'{k}' at {path} looks executable or external; covers can't have that")
            scan(v, f"{path}.{k}", depth + 1)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            scan(v, f"{path}[{i}]", depth + 1)
    elif isinstance(value, str):
        cleaned = _normalize_text(value)
        if EXECUTABLE_TEXT.search(cleaned):
            raise CoverError(f"the text at {path} contains code, markup or a link; covers can't have those")
        if ENGAGEMENT_TEXT.search(cleaned):
            raise CoverError(f"the text at {path} looks like a timer, streak, badge or push trigger; covers can't have those")


# ---- schema ---------------------------------------------------------------------------------------
class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Event(_Strict):
    name: StrictStr


class Action(_Strict):
    event: Event


class Component(_Strict):
    id: StrictStr = Field(pattern=r"^[a-z][a-z0-9-]{0,31}$")
    component: StrictStr
    label: StrictStr | None = Field(default=None, max_length=40)
    children: list[StrictStr] | None = Field(default=None, max_length=16)
    action: Action | None = None


class Theme(_Strict):
    palette: dict[StrictStr, StrictStr] = Field(max_length=8)
    font: Literal["system", "serif", "mono", "rounded"] = "system"
    motion: Literal["none", "subtle"] = "subtle"

    @model_validator(mode="after")
    def _colors(self) -> "Theme":
        for k, v in self.palette.items():
            if not re.fullmatch(r"[a-z][a-z0-9]{0,15}", k) or not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
                raise ValueError("palette entries look like  accent: '#ff00aa'")
        return self


def _check_components(catalog_id: str, comps: list[Component], allowed: set[str] | None) -> None:
    if catalog_id not in CATALOGS or (allowed is not None and catalog_id not in allowed):
        raise ValueError(f"catalog '{catalog_id}' is not allowed here")
    cat = CATALOGS[catalog_id]
    ids = [c.id for c in comps]
    if len(set(ids)) != len(ids):
        raise ValueError("component ids repeat")
    for c in comps:
        if c.component not in cat:
            raise ValueError(f"'{c.component}' is not in catalog {catalog_id}")
        want = cat[c.component]
        if c.action is not None and c.action.event.name != want:
            raise ValueError(f"'{c.component}' only sends the '{want or 'no'}' event")
    # Tree check: exactly one root, every other node reachable once, no cycles, no dangling ids.
    index = {c.id: c for c in comps}
    if "root" not in index:
        raise ValueError("a 'root' component is required")
    seen: set[str] = set()
    stack = ["root"]
    while stack:
        node = stack.pop()
        if node in seen:
            raise ValueError("components form a loop or share a child")
        seen.add(node)
        for child in index[node].children or []:
            if child not in index or child == "root":
                raise ValueError(f"unknown child '{child}'")
            stack.append(child)
    if seen != set(index):
        raise ValueError("some components are not attached to root")


class CoverBody(_Strict):
    version: Literal["1.0"]
    kind: Literal["cover"]
    id: StrictStr = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,39}$")
    title: StrictStr = Field(min_length=1, max_length=60)
    author: StrictStr | None = Field(default=None, max_length=40)
    catalogId: StrictStr
    theme: Theme
    components: list[Component] = Field(min_length=1, max_length=16)


class Cover(CoverBody):
    # Private setup: local-only scalars (e.g. which folder a gallery shows). Never exported.
    private: dict[StrictStr, StrictStr | StrictInt | StrictBool] | None = Field(default=None, max_length=32)


class Pack(_Strict):
    version: Literal["1.0"]
    kind: Literal["pack"]
    id: StrictStr = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,39}$")
    title: StrictStr = Field(min_length=1, max_length=60)
    author: StrictStr | None = Field(default=None, max_length=40)
    covers: list[CoverBody] = Field(min_length=1, max_length=12)   # CoverBody: a pack cannot carry `private`


def _plain(exc: ValidationError) -> str:
    e = exc.errors()[0]
    loc = ".".join(str(p) for p in e["loc"]) or "payload"
    return f"{loc}: {e['msg']}"


def validate_cover(raw: bytes, allowed_catalogs: set[str] | None = None) -> Cover | Pack:
    data = parse_strict(raw)
    scan(data)
    kind = data.get("kind") if isinstance(data, dict) else None
    try:
        obj = (Pack if kind == "pack" else Cover).model_validate(data)
        for c in (obj.covers if isinstance(obj, Pack) else [obj]):
            _check_components(c.catalogId, c.components, allowed_catalogs)
    except ValidationError as e:
        raise CoverError(_plain(e)) from None
    except ValueError as e:
        raise CoverError(str(e)) from None
    if isinstance(obj, Pack) and len({c.id for c in obj.covers}) != len(obj.covers):
        raise CoverError("cover ids inside the pack repeat")
    return obj


def validate_surface(raw: bytes, allowed_catalogs: set[str] | None = None) -> tuple[str, str]:
    """A2UI 1.0 'show me' stream: [createSurface, updateComponents]. Returns (surfaceId, catalogId)."""
    data = parse_strict(raw)
    scan(data)
    try:
        if not (isinstance(data, list) and len(data) == 2 and all(isinstance(m, dict) for m in data)):
            raise ValueError("a surface is exactly [createSurface, updateComponents]")
        create, update = data
        if set(create) != {"version", "createSurface"} or set(update) != {"version", "updateComponents"} \
                or create["version"] != "1.0" or update["version"] != "1.0":
            raise ValueError("unknown A2UI message or version")
        cs, uc = create["createSurface"], update["updateComponents"]
        if not (isinstance(cs, dict) and set(cs) == {"surfaceId", "catalogId"} and isinstance(uc, dict)
                and set(uc) == {"surfaceId", "components"} and uc["surfaceId"] == cs["surfaceId"]
                and isinstance(cs["surfaceId"], str) and re.fullmatch(r"[a-z][a-z0-9-]{0,31}", cs["surfaceId"])
                and isinstance(uc["components"], list) and 1 <= len(uc["components"]) <= 16):
            raise ValueError("surface fields are wrong")
        comps = [Component.model_validate(c) for c in uc["components"]]
        _check_components(cs["catalogId"], comps, allowed_catalogs)
    except ValidationError as e:
        raise CoverError(_plain(e)) from None
    except (ValueError, TypeError) as e:
        raise CoverError(str(e)) from None
    return cs["surfaceId"], cs["catalogId"]


def canonical(obj: BaseModel) -> bytes:
    return json.dumps(obj.model_dump(exclude_none=True), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _pack_id_for(ids: list[str]) -> str:
    """Build a valid Pack.id (3..40 chars) that never overflows the 40-char limit."""
    if len(ids) != 1:
        return "exported-pack"
    suffix = "-pack"
    prefix = ids[0][: MAX_PACK_ID_LEN - len(suffix)].rstrip("-")
    if not prefix:
        return "exported-pack"
    return prefix + suffix


# ---- registry -------------------------------------------------------------------------------------
class CoverRegistry:
    """Installed covers. Public bodies and private setups live in separate maps; exports read only public."""

    def __init__(
        self,
        allowed_catalogs: set[str] | None = None,
        *,
        policy_gate: PolicyGate | None = None,
        is_stopped: StopLatch | None = None,
    ):
        self.allowed = allowed_catalogs
        self.policy_gate = policy_gate
        self.is_stopped = is_stopped
        self._public: dict[str, CoverBody] = {}
        self._private: dict[str, dict] = {}

    def install(self, raw: bytes, *, user_initiated: bool) -> list[str]:
        stopped_ok, stopped_why = check_policy(
            "cover.install",
            {"risk_tier": 1, "data_class_max": "P0", "reversible": True, "targets": [], "user_initiated": user_initiated},
            policy_gate=None,
            is_stopped=self.is_stopped,
        )
        if not stopped_ok:
            raise CoverError(stopped_why)
        if user_initiated is not True:
            raise CoverError("covers and packs are only installed when you choose to install them")
        obj = validate_cover(raw, self.allowed)
        covers = obj.covers if isinstance(obj, Pack) else [obj]
        allowed, policy_why = check_policy(
            "cover.install",
            {
                "risk_tier": 1,
                "data_class_max": "P0",
                "reversible": True,
                "targets": [c.id for c in covers],
                "user_initiated": True,
            },
            policy_gate=self.policy_gate,
            is_stopped=self.is_stopped,
        )
        if not allowed:
            raise CoverError(policy_why)
        for c in covers:
            self._public[c.id] = CoverBody.model_validate(c.model_dump(exclude={"private"}))
            if isinstance(c, Cover) and c.private:
                self._private[c.id] = dict(c.private)
        return [c.id for c in covers]

    def private_setup(self, cover_id: str) -> dict:
        return dict(self._private.get(cover_id, {}))

    def set_private(self, cover_id: str, values: dict) -> None:
        if cover_id not in self._public:
            raise CoverError(f"no installed cover '{cover_id}'")
        scan(values)
        Cover.model_validate({**self._public[cover_id].model_dump(exclude_none=True), "private": values})
        self._private[cover_id] = dict(values)

    def export(self, pack_id: str, cover_ids: list[str], *, title: str, author: str | None = None) -> bytes:
        missing = [c for c in cover_ids if c not in self._public]
        if missing:
            raise CoverError(f"not installed: {', '.join(missing)}")
        pack = Pack(version="1.0", kind="pack", id=pack_id, title=title, author=author,
                    covers=[self._public[c] for c in cover_ids])
        raw = canonical(pack)
        validate_cover(raw, self.allowed)  # an export must itself pass import rules
        return raw


# ---- tool entrypoints (tools.yaml cover_validate / cover_export) ----------------------------------
def _inside(root: Path, path: str) -> Path:
    p = (Path(root) / path).resolve()
    if not p.is_relative_to(Path(root).resolve()):
        raise CoverError("that path is outside the working folder")
    return p


def validate_tool(*, root: Path, path: str) -> dict:
    try:
        obj = validate_cover(_inside(root, path).read_bytes())
        return {"ok": True, "kind": obj.kind, "id": obj.id}
    except (CoverError, OSError) as e:
        return {"ok": False, "why": str(e) if isinstance(e, CoverError) else "the file could not be read"}


def export_tool(*, root: Path, path: str, out: str, user_initiated: bool = False) -> dict:
    reg = CoverRegistry()
    try:
        ids = reg.install(_inside(root, path).read_bytes(), user_initiated=user_initiated)
        raw = reg.export(_pack_id_for(ids), ids, title="Shared covers")
        target = _inside(root, out)
        target.write_bytes(raw)
        return {"ok": True, "out": out, "covers": ids}
    except (CoverError, OSError) as e:
        return {"ok": False, "why": str(e) if isinstance(e, CoverError) else "the file could not be written"}
