"""Local profile exports, safe community-pack drafts and bounded control receipts.

The job API never has a live profile or signing grant. Only Circles and the
coordinator own publishing, entitlement and consumption decisions.
"""
from __future__ import annotations

from dataclasses import asdict
from html import escape
from io import BytesIO
from pathlib import PurePosixPath
import re
import secrets
from zipfile import ZipFile, ZipInfo

from .core import Blocked
from .knowledge_base import (canonical, evidence, execute, family, fingerprint, fixture, restrict,
                             run_recipe, sample_cases, sample_plan, sha, transform)
from .office_tools_learning import _page
from .productivity_base import (digest, entries, integer, key, load, read, records,
                                require, source, text, tools, write)
from .productivity_personal import _secret, offset_time

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
SPECS = {
    581: ("show a task timeline|inspect a task run", "Display role, tools and state from a selected hashed task export. Live updates require the authenticated desk."),
    582: ("estimate task costs|compare measured task usage", "Provided usage counts, local rate card and explicit uncertainty bounds. No billing."),
    583: ("pause a local run|resume a staged run|cancel a local run", "Pause, resume or cancel a copied local normalization workflow with checked checkpoints. Cannot change live tasks."),
    584: ("explain a routing decision|why was this tool selected", "Describe only explicit recorded constraints in an exported decision. No retrospective inference."),
    585: ("search available capabilities|search the tool catalog", "Read the local catalog at request time. Only operation bindings are listed. Device health and execution need separate checks."),
    586: ("record an explicit display preference|edit formatting preferences", "Local, explicit formatting, brevity or reduced-motion edits in a versioned draft. No profile writes or inference."),
    587: ("format a response with my settings|apply formatting preferences", "Apply an explicit saved formatting preference to approved text. No content inference."),
    588: ("export preferences|reset a preference draft", "Export or clear a copy of the current profile's formatting settings. Core and live profiles remain unchanged."),
    589: ("create a private project workspace|archive private project notes", "Encrypted local text project with a separately provisioned project key. No external sync or key recovery."),
    590: ("make accessible agent controls|prepare reader controls", "Keyboard and screen-reader markup plus exact offline command transcripts for a local disclosure panel. No live app control."),
    591: ("stage a theme pack|preview a new theme", "Validate and stage a static M61 cover and a fallback. No permission change or active installation."),
    592: ("customize a persona|change an agent display name", "Cosmetic presentation profile with fixed role and authority digest. No new grants or agent memory."),
    593: ("quarantine a community skill|inspect a skill manifest", "Import a closed-schema, declarative text transform into local quarantine. No scripts, installation or activation."),
    594: ("package a tested skill|prepare a community pack", "Build an unsigned, reproducible local review archive with replay results and declared license. No network publishing or signing."),
    595: ("compare skill revisions|check pack regressions", "Replay two versions of the same declarative skill against a fixed test set. No installation."),
    596: ("catch me up on activity|summarize changes since my last visit", "Filter a supplied event receipt by exact scope, event sequence and last-seen time. No private Store scan."),
    597: ("check progression eligibility|audit task rewards", "Replay, duplicate and synthetic-claim checks on supplied receipts. No real points. Only the authenticated Circles transaction awards activity."),
    598: ("audit author attribution|check pack authorship", "Quarantine unattributed pack claims. The platform lacks an admitted author trust root. Never awards credit based on caller assertions."),
    599: ("estimate community pack cost|estimate creator shares", "Local integer-cent scenario under the supplied terms and usage. No payments, quotes, credits or promises."),
    600: ("test a reversible pack installation|rehearse pack revocation", "Stage and remove a declarative skill in a disposable local copy. No active install, registry mutation or unsigned trust."),
}


