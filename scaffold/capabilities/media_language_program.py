"""Offline TEE prompts for short programs, supplied note events, captions and draft text."""
from __future__ import annotations

from datetime import datetime
import re

from .media_language import (
    AUDIO, CLIP, COLOR, LANGUAGES, MAKE, NUMBER, SIZE, SOUND, VIDEOS, ActionError, _consent,
    _int, _num, _one, _pair, _range, _rights, _size,
)
from .media_language_scene import _pieces

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

N = NUMBER
QUOTE = r'"([^"\r\n]{1,1000})"'
LANG = "(?:"+"|".join(map(re.escape,LANGUAGES))+")"
SPAN = rf"({N})\s*(?:-|–|to)\s*({N})(?:\s*(?:s|seconds?))?"


def _rows(raw, limit=12):
    # Semicolons separate rows only outside quoted content.
    fields, start = [], 0
    for m in re.finditer(r'"[^"]*"|;',raw):
        if m[0]==";":
            fields.append(raw[start:m.start()].strip())
            start = m.end()
    fields.append(raw[start:].strip())
    if len(fields)>limit or not all(fields):
        raise ActionError(f"Supply one to {limit} entries separated by semicolons.")
    return fields


def _fixed(raw, pattern, help_text):
    result = re.fullmatch(pattern, raw, re.I)
    if not result:
        raise ActionError(help_text)
    return result


def _literal(words, limit):
    if not words.strip() or len(words.strip())>limit:
        raise ActionError(f"Provide a quoted line of one to {limit} characters.")
    return words.strip()


def _quotes(raw, limit=12, width=300):
    return [_literal(_fixed(row,QUOTE,"Put each line in quotes and separate the lines with semicolons.")[1],width)
            for row in _rows(raw,limit)]


def _video_size(w,h):
    a,b = _size(w or 640,h or 360)
    if a%2 or b%2 or min(a,b)<64 or a*b>1920*1080:
        raise ActionError("Choose even video dimensions of at least 64 pixels, within two megapixels.")
    return [a,b]


def _cues(raw, label, max_text, count=40):
    entries = []
    for row in _rows(raw,count):
        match = _fixed(row,rf"(?:from )?{SPAN} {QUOTE}",'Give each line a time window in seconds such as 0 to 2 "Hello."')
        item = _range(match[1],match[2])
        if label=="text" and (item["end"]>300 or item["end"]-item["start"]<.08
                             or entries and item["start"]<entries[-1]["end"]):
            raise ActionError("Keep speech windows separate, in order and within five minutes.")
        if label=="caption" and not .5<=item["end"]-item["start"]<=30:
            raise ActionError("Use moments between half a second and 30 seconds long.")
        item[label] = _literal(match[3], max_text)
        entries.append(item)
    return entries


def _production(raw,names,consent,rights):
    if m := re.fullmatch(rf"dub {CLIP} (?:in|into) ({LANG}) with (?:my |the )?approved (?:translation|lines|script):\s*(.+)",raw,re.I):
        return 318, {"video":_one(names,"recorded clip"),"language":LANGUAGES[m[1].lower()],
                     "consent":_consent(consent),"translation_approved":True,"cues":_cues(m[2],"text",400)}
    if m := re.fullmatch(rf"{MAKE}(?:({COLOR}) )?(?:promo|promotional video|promo video) (?:from|with) "
                         rf"(?:my |the |these )?(?:clips|videos|shots)(?: at {SIZE})? with (?:my |the )?approved headline {QUOTE}",raw,re.I):
        if not 2<=len(names)<=8:
            raise ActionError("Select two to eight clips in order for a promotional video.")
        title = _literal(m[4],96)
        return 319, {"shots":[{"video":name} for name in names], "headline":title,"approved_claims":[title],
                     "rights":_rights(rights),"color":(m[1] or "gold").casefold(),"size":_video_size(m[2],m[3])}
    if m := re.fullmatch(rf"{MAKE}(?:({COLOR}) )?(?:video )?series {QUOTE} (?:from|with) "
                         rf"(?:my |the |these )?(?:clips|videos|episodes)(?: at {SIZE})?(?: with)? (?:episode )?titles:\s*(.+)",raw,re.I):
        titles = _quotes(m[5],6,48)
        title = _literal(m[2],40)
        if not 2<=len(names)==len(titles)==len(set(titles)) or max(map(len,titles))+len(title)+8>96:
            raise ActionError("Choose two to six clips with one distinct short episode title per clip.")
        return 320, {"series":title,"color":(m[1] or "gold").casefold(),"rights":_rights(rights),
                     "size":_video_size(m[3],m[4]),"episodes":[{"video":name,"title":t} for name,t in zip(names,titles)]}
    if m := re.fullmatch(rf"{MAKE}(?:vertical |9:16 )?(?:captioned |titled )?(?:highlights?|highlight clips?|featured clips?) "
                         rf"(?:from|of) {CLIP}(?: at {SIZE})?:\s*(.+)",raw,re.I):
        size = _video_size(m[1] or 360,m[2] or 640)
        if size[0]*16!=size[1]*9:
            raise ActionError("Supply a 9 by 16 portrait size such as 360×640.")
        return 357, {"video":_one(names,"video"),"rights":_rights(rights),"size":size,"moments":_cues(m[3],"caption",60,6)}
    if m := re.fullmatch(rf"(?:add|overlay|show|place) (?:an? )?(?:animated )?(?:lower[- ]thirds?|alerts?) "
                         rf"(?:on|over|in|to) {CLIP}:\s*(.+)",raw,re.I):
        alerts = []
        for row in _rows(m[1]):
            event = _fixed(row,rf"(?:frames? )?(\d+)(?:-|–| to )(\d+) {QUOTE}",'Supply frame ranges such as 4 to 16 "Welcome".')
            start = _int(event[1],alerts[-1]["until"] if alerts else 0,20000,"the start frame")
            alerts.append({"frame":start,"until":_int(event[2],start+3,20000,"the end frame"),"text":_literal(event[3],48)})
        return 351, {"video":_one(names,"recorded program"),"alerts":alerts}


