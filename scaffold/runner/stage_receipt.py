"""Trusted host binding for a single local NOT_RUN receipt. No CLI or model entry.

Only the host constructs ReceiptHost and Grant and calls bind, in a private,
single-driver workspace. Expose only the returned submit function to data.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from threading import Event

from scaffold.durable import executor_bridge, receipt_effect

_HIVE = Path(__file__).resolve().parents[2]
if str(_HIVE) not in sys.path:
    sys.path.insert(0, str(_HIVE))
from scaffold.hive_root import HIVE_ROOT  # noqa: E402


@dataclass(frozen=True, slots=True, repr=False)
class Grant:
    """Host approval for one effect, including identical replays until revoked."""
    work_id: str
    operation: str
    destination: Path
    input_digest: str
    expires_ns: int
    vault_ref: str | None = None
    _revoked: Event = field(init=False, default_factory=Event, compare=False)

    def revoke(self):
        self._revoked.set()

    def active(self):
        return (type(self.expires_ns) is int and time.time_ns() < self.expires_ns < 2**63
                and not self._revoked.is_set())


def _gateway_module():
    owner = HIVE_ROOT
    bridge = executor_bridge.load(src=owner / "scripts/project_run.py")
    loaded = bridge.info["owner_modules_loaded_with_sha256"]
    for name, digest in (
        ("decision_gateway", "118ee2a09187f488f2949b887d8d13f3e86e862adb9999577eb537bf93de4339"),
        ("context_policy", "fe8e7bb038652ada682272e5bbb554fd52658742740d3eb7ea234cf6b801a613"),
    ):
        rel = f"src/hive/{name}.py"
        module = sys.modules[f"hive.{name}"]
        if loaded.get(rel) != digest or Path(module.__file__).resolve() != (owner / rel).resolve():
            raise ValueError("unverified gateway")
    gateway = sys.modules["hive.decision_gateway"]
    if gateway.ContextPolicy is not sys.modules["hive.context_policy"].ContextPolicy:
        raise ValueError("unverified policy")
    return gateway


def _plain(info):
    return not (stat.S_ISLNK(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _directory(path):
    """Walk outwards from the local drive root. Never resolve through a link."""
    if type(path) is not type(Path()) or not re.fullmatch(r"[A-Za-z]:\\", path.anchor):
        raise ValueError
    for part in path.parts[1:]:
        if (not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,79}", part)
                or part.endswith(".") or PureWindowsPath(part).is_reserved()
                or part.casefold() in {"brain", "brains", "memory", "memories", "holdout",
                                       "holdouts", "private-evaluator", "private_evaluator",
                                       "private-eval", "private_eval", "agent-memory",
                                       "agent_memories", "verifier-only", "mom-postiz"}):
            raise ValueError
    for component in (*reversed(path.parents), path):
        info = component.lstat()
        if not _plain(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError
    return info


def _receipt(request, grant):
    # Snapshot only plain data. Never invoke hooks on foreign keys, values or mappings.
    if type(request) is not dict or len(request) != 4:
        return None
    data = {}
    for key, value in request.items():
        if type(key) is not str or type(value) is not str or len(key) > 16 or len(value) > 74:
            return None
        data[key] = value
    if (data.keys() != {"operation", "work_id", "filename", "purpose"}
            or data["operation"] != grant.operation or data["work_id"] != grant.work_id
            or data["filename"] != "receipt.json" or data["purpose"] not in ("preview", "preflight")):
        return None
    raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")
    if hashlib.sha256(raw).hexdigest() != grant.input_digest:
        return None
    return dict(work_id=grant.work_id, input_digest=grant.input_digest, status="NOT_RUN",
                verdict={"purpose": data["purpose"]}, usage={}, routes_used=[{"kind": "stub"}])


class ReceiptHost:
    """One pinned host per isolated interpreter. Use a new empty stage per approval."""

    def __init__(self, workspace: Path):
        _directory(workspace)
        config = (workspace / "policy.yaml").lstat()
        if not _plain(config) or not stat.S_ISREG(config.st_mode) or config.st_nlink != 1:
            raise ValueError("invalid private policy")
        self._root = workspace
        self._module = m = _gateway_module()
        policy = m.ContextPolicy(policy_path=workspace / "policy.yaml", store_root=workspace)
        self._gateway = m.DecisionGateway(policy)

    def bind(self, *, directory: Path, grant: Grant):
        """Host-only. Neither the workspace nor authorization comes from a request."""
        try:
            if (type(grant) is not Grant or type(directory) is not type(self._root)
                    or str(directory.parent) != str(self._root)
                    or not re.fullmatch(r"stage-[0-9a-f]{16}", directory.name)
                    or type(grant.destination) is not type(directory)
                    or str(grant.destination) != str(directory / "receipt.json")
                    or type(grant.operation) is not str or grant.operation != "stage_receipt"
                    or type(grant.work_id) is not str or not re.fullmatch(r"HX-[A-Z0-9][A-Z0-9_-]{0,70}", grant.work_id)
                    or type(grant.input_digest) is not str or not re.fullmatch(r"[a-f0-9]{64}", grant.input_digest)
                    or grant.vault_ref is not None and (type(grant.vault_ref) is not str or
                                                       not re.fullmatch(r"vault:stage:[1-9][0-9]{0,3}", grant.vault_ref))
                    or not grant.active()):
                raise ValueError
            original = _directory(directory)
            if any(directory.iterdir()):
                raise ValueError
        except Exception:
            raise ValueError("invalid receipt binding") from None

        def submit(request):
            try:
                receipt = _receipt(request, grant)
                if receipt is None or not grant.active() or not self._allowed(grant):
                    return "denied"
                if not grant.active() or not os.path.samestat(original, _directory(directory)):
                    return "denied"
                path = grant.destination
                # write_once can recover prefixes. This grant never authorizes that mutation.
                try:
                    existing = path.lstat()
                except FileNotFoundError:
                    pass
                else:
                    if not _plain(existing) or not stat.S_ISREG(existing.st_mode) or existing.st_nlink != 1:
                        return "denied"
                    text = receipt_effect.canonical(receipt)
                    if existing.st_size > 1024 or path.read_bytes() not in (
                            text.encode(), text.replace("\n", "\r\n").encode()):
                        return "conflict"
                if not grant.active():
                    return "denied"
                return receipt_effect.write_once(path, receipt)
            except Exception:
                return "denied"

        return submit

    def _allowed(self, grant):
        m = self._module
        check = dict(kind="PERMISSION_CHECK", tool="stage_receipt", allowed_tools=[grant.operation],
                     path=str(grant.destination), allowed_roots=[str(grant.destination.parent)],
                     input_digest=grant.input_digest)
        digest = m.DecisionRequest.from_mapping(check).sha256()
        answer = self._gateway.decide(check)
        return (type(answer) is m.Decision and answer.kind is m.DecisionKind.PERMISSION_CHECK
                and type(answer.outcome) is str and answer.outcome == "ALLOW"
                and answer.inputs_sha256 == digest and type(answer.policy_version) is int
                and answer.policy_version == 1)
