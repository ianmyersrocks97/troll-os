"""Private, local Circles. One bounded graph in the canonical HIVE Store.

EXTEND TaskStore's verified outputs, the Genie recipe allowlist and M61 static covers.
Only a successful, matching approved task can consume a tool ticket. The local
adoption record never contains the task, output, prompt, invite code or a file path.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import re
import secrets
import time

from scaffold.coordinator.community_packs import DAY, digest
from scaffold.coordinator.circle_slots import clean_slot, describe_slot, from_operation, input_slot
from scaffold.coordinator.genie_actions import describe, portable_recipe
from scaffold.stage6.covers import BUILTIN_COVERS, cover_digest, validate_cover_spec

KEY = "community/circles/v1"
MIN_USE_MS = 2_000
TICKET_MS = 15 * 60_000
CIRCLE_CAP = 20
MIN_CIRCLES = 5
GLYPHS = ("star", "diamond", "hexagon", "flower")


def now_ms():
    return time.time_ns() // 1_000_000


def _season(now):
    stamp = datetime.fromtimestamp(now / 1000, timezone.utc)
    return f"{stamp.year} Q{(stamp.month - 1) // 3 + 1}"


def _id(kind):
    return kind + "_" + secrets.token_hex(12)


def _graph(tasks):
    return tasks.store.get(KEY, {"actors": {}, "groups": {}, "items": {}, "uses": {}, "equipped": {}, "styles": {}})


def _task_recipe(task, profile):
    """Treat only the canonical server receipt as evidence, even for a local profile."""
    outputs = task.get("outputs")
    if (task.get("profile_id") != profile or task.get("kind") != "intent" or task.get("state") != "done"
            or bool(task.get("recipe")) == bool(task.get("circle_recipe")) or not isinstance(outputs, list) or not outputs
            or any(x.get("revoked") is not None for x in task.get("authorized", []))
            or any(not isinstance(o, dict) or not o.get("id") or type(o.get("bytes")) is not int
                   or o["bytes"] <= 0 or not isinstance(o.get("sha256"), str)
                   or not re.fullmatch(r"(?:sha256:)?[a-f0-9]{64}", o["sha256"]) for o in outputs)):
        raise ValueError("Choose a completed portable task with verified output from this profile.")
    if task.get("circle_recipe"):
        slot = clean_slot(task["circle_recipe"])
        summary = task.get("summary")
        if not isinstance(summary, dict) or summary.get("engine") != slot["params"]["key"]:
            raise ValueError("The private receipt does not match this tool.")
        return slot
    recipe = portable_recipe(task["recipe"])
    if recipe["action"] == "circle_slot":
        raise ValueError("Choose the original verified file operation.")
    return recipe


def _tool_description(recipe):
    if recipe["action"] == "circle_slot":
        return {"label": describe_slot(recipe), "input_slot": input_slot(recipe)}
    return {"label": describe(recipe)}


def _cover(creator, glyph, accent):
    if glyph not in GLYPHS or not re.fullmatch(r"#[a-fA-F0-9]{6}", accent):
        raise ValueError("Choose a listed glyph and a six-digit hex color.")
    base = BUILTIN_COVERS["calm-slate"]
    spec = copy.deepcopy(base)
    spec["name"] = "Circle " + glyph
    spec["id"] = "circle-" + glyph
    spec["orb_skin"] = glyph
    spec["palette"]["accent"] = accent.upper()
    spec["attribution"].update(author=creator, remixed_from=[cover_digest(base)])
    return validate_cover_spec(spec)


def _manifest(item):
    """Revalidate the complete, sealed envelope against the current allowlist on each access."""
    record = item["record"]
    if digest(record) != item["seal"] or digest(record["manifest"]) != record["content_hash"]:
        raise ValueError("The stored version failed its integrity check.")
    data = record["manifest"]
    if record["type"] == "tool":
        clean = clean_slot(data) if isinstance(data, dict) and data.get("action") == "circle_slot" else portable_recipe(data)
    elif record["type"] == "cosmetic":
        clean = _cover(record["creator_id"], data["orb_skin"], data["palette"]["accent"])
    else:
        raise ValueError("Unknown asset type.")
    if digest(clean) != record["content_hash"]:
        raise ValueError("The current runner no longer accepts this version.")
    return clean


def _available(item):
    if item["paused"] or item["reports"]:
        return False
    try:
        _manifest(item)
        return True
    except (KeyError, TypeError, ValueError):
        return False


def _member(graph, actor, cid, *, owner=False):
    group = graph["groups"].get(cid)
    if not group or actor not in group["members"] or (owner and actor != group["owner"]):
        raise PermissionError("That circle or permission is unavailable to this profile.")
    return group


def _draft(item):
    # A private copy has no origin or shares. Sharing creates a separate,
    # independently sealed version from a freshly checked original receipt.
    return item["record"]["origin_circle_id"] == ""


def _communal(item):
    return not _draft(item) and item["communal_since"] is not None and item["discovery"]


def _version(item):
    # Keep trials and worn badges private. A duplicate of the same creator's
    # settings in a draft and two groups still counts as just one version.
    r = item["record"]
    return digest([r["creator_id"], r["type"], r["version"], r["content_hash"]])


def _draft_ready(graph, item):
    # A private copy must not bypass a safety hold on the same creator's work.
    record = item["record"]
    return _available(item) and not any(
        other["record"]["creator_id"] == record["creator_id"]
        and other["record"]["content_hash"] == record["content_hash"] and not _available(other)
        for other in graph["items"].values() if not _draft(other))


def _private_access(graph, actor, item):
    return (actor == item["record"]["creator_id"]
            or (not _draft(item) and any(actor in graph["groups"][cid]["members"] for cid in item["shares"])))


def _visible(graph, actor, item):
    # A community reporter can withdraw their own hold. A report never grants private access.
    return (_private_access(graph, actor, item)
            or (_communal(item) and (actor in item["reports"] or _available(item))))


def _usable(graph, actor, cid, iid, kind):
    item = graph["items"].get(iid)
    if cid:
        _member(graph, actor, cid)
    if item and _draft(item):
        if (cid or item["record"]["type"] != kind
                or actor != item["record"]["creator_id"] or not _draft_ready(graph, item)):
            raise PermissionError("That private tool is unavailable to this profile.")
        return item
    if (not item or item["record"]["type"] != kind or not _available(item)
            or not (cid in item["shares"] if cid else _communal(item))):
        raise PermissionError("That version is private, paused, under review or no longer available.")
    return item


def _use(graph, profile, use_id, recipe, now):
    actor = graph["actors"].get(profile)
    ticket = graph["uses"].get(use_id) if isinstance(use_id, str) else None
    if (not actor or not ticket or ticket["actor"] != actor or not 0 <= now - ticket["at"] < TICKET_MS):
        raise ValueError("Open the shared tool again for a fresh approval.")
    try:
        item = _usable(graph, actor, ticket["circle"], ticket["item"], "tool")
        if ticket["seal"] != item["seal"] or digest(recipe) != digest(_manifest(item)):
            raise ValueError("The approved settings changed. Open the tool again.")
    except PermissionError:
        raise ValueError("This profile can no longer use that circle tool.") from None
    return actor, ticket, item


def verify_circle_use(tasks, profile, use_id, recipe):
    """Read-only, just before execution. The caller handles the normal approval and STOP gates."""
    if type(recipe) is not dict or recipe.get("action") == "circle_slot":
        raise ValueError("Select your own input files before reviewing this tool.")
    if recipe.get("action") == "operation":
        recipe = from_operation(recipe)
        if not recipe:
            raise ValueError("The selected files and settings do not match this tool.")
    _use(_graph(tasks), profile, use_id, recipe, now_ms())


def _activity(item, actor, circle, now, duration):
    if not circle or duration < MIN_USE_MS or actor == item["record"]["creator_id"]:
        return
    # Keep at most one qualifying use per member, circle and UTC day for the rolling window.
    events = item["events"]
    if not any(e["who"] == actor and e["circle"] == circle and e["at"] // DAY == now // DAY for e in events):
        events.append({"who": actor, "circle": circle, "at": now, "duration_ms": duration})


def _trial(graph, actor, item, now):
    """Only the verified finish transaction can add a private season mark."""
    rows = graph.setdefault("progress", {})
    season = _season(now)
    if rows.get(actor, {}).get("season") != season:
        rows[actor] = {"season": season, "seen": []}
    version = _version(item)
    if version not in rows[actor]["seen"]:
        rows[actor]["seen"].append(version)


def finish_circle_use(tasks, profile, task):
    """Called after the canonical receipt is saved, inside the runner's existing transaction."""
    if not tasks.store.db.in_transaction:
        raise ValueError("The task and circle use require a single transaction.")
    actual = tasks.get_task(task["id"])
    graph, now = _graph(tasks), now_ms()
    actor, ticket, item = _use(graph, profile, actual.get("circle_use_id"), _task_recipe(actual, profile), now)
    if not ticket["at"] <= actual["created"] <= now:
        raise ValueError("The receipt falls outside this tool session.")
    del graph["uses"][actual["circle_use_id"]]
    # This is a completed review session, not an estimate of active CPU or
    # attention. A short, successful tool still counts for personal discovery.
    _trial(graph, actor, item, now)
    _activity(item, actor, ticket["circle"], now, now - ticket["at"])
    # Only a completed approved run while the style is equipped counts. A click never counts.
    style = graph["equipped"].get(actor)
    if style and style["circle"] == ticket["circle"] and style["at"] <= ticket["at"]:
        try:
            cosmetic = _usable(graph, actor, style["circle"], style["item"], "cosmetic")
        except PermissionError:
            del graph["equipped"][actor]
        else:
            _trial(graph, actor, cosmetic, now)
            _activity(cosmetic, actor, style["circle"], now, now - ticket["at"])
    _save(tasks, graph, now)


