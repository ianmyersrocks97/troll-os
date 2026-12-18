"""Extensible declarative Pantheon 6-role registry (D-PANTHEON-ROSTER).

Enforces Charter §3A (local SQLite state) and M3 (HIVE cannot alter membrane/permissions).
Zero hardcoded character if/else branches; selectable Butler/Genie/Pantheon presenters
with zero affinity-gating.
"""
from __future__ import annotations

import re
from typing import Any

HANDSFREE_LEVEL = "H0"  # Declarative registry; voice selection arrives in Focus 4

PRESENTERS: tuple[str, ...] = ("butler", "genie", "pantheon")

LAUNCH_ROLES: tuple[dict[str, Any], ...] = (
    {
        "id": "craft",
        "display_name": "Hephaestus",
        "title": "Builder & Forge",
        "skill_tree_id": "tree.craft",
        "theme_skin": "forge",
        "default_pose": "resting",
        "allowed_scopes": ["forge.tile", "adapter.build", "ui.theme"],
        "builtin": True,
    },
    {
        "id": "image",
        "display_name": "Poseidon",
        "title": "Photo & Color",
        "skill_tree_id": "tree.image",
        "theme_skin": "pond",
        "default_pose": "resting",
        "allowed_scopes": ["photo.edit", "photo.batch", "photo.export"],
        "builtin": True,
    },
    {
        "id": "model3d",
        "display_name": "Daedalus",
        "title": "3D & Simulation",
        "skill_tree_id": "tree.model3d",
        "theme_skin": "crystal",
        "default_pose": "resting",
        "allowed_scopes": ["mesh.inspect", "scene.render"],
        "builtin": True,
    },
    {
        "id": "plan",
        "display_name": "Athena",
        "title": "Planning & Verification",
        "skill_tree_id": "tree.plan",
        "theme_skin": "paper",
        "default_pose": "resting",
        "allowed_scopes": ["task.plan", "verify.run", "regression.check"],
        "builtin": True,
    },
    {
        "id": "device",
        "display_name": "Hermes",
        "title": "Devices & Continuity",
        "skill_tree_id": "tree.device",
        "theme_skin": "cloth",
        "default_pose": "resting",
        "allowed_scopes": ["device.sync", "handoff.prepare"],
        "builtin": True,
    },
    {
        "id": "sound",
        "display_name": "Apollo",
        "title": "Voice & Audio",
        "skill_tree_id": "tree.sound",
        "theme_skin": "fire",
        "default_pose": "resting",
        "allowed_scopes": ["audio.play", "audio.edit", "voice.route"],
        "builtin": True,
    },
)

_BUILTIN_MAP: dict[str, dict[str, Any]] = {r["id"]: dict(r) for r in LAUNCH_ROLES}
FORBIDDEN_IDS: frozenset[str] = frozenset({"__proto__", "constructor", "prototype", "all", "system"})
FORBIDDEN_SCOPES: frozenset[str] = frozenset(
    {"alter_membrane", "bypass_egress", "disable_stop", "membrane.alter", "egress.bypass", "stop.disable"}
)
FORBIDDEN_SCOPE_PREFIXES: tuple[str, ...] = ("membrane.", "egress.")


