"""Post-Intro Focus Manifest validator, compiler, and Charter A9 Tier 2 preview (Build Guide §3 & §7).

Tier 1 changes (Sandbox sector promotion, hibernation, and local skill pinning) are reversible with
1-click local Undo. Tier 2 changes (Flatpak/Podman/Distrobox/OCI package pulls) never auto-download
and require explicit tactile Plan Review confirmation (voice and gesture cannot approve Tier 2).
"""
from __future__ import annotations

import re
from typing import Any

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_PROFILE_RE = re.compile(r"^[a-z0-9_-]{2,40}$")
_PKG_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,95}$")
_SKILL_ID_RE = re.compile(r"^[a-z0-9_]{2,64}$")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\ufeff]")

VALID_SCOPES = frozenset({"broad", "specific"})
VALID_SOURCES = frozenset({"flatpak", "podman", "distrobox", "oci"})
KNOWN_SECTORS = frozenset({"living_hub", "finance_hub", "media_studio", "kitchen_board"})
KNOWN_ARCHETYPES = frozenset({
    "ledger_desk",
    "wall_board",
    "light_table",
    "media_console",
    "craft_workbench",
    "bookshelf_nook",
    "comms_pedestal",
    "kitchen_counter",
    "archive_vault",
    "omni_terminal",
})

ALLOWLISTED_PACKAGES: tuple[dict[str, Any], ...] = (
    {
        "id": "org.gnucash.GnuCash",
        "source": "flatpak",
        "assigned_sector": "finance_hub",
        "archetype_prop": "ledger_desk",
        "keywords": frozenset({"budget", "budgeting", "finance", "bill", "bills", "tax", "taxes", "money", "expense"}),
        "skills": ("scan_receipt_to_budget",),
    },
    {
        "id": "org.darktable.Darktable",
        "source": "flatpak",
        "assigned_sector": "media_studio",
        "archetype_prop": "light_table",
        "keywords": frozenset({"photo", "photos", "vacation", "picture", "camera", "raw", "lightroom"}),
        "skills": ("batch_sort_vacation_photos",),
    },
    {
        "id": "org.gimp.GIMP",
        "source": "flatpak",
        "assigned_sector": "media_studio",
        "archetype_prop": "light_table",
        "keywords": frozenset({"draw", "drawing", "design", "poster", "art", "paint", "edit"}),
        "skills": ("quick_resize_for_sharing",),
    },
    {
        "id": "org.videolan.VLC",
        "source": "flatpak",
        "assigned_sector": "media_studio",
        "archetype_prop": "media_console",
        "keywords": frozenset({"video", "movie", "media", "music", "podcast", "stream"}),
        "skills": ("open_local_media_playlist",),
    },
    {
        "id": "org.libreoffice.LibreOffice",
        "source": "flatpak",
        "assigned_sector": "living_hub",
        "archetype_prop": "bookshelf_nook",
        "keywords": frozenset({"homework", "doc", "docs", "document", "school", "writing", "notes", "study", "spreadsheet"}),
        "skills": ("summarize_homework_pdf",),
    },
    {
        "id": "org.keepassxc.KeePassXC",
        "source": "flatpak",
        "assigned_sector": "finance_hub",
        "archetype_prop": "archive_vault",
        "keywords": frozenset({"password", "passwords", "privacy", "backup", "vault", "security", "safe"}),
        "skills": ("check_backup_vault_status",),
    },
    {
        "id": "org.mozilla.Thunderbird",
        "source": "flatpak",
        "assigned_sector": "living_hub",
        "archetype_prop": "comms_pedestal",
        "keywords": frozenset({"email", "mail", "family", "chat", "comms", "call", "calendar"}),
        "skills": ("read_morning_family_schedule",),
    },
    {
        "id": "org.blender.Blender",
        "source": "flatpak",
        "assigned_sector": "media_studio",
        "archetype_prop": "craft_workbench",
        "keywords": frozenset({"3d", "blender", "model", "diy", "print", "printing", "craft", "maker"}),
        "skills": ("preview_3d_part_dimensions",),
    },
)

