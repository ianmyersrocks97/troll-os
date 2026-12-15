"""Offline A2UI v1.0 subset. The client owns every component, event and data binding."""
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import time

import genie
from genie import need
from scaffold.runner import genie_documents as docs

BASE = genie.ROOT / "runtime/w32-genie"
LIMIT = 4096
PANELS = {"progress": "Progress", "sources": "Sources", "actions": "Actions", "preview": "Preview"}
KEYS = {"progress": "P", "sources": "S", "actions": "A", "preview": "O"}
CREATE = {"version": "1.0", "createSurface": {"surfaceId": "research", "catalogId": "hexGenieOS:research-v1"}}
# Each leaf has an exact, zero-argument event contract. No free-form values or outbound actions.
CATALOG = {
    name: {"id": name, "component": component, "action": {"event": {"name": event}}}
    for (name, component), event in zip(PANELS.items(), ("refresh", "citations", "inspect", "open"), strict=True)
}


def messages(order=PANELS):
    root = {"id": "root", "component": "Research", "children": list(order)}
    return [CREATE, {"version": "1.0", "updateComponents": {
        "surfaceId": "research", "components": [root, *CATALOG.values()]}}]


def unique(pairs):
    result = dict(pairs)
    need(len(result) == len(pairs), "duplicate property")
    return result


def validate(raw):
    """Only allow one root and a permutation of the four unique leaves. No other edges."""
    need(type(raw) is bytes and len(raw) <= LIMIT, "layout size")
    try:
        stream = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        nodes = stream[1]["updateComponents"]["components"]
        index = {node["id"]: node for node in nodes}
        order = index["root"]["children"]
        need(type(nodes) is list and len(nodes) == len(index) == len(PANELS)+1, "duplicate or missing ID")
        need(type(order) is list and len(order) == len(PANELS) and set(order) == PANELS.keys(), "invalid graph")
        # Compare canonical bytes to reject unknown fields, coercion, data, markup and executable instructions.
        stream[1]["updateComponents"]["components"] = [index[name] for name in ("root", *PANELS)]
        need(docs.encode(stream) == docs.encode(messages(order)), "unsupported catalog or event")
        return tuple(order)
    except (KeyError, IndexError, TypeError, ValueError, RecursionError):
        raise ValueError("invalid research layout") from None


def guard(home, path):
    need(home.parent == genie.BASE and re.fullmatch(genie.PROFILES, home.name), "unknown profile")
    need(path == BASE / home.name / "research.a2ui.json", "unknown layout")
    need(not genie.stopped(home) and not any(os.path.lexists(p / "STOP") for p in (BASE, path.parent)), "STOP")
    for folder in (BASE, path.parent):
        if os.path.lexists(folder):
            need(folder.is_dir() and folder.resolve(strict=True) == folder and
                 not folder.lstat().st_file_attributes & 1024, "indirect layout")