def _timeline(d, root):
    run = evidence(root, d["run"])
    require(key(run["id"]) == d["run_id"] and key(run["scope"]) == d["scope"])
    status = "queued"
    history = []
    transitions = {"queued": {"running","cancelled"}, "running": {"running","done","paused","cancelled","failed"},
                   "paused": {"running","cancelled"}}
    for i, event in enumerate(records(run["events"],"seq state role at",300),1):
        require(integer(event["seq"],1) == i and event["state"] in transitions.get(status,set()))
        stamp = offset_time(event["at"])
        if history:
            require(stamp >= offset_time(history[-1]["at"]))
        status = event["state"]
        role = key(event["role"])
        tool = key(event["tool"]) if "tool" in event else None
        history.append({"at":stamp.isoformat(), "role":role,"tool":tool,"state":status,"sequence":i})
    require(status == run["state"])
    return {"run":run["id"],"state":status,"timeline":history,"receipt_digest":d["run"]["sha256"],"live":False}


def _usage(d,root):
    usage = evidence(root,d["usage"])
    require(key(usage["task"]) == d["task"] and key(usage["rate_id"]) == d["rate_id"])
    low = integer(d["minimum_units"],0,10**9)
    high = integer(d["maximum_units"],low,10**9)
    actual = integer(usage["units"],0,10**9)
    rate = integer(d["microcents_per_unit"],0,10**9)
    return {"task":d["task"],"rate_id":d["rate_id"],"rate_microcents":rate,
            "estimate_microcents":[low*rate,high*rate],"actual_units":actual,"measured_microcents":actual*rate,
            "inside_estimate":low <= actual <= high,"charged":False}


def _run_control(d,root):
    checkpoint = evidence(root,d["run"])
    if d.get("scope") != "job_copy" or d.get("approved") is not True:
        raise Blocked("Control only the explicitly approved workflow copy. Live controls require the authenticated desk.")
    require(key(checkpoint["owner"]) == d["owner"] and key(checkpoint["id"]) == d["run_id"])
    state = checkpoint["state"]
    transitions = {"running":{"pause":"paused","cancel":"cancelled"},"paused":{"resume":"running","cancel":"cancelled"}}
    op = d["transition"]
    require(op in transitions.get(state,{}), "This transition is unavailable or the run is terminal.")
    plan, raw = checkpoint["plan"], text(checkpoint["input"],1600,multiline=True)
    done = len(entries(checkpoint["trace"]["events"],23,empty=True))
    old = execute(plan, raw, count=done)
    require(old == checkpoint["trace"] and old["remaining"] > 0)
    updated = transitions[state][op]
    new = execute(plan,raw,count=done+1) if op=="resume" else old
    if new["remaining"] == 0:
        updated = "done"
    sequence = integer(checkpoint["revision"],0,10000)+1
    row = {"owner":key(d["owner"]),"id":key(d["run_id"]),"plan":plan,"input":raw,
           "state":updated,"trace":new,"revision":sequence}
    return {"transition":op,"before":state,"after":updated,"job_copy":True,"revision":sequence,
            "checkpoint":new["checkpoint"]}, {f"control-{sequence}.json":canonical(row)}


def _route(d,root):
    record = evidence(root,d["decision"])
    require(key(record["id"]) == d["decision_id"])
    options = records(record["choices"], "id eligible reasons", 32, unique="id")
    reasons = {"offline":"Available offline", "format":"Supports the supplied format", "cost":"Inside the cost limit",
               "exact":"Exact action match", "policy":"Allowed by the recorded policy", "unavailable":"Unavailable at evaluation"}
    selected = next((r for r in options if r["id"] == record["selected"]),None)
    require(selected and selected["eligible"] is True)
    labels = [reasons[key(r)] for r in entries(selected["reasons"],8)]
    return {"selected":selected["id"],"reasons":labels,"evidence":d["decision"]["sha256"],
            "explanation":selected["id"]+" — "+", ".join(labels)}


def _catalog(d):
    from scaffold.adapters_factory.catalog_registry import search_verified_catalog
    query, family_name = text(d["query"],100), d.get("family")
    if family_name is not None:
        text(family_name,150)
    rows = search_verified_catalog(query,family=family_name)
    selected = []
    for row in rows:
        if row.get("operation") is True and row.get("verification") == "binding_only":
            selected.append({k:row[k] for k in ("id","capability","family","scope","limits","aliases","verification")})
    return {"results":selected,"query":query,"unlinked_omitted":len(rows)-len(selected),
            "runtime_tested":False,"count":len(selected)}