def metrics(item, groups, now):
    """Two rolling weeks, distinct active profiles and conservative overlap filtering."""
    creator = item["record"]["creator_id"]
    week1, week2 = set(), set()
    active = {}
    for event in item["events"]:
        cid, actor, age = event["circle"], event["who"], now - event["at"]
        if (event["duration_ms"] < MIN_USE_MS or actor == creator or not 0 <= age < 14 * DAY
                or cid not in item["shares"] or actor not in groups[cid]["members"]):
            continue
        (week1 if age >= 7 * DAY else week2).add(actor)
        active.setdefault(cid, set()).add(actor)

    # A tiny clone of a much larger group is still a clone. Compare against the smaller
    # membership, excluding the creator who must belong to each private share. Recently
    # departed members prevent inflating independence by removing a member after a run.
    accepted, counted = [], set()
    for cid in sorted(active, key=lambda c: (-len(active[c]), c)):
        group = groups[cid]
        members = (set(group["members"]) | {k for k, t in group["left"].items() if now - t < 14 * DAY}) - {creator}
        if not (active[cid] - counted) or any(5 * len(members & other) > min(len(members), len(other))
                                               for other in accepted):
            continue
        accepted.append(members)
        counted.update(active[cid])

    retention = len(week1 & week2) / len(week1) if week1 else 0.0
    diversity = len(accepted) / len(active) if len(accepted) >= MIN_CIRCLES else 0.0
    score = sum(min(CIRCLE_CAP, len(users)) for users in active.values()) * retention * diversity
    return {"circle_adoptions": len(week1 | week2), "distinct_circles_reached": len(active),
            "independent_circles": len(accepted), "retention_14d": retention,
            "active_promotion_score": round(score, 4), "origin_active": item["record"]["origin_circle_id"] in active,
            "last_evaluated_at": now}


