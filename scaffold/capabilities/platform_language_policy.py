"""Read-only artifact checks and explicitly bounded policy rehearsals."""
from __future__ import annotations

import re

from .media_language import ActionError, _ext, _int
from .media_language_program import _fixed, _rows
from .media_language_scene import _pieces
from .platform_language import _KEY, _authorized, _file
from .platform_language_flow import _HOST, _labels

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def _artifact(raw, names, kinds, confirmed):
    if re.fullmatch(r"(?:check|verify) (?:the )?read[- ]only file scope for (?:this |my |the )?(?:selected|approved) file",raw,re.I):
        file = _file(names,kinds,{"txt","csv","json","png","wav"},"TXT, CSV, JSON, PNG or WAV file")
        if not re.fullmatch(_KEY,file):
            raise ActionError("Use a short filename with letters, numbers, hyphens, underscores or periods.")
        return 541, {"authorized":_authorized(confirmed),"file":file,"allow":[file]}
    if m := re.fullmatch(r"(?:compare|check|review) (?:my |the )?dependency inventory against "
                         r"(?:my |the )?offline advisories (?:with|allowing) licenses (.+)",raw,re.I):
        if len(names)!=2 or kinds!={"json"}:
            raise ActionError("Select the component inventory JSON first and the supplied advisory JSON second.")
        return 548, {"authorized":_authorized(confirmed),"inventory":names[0],"advisories":names[1],"licenses":_labels(m[1])}
    if m := re.fullmatch(r"(?:check|verify) (?:the )?detached ed25519 signature (?:for|with) artifact sha-?256 "
                         r"([a-f0-9]{64}) and trusted public key sha-?256 ([a-f0-9]{64})",raw,re.I):
        if len(names)!=3 or _ext(names[0]) not in {"bin","txt","zip","whl"} or [_ext(n) for n in names[1:]]!=["pub","sig"]:
            raise ActionError("Choose the artifact, raw public key (.pub) and detached signature (.sig) in that order.")
        return 549, {"authorized":_authorized(confirmed),"artifact":names[0],"public_key":names[1],"signature":names[2],
                     "sha256":m[1].lower(),"trusted_key_sha256":m[2].lower()}
    if re.fullmatch(r"(?:inspect|review|check) (?:this |my |the )?(?:offline )?(?:zip|package) metadata "
                    r"(?:without extraction|for quarantine|in isolation)",raw,re.I):
        return 550, {"authorized":_authorized(confirmed),"bundle":_file(names,kinds,{"zip"},"ZIP package")}
    if re.fullmatch(r"(?:check|verify|inspect) (?:the |my )?(?:local )?(?:source lineage|artifact provenance) "
                    r"(?:using|from) (?:my |the )?manifest and (?:selected )?(?:sources|assets|files)",raw,re.I):
        if len(names)<2 or _ext(names[0])!="json" or not kinds<={"json","csv","txt","png","wav","mp4"}:
            raise ActionError("Select a lineage manifest JSON first, followed by the assets it describes.")
        return 556, {"authorized":_authorized(confirmed),"manifest":names[0]}


def _permissions(raw, confirmed):
    if m := re.fullmatch(r"(?:check|review|verify) (?:a |the )?declared https redirect chain (.+?) "
                         r"against approved hosts (.+)",raw,re.I):
        def hosts(text):
            values = _pieces(text,12)
            if not all(v.isascii() and len(v)<=253 and re.fullmatch(_HOST,v,re.I) for v in values):
                raise ActionError("Supply plain HTTPS hostnames without a path, port, credentials or query.")
            return ["https://"+v.lower() for v in values]
        return 542, {"origins":hosts(m[2]),"chain":hosts(m[1])}
    if m := re.fullmatch(rf"(?:check|review) (?:the )?(draft|simulate|stage) phase for local action label ({_KEY})",raw,re.I):
        data = {"mode":m[1].lower(),"action":m[2]}
        if data["mode"]=="stage":
            data["authorized"]=_authorized(confirmed)
        return 543, data
    scope = rf"({_KEY}) for ({_KEY}) (?:with )?(\d+) units?"
    if m := re.fullmatch(rf"(?:check|compare) (?:a )?synthetic approval {scope} (?:with|against) (?:a )?request {scope}",raw,re.I):
        def claim(name, recipient, units):
            return {"target":name,"recipient":recipient,"units":_int(units,1,10**6,"a proposed amount")}
        return 544, {"fixture":True,"approved":claim(*m.groups()[:3]),"request":claim(*m.groups()[3:])}
    if m := re.fullmatch(rf"(?:simulate|rehearse|test) (?:a )?(?:local )?permission (expiry|revocation) "
                         rf"for scope ({_KEY}) lasting (\d+) seconds?:\s*(.+)",raw,re.I):
        number = 545 if m[1].lower()=="expiry" else 546
        events = []
        for row in _rows(m[4],100):
            entry = _fixed(row,rf"(?:(check|queued) ({_KEY})|revocation) at (\d+)(?:s| seconds?)?",
                           "Give each check, queued request or simulated revocation a time in seconds.")
            event = {"action":entry[1].lower() if entry[1] else "revoke",
                     "at":_int(entry[3],events[-1]["at"] if events else 0,3600,"the next time in seconds")}
            if entry[2]:
                event["scope"]=entry[2]
            events.append(event)
        if any(e["action"]=="revoke" for e in events)!=(number==546):
            raise ActionError("Include a revocation event only in the revocation simulation.")
        return number, {"scope":m[2],"ttl":_int(m[3],1,600,"a permission lifetime in seconds"),"events":events}
    if m := re.fullmatch(r"(?:screen|filter|test) (untrusted|synthetic) display records:\s*(.+)",raw,re.I):
        records = []
        for row in _rows(m[2],100):
            entry = _fixed(row,rf"(?:(count|score) (\d+)|label ({_KEY}))(?: tag ({_KEY}))?",
                           "Choose count or score with an integer, or label with a short identifier. A tag is optional.")
            record = {"kind":entry[1].lower() if entry[1] else "label",
                      "value":_int(entry[2],0,10**9,"an integer") if entry[2] else entry[3]}
            if entry[4]:
                record["tag"]=entry[4]
            records.append(record)
        return (547 if m[1].lower()=="untrusted" else 558), {"records":records}
    if m := re.fullmatch(r"(?:test|replay|simulate) (?:a |the )?(?:manual )?override latch:\s*(.+)",raw,re.I):
        names = {"request":"request","halt":"stop","automatic resume":"auto_resume","human resume":"human_resume"}
        events = _pieces(m[1].lower(),100)
        if "halt" not in events or not set(events)<=names.keys():
            raise ActionError("Rehearse a halt alongside requests, automatic resume or human resume.")
        return 559, {"events":[names[event] for event in events]}


