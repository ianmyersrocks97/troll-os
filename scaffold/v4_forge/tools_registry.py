"""V4 declarative tool registry: `scaffold/config/tools.yaml`, validated with pydantic v2.

Charter §12 annotations:
- B11 (hot reload): `reload()` validates the file on disk (plus optional detached Ed25519 `.sig`
  when a `public_key` is configured, and optional `apps_forge` cross-validation); an invalid edit
  is refused with a plain-language error and the prior valid registry (tools + SHA-256 revision)
  stays exactly as it was.
- Duplicate YAML keys and unhashable/deeply nested YAML structures are errors, never silent overwrites.
- `hive run <id>` is `main(["run", id, ...])`; nothing is passed to a shell.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable, Literal

import yaml
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

HANDSFREE_LEVEL = "H0"  # config + CLI only; no voice path
DATA_CLASS_MAX = "P1"   # descriptors may name local paths; nothing leaves the machine

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
DEFAULT_TOOLS = CONFIG_DIR / "tools.yaml"
MAX_CONFIG_BYTES = 256 * 1024
GCPU_TIMEOUT_CEILING_S = 2.0      # WDDM TDR is 2 s; a GCPU kernel must finish under it
VRAM_WATERMARK_MIB = 2048          # hard floor of free VRAM before any GPU/GCPU launch
ENTRYPOINT_PREFIX = "scaffold."    # yaml may only name callables inside this tree
VALID_DATA_CLASSES: tuple[str, ...] = ("P0", "P1", "P2")
DATA_CLASS_RANK: dict[str, int] = {"P0": 0, "P1": 1, "P2": 2}
DataClass = Literal["P0", "P1", "P2"]
Runner = Literal["host", "docker", "gcpu"]

PolicyGate = Callable[[str, dict[str, Any]], Any]
StopLatch = Callable[[], bool]

_CONFIG_SIG_DOMAIN = b"hive-config-file-v1\x00"


class ConfigError(ValueError):
    """A config file was refused. The message is plain language and safe to show the user."""


# ---- shared policy gate + stop latch seam (Cedar / EffectFirewall semantics) ---------------------
def check_policy(
    action: str,
    ctx: dict[str, Any],
    *,
    policy_gate: PolicyGate | None = None,
    is_stopped: StopLatch | None = None,
) -> tuple[bool, str]:
    """Fail-closed stop-latch + policy-gate check shared across V4 Forge modules.

    `policy_gate(action, ctx)` may return:
      - `bool` (`True` = allow, `False` = block)
      - `(bool, str)` tuple
      - verdict string (`"ALLOW"` vs `"BLOCK"` / `"ESCALATE"` / `"MODIFY"` / `"DENY"`)
      - a Harmonia `FirewallDecision`-like object exposing `.verdict` (and optional `.why_plain`)
    Anything other than an explicit allow fails closed.
    """
    if is_stopped is not None:
        try:
            stopped = bool(is_stopped())
        except Exception as e:  # noqa: BLE001 - fail closed on broken stop latch
            return False, f"stop latch check failed ({type(e).__name__}); action blocked"
        if stopped:
            return False, "stop is latched, so this action is blocked until stop is cleared"

    if policy_gate is None:
        return True, "allowed"

    try:
        decision = policy_gate(action, ctx)
    except PermissionError as e:
        return False, str(e) or "policy gate blocked this action"
    except Exception as e:  # noqa: BLE001 - fail closed on policy gate error
        return False, f"policy gate error ({type(e).__name__}); action blocked"

    if decision is True:
        return True, "allowed"
    if decision is False:
        return False, f"policy gate blocked '{action}'"
    if isinstance(decision, tuple) and len(decision) == 2 and isinstance(decision[0], bool):
        ok, why = decision
        return (True, str(why or "allowed")) if ok else (False, str(why or f"policy gate blocked '{action}'"))
    if isinstance(decision, str):
        if decision.upper() == "ALLOW":
            return True, "allowed"
        return False, f"policy gate verdict '{decision}' blocked '{action}'"
    verdict = getattr(decision, "verdict", None)
    if isinstance(verdict, str):
        if verdict.upper() == "ALLOW":
            return True, "allowed"
        why = getattr(decision, "why_plain", None) or f"policy gate verdict '{verdict}' blocked '{action}'"
        return False, str(why)
    return False, f"policy gate did not allow '{action}'"


# ---- detached config file signatures --------------------------------------------------------------
def config_file_payload(label: str, raw: bytes) -> bytes:
    return _CONFIG_SIG_DOMAIN + label.encode("utf-8") + b"\x00" + raw


def sign_config_file(key: Ed25519PrivateKey, label: str, raw: bytes) -> bytes:
    """Create a detached Ed25519 signature for a config file (written as hex to `<file>.sig`)."""
    return key.sign(config_file_payload(label, raw))


def verify_detached_sig(path: Path, raw: bytes, public_key: Ed25519PublicKey | None) -> None:
    """Verify `<path>.sig` when `public_key` is configured; no-op when `public_key is None`."""
    if public_key is None:
        return
    sig_path = path.with_name(path.name + ".sig")
    try:
        sig = bytes.fromhex(sig_path.read_text("ascii").strip())
    except (OSError, ValueError):
        raise ConfigError(f"{path.name} has no valid {sig_path.name}, so it was not applied") from None
    try:
        public_key.verify(sig, config_file_payload(path.name, raw))
    except InvalidSignature:
        raise ConfigError(f"{path.name} signature in {sig_path.name} is invalid, so it was not applied") from None


# ---- strict YAML ----------------------------------------------------------------------------------
class _StrictLoader(yaml.SafeLoader):
    pass


def _no_duplicates(loader: yaml.SafeLoader, node: yaml.MappingNode, deep: bool = False) -> dict:
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            present = key in seen
        except TypeError:
            raise ConfigError(f"mapping keys must be simple values (line {key_node.start_mark.line + 1})") from None
        if present:
            raise ConfigError(f"the setting '{key}' appears twice (line {key_node.start_mark.line + 1})")
        seen.add(key)
    return loader.construct_mapping(node, deep=deep)


_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_duplicates)


def load_yaml_strict(raw: bytes, label: str) -> Any:
    if len(raw) > MAX_CONFIG_BYTES:
        raise ConfigError(f"{label} is larger than {MAX_CONFIG_BYTES // 1024} KiB")
    try:
        return yaml.load(raw.decode("utf-8"), Loader=_StrictLoader)  # noqa: S506 - SafeLoader subclass
    except ConfigError as e:
        raise ConfigError(f"{label}: {e}") from None
    except (yaml.YAMLError, UnicodeDecodeError, TypeError, RecursionError) as e:
        where = getattr(e, "problem_mark", None)
        line = f" near line {where.line + 1}" if where else ""
        raise ConfigError(f"{label} is not valid YAML{line}") from None


def plain_errors(label: str, exc: ValidationError) -> str:
    parts = []
    for err in exc.errors()[:5]:
        loc = ".".join(str(p) for p in err["loc"]) or "(top level)"
        parts.append(f"{loc}: {err['msg']}")
    return f"{label} was not applied, the previous settings are still active. " + "; ".join(parts)


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


# ---- schema ---------------------------------------------------------------------------------------
class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    argv: list[str] | None = None
    entrypoint: str | None = None
    image: str | None = None

    @model_validator(mode="after")
    def _one_kind(self) -> "Command":
        if (self.argv is None) == (self.entrypoint is None):
            raise ValueError("give exactly one of argv or entrypoint")
        if self.argv is not None and (not self.argv or any(not a for a in self.argv)):
            raise ValueError("argv must be a non-empty list of non-empty strings")
        if self.entrypoint is not None and not re.fullmatch(r"scaffold(\.[a-z_][a-z0-9_]*)+:[a-z_][a-z0-9_]*", self.entrypoint):
            raise ValueError(f"entrypoint must look like '{ENTRYPOINT_PREFIX}module:function'")
        if self.image is not None and (not re.fullmatch(r"[a-z0-9][a-z0-9._/-]*(:[A-Za-z0-9._-]+|@sha256:[0-9a-f]{64})", self.image)
                                       or self.image.endswith((":latest", ":stable", ":main-latest", ":main-stable"))):
            raise ValueError("image must be a local tag or a digest, never a floating tag like latest")
        return self


class Tool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,47}$")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    description: str = Field(min_length=3, max_length=200)
    runner: Runner
    fallback: list[Runner] = []
    timeout_s: float = Field(gt=0, le=600)
    gcpu_timeout_s: float | None = Field(default=None, gt=0)
    requires_gpu: bool = False
    min_free_vram_mib: int = Field(default=0, ge=0)
    data_class_max: DataClass
    risk_tier: int = Field(ge=0, le=3)
    reversible: bool
    transport: Literal["stdio", "any"] = "any"
    command: Command

    @field_validator("gcpu_timeout_s")
    @classmethod
    def _tdr(cls, v: float | None) -> float | None:
        if v is not None and v >= GCPU_TIMEOUT_CEILING_S:
            raise ValueError(f"a GCPU kernel must finish in under {GCPU_TIMEOUT_CEILING_S} seconds")
        return v

    @model_validator(mode="after")
    def _chain(self) -> "Tool":
        chain = self.chain
        if len(set(chain)) != len(chain):
            raise ValueError("the fallback list repeats a runner")
        if "gcpu" in chain:
            if chain[0] != "gcpu":
                raise ValueError("gcpu can only be the first runner (speculative work never runs as a fallback)")
            if self.gcpu_timeout_s is None:
                raise ValueError(f"gcpu tools need gcpu_timeout_s under {GCPU_TIMEOUT_CEILING_S} seconds")
            if not self.requires_gpu:
                raise ValueError("gcpu tools must set requires_gpu: true")
            if self.command.argv is None:
                raise ValueError("gcpu tools must run as an argv process so the timeout can stop them")
        if "docker" in chain and (self.command.image is None or self.command.argv is None):
            raise ValueError("docker runs need command.image and command.argv")
        if self.transport == "any" and "gcpu" in chain:
            raise ValueError("gcpu tools are single-client: set transport: stdio")
        return self

    @property
    def chain(self) -> list[str]:
        return [self.runner, *self.fallback]

    @property
    def vram_floor_mib(self) -> int:
        return max(VRAM_WATERMARK_MIB, self.min_free_vram_mib)


class ToolsFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1]
    tools: list[Tool] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self) -> "ToolsFile":
        ids = [t.id for t in self.tools]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            raise ValueError(f"tool ids must be unique, repeated: {', '.join(dup)}")
        return self


def parse_tools(raw: bytes, label: str = "tools.yaml") -> ToolsFile:
    data = load_yaml_strict(raw, label)
    try:
        return ToolsFile.model_validate(data)
    except ValidationError as e:
        raise ConfigError(plain_errors(label, e)) from None


# ---- registry -------------------------------------------------------------------------------------
class ToolRegistry:
    """Holds the last valid tools.yaml. `reload()` swaps state only after the whole file validates."""

    def __init__(
        self,
        path: str | Path = DEFAULT_TOOLS,
        *,
        public_key: Ed25519PublicKey | None = None,
        policy_gate: PolicyGate | None = None,
        is_stopped: StopLatch | None = None,
        cross_check: Callable[[dict[str, Tool]], None] | None = None,
    ):
        if public_key is not None and not isinstance(public_key, Ed25519PublicKey):
            raise ConfigError("public_key must be an Ed25519PublicKey")
        self.path = Path(path)
        self.public_key = public_key
        self.policy_gate = policy_gate
        self.is_stopped = is_stopped
        self.cross_check = cross_check
        raw = self.path.read_bytes()
        self._file = parse_tools(raw, self.path.name)   # first load must be valid: no prior state to keep
        self.revision = sha256(raw)
        self.history: list[str] = [self.revision]
        self.last_error: str | None = None

    @property
    def tools(self) -> dict[str, Tool]:
        return {t.id: t for t in self._file.tools}

    def get(self, tool_id: str) -> Tool:
        try:
            return self.tools[tool_id]
        except KeyError:
            raise ConfigError(f"there is no tool called '{tool_id}' in {self.path.name}") from None

    def reload(
        self,
        *,
        apps_forge: Any = None,
        cross_check: Callable[[dict[str, Tool]], None] | None = None,
    ) -> tuple[bool, str]:
        """Return (applied, message). On refusal nothing changes, including `revision`."""
        ok, why = check_policy(
            "tools.reload",
            {"risk_tier": 1, "data_class_max": "P1", "reversible": True, "targets": [str(self.path)]},
            policy_gate=self.policy_gate,
            is_stopped=self.is_stopped,
        )
        if not ok:
            self.last_error = why
            return False, why
        try:
            raw = self.path.read_bytes()
            rev = sha256(raw)
            if rev == self.revision:
                return True, "no change"
            verify_detached_sig(self.path, raw, self.public_key)
            new = parse_tools(raw, self.path.name)
            new_tools = {t.id: t for t in new.tools}
            if apps_forge is not None:
                apps_forge.validate_against_tools(new_tools)
            if self.cross_check is not None:
                self.cross_check(new_tools)
            if cross_check is not None:
                cross_check(new_tools)
        except (ConfigError, OSError) as e:
            self.last_error = str(e) if isinstance(e, ConfigError) else f"{self.path.name} could not be read"
            return False, self.last_error
        prev_file, prev_rev = self._file, self.revision
        self._file, self.revision, self.last_error = new, rev, None
        if apps_forge is not None and apps_forge.active is not None:
            try:
                apps_forge.rebuild_active()
            except Exception as e:  # noqa: BLE001 - rollback atomically if active server rebuild fails
                self._file, self.revision = prev_file, prev_rev
                self.last_error = str(e) if isinstance(e, ConfigError) else f"active app rebuild failed ({type(e).__name__})"
                return False, self.last_error
        self.history.append(rev)
        return True, f"applied revision {rev[:12]}"

    def reload_validated(self, apps_forge: Any) -> tuple[bool, str]:
        """Reload tools.yaml only if every app slice in `apps_forge` remains valid against the new tools."""
        return self.reload(apps_forge=apps_forge)


# ---- CLI: hive run <id> ---------------------------------------------------------------------------
def _kv(item: str) -> tuple[str, str]:
    if "=" not in item:
        raise argparse.ArgumentTypeError("arguments look like name=value")
    k, v = item.split("=", 1)
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", k):
        raise argparse.ArgumentTypeError(f"bad argument name '{k}'")
    return k, v


def main(argv: list[str] | None = None, *, engine: Any = None, out=None) -> int:
    out = out or sys.stdout
    ap = argparse.ArgumentParser(prog="hive", description="Run a declared HIVE tool.")
    ap.add_argument("--tools", default=str(DEFAULT_TOOLS), help="path to tools.yaml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="run one tool by id")
    run.add_argument("tool_id")
    run.add_argument("--arg", action="append", type=_kv, default=[], metavar="NAME=VALUE")
    sub.add_parser("list", help="list tools")
    sub.add_parser("check", help="validate tools.yaml")
    ns = ap.parse_args(argv)
    try:
        reg = ToolRegistry(ns.tools)
    except (ConfigError, OSError) as e:
        print(json.dumps({"ok": False, "why": str(e)}), file=out)
        return 2
    if ns.cmd == "check":
        print(json.dumps({"ok": True, "revision": reg.revision, "tools": len(reg.tools)}), file=out)
        return 0
    if ns.cmd == "list":
        print(json.dumps({"ok": True, "revision": reg.revision,
                          "tools": [{"id": t.id, "runner": t.runner, "fallback": t.fallback} for t in reg.tools.values()]}), file=out)
        return 0
    from .execution_engine import ExecutionEngine
    eng = engine or ExecutionEngine(reg)
    try:
        res = eng.run(ns.tool_id, dict(ns.arg))
    except ConfigError as e:
        print(json.dumps({"ok": False, "why": str(e)}), file=out)
        return 2
    print(json.dumps(res.public(), default=str), file=out)
    return 0 if res.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
