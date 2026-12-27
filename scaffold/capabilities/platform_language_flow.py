"""Closed local proposals for task graphs, compatibility checks and resource drills."""
from __future__ import annotations

from graphlib import CycleError, TopologicalSorter
import re

from .media_language import ActionError, IMAGES, NUMBER, _ext, _int, _num
from .media_language_program import QUOTE, _fixed, _literal, _rows
from .media_language_scene import _pieces
from .platform_language import _ASSETS, _COUNT, _KEY, _authorized, _file, _spoken_int

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_PORT = r"(?:text|table|record|image)"
_VERSION = r"\d{1,5}(?:\.\d{1,5}){0,4}"
_HOST = r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"


def _labels(raw, limit=64, minimum=1):
    values = _pieces(raw, limit)
    if (len(values)<minimum or any(not re.fullmatch(_KEY,s) for s in values)
            or len(values)!=len({s.casefold() for s in values})):
        raise ActionError(f"Choose {minimum} to {limit} distinct, short labels without spaces or paths.")
    return values


def _graph(rows, budget, files):
    """Bind selected artifacts to the named producer rows in the order specified."""
    tasks,outputs,edges,bindings = [],{},{},{}
    formats = {"text":"txt", "record":"json", "image":"png", "table":"csv"}
    for row in _rows(rows, 64):
        part = _fixed(row,rf"({_KEY}) (\d+)\s*mb produces ({_PORT})( using file)?(?: from (.+))?",
                      "Give each task a name, MB and output kind. Add ‘from’ and upstream names for dependencies.")
        key, amount, output, bind, inputs = part.groups()
        output = output.lower()
        if key.casefold() in {s.casefold() for s in outputs}:
            raise ActionError("Use distinct task names.")
        tasks.append({"id":key, "memory":_int(amount,1,budget,"task memory in MB"), "output":output})
        outputs[key] = output
        edges[key] = _labels(inputs,32) if inputs else []
        if bind:
            if len(bindings)>=len(files) or _ext(files[len(bindings)])!=formats[output]:
                raise ActionError("Select TXT, CSV, JSON or PNG files in the order marked ‘using file’, matching each output.")
            bindings[key] = files[len(bindings)]
    used = {name for deps in edges.values() for name in deps}
    if not used <= outputs.keys():
        raise ActionError("Declare every upstream task once and reuse its exact name.")
    try:
        TopologicalSorter(edges).prepare()
    except CycleError:
        raise ActionError("Remove circular task dependencies.") from None
    for task in tasks:
        if deps := edges[task["id"]]:
            task["inputs"] = [{"from":k, "type":outputs[k]} for k in deps]
    data = {"capacity":budget, "tasks":tasks}
    if files:
        if not used or used!=bindings.keys() or len(files)!=len(bindings):
            raise ActionError("Mark each upstream output ‘using file’ exactly once and select one file per output.")
        return 509, {**data, "artifacts":bindings}
    return 508, data