def _cameras(q,names,consent):
    if m := re.fullmatch(rf"preview (?:a |the )?(?:recorded )?window (?:in|from) {CLIP} "
                         r"from \(?(\d+),\s*(\d+)\)? to \(?(\d+),\s*(\d+)\)? for (\d+) frames",q):
        window = [_int(v,0,8192,"a frame coordinate") for v in m.group(1,2,3,4)]
        if any(s<16 or s%2 for s in (window[2]-window[0],window[3]-window[1])):
            raise ActionError("Choose an even window at least 16 pixels tall and wide.")
        return 342, {"video":_one(names,"recorded video"),"preview":True,"consent":_consent(consent),
                     "window":window,"stop_frame":_int(m[5],1,20000,"a preview frame count")}
    if m := re.fullmatch(rf"(?:test|check|benchmark) (?:the )?(?:offline |local )?(?:4k|uhd) (?:encoder|encoding) "
                         rf"(?:on|with|for) {CLIP} (?:at|against|with) (?:a )?({N})\s*mbps(?: uplink| budget)?",q):
        return 346, {"video":_one(names,"4K recording up to three seconds"),"uplink_mbps":_num(m[1],.1,10000,"a declared Mbps budget")}
    if m := re.fullmatch(r"(?:switch|cut) between (?:these |my |the )?(?:two |2 )?(?:recorded |aligned )?(?:videos|clips|angles|recordings)"
                         r"( by motion| using motion| by frame| using cues)?(?::\s*(.+))?",q):
        motion = "motion" in (m[1] or "")
        if not m[2] and not motion:
            raise ActionError("List camera changes by frame or ask for cuts by motion.")
        events = []
        manual = False
        for row in _rows(m[2],64) if m[2] else []:
            event = _fixed(row,r"(?:at )?frame (\d+) (?:(use|take|hold|lock) camera ([12])|release)",
                           "Use a frame number followed by ‘use camera 1’, ‘hold camera 2’ or ‘release’.")
            entry = {"frame":_int(event[1],events[-1]["frame"] if events else 0,20000,"a frame number")}
            if event[2] is None:
                if not manual:
                    raise ActionError("Only release a held camera.")
                entry.update(action="release")
                manual = False
            else:
                hold = event[2] in ("hold","lock")
                if manual and not hold:
                    raise ActionError("Release the held camera before another automatic cut.")
                entry.update(action="manual" if hold else "auto",camera=int(event[3])-1)
                manual = hold
            events.append(entry)
        return (359 if motion else 350), {"sources":_pair(names,"recorded camera angles"),
                                         "events":events,"consent":_consent(consent)}