def _preference(name,value):
    if name == "formatting":
        require(value in ("markdown","plain"))
    elif name == "brevity":
        require(value in ("short","normal","detailed"))
    else:
        require(name=="reduced_motion" and type(value) is bool)
    return value


def _history(scope, previous):
    require(previous["scope"] == scope)
    tracks = records(previous["history"],"seq field action source at",200,empty=True)
    current = {}
    last = None
    for i,row in enumerate(tracks,1):
        require(integer(row["seq"],1)==i and row["source"]=="explicit")
        stamp = offset_time(row["at"])
        require(last is None or stamp >= last)
        last, field = stamp,key(row["field"])
        if row["action"] == "set":
            require(set(row) == {"seq","action","field","source","at","value"})
            current[field] = _preference(field,row["value"])
        else:
            require(set(row) == {"seq","action","field","source","at"} and row["action"]=="revoke" and field in current)
            del current[field]
    return current


def _preferences(n,d,root):
    scope = key(d["scope"])
    previous = evidence(root,d["preferences"]) if "preferences" in d else {"scope":scope,"history":[]}
    current = _history(scope,previous)
    if n == 586:
        require(d["source"]=="explicit")
        event = {"seq":len(previous["history"])+1,"action":d["action"],"field":d["field"],"at":d["at"],"source":"explicit"}
        if d["action"]=="set":
            event["value"] = d["value"]
        result = {"scope":scope,"history":[*previous["history"],event]}
        result["current"] = _history(scope,result)
        return result, {}
    if n == 587:
        lines = [text(v,600) for v in entries(d["lines"],200)]
        fmt = current.get("formatting","plain")
        if fmt=="markdown":
            body = "\n".join("- "+re.sub(r"([\\\x60*_\[\]{}()#+.!<>|~\-])",r"\\\1",line) for line in lines)
        else:
            body = "\n".join(lines)
        return {"scope":scope,"formatting":fmt,"line_count":len(lines),"input_sha256":fingerprint(lines)}, {
            "formatted.md" if fmt=="markdown" else "formatted.txt":body}
    require(d["action"] in ("export","reset"))
    cleared = d["action"] == "reset"
    result = {"scope":scope,"history":[] if cleared else previous["history"],"current":{} if cleared else current}
    return {"scope":scope,"action":d["action"],"changed_live_profile":False}, {"preferences.json":canonical(result)}


def _project_data(d,root):
    restrict(d)
    if d.get("approved") is not True:
        raise Blocked("Confirm the selected project data before creating an encrypted archive.")
    docs = {}
    for name in entries(d["files"],32):
        require(name not in docs)
        content = source(root,name,(".txt",".md"),100_000).read_bytes()
        docs[name] = {"body":text(content.decode("utf-8"),100000,multiline=True),"sha256":sha(content)}
    return canonical({"project":key(d["project"]),"documents":docs})


def _vault(n,d,root):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if d.get("mode") == "restore":
        from .office_tools_files import _copy
        return {"files":_copy(root,_restore_project(d,root))}
    require(d.get("mode","pack") == "pack")
    plaintext = _project_data(d,root)
    key_bytes = _secret(root,d)
    nonce = secrets.token_bytes(12)
    cipher = AESGCM(key_bytes).encrypt(nonce,plaintext,b"HIVE-project-v1")
    return {"files":[write(root,"project.enc",nonce+cipher)]}


def _check_vault(n,d,out,root):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if d.get("mode") == "restore":
        restored = _restore_project(d,root)
        return out["files"] == list(restored) and all(source(root,k).read_bytes() == v for k,v in restored.items())
    raw = source(root,out["files"][0]).read_bytes()
    payload = AESGCM(_secret(root,d)).decrypt(raw[:12],raw[12:],b"HIVE-project-v1")
    return out["files"] == ["project.enc"] and payload == _project_data(d,root)


