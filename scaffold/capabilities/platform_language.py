"""Plain requests for fixed local app templates, exported observations and scoped file operations.

This parser never inspects the host, reads a file, grants device access or approves a change.
Only a separate, explicit local authorization clause can set an operation's authorized flag.
"""
from __future__ import annotations

from datetime import datetime
import re

from .media_language import (
    ALWAYS_OTHER, AUDIO, DENY, IMAGES, LEAD, MAKE, NUMBER, SIDE_EFFECT, SIZE, ActionError,
    _WORD, _cardinal, _ext, _int, _num, _one, _pair, _range, _selection,
)
from .media_language_program import QUOTE, _fixed, _literal, _rows
from .media_language_scene import _pieces


HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_KEY = r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}"
_VERSION = r"(?:0|[1-9]\d{0,4})(?:\.(?:0|[1-9]\d{0,4})){2}"
_CLOCK = r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d)"
_COUNT = rf"(?:-?\d{{1,7}}|(?:negative |minus )?{_WORD}(?:[ -](?:and[ -])?{_WORD}){{0,7}})"
_LOCAL = re.compile(r"^(?:i authorize (?:this |the )?local (?:job|build|processing|check|export)|"
                    r"with my authorization for local processing)\s*[,;:.!-]\s*",re.I)
_ASSETS = {"txt","md","json","csv","png","jpg","webp","wav","mp4","glb"}
# Avoid consuming another engine's file mention or asking it to validate our argument types.
_SELECTED = re.compile(
    r"\b(?:apk|mobile (?:page|calculator|scale)|calculator mockup|scale mockup|desktop scale|"
    r"decoder|local backup|back up|restore drill|portable (?:bundle|backup)|archival copy|backup restore|"
    r"exported events|event (?:data|timeline|log)|recurring errors|telemetry|cpu and ram|cpu and memory|"
    r"traffic counters|keyed json|local form draft|audio library|local copies|graphics headroom|"
    r"task graph|resize (?:proposal|request)|snapshot edit|artifact index|replica loss|"
    r"push[- ]to[- ]talk|speech activity|speech intervals|voice turns|speaking parts|aligned captions|"
    r"privacy[- ]masked|redacted (?:image|frame|photo|source)|object marker|file scope|"
    r"dependency inventory|ed25519 signature|(?:zip|package) metadata|source lineage|artifact provenance|"
    r"local transfer bundle|sha-?256 denylist|incident response)\b",re.I)


def _authorized(confirmed):
    if not confirmed:
        raise ActionError("Confirm this local job in your request, for example “I authorize local processing, …”.")
    return True


def _file(names, kinds, allowed, description):
    if not kinds or not kinds<=allowed:
        raise ActionError(f"Select one {description} for this request.")
    return _one(names,description)


def _integer(words):
    token = words.casefold().strip()
    if re.fullmatch(r"-?\d+",token):
        value = int(token)
    else:
        pieces=token.replace("-"," ").split()
        sign = -1 if pieces and pieces[0] in ("minus","negative") else 1
        try:
            value = sign*_cardinal(pieces[1:] if sign<0 else pieces)
        except ValueError:
            raise ActionError("Choose an integer for each scale and offset.") from None
    if not -100000<=value<=100000:
        raise ActionError("Use integer scale and offset values between −100000 and 100000.")
    return value


def _spoken_int(value, minimum, maximum, about):
    """Read a cardinal only in a numeric slot. Never rewrite names, scripts or titles."""
    if not str(value).isdigit():
        try:
            value = _cardinal(str(value).lower().replace("-"," ").split())
        except ValueError:
            raise ActionError(f"Choose {about} from {minimum} to {maximum}.") from None
    return _int(value,minimum,maximum,about)