def _sound(raw,names,consent,rights):
    if m := re.fullmatch(r"route (?:my |these |the )?(?:tracks|recordings|sources) to (?:the |a )?master "
                         r"(?:bus|mix) at (.+)",raw,re.I):
        amounts = _pieces(m[1].casefold(),8)
        if len(amounts)!=len(names):
            raise ActionError("Choose one gain in dB per recording, in selection order.")
        inputs, routes = {}, []
        for i,(name,amount) in enumerate(zip(names,amounts),1):
            match = _fixed(amount,rf"([+-]?{N})\s*db","Supply the gain for each recording in dB.")
            key = f"track{i}"
            inputs[key]=name
            routes.append({"source":key,"bus":"master","gain_db":_num(match[1],-50,12,"gain in dB")})
        return 348, {"inputs":inputs,"routes":routes}
    if m := re.fullmatch(rf"match (?:the )?(?:pace|speed|speaking rate) of {SOUND} with (?:a |the )?stock voice "
                         rf"for (timing only|local pacing only):\s*(?:sample|transcript) {QUOTE};\s*preview {QUOTE}",raw,re.I):
        return 338, {"audio":_one(names,"voice sample"),"rights":_rights(rights),"consent":_consent(consent),
                     "grant":m[1],"sample_words":_literal(m[2],500),"preview":_literal(m[3],400)}
    if m := re.fullmatch(rf"(?:answer|respond to) (?:this |my |the )?active (?P<desktop>desktop )?voice turn (?:using|with) (?:a )?local avatar"
                         r"(?: using approved replies)?:\s*(.+)",raw,re.I):
        turns = []
        for row in _rows(m[2],16):
            event = _fixed(row,rf"when {QUOTE} (?:say|answer|reply) {QUOTE}",'Use a matching pair such as when "Hello" say "Welcome."')
            turns.append({"when":_literal(event[1],160),"say":_literal(event[2],90)})
        if len({tuple(re.findall(r"\w+",t["when"].casefold())) for t in turns})!=len(turns):
            raise ActionError("Provide at most one reply per phrase.")
        return 358, {"speech":_one(names,"recorded request"),"consent":_consent(consent),"stop":False,"responses":turns,
                     **({"desktop_commands":True} if m["desktop"] else {})}


def _notes(q):
    m = re.fullmatch(rf"(?:{MAKE}|play (?:a )?|write (?:a )?)(midi|sine|bell)(?: note| notes| exercise| instrument)?"
                     r" at (\d+)\s*bpm:\s*(.+)",q)
    if not m:
        return None
    bpm = _int(m[2],30,260,"a tempo in bpm")
    notes = []
    for row in _rows(m[3],128):
        event = _fixed(row,rf"(?:note |pitch )?(\d+)(?: at (?:beat )?({N}))? for ({N}) beats?(?: (?:with |at )?velocity (\d+))?",
                       "Enter each MIDI pitch, starting beat, duration in beats and optional velocity.")
        start = _num(event[2] or 0,0,200,"a starting beat")
        duration = _num(event[3],1/480,64,"a duration in beats")
        if round(start*480)+round(duration*480)>bpm*960:
            raise ActionError("Use a note sequence lasting two minutes or less.")
        notes.append([_int(event[1],0,127,"a MIDI pitch"),start,duration,_int(event[4] or 88,1,127,"a velocity")])
    settings = {"bpm":bpm,"notes":notes}
    if m[1]=="midi":
        return 328, settings
    return 329, {**settings,"instrument":m[1]}


def _schedule(raw,names,kinds,rights):
    match = re.fullmatch(rf"(?:draft|prepare) (?:an? |my )?(?:local |offline )(?:post schedule|posting plan|social post draft)"
                         rf"( with (?:this |the )?asset)? for (.+?) at "
                         rf"(\d{{4}}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d)):\s*{QUOTE}",raw,re.I)
    if not match:
        return None
    if len(names)!=int(bool(match[1])) or not kinds<={"mp4","png","jpg","webp","wav"}:
        raise ActionError("For an optional media attachment say ‘with this asset’ and select one compatible file.")
    aliases = _pieces(match[2],16)
    if len(set(a.casefold() for a in aliases))!=len(aliases) or not all(re.fullmatch(r"[a-zA-Z0-9][\w.-]{0,47}",a) for a in aliases):
        raise ActionError("Use distinct local account labels without addresses or tokens.")
    when = match[3].upper()
    try:
        datetime.fromisoformat(when)
    except ValueError:
        raise ActionError("Choose a valid date and time with a UTC offset.") from None
    posts = [{"account_alias":alias, "text":_literal(match[4],1000),"at":when,
              **({"asset":names[0]} if names else {})} for alias in aliases]
    settings = {"draft_only":True,"rights":_rights(rights)}
    if len(posts)==1:
        return 352, {**posts[0],**settings}
    return 360, {**settings,"posts":posts}