def _save(tasks, graph, now):
    """Evaluate on local writes instead of scheduling an unattended job."""
    for group in graph["groups"].values():
        group["left"] = {k: t for k, t in group["left"].items() if now - t < 14 * DAY}
        if group.get("invite", {}).get("expires", now + 1) <= now:
            del group["invite"]
    for item in graph["items"].values():
        item["events"] = [e for e in item["events"] if 0 <= now - e["at"] < 14 * DAY]
        # A safety hold suspends use and listing. Only the creator withdrawing consent
        # resets the earned date. Retain a report only while its author has access.
        if not item["discovery"]:
            item["communal_since"] = None
        if not _communal(item):
            item["reports"] = [u for u in item["reports"] if _private_access(graph, u, item)]
        if item["discovery"] and not _communal(item) and _available(item):
            stats = metrics(item, graph["groups"], now)
            if (stats["origin_active"] and stats["independent_circles"] >= MIN_CIRCLES
                    and stats["retention_14d"] >= .60):
                item["communal_since"] = now
    # Purge the old quarter on the next local write. No permanent activity
    # history, background process, file identifiers, or cross-profile totals.
    season = _season(now)
    versions = [(item, _version(item)) for item in graph["items"].values()] if graph.get("progress") else []
    for actor, record in list(graph.get("progress", {}).items()):
        if record["season"] == season:
            visible = {version for item, version in versions
                       if _private_access(graph, actor, item) or _communal(item)}
            record["seen"] = [key for key in record["seen"] if key in visible]
        if record["season"] != season or not record["seen"]:
            del graph["progress"][actor]
    # Revocations invalidate already-open plans, even if the group is later restored.
    for field, kind in (("uses", "tool"), ("equipped", "cosmetic")):
        for key, ticket in list(graph[field].items()):
            try:
                _usable(graph, ticket.get("actor", key), ticket["circle"], ticket["item"], kind)
            except PermissionError:
                del graph[field][key]
                continue
            if field == "uses" and not 0 <= now - ticket["at"] < TICKET_MS:
                del graph[field][key]
    tasks.store.set(KEY, graph)