def _formula(raw):
    words = raw.strip().casefold()
    words = re.sub(r"^(?:takes?|accepts?) (?:a |an |one )?(?:integer|number|input|value) and ","",words)
    if shift := re.fullmatch(rf"(adds?|subtracts?) ({_COUNT})(?: (?:from|to) (?:the )?(?:input|number|value))?",words):
        words="multiply by one and "+shift[1]+" "+shift[2]
    direct = re.fullmatch(r"(-?\d{1,7})\s*(?:[x×]|\*\s*x)(?:\s*([+-])\s*(\d{1,7}))?",words)
    if direct:
        multiplier = _integer(direct[1])
        offset = _integer(direct[3] or "0")*(-1 if direct[2]=="-" else 1)
    else:
        head, *addition = re.split(r"\s+(?:and then |and |then )?(adds?|plus|subtracts?|minus)\s+",words,maxsplit=1)
        factor = _fixed(head,rf"(?:(double|triple|quadruple)s?(?: (?:a |the |my )?(?:number|input|value|it))?|"
                        rf"(?:multipl(?:y|ies)|scales?)(?: (?:a |the |my )?(?:number|input|value|it))? by ({_COUNT}))",
                        "Describe a scale and offset, such as “multiplies a number by four and adds two”.")
        multiplier = ({"double":2,"triple":3,"quadruple":4}[factor[1]] if factor[1] else _integer(factor[2]))
        offset = 0
        if addition:
            operator,term = addition
            if not re.fullmatch(_COUNT,term):
                raise ActionError("Supply one numeric offset with no additional actions.")
            offset = _integer(term)*(-1 if operator.startswith(("subtract","minus")) else 1)
    return {"template":"scale","multiplier":multiplier,"offset":offset}


def _build(raw,names,kinds):
    q = raw.casefold()
    if not names:
        m = re.fullmatch(r"(?:make|create|generate|build|compile|package|give me) (?:me )?(?:a |an )?"
                         r"(?:local |offline |portable )?(?:(?:python )?(cli|command[- ]line)|"
                         r"(desktop|tkinter)|(?:unsigned )?(windows exe|windows executable|windows installer|windows calculator executable)|"
                         r"(cross[- ]platform|desktop and mobile|cli and mobile))"
                         r"(?: (?:scale )?(?:calculator|app|tool|utility|program|gui))?"
                         r"(?: (?:that|to|for|using)|:)\s+(.+)",q)
        if m:
            if m[2] and not re.search(r"\b(?:calculator|app|tool|utility|program|gui)\b",q):
                return None
            target = 201 if m[1] else 202 if m[2] else 204 if m[3]=="windows installer" else 203 if m[3] else 219
            return target,_formula(m[5])
        if m:=re.fullmatch(r"(?:fix|repair|reproduce) (?:the )?invalid[- ]integer (?:handling|crash) "
                           r"in (?:the )?(?:hive )?calculator template for (.+)",q):
            return 216, {"fixture":True,"error":"ValueError","operation":"read_integer",**_formula(m[1])}
        if m:=re.fullmatch(rf"{MAKE}(?:local )?(?:rgb|color|colour) classifier with classes:\s*(.+?);"
                           r"\s*(?:validation|check swatches):\s*(.+)",raw,re.I):
            labels, samples, tests = set(), [], []
            for row in _rows(m[1],8):
                entry=_fixed(row,rf"({_KEY}) (.+)","List each class label and at least two hex colors.")
                colors=_pieces(entry[2],60)
                if (len(colors)<2 or entry[1] in labels or len(samples)+len(colors)>120 or
                        not all(re.fullmatch(r"#[a-fA-F0-9]{6}",shade) for shade in colors)):
                    raise ActionError("Use distinct classes and two or more #RRGGBB samples per class.")
                labels.add(entry[1])
                samples.extend({"class":entry[1],"color":shade} for shade in colors)
            for row in _rows(m[2],16):
                check=_fixed(row,rf"({_KEY}) (#[a-fA-F0-9]{{6}})","Give each validation color its expected class.")
                if check[1] not in labels:
                    raise ActionError("Check each swatch against a class you supplied.")
                tests.append({"expected":check[1],"color":check[2]})
            if len(labels)<2 or len(tests)<2:
                raise ActionError("Choose at least two classes and two validation swatches.")
            return 217, {"samples":samples,"test_swatches":tests}
    if m := re.fullmatch(rf"{MAKE}(?:responsive )?(?:calculator|scale) mockup (?:from|using) "
                         r"(?:(?:this|the|my) )?(?:layout|wireframe|source)(?: that| for| using) (.+)",q):
        return 213, {"mockup":_file(names,kinds,{"json"},"layout JSON file"),**_formula(m[1])}
    if re.fullmatch(r"(?:make|create|build|generate) (?:a )?mobile calculator from "
                    r"(?:(?:this|the|my) )?(?:desktop scale (?:specification|spec)|source)",q):
        return 214, {"desktop":_file(names,kinds,{"json"},"desktop scale specification")}
    if m := re.fullmatch(r"(?:test|check|preview) (?:this |my |the )?(?:hive )?mobile (?:scale )?page "
                         r"(?:for|using) (.+?) (?:at|on) (.+)",q):
        page = _file(names,kinds,{"html"},"unmodified HIVE scale page")
        views = []
        for value in _pieces(m[2],5):
            viewport = _fixed(value,SIZE,"List two to five viewport sizes such as 360x720 and 800x900.")
            view = [_int(viewport[1],320,1440,"a viewport width"),_int(viewport[2],610,1440,"a viewport height")]
            if view in views:
                raise ActionError("Use distinct viewport sizes.")
            views.append(view)
        if len(views)<2:
            raise ActionError("Choose two to five viewport sizes.")
        return 215, {"page":page,"viewports":views,**_formula(m[1])}