def validate_role_definition(raw: Any) -> dict[str, Any]:
    """Validate declarative RoleRegistry schema."""
    if not isinstance(raw, dict):
        raise ValueError("Role definition must be an object")
    rid = raw.get("id")
    if not isinstance(rid, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{1,31}", rid) or rid in FORBIDDEN_IDS:
        raise ValueError("Role id must be 2-32 safe lowercase letters, digits, underscores, or hyphens")
    display = raw.get("display_name")
    if not isinstance(display, str) or not (1 <= len(display.strip()) <= 40):
        raise ValueError("Role display_name must be 1-40 characters")
    title = raw.get("title") or display.strip()
    if not isinstance(title, str) or len(title.strip()) > 60:
        raise ValueError("Role title must be <= 60 characters")
    tree = raw.get("skill_tree_id")
    if not isinstance(tree, str) or not re.fullmatch(r"[a-z][a-z0-9._-]{1,47}", tree):
        raise ValueError("Role skill_tree_id must be a safe dotted identifier")
    skin = raw.get("theme_skin") or "violet"
    if not isinstance(skin, str) or not re.fullmatch(r"[a-z0-9_-]{1,32}", skin):
        raise ValueError("Role theme_skin is invalid")
    pose = raw.get("default_pose") or "resting"
    if not isinstance(pose, str) or not re.fullmatch(r"[a-z0-9_-]{1,32}", pose):
        raise ValueError("Role default_pose is invalid")
    scopes = raw.get("allowed_scopes")
    if not isinstance(scopes, list) or not all(isinstance(s, str) and re.fullmatch(r"[a-z][a-z0-9._-]{1,47}", s) for s in scopes):
        raise ValueError("Role allowed_scopes must be a list of scope strings")
    for s in scopes:
        if s in FORBIDDEN_SCOPES or s.startswith(FORBIDDEN_SCOPE_PREFIXES):
            raise PermissionError(f"M3: role scope {s!r} cannot grant membrane or egress privilege")
    return {
        "id": rid,
        "display_name": display.strip(),
        "title": title.strip(),
        "skill_tree_id": tree,
        "theme_skin": skin,
        "default_pose": pose,
        "allowed_scopes": list(dict.fromkeys(scopes)),
        "builtin": rid in _BUILTIN_MAP,
    }


class RoleRegistry:
    """Extensible Pantheon RoleRegistry backed by canonical HIVE Store KV."""

    def __init__(self, store: Any):
        self.store = store
        self._ensure_builtins()

    def _ensure_builtins(self) -> None:
        index = list(self.store.get("pantheon/roles/index") or [])
        changed = False
        for role in LAUNCH_ROLES:
            rid = role["id"]
            if self.store.get(f"pantheon/roles/{rid}") is None:
                self.store.set(f"pantheon/roles/{rid}", dict(role))
            if rid not in index:
                index.append(rid)
                changed = True
        if changed or not index:
            self.store.set("pantheon/roles/index", index)
        if self.store.get("pantheon/presenter") not in PRESENTERS:
            self.store.set("pantheon/presenter", "butler")

    def list_roles(self) -> list[dict[str, Any]]:
        index = list(self.store.get("pantheon/roles/index") or [])
        out: list[dict[str, Any]] = []
        for rid in index:
            item = self.store.get(f"pantheon/roles/{rid}")
            if item:
                out.append(item)
        return out

    def get_role(self, role_id: str) -> dict[str, Any]:
        item = self.store.get(f"pantheon/roles/{role_id}")
        if not item:
            raise KeyError(f"unknown role_id {role_id!r}")
        return item

    def register_role(self, raw: dict[str, Any], *, actor: str = "user") -> dict[str, Any]:
        if actor != "user":
            raise PermissionError("M3: HIVE and unprivileged callers cannot register or modify Pantheon role scopes")
        role = validate_role_definition(raw)
        rid = role["id"]
        if rid in _BUILTIN_MAP:
            builtin = _BUILTIN_MAP[rid]
            if set(role["allowed_scopes"]) != set(builtin["allowed_scopes"]):
                raise PermissionError(f"cannot alter allowed_scopes of built-in role {rid!r}")
        self.store.set(f"pantheon/roles/{rid}", role)
        index = list(self.store.get("pantheon/roles/index") or [])
        if rid not in index:
            index.append(rid)
            self.store.set("pantheon/roles/index", index)
        return role

    def get_presenter(self) -> str:
        val = self.store.get("pantheon/presenter")
        return val if val in PRESENTERS else "butler"

    def set_presenter(self, presenter: str) -> str:
        # Selectable Butler / Genie / Pantheon without affinity-gating or changing permissions.
        if presenter not in PRESENTERS:
            raise ValueError(f"unknown presenter {presenter!r}; expected one of {PRESENTERS}")
        self.store.set("pantheon/presenter", presenter)
        return presenter
