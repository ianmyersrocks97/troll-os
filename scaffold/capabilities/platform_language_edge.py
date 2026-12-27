"""Selected recordings, observation data and virtual rehearsals. No device commands."""
from __future__ import annotations

import re

from .media_language import AUDIO, COLOR, IMAGES, LEAD, NUMBER, ActionError, _int, _num, _prefix
from .media_language_program import QUOTE, _fixed, _literal, _rows
from .media_language_scene import _pieces
from .platform_language import _COUNT, _KEY, _authorized, _file, _spoken_int
from .platform_language_flow import _labels

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_ELAPSED = r"(\d{1,10})\s*ms"


def _consent(ok):
    if not ok:
        raise ActionError("If you have permission, start this request with “I consent to local processing,”.")
    return True


def _reference(raw):
    if raw is None:
        return {}
    if not re.search(r"\w",raw):
        raise ActionError("Use spoken words as the transcript reference.")
    return {"reference":_literal(raw,500)}


def _speech(raw, names, kinds, consent):
    if m := re.fullmatch(r"(?:save|export) (?:a |the )?(?:local )?transcript(?: draft)? "
                         r"(?:of|from) (?:my |this |the )?(?:completed |uninterrupted )?push[- ]to[- ]talk "
                         rf"(?:wav|recording|source) after press and release(?: (?:with|against) reference {QUOTE})?",raw,re.I):
        return 601, {"consent":_consent(consent),"save_transcript":True,"buttons":["press","release"],"stop":False,
                     "recording":_file(names,kinds,{"wav"},"completed push-to-talk WAV"),**_reference(m[1])}
    if not names and (m := re.fullmatch(rf"(?:save|export) (?:the )?(?:(?:first ({_COUNT}) )?(?:local )?stock voice "
                                       r"(?:sentence|sentences) as (?:separate )?wav files?|"
                                       r"each sentence as a (?:separate )?wav file (?:using|with) (?:the )?(?:local )?stock voice)"
                                       rf":?\s*{QUOTE}",raw,re.I)):
        script = _literal(m[2],600)
        if any(token in script for token in ("<",">","[[","]]")):
            raise ActionError("Choose plain text for the stock voice.")
        data = {"save_audio":True,"script":script}
        if m[1]:
            data["stop_after"]=_spoken_int(m[1],1,10,"the number of sentences to save")
        return 602, data
    if re.fullmatch(r"(?:find|locate|detect|measure|mark|show) (?:me )?(?:the )?(?:speech activity|speech intervals|voice turns|speaking parts) "
                    r"(?:in|from) (?:my |the |this )?(?:audio|recording|clip|source|wav)",raw,re.I):
        return 603, {"recording":_file(names,kinds,AUDIO,"audio recording"),"consent":_consent(consent)}
    if m := re.fullmatch(r"(?:save|export) (?:local )?aligned captions for (?:my |these |the )?(?:wav files|recordings|wavs):\s*(.+)",raw,re.I):
        rows = _rows(m[1],4)
        if not 2<=len(names)==len(rows) or kinds!={"wav"}:
            raise ActionError("Select two to four WAV files and give each a timeline entry, in selection order.")
        sources = []
        for name,row in zip(names,rows):
            item = _fixed(row,rf"({_KEY}) at {_ELAPSED} (?:with )?offset ([+-]?\d{{1,5}})\s*ms(?: (?:with )?reference {QUOTE})?",
                          "Give each recording a source label, start in ms, clock offset in ms and optional quoted reference.")
            at = _int(item[2],0,3600000,"a start time in ms")
            offset = int(_num(item[3],-60000,60000,"a clock offset in ms"))
            if offset>at or any(s["source"].casefold()==item[1].casefold() for s in sources):
                raise ActionError("Use distinct labels and nonnegative corrected start times.")
            sources.append({"file":name,"source":item[1],"timestamp_ms":at,"offset_ms":offset,**_reference(item[4])})
        return 604, {"consent":_consent(consent),"save_transcript":True,"sources":sources}


def _events(raw, replay=False):
    events = []
    seen = set()
    for row in _rows(raw,128):
        item = _fixed(row,rf"({_KEY}) (?:sequence |#)(\d+) at {_ELAPSED} level ({NUMBER})",
                      "Give each sample a source, sequence number, timestamp in ms and level between 0 and 1.")
        event = {"source":item[1],"seq":_int(item[2],0,10**9,"a sequence number"),
                 "at_ms":int(item[3]),"level":_num(item[4],0,1,"a reading")}
        key = event["source"],event["seq"]
        if replay and key in seen:
            raise ActionError("Use a new sequence number for each replay sample from the same source.")
        seen.add(key)
        events.append(event)
    return events