def _android(q,names,kinds,authorized):
    if not re.search(r"\bapk\b",q):
        return None
    suffix = r"(?: (?:for|targeting) (?:android )?api ?(\d+))?"
    if not names and (m:=re.fullmatch(rf"{MAKE}unsigned (?:native )?android offline receipt apk"+suffix,q)):
        n, args = 205, {"preset":"offline-receipt"}
    elif m:=re.fullmatch(r"(?:check|inspect|verify) (?:my |the |this )?unsigned (?:android )?offline receipt apk"+suffix,q):
        n, args = 207, {"preset":"offline-receipt","apk":_file(names,kinds,{"apk"},"unsigned offline receipt APK")}
    elif m:=re.fullmatch(r"(?:package|wrap|build) (?:my |the |this |selected )?(?:game(?: forge)?(?: project)?|source) "
                         r"(?:as|into) (?:an )?unsigned android apk"+suffix,q):
        n, args = 218, {"project":_file(names,kinds,{"json"},"Game Forge project")}
    elif m:=re.fullmatch(r"(?:package|wrap) (?:my |the |this )?(?:hive )?mobile scale page (?:for|using) (.+?) "
                         r"(?:as|into) (?:an )?unsigned android apk"+suffix,q):
        n, args = 208, {"page":_file(names,kinds,{"html"},"unmodified mobile scale page"),**_formula(m[1])}
    else:
        return None
    if m.groups()[-1] not in (None,"35"):
        raise ActionError("These unsigned Android test builds use API 35.")
    return n, {**args,"api":35,"unsigned":True,"authorized":_authorized(authorized)}


def _release(q, authorized):
    # A prepared manifest or update stays unsigned and local. It cannot trigger an install.
    match = re.fullmatch(rf"prepare (?:a |an )?(?:local )?unsigned (?:scale|calculator) (release|update) "
                         rf"(?:version )?({_VERSION}) (?:from|at) revision ([a-f0-9]{{40}}) for (.+?)"
                         rf"(?: replacing (?:version )?({_VERSION}) for (.+?) with (?:sha256|sha-256) ([a-f0-9]{{64}}))?",q)
    if not match:
        return None
    data = {"authorized":_authorized(authorized),"phase":"prepare","revision":match[3],"version":match[2],**_formula(match[4])}
    if match[1]=="update":
        if not match[5] or tuple(map(int,match[5].split(".")))>=tuple(map(int,match[2].split("."))):
            raise ActionError("Supply an earlier version, its formula and the actual rollback source digest.")
        data["previous"] = {"version":match[5],"sha256":match[7],**_formula(match[6])}
        return 212,data
    if match[5]:
        raise ActionError("Use an update for a package that replaces an earlier release.")
    return 220,data