def _restore_project(d,root):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from scaffold.coordinator.f17_http import parse_strict_json
    from .office_tools_files import _names
    restrict(d)
    if d.get("approved") is not True:
        raise Blocked("Approve recovery of the selected local project first.")
    path = source(root,d["archive"],(".enc",))
    require(digest(path) == d["sha256"], "The encrypted project differs from the expected archive.")
    raw = path.read_bytes()
    try:
        plain = AESGCM(_secret(root,d)).decrypt(raw[:12],raw[12:],b"HIVE-project-v1")
    except InvalidTag:
        raise ValueError("The supplied key cannot authenticate this project.") from None
    payload = parse_strict_json(plain)
    require(payload["project"] == key(d["project"]), "This archive belongs to another project.")
    files = payload["documents"]
    names = _names(root,list(files),{".txt",".md"})
    require(len(names) <= 32)
    restored = {}
    for name in names:
        body = text(files[name]["body"],100000,multiline=True).encode()
        require(sha(body) == files[name]["sha256"])
        restored["restored/" + name] = body
    return restored


def _controls(d):
    names = {"details":"Show task details","usage":"Show measured usage","history":"Show task history"}
    panels, active = [], None
    if "transcript" in d:
        if d.get("consent") is not True:
            raise Blocked("Use only an approved control transcript.")
        transcript = text(d["transcript"],80).casefold().strip().removesuffix(".")
        active = next((k for k,v in names.items() if v.lower() == transcript),None)
        require(active,"The spoken label is not an available control.")
    controls = records(d["controls"],"id content",3,unique="id")
    require(active is None or active in {c["id"] for c in controls})
    for row in controls:
        ident = row["id"]
        attr = " open" if active==ident else ""
        panels.append(f'<details{attr}><summary>{escape(names[ident])}</summary><p>{escape(text(row["content"],800))}</p></details>')
    return {"selected":active,"count":len(panels),"actions_performed":[]}, {"controls.html":_page("Task controls","".join(panels))}


def _theme(d,root):
    from scaffold.stage6.covers import BUILTIN_COVERS, cover_digest, validate_cover_spec
    theme = validate_cover_spec(evidence(root,d["cover"]))
    fallback = validate_cover_spec(BUILTIN_COVERS["calm-slate"])
    return {"id":theme["id"],"cover_sha256":cover_digest(theme),"fallback_id":fallback["id"],
            "permission_digest":fingerprint([]),"activated":False}, {
        "staged-cover.json":canonical(theme),"fallback.json":canonical(fallback)}


def _persona(d):
    require(set(d)=={"role","name","tone"} and key(d["role"]) in ("make","plan","research","do"))
    require(re.fullmatch(r"[A-Za-z][A-Za-z -]{0,39}",text(d["name"],40)) and d["tone"] in ("neutral","friendly","formal"))
    lock = fingerprint({"role":d["role"],"grants":[]})
    return {"display_name":d["name"],"role":d["role"],"tone":d["tone"],"authority_before":lock,
            "authority_after":lock,"activated":False}


def _pack(root, ref):
    if PurePosixPath(ref["file"]).suffix.lower() == ".zip":
        # Review bundles made by HIVE-594 are inert. A valid manifest proves
        # internal consistency, never an author's identity or a right to run.
        from scaffold.coordinator.f17_http import parse_strict_json
        from .office_tools_files import _unpack
        require(set(ref) == {"file","sha256"} and digest(source(root,ref["file"])) == ref["sha256"])
        bundle = _unpack(root,ref["file"],{".txt",".json"})
        require(set(bundle) == {"manifest.json","skill.json","LICENSE.txt"})
        spec = parse_strict_json(bundle["skill.json"])
        manifest = parse_strict_json(bundle["manifest.json"])
        require(set(manifest) == {"id","version","license","author_claim","spec_sha256","verified_cases","published","signed"})
        require(manifest["signed"] is False and manifest["published"] is False)
        require(manifest["spec_sha256"] == fingerprint(spec)
                and all(manifest[k] == spec[k] for k in ("id","license","version","author_claim"))
                and spec["license"] in bundle["LICENSE.txt"].decode("utf-8"), "The review bundle is inconsistent.")
    else:
        spec = evidence(root,ref)
    require(set(spec) == {"format","id","version","license","author_claim","recipe","permissions"})
    require(spec["format"]=="hive.text-transform.1" and spec["permissions"]==[] and
            spec["license"] in ("MIT","Apache-2.0","CC0-1.0","BSD-3-Clause"))
    key(spec["id"])
    key(spec["author_claim"])
    integer(spec["version"],1,100000)
    clean = transform(spec["recipe"])
    require(clean["id"] == spec["id"])
    return spec