def _observations(raw, consent, confirmed):
    if m := re.fullmatch(rf"(?:check|simulate|replay) (?:a |the )?(?:local )?sensor queue at {_ELAPSED} "
                         rf"with capacity (\d+) and (?:max|maximum) age {_ELAPSED}:\s*(.+)",raw,re.I):
        return 605, {"consent":_consent(consent),"now_ms":int(m[1]),"capacity":_int(m[2],1,200,"the queue capacity"),
                     "max_age_ms":_int(m[3],1,3600000,"the age limit in ms"),"events":_events(m[4])}
    if m := re.fullmatch(r"(?:estimate|check|measure|compare) (?:the )?clock (?:skew|drift) (?:from|using) "
                         r"(?:these |my )?(?:pairs|readings) in (?:ms|milliseconds):\s*(.+)",raw,re.I):
        pairs = []
        for row in _pieces(m[1],128):
            item = _fixed(row,rf"({NUMBER}) (?:to|versus|vs) ({NUMBER})","Give each pair as original time to measured time.")
            pair = [float(item[1]),float(item[2])]
            if pairs and any(now<=last for now,last in zip(pair,pairs[-1])):
                raise ActionError("Use increasing values on both clocks.")
            pairs.append(pair)
        if len(pairs)<3:
            raise ActionError("Give at least three pairs of clock readings.")
        return 606, {"pairs":pairs,"consent":_consent(consent)}
    if m := re.fullmatch(r"(?:find|search) (?:the )?observation tags (.+?) in approved records (.+?):\s*(.+)",raw,re.I):
        def terms(words):
            values = _pieces(words,24)
            if any(not re.fullmatch(r"[a-zA-Z0-9]{1,32}",s) for s in values):
                raise ActionError("Supply simple tags separated by commas.")
            return values
        allowed = _labels(m[2])
        records = []
        for row in _rows(m[3],64):
            item = _fixed(row,rf"({_KEY}) at {_ELAPSED} (?:tags|tagged) (.+)","Supply a record ID, time in ms and its tags.")
            records.append({"id":item[1],"at_ms":int(item[2]),"tags":terms(item[3])})
        if sorted(r["id"] for r in records)!=sorted(allowed):
            raise ActionError("Supply each approved observation once. Omit all other data.")
        return 609, {"consent":_consent(consent),"authorized":_authorized(confirmed),
                     "allow":allowed,"query":terms(m[1]),"observations":records}
    if m := re.fullmatch(rf"replay (?:the |my )?(?:recorded )?sensor events (?:at|with) ({NUMBER})x(?: speed)?:\s*(.+)",raw,re.I):
        return 610, {"consent":_consent(consent),"speed":_num(m[1],.125,16,"the virtual replay speed"),
                     "events":_events(m[2],replay=True)}
    if m := re.fullmatch(rf"(?:simulate|check|replay) (?:a |the )?(?:sensor )?stale[- ]data latch "
                         rf"with (?:max|maximum) age {_ELAPSED}:\s*(.+)",raw,re.I):
        samples = []
        for row in _pieces(m[2],128):
            if row.casefold()=="disconnected":
                samples.append({"connected":False})
                continue
            item = _fixed(row,rf"(?:connected )?{_ELAPSED}( reviewed resume| halt)?",
                          "Use disconnected, or an age in ms optionally followed by ‘reviewed resume’ or ‘halt’.")
            state = (item[2] or "").strip().lower()
            samples.append({"connected":True,"age_ms":_int(item[1],0,10**9,"a sample age"),
                            "reviewed_resume":state=="reviewed resume","stop":state=="halt"})
        return 616, {"consent":_consent(consent),"max_age_ms":_int(m[1],0,3600000,"the age limit in ms"),"samples":samples}