# Commands accept strings only. The client cannot post a recipe, creator, timestamp, usage count or tier.
COMMANDS = {
    "create": ("name",), "join": ("code",), "invite": ("circle_id",), "revoke": ("circle_id",),
    "keep": ("task_id",), "keep_badge": ("glyph", "accent"), "discard": ("item_id",),
    "remove": ("circle_id", "member"), "leave": ("circle_id",),
    "share": ("circle_id", "task_id"), "style": ("circle_id", "glyph", "accent"),
    "extend": ("circle_id", "item_id"), "unshare": ("circle_id", "item_id"),
    "pause": ("item_id",), "resume": ("item_id",), "discover": ("item_id",), "private": ("item_id",),
    "flag": ("item_id",), "unflag": ("item_id",), "curate": ("item_id",), "uncurate": ("item_id",),
    "prepare": ("circle_id", "item_id"), "equip": ("circle_id", "item_id"), "unequip": (),
    "refresh": (),
}


def _new_item(graph, actor, cid, kind, manifest):
    hashed = digest(manifest)
    copies = [item for item in graph["items"].values()
              if item["record"]["creator_id"] == actor and item["record"]["content_hash"] == hashed]
    if any(not _available(item) for item in copies):
        raise ValueError("This version is paused or under review.")
    for item in copies:
        if _draft(item) == (not cid):
            if cid and cid not in item["shares"]:
                item["shares"].append(cid)
            return item["record"]["item_id"]
    if len(graph["items"]) >= 256:
        raise ValueError("The local library has reached its limit of 256 versions.")
    iid = _id("ast")
    record = {"item_id": iid, "version": "1.0.0", "content_hash": hashed, "creator_id": actor,
              "type": kind, "license_boundary": "native_asset", "origin_circle_id": cid, "manifest": manifest}
    graph["items"][iid] = {"record": record, "seal": digest(record), "shares": [cid] if cid else [],
                            "reports": [], "paused": False, "discovery": False, "events": [],
                            "communal_since": None}
    return iid


def _change_item(graph, actor, command, cid, iid, now):
    item = graph["items"].get(iid)
    if not item or not _visible(graph, actor, item):
        raise PermissionError("No shared version is visible to this profile.")
    r = item["record"]
    if _draft(item):
        if command == "discard" and actor == r["creator_id"]:
            del graph["items"][iid]
            return {}
        if command not in ("prepare", "equip"):
            raise PermissionError("Drafts are private. Choose an original verified result to share settings.")
    if command in ("flag", "unflag"):
        reports = item["reports"]
        if command == "flag" and actor not in reports:
            reports.append(actor)
        elif command == "unflag" and actor in reports:
            reports.remove(actor)
    elif command in ("prepare", "equip"):
        is_tool = command == "prepare"
        _usable(graph, actor, cid, iid, "tool" if is_tool else "cosmetic")
        ticket = {"circle": cid, "item": iid, "at": now}
        if is_tool:
            pending = sum(t["actor"] == actor and 0 <= now - t["at"] < TICKET_MS
                          for t in graph["uses"].values())
            if pending >= 16:
                raise ValueError("There are 16 open reviews. Finish one or let the oldest expire in 15 minutes.")
            uid = _id("use")
            graph["uses"][uid] = {**ticket, "actor": actor, "seal": item["seal"]}
            return {"use_id": uid, "recipe": _manifest(item)}
        graph["equipped"][actor] = ticket
    elif r["creator_id"] != actor:
        raise PermissionError("Only the creator can change sharing for a version.")
    elif command in ("extend", "unshare"):
        _member(graph, actor, cid)
        if command == "extend" and cid not in item["shares"]:
            if not _available(item):
                raise ValueError("This version is paused or under review.")
            item["shares"].append(cid)
        elif command == "unshare" and cid in item["shares"]:
            item["shares"].remove(cid)
    elif command in ("discover", "private"):
        item["discovery"] = command == "discover"
    elif command in ("pause", "resume"):
        item["paused"] = command == "pause"
    elif command in ("curate", "uncurate"):
        if r["type"] != "cosmetic":
            raise ValueError("Only cosmetics belong in a Set Style.")
        styles = graph["styles"].setdefault(actor, [])
        if command == "curate" and iid not in styles:
            if not _available(item):
                raise ValueError("Paused or flagged cosmetics cannot be added to a Set Style.")
            styles.append(iid)
        elif command == "uncurate" and iid in styles:
            styles.remove(iid)
    else:
        raise ValueError("Unknown circle operation.")
    return {}