def _test_pack(spec, tests):
    checks = []
    for row in records(tests,"id input expected",100,unique="id"):
        raw = text(row["input"],800)
        result = run_recipe(spec["recipe"],raw)
        checks.append({"case":row["id"],"passed":result == text(row["expected"],800),
                       "input_digest":fingerprint(raw),"output_digest":fingerprint(result)})
    return checks


def _bundle(root,d):
    spec = _pack(root,d["pack"])
    if d.get("redistribution_authorized") is not True:
        raise Blocked("Confirm redistribution rights to prepare a local review bundle.")
    cases = evidence(root,d["tests"])["cases"]
    checks = _test_pack(spec,cases)
    require(len(checks) >= 2 and all(x["passed"] for x in checks), "The pack must pass multiple replayable test cases.")
    rights = text(d["license_notice"],3000,multiline=True)
    require(spec["license"] in rights)
    manifest = {"id":spec["id"],"version":spec["version"],"license":spec["license"],
                "author_claim":spec["author_claim"],"spec_sha256":fingerprint(spec),
                "verified_cases":checks,"published":False,"signed":False}
    payload = {"manifest.json":canonical(manifest),"skill.json":canonical(spec),"LICENSE.txt":rights.encode()}
    buf = BytesIO()
    with ZipFile(buf,"w") as z:
        for name,data in payload.items():
            entry = ZipInfo(name,date_time=(1980,1,1,0,0,0))
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            z.writestr(entry,data)
    return manifest, {"skill-review.zip":buf.getvalue()}


def _pack_review(n,d,root):
    spec = _pack(root,d["pack"])
    token = fingerprint(spec)
    if n == 593:
        return {"id":spec["id"],"candidate_sha256":token,"status":"quarantined",
                "author_trusted":False,"activated":False}, {"quarantined.json":canonical(spec)}
    if n == 598:
        # A self-supplied name, hash, key or verification flag is never an author authority.
        if d.get("require_verified"):
            raise Blocked("No admitted pack-author trust roots or offline cosign verification records are available.")
        return {"id":spec["id"],"pack_sha256":token,"unverified_claim":spec["author_claim"],
                "verified_author":None,"credit":0,"status":"unverified",
                "reason":"An admitted pack-author trust root and verified signature are required."}, {}
    cases = evidence(root,d["tests"])["cases"]
    results = _test_pack(spec,cases)
    if n == 595:
        old = _pack(root,d["older"])
        require(old["id"]==spec["id"] and old["version"] < spec["version"])
        before = _test_pack(old,cases)
        diffs = [k for k in sorted(spec) if spec[k] != old[k]]
        return {"before":fingerprint(old),"after":token,"changes":diffs,
                "regressions":[a["case"] for a,b in zip(before,results) if a["passed"] and not b["passed"]],
                "fixed":[a["case"] for a,b in zip(before,results) if not a["passed"] and b["passed"]],
                "permissions_changed":old["permissions"] != spec["permissions"]}, {}
    if d.get("approved_draft") is not True:
        raise Blocked("Approve a disposable installation rehearsal first.")
    require(all(r["passed"] for r in results))
    previous = {key(k):text(v,64) for k,v in d["previous"].items()}
    require(spec["id"] not in previous and all(re.fullmatch("[a-f0-9]{64}",v) for v in previous.values()))
    staged = {**previous,spec["id"]:token}
    restored = {k:v for k,v in staged.items() if k != spec["id"]}
    return {"before":fingerprint(previous),"staged":fingerprint(staged),"after_revoke":fingerprint(restored),
            "permissions":[],"activated":False,"tests":results}, {
            "staged-index.json":canonical(staged),"revoked-index.json":canonical(restored)}