def _contracts(raw, names, kinds, confirmed):
    if m := re.fullmatch(r"(?:plan|check) (?:a |my |the )?(?:local )?task graph with (\d+)\s*mb(?: capacity)?:\s*(.+)",raw,re.I):
        return _graph(m[2], _int(m[1],1,65536,"the task memory limit in MB"), names)
    if m := re.fullmatch(r"(?:preview|inspect|review) (?:a |the )?(?:local )?(?:resize proposal|resize request) "
                         rf"for (?:this |my |the )?(?:photo|image|source) at ({_COUNT})\s*(?:pixels|px)",raw,re.I):
        length = _spoken_int(m[1],16,4096,"the longer side in pixels")
        return 502, {"request":f"Resize image to {length} pixels", "image":_file(names,kinds,IMAGES,"source photo")}
    if m := re.fullmatch(rf"(?:preview|draft) (?:an? |the )?(accessibility|web form) snapshot edit "
                         rf"(?:of |to )?{QUOTE} (?:to|as) {QUOTE}"
                         rf"(?: on https host ({_HOST}) with approved host ({_HOST}))?", raw,re.I):
        data = {"authorized":_authorized(confirmed),"snapshot":_file(names,kinds,{"json"},"field snapshot JSON file"),
                "label":_literal(m[2],64),"value":_literal(m[3],160)}
        if m[1].casefold()=="accessibility" and not m[4]:
            return 515, data
        if (m[1].casefold()!="web form" or not m[4] or len(m[4])>152
                or not m[4].isascii() or m[4].lower()!=m[5].lower()):
            raise ActionError("For an offline web form preview, give the HTTPS host and the exact approved host.")
        return 516, {**data, "origin":"https://"+m[4].lower(), "approved_origin":"https://"+m[5].lower()}
    if m := re.fullmatch(rf"(?:verify|check) (?:my |the )?local artifact index for owner ({_KEY}) "
                         r"(?:with|using) sha-?256 ([a-f0-9]{64})",raw,re.I):
        if len(names)<2 or _ext(names[0])!="json" or not kinds<=_ASSETS:
            raise ActionError("Select an index JSON first, followed by the local assets it describes.")
        return 507, {"index":names[0],"owner":m[1],"sha256":m[2].lower(),"authorized":_authorized(confirmed)}
    if names:
        return None
    if m := re.fullmatch(r"(?:make|build|show|prepare) (?:a |the )?(?:local )?tool manifest for "
                         r"(?:the )?(photo resizing|image resizing|rose illustration|rose animation|recording captions)",raw,re.I):
        key = {"photo resizing":242,"image resizing":242,"rose illustration":253,
               "rose animation":315,"recording captions":354}[m[1].casefold()]
        return 503, {"id":f"HIVE-{key}"}
    if m := re.fullmatch(rf"(?:use|try|check) (?:the )?local mcp word count (?:on|for) {QUOTE}",raw,re.I):
        return 504, {"tool":"hive.word_count","allow_local":_authorized(confirmed),"arguments":{"text":_literal(m[1],1000)}}
    if m := re.fullmatch(rf"(?:choose|find|pick) (?:the )?(?:newest|latest|highest) ({_KEY}) interface version "
                         rf"(?:at least|from) ({_VERSION}) (?:and )?below ({_VERSION}) (?:among|from|in) (.+)",raw,re.I):
        def key(value):
            return tuple(map(int,value.split(".")))+(0,)*(4-value.count("."))
        versions = _pieces(m[4],32)
        if key(m[2])>=key(m[3]) or any(not re.fullmatch(_VERSION,v) for v in versions):
            raise ActionError("Use an increasing version range and numeric versions such as 1.4.2.")
        return 505, {"interface":m[1],"range":f">={m[2]},<{m[3]}",
                     "versions":[{"interface":m[1],"version":v} for v in versions]}
    if re.fullmatch(r"(?:test|check) (?:cooperative )?cancellation (?:of|in) an isolated (?:local )?worker",raw,re.I):
        return 512, {"cancel":True}
    if m := re.fullmatch(rf"(?:choose|pick|check) (?:a |the )?local fallback for ({_KEY}) to ({_KEY}) "
                         rf"(?:under|with) contract ({_KEY}):\s*(.+)",raw,re.I):
        contract = list(m.groups()[:3])
        routes = []
        for row in _rows(m[4],16):
            part = _fixed(row,rf"({_KEY}) (ready|unavailable)(?: for ({_KEY}) to ({_KEY}) under ({_KEY}))?",
                          "Name each route and say ready or unavailable. Optionally add its input, output and contract.")
            if any(r["id"].casefold()==part[1].casefold() for r in routes):
                raise ActionError("Choose distinct local route IDs.")
            routes.append({"id":part[1],"ready":part[2].lower()=="ready","local":True,
                           "contract":list(part.groups()[2:]) if part[3] else contract.copy()})
        return 513, {"contract":contract, "routes":routes}