def _mobile(raw,authorized):
    if m := re.fullmatch(rf"(?:make|export|prepare|create) (?:a |an )?(?:local )?reminder file {QUOTE} (?:with )?id ({_KEY}) "
                         r"(?:starting |on )?(\d{4}-\d\d-\d\d[ T]\d\d:\d\d) ([a-zA-Z_]+(?:/[a-zA-Z_-]+){0,2}) "
                         r"for (\d+) minutes? every (\d+) days? (?:for )?(\d+) times? (?:with )?(?:an? )?alert (\d+) minutes? before",raw,re.I):
        try:
            when = datetime.fromisoformat(m[3]).isoformat()
        except ValueError:
            raise ActionError("Choose a valid local start date and time.") from None
        return 209, {"authorized":_authorized(authorized),"title":_literal(m[1],100),"id":m[2],"local_start":when,
                     "zone":m[4],"minutes":_int(m[5],1,1440,"a duration in minutes"),"every_days":_int(m[6],1,365,"days between events"),
                     "count":_int(m[7],1,100,"an event count"),"lead_minutes":_int(m[8],1,1440,"an alert lead time")}
    if m := re.fullmatch(r"(?:simulate|test|replay) (?:local |offline )?(?:media )?permission (?:changes|events|transitions):\s*(.+)",raw.casefold()):
        events = []
        for row in _rows(m[1],100):
            event = _fixed(row,r"(camera|microphone) (granted|denied|prompt|revoked)",
                           "Use camera or microphone followed by granted, revoked, prompt or denied for each simulated event.")
            events.append(list(event.groups()))
        return 210, {"authorized":_authorized(authorized),"targets":list(dict.fromkeys(e[0] for e in events)),"events":events}
    if m := re.fullmatch(rf"{MAKE}(?:local )?sqlite notes (?:database|store) with strictly newer revisions:\s*(.+)",raw,re.I):
        existing, pending = [], []
        used = set()
        for item in _rows(m[1],128):
            entry = _fixed(item,rf"({_KEY})(?: revision (\d+))? {QUOTE}",
                           'Use a note ID and a quoted title. Add revision numbers to all changes.')
            note = {"id":entry[1],"title":_literal(entry[3],200)}
            if entry[2]:
                pending.append({**note,"revision":_int(entry[2],1,10**9,"a revision")})
            else:
                if entry[1] in used or pending:
                    raise ActionError("List each existing note once before any revisions.")
                used.add(entry[1])
                existing.append(note)
        if not pending:
            raise ActionError("Include at least one note with a revision number.")
        return 211, {"authorized":_authorized(authorized),"policy":"strictly-newer","existing":existing,"pending":pending}