def _frames(raw, names, kinds, consent):
    if m := re.fullmatch(r"(?:save|export) (?:a |the )?(?:local )?(?:privacy[- ]masked|redacted) "
                         r"(?:image|frame|photo|source) with (?:masks|rectangles):\s*(.+)",raw,re.I):
        boxes = []
        for row in _rows(m[1],100):
            item = _fixed(row,r"(\d+)\s*(?:x|by)\s*(\d+) at (\d+),\s*(\d+)","Specify width by height at x,y for each mask in pixels.")
            boxes.append([_int(v,1 if i<2 else 0,2_000_000,"a mask coordinate or dimension")
                          for i,v in enumerate(item.groups())])
        return 607, {"consent":_consent(consent),"frame":_file(names,kinds,IMAGES,"image"),
                     "masks":[[x,y,w,h] for w,h,x,y in boxes],"save_masked":True}
    if m := re.fullmatch(rf"(?:measure|track) (?:the |a )?({COLOR}) (?:rectangular )?object marker in "
                         r"(?:these |my )?(?:selected )?pngs (?:with|using) offsets (.+?); times (.+?)\s*ms",raw,re.I):
        cameras = []
        for row in _rows(m[2],4):
            item = _fixed(row,rf"({_KEY}) ([+-]?{NUMBER}),\s*([+-]?{NUMBER})","Give each view a name and x,y calibration offsets.")
            if any(c["id"].casefold()==item[1].casefold() for c in cameras):
                raise ActionError("Use distinct view names.")
            cameras.append({"id":item[1],"offset":[_num(v,-4096,4096,"a pixel offset") for v in item.groups()[1:]]})
        stamps = [_int(t,0,3600000,"a frame time in ms") for t in _pieces(m[3],8)]
        if len(cameras)<2 or len(stamps)<2 or stamps!=sorted(set(stamps)) or len(names)!=len(cameras)*len(stamps) or kinds!={"png"}:
            raise ActionError("Select PNG files by time then view, with two to four views at each increasing timestamp.")
        frames = [{"at_ms":t,"views":{cam["id"]:names[i*len(cameras)+k] for k,cam in enumerate(cameras)}}
                  for i,t in enumerate(stamps)]
        return 608, {"consent":_consent(consent),"objects_only":True,"marker":m[1].lower(),"cameras":cameras,"frames":frames}


def _profiles(raw, consent, confirmed):
    if re.fullmatch(r"(?:check|show|verify) (?:the |my )?local cpu architecture and (?:offline |local )?speech support",raw,re.I):
        return 611, {"authorized":_authorized(confirmed),"scope":"this-host"}
    if m := re.fullmatch(rf"(?:compare|rank) (?:these )?local workstation profiles for (P[012]) "
                         rf"with deadline {_ELAPSED} and budget ({NUMBER}):\s*(.+)",raw,re.I):
        profiles = []
        for row in _rows(m[4],24):
            part = _fixed(row,rf"({_KEY}) (approved|unapproved) (available|unavailable) {_ELAPSED} cost ({NUMBER})",
                          "Use a workstation label, approved or unapproved, availability, latency in ms and cost.")
            if any(r["id"].casefold()==part[1].casefold() for r in profiles):
                raise ActionError("Give each profile a distinct label.")
            profiles.append({"id":part[1],"location":"workstation","approved":part[2].lower()=="approved",
                             "available":part[3].lower()=="available","latency_ms":_int(part[4],0,3600000,"latency in ms"),
                             "cost":_num(part[5],0,10**6,"a profile cost")})
        return 614, {"authorized":_authorized(confirmed),"classification":m[1].upper(),"consider_external":False,
                     "deadline_ms":_int(m[2],0,3600000,"the deadline in ms"),"budget":_num(m[3],0,10**6,"a cost limit"),
                     "profiles":profiles}
    if m := re.fullmatch(r"(?:compare|reconcile|merge) (?:my |the )?offline receipts from approved devices (.+?):\s*(.+)",raw,re.I):
        devices = _labels(m[1])
        receipts = []
        for row in _rows(m[2],40):
            entry = _fixed(row,rf"({_KEY}) on ({_KEY}) (done|failed|cancelled) sha-?256 ([0-9a-f]{{64}})",
                           "Supply the receipt ID, device, final state and full SHA-256 digest.")
            if entry[2] not in devices:
                raise ActionError("Use only the approved device labels.")
            receipts.append({"id":entry[1],"device":entry[2],"state":entry[3].lower(),"sha256":entry[4].lower()})
        return 615, {"authorized":_authorized(confirmed),"devices":devices,"receipts":receipts}
    if m := re.fullmatch(rf"(?:summarize|review) (?:my |the )?offline status for approved devices (.+?) "
                         rf"with max(?:imum)? age {_ELAPSED} and latency {_ELAPSED}:\s*(.+)",raw,re.I):
        allowed = _labels(m[1])
        devices = []
        for row in _rows(m[4],64):
            part = _fixed(row,rf"({_KEY}) (?:offline|(P[012]) (ready|busy|idle|private) age {_ELAPSED} latency {_ELAPSED})",
                          "Give a device label and ‘offline’, or its class, status, age and latency in ms.")
            device = {"id":part[1],"online":bool(part[2])}
            if part[2]:
                device.update({"class":part[2].upper(),"status":part[3].lower(),"age_ms":_int(part[4],0,10**9,"an age in ms"),
                               "latency_ms":_int(part[5],0,60000,"latency in ms")})
            devices.append(device)
        if sorted(r["id"] for r in devices)!=sorted(allowed):
            raise ActionError("Describe each approved device exactly once.")
        return 620, {"authorized":_authorized(confirmed),"consent":_consent(consent),"goal":"status","stop":False,
                     "approved_devices":allowed,"max_age_ms":_int(m[2],0,3600000,"maximum age in ms"),
                     "limit_ms":_int(m[3],0,60000,"the latency limit in ms"),"devices":devices}


