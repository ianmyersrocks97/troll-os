"""Owner-specified plans over labels, approved attachments and declared event metadata."""
from __future__ import annotations

from datetime import datetime
from graphlib import CycleError, TopologicalSorter
import re

from .media_language import ActionError
from .media_language_program import QUOTE, _fixed, _literal, _rows
from .media_language_scene import _pieces
from .platform_language import _ASSETS, _CLOCK, _KEY, _authorized, _file
from .platform_language_flow import _labels

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def _when(value):
    try:
        return datetime.fromisoformat(value.upper()).isoformat()
    except ValueError:
        raise ActionError("Supply a valid date and time including a UTC offset.") from None


def _list(words):
    return [] if words.lower()=="none" else _labels(words)


def _workstation(raw):
    if re.fullmatch(r"(?:check|inspect|verify) (?:the )?hexgenie (?:linux environment|wsl2? distro)",raw,re.I):
        # Same fixed check as the coordinator. No user text becomes a WSL argument.
        from .platform_wsl import REQUEST
        return 232, dict(REQUEST)
    if m := re.fullmatch(r"(?:plan|preview|check) (?:a |my |the )?startup profile with available (.+?)"
                         r";\s*enabled (.+?);\s*desired (.+)",raw,re.I):
        available, enabled = _labels(m[1]),_list(m[2])
        wanted,*links = _rows(m[3],65)
        desired = _list(wanted)
        if not set(desired+enabled)<=set(available):
            raise ActionError("Use only the available service labels in this startup plan.")
        requires = {}
        for line in links:
            pair = _fixed(line,rf"({_KEY}) requires (.+)","List a selected service and the dependencies it requires.")
            deps = _labels(pair[2])
            if pair[1] not in desired or pair[1] in requires or not set(deps)<=set(desired):
                raise ActionError("List each dependency group once and include its services in the desired set.")
            requires[pair[1]]=deps
        try:
            TopologicalSorter(requires).prepare()
        except CycleError:
            raise ActionError("Remove circular startup dependencies.") from None
        return 223, {"available":available,"enabled":enabled,"desired":desired,"requires":requires}
    if m := re.fullmatch(rf"(?:review|reconcile|check) (?:my |the )?offline schedule as of ({_CLOCK}):\s*(.+)",raw,re.I):
        schedule, completed, cancelled = [],[],[]
        for line in _rows(m[2],128):
            entry = _fixed(line,rf"({_KEY}) (?:due|at) ({_CLOCK})(?: (completed|cancelled))?",
                           "Use a job label, scheduled time with UTC offset and optional completed or cancelled status.")
            if any(item["id"].casefold()==entry[1].casefold() for item in schedule):
                raise ActionError("Give each scheduled instance a unique label.")
            schedule.append({"id":entry[1],"at":_when(entry[2])})
            if entry[3]:
                (completed if entry[3].lower()=="completed" else cancelled).append(entry[1])
        return 225, {"as_of":_when(m[1]),"schedule":schedule,"completed":completed,"cancelled":cancelled}
    if m := re.fullmatch(r"(?:check|review|test) (?:the |my )?workspace role matrix:\s*(.+)",raw,re.I):
        roles,accounts,requests = {},{},[]
        for line in _rows(m[1],128):
            if entry := re.fullmatch(rf"role ({_KEY}) permits (.+)",line,re.I):
                if entry[1].casefold() in {r.casefold() for r in roles}:
                    raise ActionError("Use distinct role names.")
                roles[entry[1]]=_list(entry[2])
            elif entry := re.fullmatch(rf"alias ({_KEY}) has role ({_KEY})",line,re.I):
                if entry[1].casefold() in {a.casefold() for a in accounts}:
                    raise ActionError("Use distinct account aliases.")
                accounts[entry[1]]=entry[2]
            else:
                entry = _fixed(line,rf"({_KEY}) requests ({_KEY})",
                               "List role permissions, local aliases and requests using short, non-secret labels.")
                requests.append(list(entry.groups()))
        if (not requests or not set(accounts.values())<=roles.keys()
                or not {account for account,_ in requests}<=accounts.keys()):
            raise ActionError("Declare every requested alias and role. Include at least one request.")
        return 226, {"roles":roles,"accounts":accounts,"requests":requests}
    if m := re.fullmatch(r"(?:check|simulate|test) (?:a |the )?label[- ]only firewall policy with allowed (.+?);"
                         r"\s*cases (.+)",raw,re.I):
        def cases(entries):
            result = []
            for row in _pieces(entries,64):
                item = _fixed(row,rf"(app|guest|local) to ({_KEY})","Use a traffic class and an abstract service label.")
                if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,39}",item[2]):
                    raise ActionError("Use a short service label, without a host or network address.")
                result.append([item[1].lower(),item[2]])
            return result
        return 227, {"allow":[] if m[1].lower()=="none" else cases(m[1]),"cases":cases(m[2])}
    if m := re.fullmatch(r"(?:classify|review|check) (?:my |the )?(?:recorded|exported) connectivity observations:\s*(.+)",raw,re.I):
        rows = []
        for row in _rows(m[1],64):
            item = _fixed(row,r"link (up|down),? name (resolved|unresolved),? service (reachable|unreachable)",
                          "Report the recorded link, name resolution and service states.")
            link,resolved,reachable = item[1].lower()=="up",item[2].lower()=="resolved",item[3].lower()=="reachable"
            if (reachable and not resolved) or (resolved and not link):
                raise ActionError("Choose consistent recorded connection states.")
            rows.append({"link":link,"resolved":resolved,"reachable":reachable})
        return 228, {"observations":rows}
    if m := re.fullmatch(rf"(?:test|check) (?:a |an )?ephemeral (?:synthetic|test) vault entry for scope ({_KEY})",raw,re.I):
        return 234, {"fixture":True,"scope":m[1]}
    if m := re.fullmatch(r"(?:compare|check|review) synthetic service labels declared (.+?) against approved (.+)",raw,re.I):
        def service_labels(entries):
            names = _list(entries.lower())
            if not set(names)<={"calendar","viewer","renderer","notes"}:
                raise ActionError("Only the built-in synthetic calendar, viewer, renderer and notes labels are available.")
            return ["demo-"+s for s in names]
        return 235, {"fixture":True,"declared":service_labels(m[1]),"approved":service_labels(m[2])}
    if m := re.fullmatch(r"(?:compare|check|review) (?:my |the )?configuration flags:\s*baseline (.+?);\s*observed (.+)",raw,re.I):
        def flags(values):
            result = {}
            for row in _pieces(values,64):
                pair = _fixed(row,rf"({_KEY}) (on|off|true|false)","Use a flag name followed by on or off.")
                if pair[1].casefold() in {k.casefold() for k in result}:
                    raise ActionError("List each configuration flag once in each group.")
                result[pair[1]]=pair[2].lower() in ("on","true")
            return result
        return 237, {"baseline":flags(m[1]),"observed":flags(m[2])}
    if m := re.fullmatch(r"(?:use|ask|query) (?:one |the |a )?shared local cpu model "
                         r"(?:for|with) (?:two|2) separate roles:\s*(.+)",raw,re.I):
        roles = []
        for row in _rows(m[1],2):
            item = _fixed(row,rf"({_KEY}) (?:asks )?{QUOTE}","Name each role and put its separate request in quotes.")
            roles.append({"name":item[1],"task":_literal(item[2],700)})
        if len(roles)!=2 or any(roles[0][k].casefold()==roles[1][k].casefold() for k in ("name","task")):
            raise ActionError("Choose two distinct roles and two distinct quoted prompts.")
        return 525, {"roles":roles}


