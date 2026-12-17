"""Read-only projection of trusted Forge.replay and Notes.reopen results only.

No database opens, grants, backend calls, raw paths or personal input in the projection.
The caller applies revocation to the queue using Forge.stop or Notes.control first.
"""
from copy import deepcopy
import re

if __package__:
    from .poseidon import PROVIDER, SCOPE, digest, recipe
else:
    from poseidon import PROVIDER, SCOPE, digest, recipe

TREES = {"forge": ("HIVE-242", "HIVE-243"), "notes": ("hive:cap:C07", "HIVE-049", "HIVE-023")}
EDITABLE = ("width", "height", "format")


def edit(spec, **fields):
    """One immutable draft path for character controls, plain settings and parsed requests."""
    if fields.keys() - set(EDITABLE) or spec["scope"] != SCOPE or spec["provider"] != PROVIDER:
        raise ValueError("Only local fit bounds and format are editable")
    values = [fields.get(name, spec[name]) for name in EDITABLE]
    proposal = recipe(*values, parent=spec)
    return proposal if any(proposal[k] != spec[k] for k in EDITABLE) else deepcopy(spec)


def reset_affinity():
    return {}


def _hash(value):
    return type(value) is str and bool(re.fullmatch("[a-f0-9]{64}", value))


def _forge(row):
    spec = row["spec"]
    if not (type(spec["version"]) is int and spec["version"] > 0
            and row["state"] == "ACCEPTED" and row["seat"] == "Poseidon" and row["scope"] == SCOPE
            and spec["scope"] == SCOPE and spec["steps"] == recipe()["steps"]
            and row["requirement_revision"] == digest(spec)
            and type(row["event_cursor"]) is int and row["event_cursor"] > 0
            and row["cursor"] == len(row["results"]) == len(row["inputs"]) > 0
            and row["checkpoint"] == row["results"][-1]["effect"]):
        return False
    for i, result in enumerate(row["results"]):
        source = row["inputs"][i]["sha256"]
        if not (_hash(source) and result["ok"] is True and result["check"] == "reopen.v1"
                and result["origin"] == "OBS" and _hash(result["sha256"]) and _hash(result["pixels"])
                and result["effect"] == digest([row["job"], digest(spec), i, source])):
            return False
    return True


def _notes(row):
    verdict = row["verdict"]
    return (row.get("state", "ACCEPTED") == "ACCEPTED" and row["fixture"] is True and row["recipe"] in ("compare", "checklist", "deadlines")
            and _hash(row["artifact"]) and _hash(verdict["result"]) and row["passages"]
            and len(verdict["permissions"]) == len(verdict["verdicts"]) == 2
            and all(verdict["permissions"]) and all(verdict["verdicts"]))


def _sheet(kind, rows, check, revoked, provider, scope, ready=None, affinity=None):
    recipes = []
    seen = set()
    ids = TREES[kind]
    for row in rows:
        job = row.get("job") if isinstance(row, dict) else None
        pattern = r"[a-f0-9]{32}" if kind == "forge" else r"wo-[a-f0-9]{16}"
        if not isinstance(job, str) or not re.fullmatch(pattern, job):
            continue
        if job in seen:
            continue
        seen.add(job)  # newest first, an older receipt cannot undo a withdrawal
        try:
            checked = check(row)
        except (KeyError, TypeError, ValueError, IndexError):
            checked = False
        if checked:
            recipes.append(dict(job=job, recipe="resize-export" if kind == "forge" else row["recipe"],
                                version=row["spec"]["version"] if kind == "forge" else None,
                                evidence=row["event_cursor"] if kind == "forge" else row["artifact"]))
    return dict(tree_version=1, checked_ids=list(ids) if recipes else [], total=len(ids), recipes=recipes,
                provider=provider, scope=scope, ready=False if revoked else ready, revoked=revoked,
                hardware_ceiling=None, learning_history=None, affinity=deepcopy(affinity))


def project(forge_rows=(), notes_reports=(), *, draft=None, affinity=None, ready=None,
            revoked=False, notes_revoked=False):
    """Newest first, one row per current job. Unknown history and hardware stay unknown."""
    if type(revoked) is not bool or type(notes_revoked) is not bool or (ready is not None and type(ready) is not bool):
        raise ValueError("invalid seat state")
    if affinity is not None:
        if not isinstance(affinity, dict) or affinity.keys() - set(EDITABLE):
            raise ValueError("unsupported retained preference")
        recipe(affinity.get("width", 800), affinity.get("height", 800), affinity.get("format", "PNG"))
    image = _sheet("forge", forge_rows, _forge, revoked, PROVIDER, SCOPE, ready, affinity)
    image.update(seat="image", owner="Poseidon", draft=None if draft is None else
                 {k: draft[k] for k in (*EDITABLE, "version", "parent")})
    notes = _sheet("notes", notes_reports, _notes, notes_revoked, "pantheon.lexrank",
                   "W28-NOTES:synthetic-a2:offline:md+pdf:v1")
    notes.update(seat=None, owner=None, draft=None)
    return dict(forge=image, notes=notes)