_ALLOWLIST_BY_ID: dict[str, dict[str, Any]] = {entry["id"]: entry for entry in ALLOWLISTED_PACKAGES}
_KITCHEN_KEYWORDS = frozenset({"recipe", "recipes", "kitchen", "cook", "cooking", "meal", "meals", "grocery", "timer"})


def _clean_plain(value: Any, max_len: int, field: str) -> str:
    if not isinstance(value, str) or _CONTROL_CHAR_RE.search(value):
        raise ValueError(f"Invalid {field}.")
    clean = " ".join(value.split())
    if not 1 <= len(clean) <= max_len:
        raise ValueError(f"{field} must be 1 to {max_len} characters.")
    return clean


def validate_focus_manifest(raw: Any) -> dict[str, Any]:
    """Strictly validate a focus_manifest.json document."""
    if not isinstance(raw, dict):
        raise ValueError("focus_manifest must be an object.")
    if raw.get("manifest_version") != "1.0":
        raise ValueError("Unsupported manifest_version (expected 1.0).")
    profile_id = raw.get("profile_id")
    if not isinstance(profile_id, str) or not _PROFILE_RE.fullmatch(profile_id):
        raise ValueError("Invalid profile_id.")
    scope = raw.get("focus_scope")
    if not isinstance(scope, str) or scope not in VALID_SCOPES:
        raise ValueError("focus_scope must be broad or specific.")
    user_intent = _clean_plain(raw.get("user_intent"), 280, "user_intent")

    raw_promoted = raw.get("sectors_promoted")
    if not isinstance(raw_promoted, list) or not raw_promoted:
        raise ValueError("sectors_promoted must contain at least one known sector.")
    promoted: list[str] = []
    for sector in raw_promoted:
        if not isinstance(sector, str) or sector not in KNOWN_SECTORS:
            raise ValueError(f"Unknown promoted sector: {sector!r}")
        if sector not in promoted:
            promoted.append(sector)

    raw_hibernated = raw.get("sectors_hibernated")
    if not isinstance(raw_hibernated, list):
        raise ValueError("sectors_hibernated must be an array.")
    hibernated: list[str] = []
    for sector in raw_hibernated:
        if not isinstance(sector, str) or sector not in KNOWN_SECTORS:
            raise ValueError(f"Unknown hibernated sector: {sector!r}")
        if sector in promoted:
            raise ValueError(f"Sector cannot be both promoted and hibernated: {sector}")
        if sector not in hibernated:
            hibernated.append(sector)

    raw_packages = raw.get("packages_to_pull")
    if not isinstance(raw_packages, list) or len(raw_packages) > 16:
        raise ValueError("packages_to_pull must be an array of at most 16 entries.")
    packages: list[dict[str, str]] = []
    for pkg in raw_packages:
        if not isinstance(pkg, dict):
            raise ValueError("Each package entry must be an object.")
        pkg_id = pkg.get("id")
        if not isinstance(pkg_id, str) or not _PKG_ID_RE.fullmatch(pkg_id):
            raise ValueError(f"Invalid package id: {pkg_id!r}")
        allowlisted = _ALLOWLIST_BY_ID.get(pkg_id)
        if allowlisted is None:
            raise ValueError(f"Package is not in allowlist: {pkg_id!r}")
        source = pkg.get("source")
        if not isinstance(source, str) or source not in VALID_SOURCES or source != allowlisted["source"]:
            raise ValueError(f"Unsupported package source: {source!r}")
        assigned = pkg.get("assigned_sector")
        if not isinstance(assigned, str) or assigned not in KNOWN_SECTORS:
            raise ValueError(f"Unknown assigned_sector: {assigned!r}")
        arch = pkg.get("archetype_prop")
        if not isinstance(arch, str) or arch not in KNOWN_ARCHETYPES:
            raise ValueError(f"Unknown archetype_prop: {arch!r}")
        packages.append({
            "id": pkg_id,
            "source": source,
            "assigned_sector": assigned,
            "archetype_prop": arch,
        })

    raw_skills = raw.get("trolley_pinned_skills")
    if not isinstance(raw_skills, list) or len(raw_skills) > 16:
        raise ValueError("trolley_pinned_skills must be an array of at most 16 items.")
    skills: list[str] = []
    for sk in raw_skills:
        if not isinstance(sk, str) or not _SKILL_ID_RE.fullmatch(sk):
            raise ValueError(f"Invalid skill id: {sk!r}")
        if sk not in skills:
            skills.append(sk)

    return {
        "manifest_version": "1.0",
        "profile_id": profile_id,
        "focus_scope": scope,
        "user_intent": user_intent,
        "sectors_promoted": promoted,
        "sectors_hibernated": hibernated,
        "packages_to_pull": packages,
        "trolley_pinned_skills": skills,
    }