def _capacity(raw):
    amount = r"(\d+)\s*mb ram,? (\d+)\s*mb vram,? (\d+) cpu slots?,? (?:and )?(\d+)\s*mb disk"
    if m := re.fullmatch(rf"(?:model|simulate|plan|check) (?:a )?job capacity (?:of|with) {amount}:\s*(.+)",raw,re.I):
        def budget(values):
            return {k:_int(v,0,10**9,"an available resource amount")
                    for k,v in zip(("ram_mb","vram_mb","cpu_slots","disk_mb"),values)}
        jobs = []
        for row in _rows(m[5],64):
            item = _fixed(row,rf"({_KEY}) (?:needs )?{amount}","List each job’s RAM, VRAM, CPU slots and disk needs.")
            if any(job["id"].casefold()==item[1].casefold() for job in jobs):
                raise ActionError("Use distinct job names.")
            jobs.append({"id":item[1],**budget(item.groups()[1:])})
        return 522, {"capacity":budget(m.groups()[:4]),"jobs":jobs}
    if m := re.fullmatch(r"(?:compare|summarize|review) (?:my |the )?(?:model )?load times:\s*(.+)",raw,re.I):
        observations = []
        for row in _pieces(m[1],128):
            item = _fixed(row,rf"(cold|warm|evict|eviction) ({NUMBER})\s*ms","Label each time cold, warm or eviction and use ms.")
            state = item[1].lower()
            observations.append({"state":"evict" if state=="eviction" else state,"ms":_num(item[2],0,3600000,"a load time in ms")})
        if len({r["state"] for r in observations})!=3:
            raise ActionError("Include cold, warm and eviction times.")
        return 523, {"observations":observations}
    if m := re.fullmatch(r"(?:check|model|simulate|review) (?:a |my |the )?token budget of (\d+) "
                         r"(?:with|and) (?:job )?limits (.+?):\s*(.+)",raw,re.I):
        limits, requests = {}, []
        for row in _pieces(m[2],64):
            item = _fixed(row,rf"({_KEY}) (\d+)","Give each job a name and a token limit.")
            if item[1].casefold() in {k.casefold() for k in limits}:
                raise ActionError("Declare each job once.")
            limits[item[1]] = _int(item[2],0,10**9,"a token limit")
        for row in _rows(m[3],128):
            item = _fixed(row,rf"({_KEY}) (\d+) (?:in|input),? (\d+) (?:out|output),? (?:and )?(\d+) (?:cached|cache reads?)",
                          "Supply the input, output and cache read tokens for each request.")
            if item[1] not in limits:
                raise ActionError("Give this job a limit first and use its exact name.")
            requests.append({"job":item[1],**{k:_int(v,0,10**9,"a token count")
                           for k,v in zip(("input","output","cache_read"),item.groups()[1:])}})
        return 526, {"campaign":_int(m[1],1,10**9,"the overall token budget"),"limits":limits,"requests":requests}
    if m := re.fullmatch(rf"(?:check|estimate|calculate|review) (?:my |the )?job energy (?:cost )?from "
                         rf"(recorded|estimated) (?:readings )?({NUMBER})\s*wh to ({NUMBER})\s*wh "
                         rf"(?:over|from) ({NUMBER})\s*(?:s|seconds?) to ({NUMBER})\s*(?:s|seconds?) "
                         rf"with ({NUMBER})\s*(?:s|seconds?) (?:of )?accelerator (?:use|time) at "
                         rf"({NUMBER}) cents (?:per|/) ?kwh",raw,re.I):
        start = _num(m[4],0,10**7,"the start time in seconds")
        end = _num(m[5],start+.001,10**7,"the end time in seconds")
        before = _num(m[2],0,10**7,"the initial meter reading in Wh")
        return 527, {"energy_source":"recorded" if m[1].lower()=="recorded" else "estimate",
                     "counter_wh":[before,_num(m[3],before,10**7,"the last meter reading in Wh")],
                     "start_s":start,"end_s":end,"accelerator_s":_num(m[6],0,end-start,"active seconds"),
                     "cents_per_kwh":_num(m[7],0,10**6,"the price in cents per kWh")}