def parse(raw, names, kinds, confirmed):
    if m := re.fullmatch(rf"stage (?:a )?local transfer bundle of (?:these |the |my )?(?:selected )?files "
                         rf"for ({_KEY}) with trusted peers? (.+)",raw,re.I):
        peers = _labels(m[2])
        if m[1] not in peers or not names or not kinds<=_ASSETS:
            raise ActionError("Select local files to stage and use a peer alias from your trusted list.")
        return 229, {"authorized":_authorized(confirmed),"stage_only":True,"peer":m[1],"trusted":peers,"files":names}
    if m := re.fullmatch(r"(?:check|compare) (?:these |my |the )?(?:selected )?files (?:against|with) "
                         r"(?:my |the )?sha-?256 denylist:\s*(.+)",raw,re.I):
        hashes = _pieces(m[1].lower(),64)
        if not names or not kinds<=_ASSETS or not all(re.fullmatch(r"[0-9a-f]{64}",s) for s in hashes):
            raise ActionError("Select files and provide full SHA-256 digests from your list.")
        return 233, {"files":names,"authorized":_authorized(confirmed),"denied_digests":hashes}
    if m := re.fullmatch(r"(?:draft|prepare) (?:a |an )?(?:local )?incident response (?:from|using) "
                         r"(?:my |the )?(?:event log|exported events|source) for owned components? (.+)",raw,re.I):
        return 240, {"events":_file(names,kinds,{"json"},"event log JSON file"),"authorized":_authorized(confirmed),
                     "owned_components":_labels(m[1])}
    if not names:
        return _workstation(raw)