def compile_focus_manifest(
    user_intent: str,
    *,
    profile_id: str = "home_primary",
    focus_scope: str = "specific",
) -> dict[str, Any]:
    """Deterministically compile plain-English user goals into a validated focus_manifest.json."""
    intent = _clean_plain(user_intent, 280, "user_intent")
    words = set(re.findall(r"[a-z0-9]+", intent.lower()))
    promoted: list[str] = []
    packages: list[dict[str, str]] = []
    skills: list[str] = []

    for entry in ALLOWLISTED_PACKAGES:
        if entry["keywords"] & words:
            sector = entry["assigned_sector"]
            if sector not in promoted:
                promoted.append(sector)
            packages.append({
                "id": entry["id"],
                "source": entry["source"],
                "assigned_sector": sector,
                "archetype_prop": entry["archetype_prop"],
            })
            for sk in entry["skills"]:
                if sk not in skills:
                    skills.append(sk)

    if _KITCHEN_KEYWORDS & words:
        if "kitchen_board" not in promoted:
            promoted.append("kitchen_board")
        if "voice_timer_and_recipe_readout" not in skills:
            skills.append("voice_timer_and_recipe_readout")

    if not promoted:
        promoted.append("living_hub")
    hibernated = sorted(KNOWN_SECTORS - set(promoted))

    if not isinstance(profile_id, str):
        raise ValueError("Invalid profile_id.")
    if not isinstance(focus_scope, str):
        raise ValueError("focus_scope must be broad or specific.")
    return validate_focus_manifest({
        "manifest_version": "1.0",
        "profile_id": profile_id if _PROFILE_RE.fullmatch(profile_id) else "home_primary",
        "focus_scope": focus_scope if focus_scope in VALID_SCOPES else "specific",
        "user_intent": intent,
        "sectors_promoted": promoted,
        "sectors_hibernated": hibernated,
        "packages_to_pull": packages,
        "trolley_pinned_skills": skills,
    })


def build_refocus_plan(
    user_intent: str,
    *,
    profile_id: str = "home_primary",
    focus_scope: str = "specific",
) -> dict[str, Any]:
    """Build a safe refocusing preview splitting Tier 1 (undoable) and Tier 2 (Charter A9 gated)."""
    manifest = compile_focus_manifest(user_intent, profile_id=profile_id, focus_scope=focus_scope)
    pkg_count = len(manifest["packages_to_pull"])
    return {
        "manifest": manifest,
        "tier1_changes": {
            "reversible": True,
            "undo": "one_click_local_undo",
            "sectors_promoted": manifest["sectors_promoted"],
            "sectors_hibernated": manifest["sectors_hibernated"],
            "trolley_pinned_skills": manifest["trolley_pinned_skills"],
        },
        "tier2_proposal_preview": {
            "requires_approval": True,
            "can_approve_t2": False,
            "can_approve_by_voice": False,
            "can_approve_by_gesture": False,
            "auto_download": False,
            "rollback_boundary": "atomic_sector_snapshot",
            "package_count": pkg_count,
            "packages": manifest["packages_to_pull"],
            "notice": (
                f"{pkg_count} optional package(s) require tactile Plan Review approval before anything is downloaded or installed."
                if pkg_count
                else "No extra packages needed for this focus."
            ),
        },
    }