def change(tasks, profile, body):
    """Mutate only within the authenticated transaction held by routes_circles."""
    command = body.get("action")
    if (not isinstance(command, str) or command not in COMMANDS
            or set(body) != {"action", *COMMANDS[command]}
            or not all(isinstance(v, str) and len(v) <= 128 for v in body.values())):
        raise ValueError("Check the fields for this circle operation.")
    graph, now = _graph(tasks), now_ms()
    groups = graph["groups"]
    actor = graph["actors"].setdefault(profile, _id("usr"))
    cid = body.get("circle_id", "")
    reply = {}
    if command == "create":
        name = body["name"].strip()
        if not re.fullmatch(r"[\w][\w '-]{0,39}", name):
            raise ValueError("Use 1 to 40 letters, digits, spaces, apostrophes, hyphens or underscores.")
        if len(groups) >= 128:
            raise ValueError("This device already has 128 circles.")
        cid = _id("cir")
        groups[cid] = {"name": name, "owner": actor, "members": [actor], "left": {}}
        reply = {"circle_id": cid}
    elif command in ("invite", "revoke"):
        group = _member(graph, actor, cid, owner=True)
        group.pop("invite", None)
        if command == "invite":
            code = secrets.token_hex(10)
            group["invite"] = {"hash": digest(code), "expires": now + DAY}
            reply = {"code": code}
    elif command == "join":
        hashed = digest(body["code"].strip().lower())
        for target, group in groups.items():
            invite = group.get("invite")
            if invite and invite["expires"] > now and secrets.compare_digest(invite["hash"], hashed):
                if actor in group["members"] or len(group["members"]) >= 128:
                    raise ValueError("Already joined or the circle has reached 128 members.")
                group["members"].append(actor)
                group["left"].pop(actor, None)
                del group["invite"]
                reply = {"circle_id": target}
                break
        else:
            raise ValueError("This one-time code is invalid, used or expired.")
    elif command in ("leave", "remove"):
        group = _member(graph, actor, cid, owner=command == "remove")
        who = body.get("member", actor)
        if who == group["owner"] or who not in group["members"]:
            raise ValueError("Choose a current member other than the owner.")
        group["members"].remove(who)
        group["left"][who] = now
        for item in graph["items"].values():
            if cid in item["shares"] and item["record"]["creator_id"] == who:
                item["shares"].remove(cid)
    elif command in ("share", "style", "keep", "keep_badge"):
        private = command in ("keep", "keep_badge")
        if not private:
            _member(graph, actor, cid)
        if command in ("share", "keep"):
            from scaffold.coordinator.intent_jobs import verified_output
            try:
                task = tasks.get_task(body["task_id"])
                if task.get("circle_use_id"):
                    raise ValueError("Keep attribution with the original creator.")
                manifest = _task_recipe(task, profile)
            except (KeyError, TypeError, ValueError):
                raise ValueError("Choose your own original verified task with portable settings.") from None
            # Refuse missing or corrupted bytes without copying the output into the graph.
            verified_output(tasks, task)
        else:
            manifest = _cover(actor, body["glyph"], body["accent"])
        kind = "cosmetic" if command in ("style", "keep_badge") else "tool"
        iid = _new_item(graph, actor, cid, kind, manifest)
        reply = {"draft_id" if private else "item_id": iid}
    elif command == "unequip":
        graph["equipped"].pop(actor, None)
    elif command != "refresh":
        reply = _change_item(graph, actor, command, cid, body["item_id"], now)
    _save(tasks, graph, now)
    return reply