def _recovery(raw, confirmed):
    if m := re.fullmatch(r"(?:test|simulate) (?:local )?scratch cleanup at (?:time )?(\d+):\s*(.+)",raw,re.I):
        files = []
        for row in _rows(m[2],32):
            item = _fixed(row,rf"({_KEY}) (owned|unowned) expires (?:at )?(\d+)",
                          "Give each test item a label, owned or unowned, and an expiry time.")
            if any(r["id"].casefold()==item[1].casefold() for r in files):
                raise ActionError("Use separate labels for each scratch item.")
            files.append({"id":item[1],"owned":item[2].lower()=="owned","expires":_int(item[3],0,10**10-1,"an expiry time")})
        return 529, {"authorized":_authorized(confirmed),"now":_int(m[1],0,10**10-1,"the trial time"),"scratch":files}
    if m := re.fullmatch(r"(?:test|simulate|replay|check) (?:a |the )?(?:local )?route health "
                         r"(?:policy )?with (\d+) (?:consecutive )?failures(?: to isolate)?:\s*(.+)",raw,re.I):
        checks = []
        for row in _pieces(m[2],128):
            item = _fixed(row,rf"({_KEY}) (ok|passed|failed|failed check|healthy|unhealthy)",
                          "Name each route and say passed or failed.")
            checks.append({"route":item[1],"ok":item[2].lower() in ("ok","passed","healthy")})
        return 530, {"threshold":_int(m[1],1,20,"the consecutive failure threshold"),"checks":checks}
    if m := re.fullmatch(r"(?:test|simulate|rehearse) (?:local )?(job|outage) recovery (?:from|after) "
                         r"(?:a |an )?(?:sqlite )?disconnect after (?:step )?(\d+):\s*(.+)",raw,re.I):
        steps = _labels(m[3],128,2)
        return (531 if m[1].lower()=="job" else 537), {
            "fault":"disconnect","checkpoint":_int(m[2],1,len(steps)-1,"the last committed step"),"units":steps}
    if m := re.fullmatch(r"(?:create|prepare|make|build) (?:a )?(?:local )?redacted (?:run|replay) log:\s*(.+)",raw,re.I):
        events = []
        for row in _rows(m[1],128):
            item = _fixed(row,rf"({_KEY}) (allow|deny|blocked|passed|failed) (?:at|during) ({_KEY})",
                          "Use a short operation ID, a verdict and a stage. Do not include raw request data.")
            events.append({"operation":item[1],"verdict":item[2].lower(),"stage":item[3]})
        return 535, {"events":events}
    if m := re.fullmatch(rf"(?:simulate|test|check) (?:a |the )?(?:local )?lease expiry for ({_KEY}) "
                         r"generation (\d+) at (?:time )?(\d+):\s*(.+)",raw,re.I):
        leases = []
        for row in _rows(m[4],50):
            entry = _fixed(row,rf"({_KEY}) owner ({_KEY}) generation (\d+) expires (?:at )?(\d+)",
                           "For each test lease, supply its label, owner, generation and expiry time.")
            if any(item["id"].casefold()==entry[1].casefold() for item in leases):
                raise ActionError("Use a unique ID for each test lease.")
            leases.append({"id":entry[1],"owner":entry[2],"generation":_int(entry[3],1,10**9,"a lease generation"),
                           "expires":_int(entry[4],0,10**10-1,"an expiry time")})
        return 536, {"owner":m[1],"generation":_int(m[2],1,10**9,"the current generation"),
                     "now":_int(m[3],0,10**10-1,"the trial time"),"leases":leases}


def parse(raw, names, kinds, confirmed):
    if result := _contracts(raw, names, kinds, confirmed):
        return result
    if m := re.fullmatch(rf"(?:test|simulate) (?:local )?replica loss (?:for|on) "
                         rf"(?:this |the |my )?(?:file|source) (?:with|using) slots (.+?) "
                         rf"(?:losing ({_KEY})|with ({_KEY}) unavailable)",raw,re.I):
        slots = _labels(m[1],4,2)
        unavailable = m[2] or m[3]
        if unavailable not in slots:
            raise ActionError("Choose a lost slot from the list.")
        return 533, {"file":_file(names,kinds,{"txt","png","json"},"TXT, PNG or JSON file"),
                     "slots":slots,"unavailable":unavailable,"authorized":_authorized(confirmed)}
    if not names:
        return _capacity(raw) or _recovery(raw, confirmed)