def _chat(raw):
    q = re.fullmatch(r"(?:review|scan|check) (?:the |my )?chat (?:lines|messages) for (.+?):\s*(.+)",raw,re.I)
    if q:
        phrases = _quotes(q[1],32,64)
        messages = _quotes(q[2],200,500)
        if len({s.casefold() for s in phrases})!=len(phrases):
            raise ActionError("Use distinct phrases to review.")
        return 353, {"messages":messages,"rules":[{"name":f"rule {i}","phrase":s} for i,s in enumerate(phrases,1)]}
    if m := re.fullmatch(r"(?:translate|match) (?:my |these )?chat (?:lines|messages) (?:using|with) "
                         r"(?:my |the )?([a-zA-Z -]{2,32}) phrasebook (.+?):\s*(.+)",raw,re.I):
        pairs = []
        for row in _rows(m[2],120):
            item = _fixed(row,rf"{QUOTE} (?:means|to|=) {QUOTE}",'Supply a phrasebook entry such as "Hello" means "Bonjour".')
            pairs.append([_literal(s,300) for s in item.groups()])
        if len({a.casefold() for a,_ in pairs})!=len(pairs):
            raise ActionError("Supply one translation per phrase.")
        return 355, {"language":m[1].strip(),"translations":pairs,"messages":_quotes(m[3],120)}
    if m := re.fullmatch(rf"draft (?:a )?chat (?:reply|response) to {QUOTE} using (?:my |the )?approved replies:\s*(.+)",raw,re.I):
        context = []
        for row in _rows(m[2],24):
            pair = _fixed(row,rf"([\w, -]{{1,120}}) (?:means|->|=) {QUOTE}",'Use topic words followed by an approved reply in quotes.')
            tags = _pieces(pair[1],16)
            if not all(re.fullmatch(r"\w{1,32}",tag) for tag in tags):
                raise ActionError("Choose single-word topics such as ‘time’ or ‘gallery’.")
            context.append({"tags":tags,"answer":_literal(pair[2],300)})
        return 356, {"question":_literal(m[1],400),"context":context}


def parse(raw,names,kinds,consent,rights):
    raw = raw.replace("“",'"').replace("”",'"')
    q = raw.casefold()
    if schedule:=_schedule(raw,names,kinds,rights):
        return schedule
    if not names:
        return _notes(q) or _chat(raw)
    if kinds=={"pcm"}:
        if m := re.fullmatch(r"save (?:these |my |the )?(?:recorded )?(mono|stereo) pcm16 (?:chunks|files|recordings?) "
                             r"as (?:a |one )?wav(?: file)? at (\d+)\s*(hz|khz)",q):
            unit = 1000 if m[3]=="khz" else 1
            return 322, {"pcm_chunks":names,"rate":_int(int(m[2])*unit,8000,48000,"a PCM rate in Hz"),
                         "channels":1 if m[1]=="mono" else 2,"consent":_consent(consent),"persist":True}
        return None
    if kinds<={"txt","md"}:
        if m := re.fullmatch(rf"{MAKE}(?:spoken )?(?:podcast|audio digest)(?: episode)? {QUOTE} from (?:these |my |the )?"
                             r"(?:notes|excerpts|sources)(?: using (?:these )?excerpts)?:\s*(.+)",raw,re.I):
            excerpts = _quotes(m[2],12,480)
            if len(excerpts)!=len(names):
                raise ActionError("Choose one exact quoted excerpt from each selected document in order.")
            return 339, {"title":_literal(m[1],100),"rights":_rights(rights),
                         "sections":[{"source":n,"text":t} for n,t in zip(names,excerpts)]}
        return None
    if kinds<=VIDEOS or kinds<=AUDIO:
        if m := re.fullmatch(rf"(?:{MAKE}|add |record )(?:timed )?audio descriptions? for (?:{CLIP}|{SOUND})(?: in ({LANG}))?:\s*(.+)",raw,re.I):
            return 337, {"recording":_one(names,"recording"),"consent":_consent(consent),
                         "language":LANGUAGES[(m[1] or "english").lower()],"descriptions":_cues(m[2],"text",400)}
        if kinds<=VIDEOS:
            return _production(raw,names,consent,rights) or _cameras(q,names,consent)
        return _sound(raw,names,consent,rights)
    return None