def _shareable(tasks, profile, kept):
    choices, seen = [], set()
    for task in tasks.list_tasks():
        if (task.get("circle_use_id") or task.get("profile_id") != profile
                or not (task.get("recipe") or task.get("circle_recipe"))):
            continue
        try:
            recipe = _task_recipe(task, profile)
        except (KeyError, ValueError, TypeError):
            continue
        fingerprint = digest(recipe)
        if fingerprint not in seen:
            seen.add(fingerprint)
            entry = {"task_id": task["id"], **_tool_description(recipe)}
            if fingerprint in kept:
                entry["kept_id"] = kept[fingerprint]
            choices.append(entry)
            if len(choices) == 32:
                break
    return choices


def _describe(item):
    r = item["record"]
    manifest = _manifest(item)
    if r["type"] == "tool":
        return _tool_description(manifest)
    return {"glyph": manifest["orb_skin"], "accent": manifest["palette"]["accent"]}


def view(tasks, profile):
    graph, now = _graph(tasks), now_ms()
    actor = graph["actors"].get(profile)
    groups, visible, tracks = {}, [], {"tool": [], "cosmetic": []}
    drafts, badges, kept, completed = [], [], {}, {"tool": set(), "cosmetic": set()}
    season = _season(now)
    row = graph.get("progress", {}).get(actor, {})
    seen = set(row["seen"]) if row.get("season") == season else set()
    for cid, group in graph["groups"].items():
        if actor not in group["members"]:
            continue
        owner = actor == group["owner"]
        members = group["members"]
        groups[cid] = {"circle_id": cid, "name": group["name"], "owner": owner, "count": len(members)}
        if owner:
            groups[cid].update(members=[u for u in members if u != actor],
                               invite_active=group.get("invite", {}).get("expires", 0) > now)
    stats = {iid: metrics(item, graph["groups"], now) for iid, item in graph["items"].items() if not _draft(item)}
    communal = {iid for iid, item in graph["items"].items() if _communal(item) and _available(item)}
    for iid, item in graph["items"].items():
        if not _visible(graph, actor, item):
            continue
        r = item["record"]
        me = actor == r["creator_id"]
        row = {k: r[k] for k in ("item_id", "version", "creator_id", "content_hash", "type", "license_boundary")}
        available = _draft_ready(graph, item) if _draft(item) else _available(item)
        version = _version(item)
        row.update(available=available, tried=available and version in seen)
        if row["tried"]:
            completed[r["type"]].add(version)
        if _draft(item):
            if available:
                row.update(_describe(item))
            if r["type"] == "tool":
                kept[r["content_hash"]] = iid
                drafts.append(row)
            else:
                badges.append(row)
            continue
        row.update(mine=me, circles=[c for c in item["shares"] if c in groups],
                   tier="communal" if _communal(item) else "circle",
                   paused=item["paused"], flagged=bool(item["reports"]), reported=actor in item["reports"])
        if row["available"]:
            row.update(_describe(item))
        if iid in communal:
            tracks[r["type"]].append(iid)
            row["returning"] = _season(item["communal_since"]) != season
        if me:
            s = stats[iid]
            category = sorted((stats[i]["retention_14d"] for i in communal
                               if graph["items"][i]["record"]["type"] == r["type"]), reverse=True)
            upper_quartile = len(category) >= 4 and s["retention_14d"] >= category[(len(category) - 1) // 4] > 0
            ready = bool(iid in communal and now - item["communal_since"] >= 14 * DAY and
                         (s["independent_circles"] >= 25 or upper_quartile))
            row.update(discovery=item["discovery"], metrics=s, communal_since=item["communal_since"],
                       store_usage_met=ready, in_set=iid in graph["styles"].get(actor, []))
        visible.append(row)
    for ids in tracks.values():
        # Never demote a legacy creation when the calendar changes. Rotate
        # equally ranked slots and leave all other available versions browsable.
        ids.sort(key=lambda key: (-stats[key]["active_promotion_score"], digest([season, key])))
        del ids[12:]
    equipped = graph["equipped"].get(actor)
    equipped_id = None
    if equipped:
        try:
            _usable(graph, actor, equipped["circle"], equipped["item"], "cosmetic")
            equipped_id = equipped["item"]
        except PermissionError:
            pass
    return {"circles": list(groups.values()), "items": visible, "shareable": _shareable(tasks, profile, kept),
            "drafts": drafts, "private_badges": badges,
            "progress": {kind: len(versions) for kind, versions in completed.items()},
            "actor": actor, "equipped": equipped_id,
            "equipped_circle": equipped["circle"] if equipped_id else None,
            "tracks": tracks, "minimum_ms": MIN_USE_MS,
            "season": season, "store_enabled": False}