def _digest(d,root):
    last = offset_time(d["last_seen"])
    end = offset_time(d["as_of"])
    require(last <= end)
    events = evidence(root,d["events"])["events"]
    results = []
    previous = 0
    for row in records(events,"id seq at scope type subject",500,unique="id",empty=True):
        seq = integer(row["seq"],previous+1,10**9)
        previous = seq
        stamp = offset_time(row["at"])
        if key(row["scope"]) != d["scope"] or not last < stamp <= end:
            continue
        require(row["type"] in ("completed","changed","reverted","promoted","rejected","revoked"))
        results.append({"event":row["id"],"seq":seq,"at":stamp.isoformat(),"type":row["type"],"subject":key(row["subject"])})
    return {"events":results,"source_sha256":d["events"]["sha256"],"count":len(results)}


def _progress(d,root):
    if d.get("award") or d.get("grant_points"):
        raise Blocked("Only authenticated completed tasks in Circles can receive real activity credit.")
    receipts = evidence(root,d["receipts"])["runs"]
    seen = set()
    rows = []
    for row in records(receipts,"task trace plan input expected actor verifier origin",160):
        task = key(row["task"])
        signature = fingerprint([row["actor"],row["plan"],row["input"],row["trace"]])
        if row["origin"] != "user":
            reason = "practice_or_synthetic"
        elif key(row["actor"]) == key(row["verifier"]):
            reason = "self_review"
        elif row["actor"] != key(d["actor"]):
            reason = "wrong_actor"
        elif task in seen or signature in seen:
            reason = "duplicate"
        else:
            replay = execute(row["plan"],row["input"])
            if row["trace"] != replay or replay["result"] != row["expected"]:
                reason = "failed_replay"
            else:
                seen.update((task,signature))
                reason = "requires_authenticated_completion"
        rows.append({"task":task,"reason":reason,"points":0})
    return {"checks":rows,"total_awarded":0,"live_ledger_changed":False}


def _cost(d):
    from scaffold.coordinator.community_packs import preview_credits
    seconds = integer(d["measured_seconds"],1,86400)
    rate = integer(d["microcents_per_second"],0,10**9)
    usage = integer(d["runs"],1,100000)
    if d.get("scope") == "compute_only":
        require(set(d) == {"scope", "measured_seconds", "microcents_per_second", "runs"})
        return {"scope": "compute_only", "compute_microcents": seconds * rate * usage,
                "assumptions": {"seconds_per_run": seconds, "runs": usage, "microcents_per_second": rate},
                "scenario_only": True, "charged": False}
    plan = d["scenario"]
    allowed = {"bundle_id","bundle_type","purchase_id","items","purchased_at","gross_cents",
               "processor_fee_cents","mandatory_taxes_cents","awarded","roll_count","payout_split_bps"}
    require(type(plan) is dict and set(plan) <= allowed)
    credits = preview_credits(**{**plan,"awarded":tuple(plan.get("awarded",()))})
    return {"compute_microcents":seconds*rate*usage,"assumptions":{"seconds_per_run":seconds,"runs":usage,"microcents_per_second":rate},
            "shares":[{**asdict(c),"item_ids":list(c.item_ids)} for c in credits],
            "net_cents":sum(c.creator_share_cents for c in credits),"scenario_only":True,"charged":False}


def render(n,d,root):
    if n in (581,582,584,596,597):
        return {581:_timeline,582:_usage,584:_route,596:_digest,597:_progress}[n](d,root), {}
    if n == 583:
        return _run_control(d,root)
    if n == 585:
        return _catalog(d), {}
    if n in (586,587,588):
        return _preferences(n,d,root)
    if n == 590:
        return _controls(d)
    if n == 591:
        return _theme(d,root)
    if n == 592:
        return _persona(d), {}
    if n in (593,595,598,600):
        return _pack_review(n,d,root)
    if n == 594:
        return _bundle(root,d)
    return _cost(d), {}