def _privacy(raw):
    if m := re.fullmatch(r"(?:minimize|redact|summarize) (?:my |the )?(?:local )?job timing log:\s*(.+)",raw,re.I):
        events = []
        for row in _rows(m[1],128):
            event = _fixed(row,rf"({_KEY}) (\d+)\s*ms(?: tag ({_KEY}))?",
                           "Give a state and duration in ms. An optional short, non-secret tag will be omitted.")
            events.append({"state":event[1].lower(),"elapsed_ms":_int(event[2],0,86400000,"a duration in ms"),
                           **({"tag":event[3]} if event[3] else {})})
        return 551, {"events":events}
    if m := re.fullmatch(r"(?:compare|review|check) synthetic (?:claims|labels) for (?:conflict|conflicts):\s*(.+)",raw,re.I):
        claims = []
        for row in _rows(m[1],128):
            entry = _fixed(row,rf"({_KEY}) is ({_KEY}) (?:from|in) ({_KEY})",
                           "Give each synthetic attribute, value and source a short label.")
            claims.append({"attribute":entry[1],"value":entry[2],"source":entry[3]})
        return 552, {"synthetic":True,"claims":claims}
    if m := re.fullmatch(r"(?:test|simulate|rehearse) (?:a )?(\d+)[ -]day retention (?:period|rule) "
                         r"(?:on|for) synthetic records after (\d+) days?",raw,re.I):
        return 553, {"synthetic":True,"days":_int(m[1],1,365,"a retention period in days"),
                     "elapsed_days":_int(m[2],0,730,"elapsed days")}
    if m := re.fullmatch(r"(?:review|check|preview) (?:the )?(?:privacy|egress) policy for (?:these )?field labels:\s*(.+)",raw,re.I):
        fields = []
        for row in _pieces(m[1],80):
            entry = _fixed(row,rf"({_KEY}) (P[012])","Give a field label and its classification P0, P1 or P2.")
            if any(f["field"].casefold()==entry[1].casefold() for f in fields):
                raise ActionError("Give each field just one classification.")
            fields.append({"field":entry[1],"class":entry[2].upper()})
        return 554, {"fields":fields}
    if m := re.fullmatch(r"(?:review|check|test) (?:my |the )?workspace exclusions for (?:proposed )?labels:\s*(.+)",raw,re.I):
        labels = _pieces(m[1],64)
        if any(len(label)>180 or not re.fullmatch(rf"{_KEY}(?:/{_KEY}){{0,5}}",label) for label in labels):
            raise ActionError("Use proposed relative labels with short segments, no host paths.")
        return 555, {"proposed":labels}
    if m := re.fullmatch(r"(?:check|review|classify) synthetic partition (?:labels|categories):\s*(.+)",raw,re.I):
        categories = _pieces(m[1].lower(),24)
        if not set(categories)<={"draft","experiment","evaluation","sealed"}:
            raise ActionError("Use only the four synthetic category names draft, experiment, evaluation and sealed.")
        return 557, {"synthetic":True,"partitions":categories}
    if m := re.fullmatch(r"(?:make|write|build|create) (?:a |an )?(?:local )?permission audit trail:\s*(.+)",raw,re.I):
        events = []
        for row in _rows(m[1],128):
            entry = _fixed(row,rf"({_KEY}) (allowed|denied|blocked|deferred) (?:at|during) ({_KEY})",
                           "Supply each operation, decision and stage using short labels.")
            events.append({"operation":entry[1],"verdict":entry[2].lower(),"stage":entry[3]})
        return 560, {"events":events}


def parse(raw, names, kinds, confirmed):
    result = _artifact(raw,names,kinds,confirmed)
    if result or names:
        return result
    return _permissions(raw,confirmed) or _privacy(raw)