def install(home):
    """Create separately from the job profile, before the W28 viewer's write confinement."""
    path = BASE / home.name / "research.a2ui.json"
    guard(home, path)
    genie.pin(genie.RUNNER / "test_paired_trial.py",
              "66b0e4405f80d97b705ab780c0082cbf250fdead4d999dae08dbcdf9f9fc70b6")
    from scaffold.runner import test_paired_trial as trusted
    trusted.plain(BASE.parent)
    for folder in (BASE, path.parent):
        guard(home, path)
        if not folder.exists():
            try:
                trusted.create_home(folder)
            except AssertionError:
                if not folder.exists():
                    raise
        trusted.plain(folder)
    guard(home, path)
    if not os.path.lexists(path):
        raw = docs.encode(messages())
        validate(raw)
        temp = path.parent / ("new-" + secrets.token_hex(12))
        with temp.open("xb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        guard(home, path)
        try:
            temp.rename(path)  # Windows refuses an existing destination.
        except FileExistsError:
            need(docs.read(temp) == raw, "changed pending file")
            temp.unlink()
    validate(docs.read(path, LIMIT))
    return path


def commands(local, recipe, state, job):
    prefix = "genie.py " + ("local " if local else "")
    items = ["desk", "status"]
    if state == "READY":
        items += ["submit " + recipe, "drain"]
    elif state == "HELD":
        items += ["resume " + job]
    elif state in {"QUEUED", "CLAIMED", "STAGED"}:
        items += ["hold " + job, "restart"]
    elif state == "ACCEPTED":
        items += ["open " + job]
    return [prefix + item for item in items]


def resources(home):
    values = {"cpu": round(time.process_time(), 2), "disk": None, "ram": None}
    try:
        values["disk"] = round(shutil.disk_usage(home).free / (1 << 30), 1)
        import psutil
        values["ram"] = round(psutil.virtual_memory().available / (1 << 30), 1)
    except (OSError, ImportError):
        pass
    return values


def diagnostics(journey, job, result):
    """Extract only bounded, known fields after W28 reopen. Never forward receipt content wholesale."""
    raw = docs.read(journey.home / job / "saved/receipt.json")
    rec = journey.get(job)
    need(rec["state"] == "ACCEPTED" and rec["committed"] and docs.sha(raw) == rec["proposal"]["digest"],
         "changed delivery")
    receipt = json.loads(raw)
    app = receipt["application"]
    need(receipt["work_id"] == job and receipt["artifact"] == result["artifact"]
         and app == rec["spec"]["application"] and re.fullmatch("[0-9a-f]{64}", app)
         and receipt["routes_used"] == [docs.TOOL, "HIVE-049", "HIVE-023"]
         and receipt["usage"]["model_calls"] == 0, "unexpected receipt")
    return dict(application=app, tools=receipt["routes_used"], calls=0, input_tokens=None, output_tokens=None)


def snapshot(journey, path, recipe):
    """Produce a bounded view. Never expose raw status, errors, receipts, tokens or paths outside D1."""
    need(recipe in docs.SOURCES, "unknown report")
    home = journey.home
    guard(home, path)
    order = validate(docs.read(path, LIMIT))
    view = dict(title=docs.TITLES[recipe], order=order, state="UNAVAILABLE", job=None, step=None, attempts=None,
                scope="D1 approved" if journey.local else "Fixture",
                resources=resources(home), receipt=None, sources=[], preview=[], commands=[], message="Access unavailable. Check the local desk.")
    try:
        genie.safe_tree(home)
        need(docs.read(home / "policy.yaml") == b"policy_version: 1\n", "policy unavailable")
        # Use the same native W28 interfaces as the CLI. No store clone, queue drain or DBOS connection.
        rows = genie.command(journey, ["status"])
        found = [row for row in rows if row["recipe"] == recipe]
        if found:
            row, = found
            state, job = row["state"], row["job"]
            need(state in {"QUEUED","CLAIMED","STAGED","HELD","CANCELLED","WITHDRAWN","ACCEPTED","PARKED"}
                 and re.fullmatch("wo-[0-9a-f]{16}", job) and type(row["step"]) is int and 0 <= row["step"] <= 2
                 and type(row["attempts"]) is int and 0 <= row["attempts"] <= 3, "unknown status")
            view.update(job=job, step=row["step"], attempts=row["attempts"])
        else:
            state, job = "READY", None
        if state in {"WITHDRAWN", "CANCELLED"}:
            view.update(state=state, message="Access revoked. This request is closed.")
            return view
        sources = []
        for spec in docs.SOURCES[recipe]:
            docs.source(spec)
            sources.append(dict(path=spec[0], digest=spec[1], query=spec[2]))
        passages, receipt = [], None
        if state == "ACCEPTED":
            result = genie.command(journey, ["open", job])
            need(result["job"] == job and result["artifact"] == row["digest"], "changed result")
            receipt = diagnostics(journey, job, result)
            passages = result["passages"]
        guard(home, path)
        need(validate(docs.read(path, LIMIT)) == order and docs.read(home / "policy.yaml") == b"policy_version: 1\n",
             "view changed")
        message = {"ACCEPTED": "Verified Markdown and HTML", "READY": "Make this report on the local desk.",
                   "HELD": "On hold. Resume from the desk.", "PARKED": "Stopped. Inspect the desk before retrying."}
        view.update(state=state, sources=sources, preview=passages, receipt=receipt, commands=commands(journey.local, recipe, state, job),
                    message=message.get(state, "No verified report yet. Check progress on the desk."))
    except Exception:
        # Availability errors are data, never browser diagnostics or stale document contents.
        pass
    return view