def verify(n,d,row,extra,root):
    if n == 581:
        return row["timeline"][-1]["state"] == row["state"] and not row["live"]
    if n == 582:
        return row["actual_units"]*row["rate_microcents"] == row["measured_microcents"] and not row["charged"]
    if n == 583:
        current = load(root,extra[0])
        return current["state"] == row["after"] and current["trace"]["checkpoint"] == row["checkpoint"]
    if n == 584:
        return row["selected"] == evidence(root,d["decision"])["selected"] and bool(row["reasons"])
    if n == 585:
        return (len(row["results"]) == row["count"] and not row["runtime_tested"]
                and all(r["verification"] == "binding_only" and r["scope"] in ("full","bounded") for r in row["results"]))
    if n == 586:
        return _history(d["scope"],row) == row["current"]
    if n == 587:
        return row["line_count"] == len(read(root,extra[0]).splitlines())
    if n == 588:
        return load(root,extra[0])["scope"] == d["scope"] and not row["changed_live_profile"]
    if n == 590:
        return read(root,extra[0]).count("<summary>") == len(d["controls"])
    if n == 591:
        from scaffold.stage6.covers import cover_digest
        return cover_digest(load(root,extra[0])) == row["cover_sha256"] and not row["activated"]
    if n == 592:
        return row["authority_before"] == row["authority_after"] and not row["activated"]
    if n == 593:
        return fingerprint(load(root,extra[0])) == row["candidate_sha256"] and not row["activated"]
    if n == 594:
        with ZipFile(source(root,extra[0])) as archive:
            return (archive.testzip() is None and archive.read("manifest.json") == canonical(row)
                    and sha(archive.read("skill.json")) == row["spec_sha256"] and not row["published"])
    if n == 595:
        return not set(row["regressions"]).intersection(row["fixed"]) and not row["permissions_changed"]
    if n == 596:
        return row["count"] == len(row["events"]) and all(offset_time(e["at"]) > offset_time(d["last_seen"]) for e in row["events"])
    if n == 597:
        return row["total_awarded"] == sum(r["points"] for r in row["checks"]) == 0 and not row["live_ledger_changed"]
    if n == 598:
        return not row["credit"] and row["verified_author"] is None
    if n == 599:
        if d.get("scope") == "compute_only":
            return (row["compute_microcents"] == d["measured_seconds"] * d["runs"] * d["microcents_per_second"]
                    and "shares" not in row and "net_cents" not in row and not row["charged"])
        plan = d["scenario"]
        return row["net_cents"] == plan["gross_cents"]-plan["processor_fee_cents"]-plan["mandatory_taxes_cents"] and not row["charged"]
    return (row["before"] == row["after_revoke"] != row["staged"] and not row["activated"]
            and load(root,extra[1]) == d["previous"])


def _sample_pack(version=2):
    return {"id":"short-label","author_claim":"sample-author","format":"hive.text-transform.1",
            "version":version,"license":"CC0-1.0","permissions":[],
            "recipe":{"id":"short-label","params":{"strip":True,"case":"upper","collapse_ws":version==2}}}


