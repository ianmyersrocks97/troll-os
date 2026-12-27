"""Private native profile and Circle controls. No renderer messages, routes or bearer input.

Rows are built from the authenticated active profile. Only a live row from the displayed
directory can be reviewed. Each confirmation refreshes the directory before writing.
Running a tool always returns to the normal Genie plan and native approval.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re

from kiosk_intent import IntentError, Outcome, SessionChanged, _ID, _job_result, draft

_DENIED = "This selection changed. Reopen Circles before continuing."
_GROUPS = "/api/circles"
_GLYPHS = {"star": "✦", "diamond": "◆", "hexagon": "⬡", "flower": "✿"}
_NAME = re.compile(r"[\w][\w '-]{0,39}")
_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
_CODE = re.compile(r"[0-9a-fA-F]{20}")


def _key(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise IntentError(_DENIED)
    return value


def _name(row):
    return draft(row["name"])[:64] + " · " + _key(row["id"])[-6:]


def _style(row):
    glyph, color = row.get("glyph"), row.get("accent")
    if not isinstance(glyph, str) or glyph not in _GLYPHS or not isinstance(color, str) or not _COLOR.fullmatch(color):
        raise IntentError(_DENIED)
    return f"{_GLYPHS[glyph]} {glyph} {color}"


@dataclass(frozen=True)
class FileSlot:
    suffixes: tuple[str, ...]
    minimum: int
    maximum: int

    def accepts(self, name):
        return type(name) is str and name.casefold().endswith(self.suffixes)


def _slot(row):
    value = row.get("input_slot")
    if value is None:
        return None
    if (type(value) is not dict or set(value) != {"accept", "min", "max"} or
            type(value["min"]) is not int or type(value["max"]) is not int or type(value["accept"]) is not str):
        raise IntentError(_DENIED)
    shape = (value["accept"], value["min"], value["max"])
    if shape not in {(".csv", 1, 1), (".pdf", 2, 12), (".png,.jpg,.jpeg,.webp", 1, 1),
                     (".png,.jpg,.jpeg,.webp", 1, 12)}:
        raise IntentError(_DENIED)
    return FileSlot(tuple(value["accept"].split(",")), value["min"], value["max"])


@dataclass(frozen=True)
class Choice:
    action: str
    label: str
    fields: tuple[tuple[str, str], ...] = ()
    seal: str = ""
    slot: FileSlot | None = None
    info: str = ""
    preview: tuple[str, str] | None = None

    @property
    def prompt(self):
        return {"profile_create": "New profile name", "create": "Private Circle name",
                "join": "One-time invite code", "style": "Badge color, e.g. #3264AB",
                "keep_badge": "Private badge color, e.g. #3264AB"}.get(self.action)

    @property
    def tool(self):
        return self.action in ("prepare", "reuse")


@dataclass(frozen=True)
class Section:
    key: str
    title: str
    choices: tuple[Choice, ...]
    info: str = ""


@dataclass(frozen=True)
class Change:
    section: Section
    choice: Choice
    extra: tuple[tuple[str, str], ...]
    summary: str


@dataclass(frozen=True)
class Receipt:
    message: str = ""
    section: str | None = None
    switched: bool = False
    plan: Outcome | None = None


def _profiles(row, recovery):
    choices = [] if recovery else [Choice("profile_create", "Create a local adult profile")]
    for target in row["profiles"]:
        kinds = ("adult",) if recovery else ("adult", "child")
        if target["id"] != row["active_profile"]["id"] and target["kind"] in kinds:
            prefix = "Keep STOP active and switch to " if recovery else "Switch to "
            choices.append(Choice("profile_switch", prefix + _name(target), (("profile_id", target["id"]),)))
    if not choices:
        raise IntentError("STOP stays active. No existing adult profile is available.")
    return (Section("profiles", "Local profiles", tuple(choices)),)


def _circles(row, author=None):
    personal = [Choice("create", "Create a private Circle"), Choice("join", "Join with an invite")]
    saved = [(draft(task["label"]), _key(task["task_id"]), _slot(task), task.get("kept_id"))
             for task in row["shareable"] if not task.get("circle_use_id")]
    for label, task, slot, kept in saved:
        if not slot:
            personal.append(Choice("reuse", "Review saved tool · " + label, (("task_id", task),)))
        if not kept:
            personal.append(Choice("keep", "Keep as tool · " + label, (("task_id", task),)))
    if row.get("equipped"):
        personal.append(Choice("unequip", "Remove equipped badge"))
    sections = [Section("personal", "My tools and invitations", tuple(personal))]
    for group in row["circles"]:
        cid = _key(group["circle_id"])
        fields = (("circle_id", cid),)
        choices = []
        count = int(group["count"])
        title = f"{draft(group['name'])} · {cid[-6:]} · {count} " + ("member" if count == 1 else "members")
        if group.get("owner") is True:
            choices.append(Choice("invite", "Replace invite" if group["invite_active"] else "Create invite", fields))
            if group["invite_active"]:
                choices.append(Choice("revoke", "Revoke unused invite", fields))
        for item in row["items"]:
            if cid not in item["circles"]:
                if item["mine"] is True and item["available"] and item.get("creator_id"):
                    ref = fields + (("item_id", _key(item["item_id"])),)
                    choices.append(Choice("extend", "Share here · " + _label(item), ref, preview=_preview(item)))
                continue
            iid = _key(item["item_id"])
            ref = fields + (("item_id", iid),)
            label = "version " + iid[-6:]
            if item["available"] is True:
                if item["type"] == "tool":
                    label = draft(item["label"])
                    choices.append(Choice("prepare", "Review tool · " + label, ref, item["content_hash"], _slot(item)))
                elif item["type"] == "cosmetic":
                    label = _style(item)
                    choices.append(Choice("equip", "Equip · " + label, ref, preview=_preview(item)))
            if item["mine"] is True:
                choices.append(Choice("unshare", "Stop sharing · " + label, ref))
            elif item.get("reported"):
                choices.append(Choice("unflag", "Withdraw my report · " + label, (("item_id", iid),)))
            elif item["available"] is True:
                choices.append(Choice("flag", "Report and pause · " + label, (("item_id", iid),)))
        for label, task, _, _ in saved:
            choices.append(Choice("share", "Share settings · " + label, fields + (("task_id", task),)))
        for glyph, icon in _GLYPHS.items():
            choices.append(Choice("style", f"Share {icon} {glyph} badge", fields + (("glyph", glyph),)))
        if group.get("owner") is True:
            for member in group["members"]:
                choices.append(Choice("remove", "Remove member " + _key(member), fields + (("member", member),)))
        else:
            choices.append(Choice("leave", "Leave this Circle", fields))
        sections.append(Section(cid, title, tuple(choices)))
    if row.get("drafts") or "private_badges" in row:
        tools = []
        for item in row.get("drafts", []):
            if item["type"] != "tool" or item["creator_id"] != row["actor"]:
                raise IntentError(_DENIED)
            if item["available"]:
                tools.append(_readable(item, "", "Tried · " if item["tried"] else ""))
            tools.append(Choice("discard", "Remove private draft · " + _label(item),
                                (("item_id", _key(item["item_id"])),)))
        for item in row.get("private_badges", []):
            if item["type"] != "cosmetic" or item["creator_id"] != row["actor"]:
                raise IntentError(_DENIED)
            if item["available"]:
                tools.append(_readable(item, "", "Worn · " if item["tried"] else ""))
            tools.append(Choice("discard", "Delete private badge · " + _label(item),
                                (("item_id", _key(item["item_id"])),), preview=_preview(item)))
        for glyph, icon in _GLYPHS.items():
            tools.append(Choice("keep_badge", f"Design private {icon} {glyph} badge", (("glyph", glyph),)))
        sections.append(Section("drafts", "My tools · Private drafts", tuple(tools),
                                "Keep an original result in My tools and invitations. Pair it with a private badge. "
                                "Sharing is separate. Choose a Circle to share settings or a badge."))
    if "tracks" in row:
        sections.extend(_free_sections(row, author))
        sections.extend(_creator_section(row))
    return tuple(sections)


def badge_preview(glyph, color):
    """Pango sees only an allowlisted symbol and six hexadecimal digits."""
    if type(glyph) is not str or glyph not in _GLYPHS or type(color) is not str or not _COLOR.fullmatch(color):
        return ""
    return f'<span size="xx-large" foreground="{color}">{_GLYPHS[glyph]}</span>   {glyph} · {color.upper()}'


def _artist(item):
    return "@" + _key(item["creator_id"])[-8:]


def _label(item):
    if not item["available"]:
        return "version " + _key(item["item_id"])[-6:]
    return _style(item) if item["type"] == "cosmetic" else draft(item["label"])


def _preview(item):
    if item["type"] == "cosmetic" and item["available"]:
        _style(item)
        return item["glyph"], item["accent"]
    return None


def _readable(item, scope, prefix=""):
    iid = _key(item["item_id"])
    fields = (("circle_id", scope), ("item_id", iid))
    name = _label(item)
    if item["type"] == "tool":
        return Choice("prepare", prefix + "Review tool · " + name, fields, item["content_hash"], _slot(item))
    if item["type"] == "cosmetic":
        return Choice("equip", prefix + "Wear badge · " + name, fields, preview=_preview(item))
    raise IntentError(_DENIED)


def _featured(items, *, slots=False, links=True):
    choices = []
    makers = []
    for pos, item in enumerate(items):
        maker = _artist(item)
        label = _label(item)
        mark = "Tried" if item["type"] == "tool" else "Worn"
        tier = f"Tier {pos // 4 + 1} · {pos + 1} · " if slots else ""
        title = tier + maker + " · " + (mark + " · " if item.get("tried") else "")
        choices.append(_readable(item, "", title))
        if not item["mine"]:
            choices.append(Choice("flag", f"Report and pause · {maker} · {label}", (("item_id", item["item_id"]),)))
        if links and item["creator_id"] not in makers:
            choices.append(Choice("creator", f"More from {maker}", (("creator_id", item["creator_id"]),)))
            makers.append(item["creator_id"])
    return choices


def _free_sections(row, author=None):
    visible = {_key(item["item_id"]): item for item in row["items"]
               if item.get("tier") == "communal" and item["available"] is True}
    sections, shown = [], set()
    season = draft(row["season"])
    progress = row.get("progress", {})
    tools, badges = int(progress.get("tool", 0)), int(progress.get("cosmetic", 0))
    note = (f"{season} · Your private progress · {tools} {'tool' if tools == 1 else 'tools'} tried · "
            f"{badges} {'badge' if badges == 1 else 'badges'} worn.\n"
            "All tiers are free. Wear a badge while completing a tool from these tracks or from the same Circle. "
            "Only finished jobs count. Your own trials never promote your work.")
    for kind, title in (("tool", "Community Utility Track"), ("cosmetic", "Cosmetic Track")):
        ids = row["tracks"][kind]
        if len(ids) > 12 or any(key not in visible or visible[key]["type"] != kind for key in ids):
            raise IntentError(_DENIED)
        featured = [visible[key] for key in ids]
        shown.update(ids)
        done = sum(item.get("tried") is True for item in featured)
        choices = _featured(featured, slots=True)
        choices.append(Choice("refresh", "Recalculate free tracks"))
        summary = note + ("\nNo local creation has qualified yet." if not ids else "")
        sections.append(Section("free-" + kind, f"Free · {title} · {done}/{len(ids)}", tuple(choices), summary))
    more = [row for key, row in visible.items() if key not in shown]
    if more:
        sections.append(Section("community", "Community library", tuple(_featured(more)),
                                "Other eligible creations stay free between seasons. " + note))
    held = [item for item in row["items"] if item.get("tier") == "communal" and item.get("reported")]
    if held:
        withdraw = [Choice("unflag", "Withdraw my report · " + _label(item), (("item_id", _key(item["item_id"])),))
                    for item in held]
        sections.append(Section("reports", "My community reports", tuple(withdraw),
                                "An unresolved report pauses the shared version. You can withdraw only your own report."))
    if author:
        work = [item for item in visible.values() if item["creator_id"] == author]
        if work:
            sections.append(Section("maker", "By " + _artist(work[0]), tuple(_featured(work, links=False)),
                                    "This creator’s available free work on this device. " + note))
    return sections


def _creator_section(row):
    choices, curated = [], []
    for item in row["items"]:
        if item["mine"] is not True:
            continue
        iid = _key(item["item_id"])
        stats = item["metrics"]
        ref = (("item_id", iid),)
        label = _label(item)
        details = (f"{int(stats['circle_adoptions'])} active members · "
                   f"{int(stats['independent_circles'])} independent circles · "
                   f"{round(float(stats['retention_14d']) * 100)}% returned in week two.")
        ids = row["tracks"][item["type"]]
        if iid in ids:
            details += f" Featured in {row['season']} · slot {ids.index(iid) + 1}."
        if item.get("flagged"):
            details += " Paused for a safety report."
        elif item.get("paused"):
            details += " Paused by you."
        if item.get("store_usage_met"):
            details += " Usage gates met. No store or payout service is connected."
        def option(action, name):
            return Choice(action, name + " · " + label, ref, info=details, preview=_preview(item))
        choices.append(option("resume", "Resume") if item["paused"] else option("pause", "Pause everywhere"))
        if item["discovery"]:
            choices.append(option("private", "Keep in private Circles"))
        elif item["available"]:
            choices.append(option("discover", "Allow free discovery"))
        if item["type"] == "cosmetic":
            if item.get("in_set"):
                choices.append(option("uncurate", "Remove from Set Style"))
                curated.append(label if item["available"] else "On hold")
            elif item["available"]:
                choices.append(option("curate", "Add to Set Style"))
        if item.get("reported"):
            choices.append(option("unflag", "Withdraw my report"))
    if not choices:
        return []
    note = ("Discoverable items need five independent Circles including the origin and 60% week-two retention. "
            "Only approved sessions completed at least two seconds after opening review count for promotion. "
            "Waiting alone never counts. No checkout or payouts.")
    if curated:
        note += "\nSet Style draft · " + " · ".join(curated)
    return [Section("creations", "My creations", tuple(choices), note)]


class Library:
    """One native directory. Profile switch retires the whole dialog and its page."""

    def __init__(self, intent, profiles=False, recovery=None):
        self.intent = intent
        self.profiles = profiles
        self.recovery = recovery
        self.discard()

    def discard(self):
        self.sections = ()
        self.identity = ""
        self.badge = ""
        self._author = None
        self._pending = None

    def cancel(self):
        self._pending = None

    def _reply(self, data=None):
        if data is not None:
            data = {**data, "profile": self.intent._profile, "profile_generation": self.intent._generation}
        row = self.intent._exchange(_GROUPS, data)
        if (row.get("ok") is not True or row.get("data_class") != "P0" or
                type(row.get("profile_generation")) is not int or row["profile_generation"] != self.intent._generation or
                row.get("profile") != self.intent._profile):
            raise SessionChanged(_DENIED)
        return row

    def load(self):
        author = self._author
        self.discard()
        current = self.intent.check()
        identity = _name(current["active_profile"])
        if self.recovery is not None and (not self.profiles or current["active_profile"].get("kind") != "child"):
            raise IntentError(_DENIED)
        if self.profiles:
            sections = _profiles(current, self.recovery)
        else:
            row = self._reply()
            self.intent.check()
            sections = _circles(row, author)
            if any(section.key == "maker" for section in sections):
                self._author = author
            self.badge = next((_style(item) for item in [*row["items"], *row.get("private_badges", [])]
                               if item["item_id"] == row["equipped"]
                               and item["type"] == "cosmetic" and item["available"] is True), "")
        self.identity, self.sections = identity, sections
        return sections

    def review(self, section, choice, value=""):
        self._pending = None
        if not any(section is s and any(choice is c for c in s.choices) for s in self.sections):
            raise IntentError(_DENIED)
        action = choice.action
        extra = ()
        summary = f"{self.identity} · {section.title}\n{choice.label}"
        value = draft(value).strip()
        if action in ("profile_create", "create"):
            if not _NAME.fullmatch(value):
                raise IntentError("Use 1–40 letters, numbers, spaces, apostrophes, hyphens or underscores.")
            extra = (("name", value),)
            summary += f" “{value}”"
        elif action == "join":
            if not _CODE.fullmatch(value):
                raise IntentError("Enter the 20 characters of an unused invitation.")
            extra = (("code", value.lower()),)
            summary += " ending in " + value[-4:]
        elif action in ("style", "keep_badge"):
            if not _COLOR.fullmatch(value):
                raise IntentError("Enter a six-digit badge color such as #3264AB.")
            extra = (("accent", value.upper()),)
            summary += " in " + value.upper()
        elif value:
            raise IntentError(_DENIED)
        hint = {
            "keep": "Keep these settings privately without sharing. Files and prompts are excluded.",
            "keep_badge": "Only this profile will see the badge. Wearing it is a separate choice.",
            "discard": "Remove the draft and cancel its open reviews. Existing results and separate shares remain.",
            "extend": "Share a separate version with this Circle. The original creator keeps control.",
            "discover": "If eligible, this version will become free to other profiles on this device.",
            "private": "Withdraw this version from the free tracks and reset its community start date.",
            "pause": "This pauses the version and cancels any pending reviews.",
            "curate": "Add only this badge to your private Set Style draft. Nothing is published.",
            "uncurate": "Remove this badge from your private Set Style draft.",
            "refresh": "Recheck local eligibility. No data leaves this device.",
            "share": "Members get these settings. Your request and output file stay private.",
            "invite": "One use within 24 hours on this device. Any earlier code will stop working.",
            "profile_switch": "Close this dialog, clear the room and lock open vaults.",
            "profile_create": "The current profile stays active. Switch profiles separately.",
            "leave": "This removes your memberships and shares in this Circle.",
            "remove": "This member will lose access and their shares in this Circle will be removed.",
            "flag": "This pauses the shared version for every member.",
        }.get(action)
        self._pending = Change(section, choice, extra, summary + ("\n" + hint if hint else ""))
        return self._pending

    def _saved(self, tid):
        row = self.intent._exchange("/api/comp/intent/jobs/" + _key(tid))
        task = row.get("task") or {}
        digest = task.get("plan_sha256")
        if (not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)
                or _job_result(row, self.intent._profile, digest, tid).state != "done"
                or task.get("circle_use_id") or not isinstance(task.get("recipe"), dict)):
            raise IntentError(_DENIED)
        return self.intent._proposal({"recipe": task["recipe"], "parent_task_id": tid})

    def apply(self, change, modality, selection=None):
        if change is None or change is not self._pending or modality not in ("keyboard", "pointer"):
            raise IntentError(_DENIED)
        self._pending = None
        choice, section = change.choice, change.section
        if choice.slot:
            from kiosk_files import Selection
            slot = choice.slot
            if (choice.action != "prepare" or not isinstance(selection, Selection)
                    or not slot.minimum <= len(selection.copies) <= slot.maximum
                    or not all(slot.accepts(name) for name, _ in selection.copies)):
                raise IntentError("Choose your own files of the requested type and count.")
            selection.check(self.intent)
        elif selection is not None:
            raise IntentError(_DENIED)
        if not any(s.key == section.key and s.title == section.title and choice in s.choices for s in self.load()):
            raise IntentError(_DENIED)
        action = choice.action
        data = dict(choice.fields + change.extra)
        if action in ("profile_create", "profile_switch"):
            switching = action == "profile_switch"
            if self.recovery:
                if not switching:
                    raise IntentError(_DENIED)
                row = self.intent.switch_for_recovery(self.recovery, data["profile_id"], modality)
            else:
                row = self.intent._exchange("/api/profiles/switch" if switching else "/api/profiles",
                                            {**data, "profile_generation": self.intent._generation})
            if switching:
                self.discard()
                if (row.get("ok") is not True or row.get("guest_active") is not False
                        or (row.get("active_profile") or {}).get("id") != data["profile_id"]):
                    raise SessionChanged(_DENIED)
                return Receipt(switched=True)
            if row.get("ok") is not True or (row.get("profile") or {}).get("name") != data["name"]:
                raise IntentError(_DENIED)
            self.load()
            return Receipt("Profile created. Choose Switch to use it.")
        if action == "reuse":
            return Receipt(plan=self._saved(data["task_id"]))
        if action == "creator":
            self._author = _key(data["creator_id"])
            self.load()
            if not self._author:
                raise IntentError(_DENIED)
            return Receipt("Showing this creator’s free work on this device.", "maker")
        row = self._reply({"action": action, **data})
        self.intent.check()
        if action == "prepare":
            recipe = row.get("recipe")
            raw = json.dumps(recipe, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            if not isinstance(recipe, dict) or "sha256:" + hashlib.sha256(raw).hexdigest() != choice.seal:
                raise IntentError(_DENIED)
            if bool(choice.slot) != (recipe.get("action") == "circle_slot"):
                raise IntentError(_DENIED)
            if choice.slot:
                return Receipt(plan=self.intent.plan_slot(recipe, _key(row.get("use_id")), selection))
            return Receipt(plan=self.intent._proposal({"recipe": recipe, "circle_use_id": _key(row.get("use_id"))}))
        self.load()
        if action in ("keep", "keep_badge"):
            kept = _key(row.get("draft_id"))
            if not any(s.key == "drafts" and any(dict(c.fields).get("item_id") == kept for c in s.choices)
                       for s in self.sections):
                raise IntentError(_DENIED)
            return Receipt("Kept privately. No settings were shared.", "drafts")
        if action == "invite":
            code = row.get("code")
            if not isinstance(code, str) or not _CODE.fullmatch(code):
                raise IntentError(_DENIED)
            return Receipt("One use on this device within 24 hours. Save this code now.\n" + code, section.key)
        return Receipt("Saved for this profile.", row.get("circle_id", section.key))
