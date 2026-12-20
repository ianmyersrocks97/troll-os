"""Extensible declarative Pantheon 6-role registry (D-PANTHEON-ROSTER).

Enforces Charter §3A (local SQLite state) and M3 (HIVE cannot alter membrane/permissions).
Zero hardcoded character if/else branches; selectable Butler/Genie/Pantheon presenters
with zero affinity-gating.
"""
from __future__ import annotations

import re
from typing import Any

from .profession_pack import PROFESSION_ROLES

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
        "pack": "forge",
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
        "pack": "forge",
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
        "pack": "forge",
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
        "pack": "forge",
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
        "pack": "forge",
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
        "pack": "forge",
    },
)

def _guild(rid: str, name: str, title: str, scopes: list[str], *, advisory: bool = False) -> dict[str, Any]:
    return {
        "id": rid,
        "display_name": name,
        "title": title,
        "skill_tree_id": f"tree.{rid}",
        "theme_skin": "guild",
        "default_pose": "resting",
        "allowed_scopes": scopes,
        "builtin": True,
        "pack": "guild",
        "advisory": advisory,
    }


# HV4-08: second role pack on the same registry. Loaded on request (RoleRegistry.load_pack), never
# changes the six launch roles. guard/ledger are read-only advisory presenters (Charter M3).
GUILD_ROLES: tuple[dict[str, Any], ...] = (
    _guild("guard", "The Sentinel", "Firewall & Stop", ["firewall.inspect", "provenance.read", "audit.egress_read"], advisory=True),
    _guild("ledger", "The Steward", "Budgets & Ledger", ["budget.read", "ledger.read", "laya.inspect"], advisory=True),
    _guild("quest", "The Wayfinder", "Quests & Next Step", ["task.plan", "quest.propose"]),
    _guild("mentor", "The Guildmaster", "Show Me & Teach Me", ["scaffold.teach", "forge.tile"]),
    _guild("body", "The Apothecary", "Pacing, Fitness & Food", ["pacing.read", "fitness.read", "nutrition.read"]),
    _guild("archive", "The Chronicler", "Memory & Export", ["memory.read", "export.prepare"]),
)
PACKS: dict[str, tuple[dict[str, Any], ...]] = {
    "forge": LAUNCH_ROLES, "guild": GUILD_ROLES, "professions": PROFESSION_ROLES,
}

_BUILTIN_MAP: dict[str, dict[str, Any]] = {r["id"]: dict(r) for r in LAUNCH_ROLES}
_ADVISORY_IDS = frozenset(r["id"] for pack in PACKS.values() for r in pack if r.get("advisory"))
FORBIDDEN_IDS: frozenset[str] = frozenset({"__proto__", "constructor", "prototype", "all", "system"})
FORBIDDEN_SCOPES: frozenset[str] = frozenset(
    {"alter_membrane", "bypass_egress", "disable_stop", "membrane.alter", "egress.bypass", "stop.disable"}
)
FORBIDDEN_SCOPE_PREFIXES: tuple[str, ...] = ("membrane.", "egress.")
_ADVISORY_SUFFIXES: tuple[str, ...] = (".read", ".inspect", "_read", "_inspect")


def validate_role_definition(raw: Any, *, _pack: str | None = None) -> dict[str, Any]:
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
    advisory = rid in _ADVISORY_IDS
    for s in scopes:
        if s in FORBIDDEN_SCOPES or s.startswith(FORBIDDEN_SCOPE_PREFIXES):
            raise PermissionError(f"M3: role scope {s!r} cannot grant membrane or egress privilege")
        if advisory and not s.endswith(_ADVISORY_SUFFIXES):
            raise PermissionError(f"M3: advisory role {rid!r} may only hold read/inspect scopes, not {s!r}")
    return {
        "id": rid,
        "display_name": display.strip(),
        "title": title.strip(),
        "skill_tree_id": tree,
        "theme_skin": skin,
        "default_pose": pose,
        "allowed_scopes": list(dict.fromkeys(scopes)),
        "builtin": _pack is not None or rid in _BUILTIN_MAP,
        "pack": _pack or ("forge" if rid in _BUILTIN_MAP else "custom"),
    }


class RoleRegistry:
    """Extensible Pantheon RoleRegistry backed by canonical HIVE Store KV."""

    def __init__(self, store: Any, packs: tuple[str, ...] = ("forge",)):
        self.store = store
        self._ensure_builtins()
        for pack in packs:
            if pack != "forge":
                self.load_pack(pack)

    def load_pack(self, pack: str) -> list[dict[str, Any]]:
        """Load a declarative role pack (e.g. 'guild') into the store; idempotent, never overwrites."""
        if not isinstance(pack, str) or pack not in PACKS:
            raise ValueError(f"unknown role pack {pack!r}; expected one of {tuple(PACKS)}")
        index = list(self.store.get("pantheon/roles/index") or [])
        if pack == "professions":
            for item in PACKS[pack]:
                existing = self.store.get(f"pantheon/roles/{item['id']}")
                if existing is not None and existing.get("pack") != pack:
                    raise ValueError("A custom role already uses a profession id. Rename it before loading this pack.")
        for raw in PACKS[pack]:
            role = validate_role_definition(raw, _pack=pack)
            existing = self.store.get(f"pantheon/roles/{role['id']}")
            if role["id"] in index and existing is not None and existing.get("builtin"):
                continue
            self.store.set(f"pantheon/roles/{role['id']}", role)
            if role["id"] not in index:
                index.append(role["id"])
        self.store.set("pantheon/roles/index", index)
        return self.list_roles(pack)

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

    def list_roles(self, pack: str | None = None) -> list[dict[str, Any]]:
        index = list(self.store.get("pantheon/roles/index") or [])
        out: list[dict[str, Any]] = []
        for rid in index:
            item = self.store.get(f"pantheon/roles/{rid}")
            if item and (pack is None or item.get("pack", "forge" if item.get("builtin") else "custom") == pack):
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
        raw_id = raw.get("id") if isinstance(raw, dict) else None
        existing = self.store.get(f"pantheon/roles/{raw_id}") if isinstance(raw_id, str) else None
        if not existing and any(raw_id == item["id"] for item in PROFESSION_ROLES):
            raise PermissionError("Profession role ids are reserved. Load the professions pack first.")
        existing_pack = existing.get("pack") if (existing and existing.get("builtin")) else None
        role = validate_role_definition(raw, _pack=existing_pack)
        rid = role["id"]
        builtin = _BUILTIN_MAP.get(rid) or (existing if existing and existing.get("builtin") else None)
        if builtin is not None:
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