def _simulations(raw):
    point = rf"({_COUNT})(?:,\s*| comma )({_COUNT})"
    if m := re.fullmatch(rf"(?:plan|simulate|find) (?:a |the )?tabletop (?:route|path) on (?:a )?({_COUNT})\s*(?:by|x)\s*({_COUNT}) "
                         rf"(?:(?:grid|board) )?from {point} to {point} (?:in|within) ({_COUNT}) moves?(?:,? avoiding (.+))?",raw,re.I):
        width,height = [_spoken_int(m[i],2,32,"a grid dimension") for i in (1,2)]
        def position(x,y):
            return [_spoken_int(x,0,width-1,"a column"), _spoken_int(y,0,height-1,"a row")]
        blocked = []
        if m[8]:
            for row in re.split(r"\s+and\s+|;\s*",m[8],flags=re.I):
                pair = _fixed(row,point,"Give each blocked cell as column,row and separate cells with ‘and’.")
                blocked.append(position(*pair.groups()))
        start,goal = position(m[3],m[4]),position(m[5],m[6])
        if start in blocked or goal in blocked or len(blocked)>200:
            raise ActionError("Use at most 200 blocked cells. Leave the start and goal open.")
        return 617, {"mode":"simulation","grid":[width,height],"start":start,"goal":goal,
                     "max_moves":_spoken_int(m[7],0,1024,"a move limit"),"blocked":blocked}
    if m := re.fullmatch(r"(?:test|simulate|replay) (?:a |the )?virtual light sensor:\s*(.+)",raw,re.I):
        script = []
        for row in _pieces(m[1].lower(),200):
            part = _fixed(row,r"(?:(read|disconnect|reconnect|fault)|reading (\d+)%?)",
                          "Choose a reading from 0 to 100, read, fault, disconnect or reconnect.")
            script.append({"event":"connect" if part[1]=="reconnect" else part[1]} if part[1] else
                          {"event":"reading","value":_int(part[2],0,100,"the light reading")})
        return 618, {"mode":"simulation","model":"virtual-light","script":script}
    if m := re.fullmatch(rf"(?:test|simulate|model) (?:a |the )?virtual brightness (?:control|indicator) "
                         rf"at ({NUMBER})% (?:with|using) (?:a )?({NUMBER})% (?:change|step) limit:\s*(.+)",raw,re.I):
        observations = []
        for row in _pieces(m[3].lower(),200):
            part = _fixed(row,rf"(?:(fault|stale|halt)|({NUMBER})%)","Use a percentage, stale, fault or halt for each step.")
            observations.append({"state":"stop" if part[1]=="halt" else part[1]} if part[1] else
                                {"state":"fresh","light":_num(part[2],0,100,"a percentage")/100})
        return 619, {"mode":"simulation","target":_num(m[1],0,100,"a brightness percentage")/100,
                     "change_limit":_num(m[2],1,25,"a step percentage")/100,"observations":observations}


def parse(raw, names, kinds, confirmed):
    # Rights and permission are distinct. Ownership alone cannot stand in for consent.
    consent = False
    if re.match(r"^(?:i consent|with my consent)\b",raw,re.I):
        raw, consent, rights = _prefix(raw)
        if rights:
            return None
        raw = LEAD.sub("",raw,count=1)
    proposal = _speech(raw,names,kinds,consent) or _frames(raw,names,kinds,consent)
    if proposal or names:
        return proposal
    return (_observations(raw,consent,confirmed) or _profiles(raw,consent,confirmed)
            or _simulations(raw))
