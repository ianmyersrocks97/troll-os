"""Local utility actions over selected files or explicitly supplied values."""
from __future__ import annotations

import re

from .office_language import _DEC, _bounded, _match, _number
from .utilities_language_core import HASH, ID, Q, STAMP, check, fixed, labels, rows, stamp, unique

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_SAFE = (".txt",".md",".csv",".tsv",".json",".png",".jpg",".jpeg",".webp",".pdf",
         ".docx",".xlsx",".pptx",".wav",".mp4",".bin",".glb",".zip",".img",".raw",".enc")


def _files(r):
    w = r.words
    if m := _match(rf"(?:mark|annotate|label) (?:this |my |the )?(?:screenshot|screen capture) "
                   rf"(?:with )?{Q} (?:in a box )?from (\d+),\s*(\d+) to (\d+),\s*(\d+)",w):
        box = [_bounded(v,0,10000) for v in m.groups()[1:]]
        x,y,right,bottom = box
        label = r.literal(m[1],50)
        check(label.isascii() and y>=26 and right-x>=8 and bottom-y>=8,
              "Use a short ASCII label and an 8-pixel or larger box below the 26-pixel label margin.")
        return 8, {"source":r.selected((".png",))[0],"capture_consent":r.require_consent(),"label":label,"box":box}
    if m := _match(r"(?:assemble|combine|turn) (?:these |my |the )?(?:selected )?(?:screenshots|screen captures) "
                   r"into (?:a |an )?(?:silent )?gif (?:with|at) (\d+)\s*ms per frame",w):
        frames = r.selected((".png",),2,16)
        delay = _bounded(m[1],50,2000)
        check(delay%10==0 and len(frames)*delay<=30000,"Use a multiple of 10 ms over at most 30 seconds.")
        return 9, {"frames":frames,"capture_consent":r.require_consent(),"frame_ms":delay}
    if m := _match(rf"(package|plan packaging) (?:this |my |the )?text file as (?:a )?docx and (?:a )?pdf "
                   rf"in (?:a )?zip (?:named|titled) {Q}",w):
        title = r.literal(m[2],90)
        check(title.isascii(),"Choose an ASCII document title.")
        r.require_permission()
        return 20, {"source":r.selected((".txt",))[0],"title":title,"goal":"Package DOCX and PDF in a ZIP",
                    "allowed":["docx","pdf","zip"],"dry_run":m[1].lower().startswith("plan")}
    if m := _match(rf"(?:restore|recover) (?:this |my |the )?(?:local )?(?:hive )?(?:backup|snapshot) "
                   rf"(?:with|using) (?:original )?sha-?256 ({HASH})",w):
        return 31, {"archive":r.selected((".zip",))[0],"sha256":m[1].lower()}
    if m := _match(r"(copy|recover pngs from) (?:this |my |the )?unmounted (?:virtual |raw )?disk image file",w):
        check(r.owner,"Confirm you own the selected unmounted disk image file. Physical drives are unsupported.")
        return (32 if m[1].lower()=="copy" else 33), {"source":r.selected((".img",".raw"))[0],"owned":True,"unmounted":True}
    if m := _match(r"(?:review|estimate|check) (?:the )?(?:reclaimable space|storage savings) "
                   r"(?:in|for|among) (?:my |these |the )?(?:selected )?files(?: protecting (?:the )?first (\d+) files?)?",w):
        names = r.selected(_SAFE,2,16)
        count = _bounded(m[1],1,len(names)) if m[1] else 0
        return 39, {"files":names,"protected_roots":[],"dependencies":names[:count]}


def parse(r):
    if r.names:
        return _files(r)
    w = r.words
    if m := _match(rf"convert ({_DEC}) ([a-z]{{3}}) to ([a-z]{{3}}) (?:with|using) (?:my )?rate "
                   rf"1 ([a-z]{{3}}) (?:is|equals|=) ({_DEC}) ([a-z]{{3}}) from {Q} at ({STAMP})",w):
        amount,rate = _number(m[1]),_number(m[5])
        base,quote = m[2].upper(),m[3].upper()
        check(base!=quote and base==m[4].upper() and quote==m[6].upper() and 0<=amount<=1e9 and 1e-9<=rate<=1e9,
              "Give matching currency codes and a positive, dated exchange rate.")
        return 3, {"amount":amount,"from":base,"to":quote,"rates":{base:1,quote:rate},
                   "source":r.literal(m[7],160),"timestamp":stamp(m[8]).isoformat()}
    if m := _match(r"(?:show|recall) (?:the )?(\d+)(?:st|nd|rd|th)? newest (?:local )?snippet "
                   r"from (?:these )?non[- ]sensitive snippets (?:in )?oldest first:\s*(.+)",w):
        snippets = [{"text":r.literal(fixed(row,Q,"Put each supplied snippet in quotes.")[0],2000),"sensitive":False}
                    for row in rows(m[2],100)]
        return 13, {"approved":r.require_permission(),"snippets":snippets,"recall":_bounded(m[1],1,len(snippets))-1}
    if m := _match(rf"(?:count|check|review) (?:recorded )?reconnects for ({ID}) model ({ID}) "
                   r"(?:with|among) supported models? (.+?):\s*(.+)",w):
        supported = labels(m[3])
        check(m[2] in supported,"Use a model on the supplied support list.")
        events = []
        previous = None
        for line in rows(m[4]):
            event = fixed(line,rf"(connected|disconnected) at ({STAMP})","Give each recorded state and timestamp in order.")
            when = stamp(event[2])
            check(previous is None or previous<when,"List recorded events in increasing time order.")
            previous = when
            events.append({"device":m[1],"at":when.isoformat(),"connected":event[1].lower()=="connected"})
        return 16, {"operation":"inspect","device":m[1],"model":m[2],"supported_models":supported,"events":events}
    if m := _match(rf"(?:find|locate|show me) {Q} in (?:this |my |the )?(?:exported )?(?:interface|accessibility) tree:\s*(.+)",w):
        target = r.literal(m[1],150)
        tree = []
        for row in rows(m[2]):
            item = fixed(row,rf"({ID}) (menu|panel|button|tab|textbox|link|toolbar) {Q} "
                         rf"(?:under ({ID})|at root) (enabled|disabled)",
                         "Name the control, role, quoted label, parent or root, and enabled or disabled state.")
            check(not item[4] or item[4] in {t["id"] for t in tree},"Put each parent before its children.")
            tree.append({"id":item[1],"role":item[2].lower(),"label":r.literal(item[3],150),"parent":item[4],
                         "enabled":item[5].lower()=="enabled"})
        check(sum(t["label"].casefold()==target.casefold() for t in tree)==1,"Use the exact label of a single control.")
        return 19, {"question":target,"tree":unique(tree)}
