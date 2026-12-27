"""Offline lesson tools. No arbitrary code, control of a device or automatic playback."""
from __future__ import annotations

import re

from .office_language import _DEC, _bounded, _match, _number
from .utilities_language_core import ID, Q, check, fixed, parts, rows, unique

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_LANG = {"english":"en","french":"fr","spanish":"es","german":"de","italian":"it","portuguese":"pt"}
_CODES = "(?:"+"|".join(_LANG)+")"


def _cues(r,raw,paired=False):
    cues,memory = [],{}
    for row in rows(raw,100):
        pattern = rf"(\d{{1,7}}) to (\d{{1,7}})\s*ms {Q}"+(rf" means {Q}" if paired else "")
        line = fixed(row,pattern,"Specify increasing start and end times in ms and quote the exact text for every cue.")
        start,end = int(line[1]),int(line[2])
        phrase = r.literal(line[3],400)
        check((not cues or start>=cues[-1]["end_ms"]) and end>start and "-->" not in phrase,
              "Use non-overlapping time ranges and plain caption text.")
        cues.append({"start_ms":start,"end_ms":end,"text":phrase})
        if paired:
            translated = r.literal(line[4],400)
            check("-->" not in translated and memory.get(phrase,translated)==translated,"Use one translation per source line.")
            memory[phrase]=translated
    return cues,memory


def _recordings(r):
    w = r.words
    if m := _match(rf"(?:prepare|make|build) (?:a |an )?(captioned|accessible) video lesson {Q} "
                   rf"from (?:this |my |the )?mp4(?: with visual description {Q})? and captions:\s*(.+)",w):
        check((m[1].lower()=="accessible")==bool(m[3]),"Include a visual description for an accessible video lesson.")
        cues,_ = _cues(r,m[4])
        data = {"video":r.selected((".mp4",))[0],"authorized":r.require_permission(),"title":r.literal(m[2],120),"captions":cues}
        if m[3]:
            return 139, {**data,"descriptions":r.literal(m[3],1800)}
        return 128, data
    if m := _match(rf"(?:transcribe|check|review) (?:this |my |the )?(?:recorded )?lesson dictation"
                   rf"(?: (?:with|against) reference {Q})?",w):
        data = {"audio":r.selected((".wav",))[0],"consent":r.require_consent()}
        if m[1]:
            data["reference"]=r.literal(m[1],800)
            check(re.search(r"\w",data["reference"]),"Quote the spoken words.")
        return 130,data
    if m := _match(rf"(?:make|save|prepare) bilingual lesson captions for (?:this |my |the )?wav "
                   rf"from ({_CODES}) to ({_CODES}) using my translations:\s*(.+)",w):
        check(m[1].lower()!=m[2].lower(),"Choose two different languages.")
        cues,memory = _cues(r,m[3],True)
        return 136, {"audio":r.selected((".wav",))[0],"consent":r.require_consent(),"captions":cues,
                     "translations":memory,"from":_LANG[m[1].lower()],"to":_LANG[m[2].lower()]}


def _expression(raw,variable=False):
    # Keep the local lesson evaluator's inputs to simple arithmetic tokens.
    term = r"(?:x|\d{1,8}(?:\.\d{1,5})?)" if variable else r"\d{1,8}(?:\.\d{1,5})?"
    check(len(raw)<=100 and re.fullmatch(rf"-?{term}(?:\s*[-+*/]\s*{term}){{0,12}}",raw),
          "Use a short arithmetic expression with numbers and ordinary operators.")
    return raw


def parse(r):
    if r.names:
        return _recordings(r)
    w = r.words
    if m := _match(rf"(?:grade|check|mark) (?:the |my )?(square|fahrenheit|absolute) exercise "
                   rf"(?:with|using) (?:answer )?{Q}",w):
        return 127, {"exercise":m[1].lower(),"submission":_expression(r.literal(m[2],100),True)}
    if m := _match(rf"(?:save|generate|make) (?:an? )?(?:offline )?spoken lesson in "
                   rf"(english|british english|french|spanish|german|italian|brazilian portuguese) "
                   rf"at (\d{{2,3}}) (?:wpm|words per minute):\s*{Q}",w):
        voice = {**_LANG,"english":"en-us","british english":"en-gb","brazilian portuguese":"pt-br"}[m[1].lower()]
        script = r.literal(m[3],850)
        check(not any(v in script for v in ("<",">","[[","]]")),"Use plain spoken text.")
        return 129, {"language":voice,"text":script,"wpm":_bounded(m[2],95,235)}
    if m := _match(rf"(?:preview|test|simulate) (?:the |my )?lesson reader command {Q} from page (\d{{1,3}}) "
                   r"allowing (.+?) on pages:\s*(.+)",w):
        phrase = r.literal(m[1],80).strip().lower().removesuffix(".")
        allowed = parts(m[3].lower(),3)
        check(phrase in allowed and set(allowed)<={"next page","previous page","first page"} and len(set(allowed))==len(allowed),
              "Allow the exact reader command next page, previous page or first page.")
        pages = [r.literal(fixed(line,Q,"Put each page in quotes.")[0],800) for line in rows(m[4],100)]
        page = _bounded(m[2],1,len(pages))
        check(phrase=="first page" or 1<=page+(1 if phrase=="next page" else -1)<=len(pages),
              "Choose a command that stays within these pages.")
        return 132, {"transcript":phrase,"allow":allowed,"page":page,"pages":pages}
    if m := _match(rf"(?:grade|check|practice) (?:my |a )?({_CODES}) conversation {Q}:\s*(.+)",w):
        turns = []
        for row in rows(m[3],50):
            entry = fixed(row,rf"({ID}) prompt {Q} accepts (.+?) (?:my )?answer {Q}",
                          "Supply the turn ID, quoted prompt, allowed replies and the actual answer.")
            options = [r.literal(fixed(v,Q,"Quote each accepted answer.")[0],400) for v in parts(entry[3],8)]
            answer = r.literal(entry[4],400)
            check(all(re.search(r"\w",s) for s in [*options,answer]),"Use words in each answer.")
            turns.append({"id":entry[1],"prompt":r.literal(entry[2],400),"responses":options,"answer":answer})
        return 135, {"language":_LANG[m[1].lower()],"scenario":r.literal(m[2],160),"turns":unique(turns)}
    if m := _match(rf"(?:build|create|make) (?:an? )?(?:interactive |offline )?arithmetic course {Q} for {Q}:\s*(.+)",w):
        lessons = []
        for row in rows(m[3],30):
            item = fixed(row,rf"({ID}) objective {Q} lesson {Q} exercise {Q} answer ({_DEC})",
                         "Give each unit an ID, quoted objective, lesson and arithmetic exercise, plus its numeric answer.")
            lessons.append({"id":item[1],"objective":r.literal(item[2],120),"lesson":r.literal(item[3],1000),
                            "expression":_expression(r.literal(item[4],100)),"answer":_number(item[5])})
        return 140, {"title":r.literal(m[1],100),"learner":r.literal(m[2],80),"lessons":unique(lessons)}