def _system(raw,names,kinds,authorized):
    q = raw.casefold()
    if not names and re.fullmatch(r"how much cpu and (?:ram|memory) (?:am i|is my (?:pc|computer|system)) using(?: right now)?",q):
        return 221, {"samples":2}
    if m := re.fullmatch(r"(?:check|sample|monitor|measure|show) (?:my |the |local )?(?:cpu and (?:memory|ram)|system usage)"
                         rf"(?: usage)?(?: (?:with |for )?({_COUNT}) (?:samples?|times))?"
                         r"(?: (?:with|using) (?:my |the )?(gpu capture|source))?",q):
        if names and not m[2]:
            return None
        data = {"samples":_spoken_int(m[1] or 2,1,6,"a local sample count")}
        if m[2]:
            data["gpu_capture"]=_file(names,kinds,{"json"},"GPU sample JSON")
        return 221,data
    if not names and (m:=re.fullmatch(r"(?:check|compare|review) (?:my |the )?(?:local |installed )?python "
                                      r"(?:versions|packages|dependencies) (?:against|with) (.+)",raw,re.I)):
        pins, known = [], set()
        for piece in _pieces(m[1],24):
            item = _fixed(piece,rf"({_KEY})(?:==| (?:version )?)(\d+(?:\.\d+){{0,5}})",
                          "List Python package names and numeric versions, for example Pillow 11.1.0.")
            if item[1].casefold() in known or len(item[2])>32:
                raise ActionError("Use each package once with a short numeric version.")
            known.add(item[1].casefold())
            pins.append(list(item.groups()))
        return 222, {"pins":pins}
    if not names and re.fullmatch(r"(?:test|check|verify|run) (?:the |my )?(?:local )?(?:python isolation(?: check| test)?|isolated python self[- ]test)",q):
        return 231, {"check":"isolated-python"}
    if not names and re.fullmatch(r"(?:test|check|verify) (?:the |my )?(?:local )?linux isolation",q):
        return 231, {"check":"linux-isolation"}
    if not names and re.fullmatch(r"(?:(?:which|what) version of python (?:do i have|am i (?:using|running)|is active)|"
                                  r"what(?:'s| is) (?:my |the )?(?:active |local )?python version|"
                                  r"(?:check|show|inspect|verify) (?:my |the )?(?:active |local )?python (?:runtime|interpreter|version))",q):
        return 501, {"runtime":"python"}
    if not names and (m:=re.fullmatch(rf"(?:check|estimate|assess) (?:my |the )?(?:resource pressure|thermal headroom) "
                                      rf"at ({NUMBER})\s*°?c (?:with )?a cutoff (?:of |at )?({NUMBER})\s*°?c "
                                      r"and (?:at least )?(\d+) (?:mb|mib) (?:of )?(?:free )?ram",q)):
        return 538, {"temperature_c":_num(m[1],0,150,"a supplied temperature in °C"),
                     "stop_c":_num(m[2],1,150,"a cutoff temperature in °C"),"minimum_ram_mb":_int(m[3],1,10**7,"a RAM floor in MiB")}
    if not names and (m:=re.fullmatch(r"(?:run|start|test|check) (?:a |the )?(?:local |offline )?(?:sqlite|mixed workload) "
                                      rf"(?:benchmark|reliability check) (?:with|for) ({_COUNT}) (?:iterations|rounds)",q)):
        return 540, {"iterations":_spoken_int(m[1],10,150,"the number of in-memory trials")}


def _observations(raw,names,kinds,authorized):
    q = raw.casefold()
    if m := re.fullmatch(rf"(?:filter|show|review) (?:the |my |these )?(?:exported events|event log) (?:between|from) "
                         rf"({_CLOCK}) (?:and|to) ({_CLOCK})",raw,re.I):
        try:
            early,late = [datetime.fromisoformat(t.upper()) for t in m.groups()]
        except ValueError:
            raise ActionError("Use valid ISO times with UTC offsets.") from None
        if early>=late:
            raise ActionError("Choose a later end time.")
        return 224, {"events":_file(names,kinds,{"json"},"exported event JSON file"),"authorized":_authorized(authorized),
                     "after":early.isoformat(),"before":late.isoformat()}
    if re.fullmatch(r"(?:find|summarize|check|show) recurring errors in (?:these |my |the )?(?:exported events|event log|source)",q):
        return 236, {"events":_file(names,kinds,{"json"},"exported event JSON file"),"authorized":_authorized(authorized)}
    if m := re.fullmatch(r"(?:build|create|make|check) (?:a |an |the |my )?event timeline (?:from (?:my |the )?(?:exported events|event log) )?"
                         r"with gaps (?:over|longer than) (\d+) seconds?(?: (?:with |and )?shift ([\w.-]+) by ([+-]?\d+) seconds?)?",raw,re.I):
        settings = {"events":_file(names,kinds,{"json"},"event JSON file"),"authorized":_authorized(authorized),
                    "gap_seconds":_int(m[1],1,86400,"a gap in seconds")}
        if m[2]:
            if not re.fullmatch(_KEY,m[2]):
                raise ActionError("Choose a simple local component ID.")
            settings["offset_seconds"]={m[2]:_num(m[3],-86400,86400,"a clock correction")}
        return 238,settings
    if re.fullmatch(r"(?:total|summarize|check) (?:my |the |these )?(?:exported )?traffic counters",q):
        return 230, {"capture":_file(names,kinds,{"json"},"payload-free counter JSON file"),"authorized":_authorized(authorized)}
    if re.fullmatch(r"(?:check|measure|summarize) (?:gpu and encoder|graphics) headroom (?:from|using) (?:my |this |the )?(?:telemetry|source)",q):
        return 521, {"samples":_file(names,kinds,{"json"},"telemetry file")}
    if m := re.fullmatch(r"(?:simulate|model|replay) (?:local )?background pauses (?:from|using) (?:my |this |the )?telemetry "
                         r"(?:with|at) (?:a )?(\d+)% gpu (?:limit|threshold)",q):
        return 528, {"samples":_file(names,kinds,{"json"},"telemetry file"),"gpu_limit":_int(m[1],1,100,"a GPU percentage")}
    if re.fullmatch(r"(?:summarize|review|analyze|group) (?:my |the |this )?(?:exported )?telemetry by (?:utc )?day",q):
        return 539, {"samples":_file(names,kinds,{"json"},"telemetry file")}