def example(n,root):
    at = "2026-04-01T09:00:00Z"
    scope = "draft"
    if n == 581:
        ref = {"id":"t1","state":"done","scope":scope,"events":[
            {"seq":1,"state":"running","role":"maker","tool":"normalize","at":at},
            {"seq":2,"state":"done","role":"reviewer","at":"2026-04-01T09:00:01Z"}]}
        return {"scope":scope,"run_id":"t1","run":fixture(root,"run",ref)}
    if n == 582:
        return {"task":"t1","rate_id":"local","microcents_per_unit":3,"minimum_units":100,"maximum_units":300,
                "usage":fixture(root,"usage",{"task":"t1","rate_id":"local","units":180})}
    if n == 583:
        plan, raw = sample_plan(), sample_cases()[0]["input"]
        run = {"id":"t1","owner":"p1","state":"paused","plan":plan,"input":raw,"revision":1,"trace":execute(plan,raw,count=1)}
        return {"scope":"job_copy","approved":True,"run_id":"t1","owner":"p1","transition":"resume","run":fixture(root,"run",run)}
    if n == 584:
        return {"decision_id":"r1","decision":fixture(root,"route",{"id":"r1","selected":"text","choices":[
            {"id":"text","eligible":True,"reasons":["offline","format"]}]})}
    if n == 585:
        return {"query":"HIVE-001"}
    if n == 586:
        return {"scope":scope,"action":"set","field":"brevity","value":"short","source":"explicit","at":at}
    if n in (587,588):
        old = {"scope":scope,"history":[{"seq":1,"action":"set","field":"formatting","value":"markdown","source":"explicit","at":at}]}
        prefs = fixture(root,"saved",old)
        return {"scope":scope,"preferences":prefs,**({"lines":["Review a draft","Store the output"]} if n==587 else {"action":"reset"})}
    if n == 589:
        return {"project":"garden","approved":True,"files":[write(root,"notes.md","A red rose.")],
                "privacy":"encrypted","key_file":write(root,"project.key",secrets.token_bytes(32))}
    if n == 590:
        return {"consent":True,"transcript":"Show task history","controls":[
            {"id":"usage","content":"One approved step."},{"id":"history","content":"Local example completed."}]}
    if n == 591:
        from scaffold.stage6.covers import BUILTIN_COVERS
        name = next((k for k in BUILTIN_COVERS if k != "calm-slate"), "calm-slate")
        return {"cover":fixture(root,"cover",BUILTIN_COVERS[name])}
    if n == 592:
        return {"role":"make","name":"Studio assistant","tone":"friendly"}
    if n in (593,594,595,598,600):
        result = {"pack":fixture(root,"pack",_sample_pack())}
        if n in (594,595,600):
            result["tests"] = fixture(root,"tests",{"cases":sample_cases()})
        if n == 594:
            result.update(redistribution_authorized=True,license_notice="CC0-1.0 — original sample transform for local testing.")
        if n == 595:
            result["older"] = fixture(root,"old",_sample_pack(1))
        if n == 600:
            result.update(previous={"existing":fingerprint("prior")},approved_draft=True)
        return result
    if n == 596:
        events = [{"seq":1,"id":"e1","scope":scope,"at":at,"type":"completed","subject":"test"},
                  {"seq":2,"id":"e2","scope":scope,"at":"2026-04-01T10:00:00Z","type":"changed","subject":"draft"}]
        return {"scope":scope,"last_seen":at,"as_of":"2026-04-01T11:00:00Z","events":fixture(root,"activity",{"events":events})}
    if n == 597:
        example = sample_cases()[0]
        r = {**example,"task":"t1","actor":"p1","verifier":"reviewer","origin":"synthetic","plan":sample_plan(),
             "trace":execute(sample_plan(),example["input"])}
        return {"actor":"p1","receipts":fixture(root,"receipts",{"runs":[r]})}
    hypothetical_item = {"item_id":"s1","type":"tool","tier":"store","creator_id":"creator","version":"1",
                         "vetted":True,"opted_in":True,"payout_verified":True,"license_verified":True,
                         "content_hash":"sha256:"+fingerprint(_sample_pack())}
    return {"measured_seconds":15,"microcents_per_second":120,"runs":20,"scenario":{
        "bundle_id":"example","bundle_type":"tool_bundle","purchase_id":"example-only","items":[hypothetical_item],
        "purchased_at":1_700_000_000_000,"gross_cents":1000,"processor_fee_cents":40,"mandatory_taxes_cents":60}}


TOOLS = sorted([
    *family({k: v for k, v in SPECS.items() if k != 589}, render, example, verify),
    *tools({589: SPECS[589]}, _vault, example, _check_vault),
], key=lambda tool: tool.number)