def _documents(raw,names,kinds,authorized):
    q = raw.casefold()
    if re.fullmatch(r"(?:back up (?:my |the |these )?(?:selected )?files locally|"
                    r"(?:make|create|prepare) (?:a )?local backup of (?:my |the |these )?(?:selected )?files)",q):
        if not names or not kinds<=_ASSETS:
            raise ActionError("Select the documents or media for a local backup.")
        return 520, {"files":names,"authorized":_authorized(authorized)}
    if m := re.fullmatch(r"(?:prepare|create|make|test|verify|run|do) (?:a |an |the )?(?:local )?"
                         r"(restore drill|portable bundle|portable backup|backup restore|archival copy) "
                         r"(?:for|of|on|from|with) (?:these |my |the |selected )*(?:files|assets|documents|file|source)",q):
        if not names or not kinds<=_ASSETS:
            raise ActionError("Select the source documents or media to copy into the local package.")
        n = {"restore drill":239,"portable bundle":520,"portable backup":520,"backup restore":532,"archival copy":534}[m[1]]
        return n, {"files":names,"authorized":_authorized(authorized)}
    if re.fullmatch(r"(?:normalize|turn|map) (?:this |my |the )?(?:csv|table|source) (?:into|to|as) keyed json(?: records)?",q):
        return 506, {"table":_file(names,kinds,{"csv"},"CSV table")}
    if m := re.fullmatch(r"(?:prepare|make|create) (?:a )?local form draft (?:from|using) (?:my |the |this )?(?:record|source) "
                         r"(?:with|mapping|using) (.+)",q):
        mapping, fields = [], set()
        for term in _pieces(m[1],4):
            item = _fixed(term,r"(title|category|notes|color) (?:to|as) (title|category|summary|color)",
                          "Map title, category, notes or color to a draft field.")
            if item[2] in fields:
                raise ActionError("Assign each draft field at most once.")
            fields.add(item[2])
            mapping.append([item[2],item[1]])
        return 517, {"record":_file(names,kinds,{"json"},"approved JSON record"),"authorized":_authorized(authorized),"mapping":mapping}
    if m := re.fullmatch(rf"(?:preview|extract) (?:my |the |this )?(?:local )?audio library (?:clip|track) "
                         rf"from ({NUMBER})(?: seconds?)? to ({NUMBER}) seconds?",q):
        span = _range(m[1],m[2])
        if not .01<=span["end"]-span["start"]<=30:
            raise ActionError("Choose an audio library preview from 0.01 to 30 seconds long.")
        return 518, {"track":_file(names,kinds,AUDIO,"audio track"),"authorized":_authorized(authorized),**span}
    if m := re.fullmatch(rf"compare (?:these |my |the )?(?:two |2 )?local copies (?:from|for) ({_KEY}) and ({_KEY})",raw,re.I):
        if not kinds<={"txt","csv","json"} or m[1].casefold()==m[2].casefold():
            raise ActionError("Use two distinct local labels and two TXT, JSON or CSV copies.")
        return 519, {"copies":_pair(names,"local copies"),"peers":list(m.groups()),"authorized":_authorized(authorized)}
    if m := re.fullmatch(r"(?:warm up|prewarm|test) (?:my |the )?(?:image |photo )?decoder (?:using|with|on) "
                         r"(?:this |my |the )?(?:image|photo|source) (?:with|under) (?:a )?(\d+)\s*(bytes|kib|mib)(?: buffer| budget)?",q):
        total = int(m[1])*{"bytes":1,"kib":1024,"mib":1048576}[m[2]]
        return 524, {"image":_file(names,kinds,IMAGES,"source image"),"max_decoded_bytes":_int(total,64,8<<20,"a byte budget")}


def _word_jobs(raw):
    if m := re.fullmatch(rf"(?:checkpoint|resume) (?:a |the |my )?(?:local )?word count (?:job )?({_KEY}) "
                         rf"(?:with|and calculate) average (?:word )?length:\s*{QUOTE}",raw,re.I):
        return 510, {"job":m[1],"input":_literal(m[2],1000),"stages":["word_count","average_length"]}
    if m := re.fullmatch(rf"(?:test|check) (?:duplicate handling|deduplication) for (?:a |the )?(?:local )?"
                         rf"word count (?:job )?({_KEY}) (?:with|using) (\d+) (?:submissions|copies):\s*{QUOTE}",raw,re.I):
        return 511, {"job":m[1],"input":_literal(m[3],1000),"submissions":_int(m[2],2,16,"a submission count")}
    if m := re.fullmatch(rf"(?:compare|check) (?:the )?local (?:cli and api|command line and api) word counts? "
                         rf"(?:for|on) {QUOTE}",raw,re.I):
        content = _literal(m[1],1000)
        if content.startswith("-"):
            raise ActionError("Start the comparison with a text value.")
        return 514, {"argv":["--text",content],"body":{"text":content}}


def parse(words: str,names: list[str]) -> tuple[int,dict] | None:
    """Propose one typed local operation. No fallback IDs or synthesized file content."""
    if not isinstance(words,str) or not 1<=len(words)<=4096 or type(names) is not list or len(names)>16:
        return None
    normalized = " ".join(words.split())
    raw = LEAD.sub("",normalized,count=1).replace("“",'"').replace("”",'"').rstrip(" !?.")
    if re.match(r"^an? ",raw,re.I) and re.search(r"\bi(?: want| would like|['’]d like) ",normalized[:len(normalized)-len(raw)],re.I):
        raw = "Make "+raw
    if (not raw or ALWAYS_OTHER.search(raw) or DENY.search(raw) or SIDE_EFFECT.search(raw)
            or re.search(r"\bhive[- ]*\d+\b|://|[\\]|(?:^|\s)\.\./",raw,re.I)):
        return None
    confirmed = _LOCAL.match(raw)
    if confirmed:
        raw = LEAD.sub("",raw[confirmed.end():],count=1)
    if names:
        if not _SELECTED.search(raw):
            return None
        raw,names = _selection(raw,names)
    kinds = {_ext(n) for n in names}
    authorized = bool(confirmed)
    base = (_build(raw,names,kinds) or _android(raw.casefold(),names,kinds,authorized)
            or _system(raw,names,kinds,authorized))
    if base:
        return base
    if names:
        result = _observations(raw,names,kinds,authorized) or _documents(raw,names,kinds,authorized)
    else:
        result = _release(raw.casefold(),authorized) or _mobile(raw,authorized) or _word_jobs(raw)
    if result:
        return result
    from . import platform_language_edge as edge, platform_language_flow as flow
    from . import platform_language_policy as policy, platform_language_workstation as workstation
    for module in (flow,edge,policy,workstation):
        if proposal := module.parse(raw,names,kinds,authorized):
            return proposal
