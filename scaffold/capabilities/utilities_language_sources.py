"""Requests about saved pages and feeds. All locations remain inert source metadata."""
from __future__ import annotations

import re

from .office_language import _DATE, _bounded, _day, _match
from .utilities_language_core import ID, HASH, Q, STAMP, check, fixed, labels, parts, rows, stamp, unique

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_HOST = r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"
_PATH = r"(?:/[a-z0-9_~-][a-z0-9_.~-]{0,88}){0,8}/?"
_LINK = _HOST+_PATH
_TYPES = {"txt":"text/plain","json":"application/json","png":"image/png","csv":"text/csv"}


def _host(raw):
    check(raw.isascii() and len(raw)<=253 and _match(_HOST,raw),"Use a plain HTTPS host name as source metadata.")
    return "https://"+raw.lower()


def _link(raw, origins):
    host,slash,part = raw.partition("/")
    origin = _host(host)
    check(origin in origins and raw.isascii() and len(raw)<=680,"Use a page from your approved HTTPS hosts.")
    return origin+slash+part


def _fields(r,raw,maximum=24):
    values = [r.literal(part,80) for part in parts(raw,maximum)]
    check(len({v.casefold() for v in values})==len(values) and all(":" not in v for v in values),
          "Use distinct field names without colons.")
    return values


def _saved_file(r,command,body,origins):
    if m := _match(rf"(?:read|list|filter) (?:my |the )?saved rss feed(?: for {Q})? "
                   rf"from ({STAMP}) to ({STAMP})(?: excluding ids (.+))?",command):
        start,end = stamp(m[2]),stamp(m[3])
        check(end>=start,"Use an increasing RSS date range.")
        link = fixed(body,_LINK,"Give the original RSS host and path.")[0]
        data = {"source":r.selected((".rss",".xml"))[0],"url":_link(link,origins),
                "since":start.isoformat(),"as_of":end.isoformat(),"seen":labels(m[4]) if m[4] else []}
        if m[1]:
            return 109, {**data,"term":r.literal(m[1],80)}
        return 104, data
    if m := _match(rf"(?:verify|import) (?:this |the )?saved (?:(csv|txt|png|json) file|public dataset "
                   rf"({ID}) version ({ID}) by {Q} dated ({_DATE}) with columns (.+))",command):
        item = fixed(body,rf"({_LINK}) (?:directly|via (.+?)) (\d{{1,7}}) bytes? sha-?256 ({HASH})",
                     "Give the saved file’s host/path, any redirects or ‘directly’, byte count and recorded SHA-256.")
        links = [_link(item[1],origins)]+[_link(fixed(u,_LINK,"Use a hostname and path.")[0],origins)
                                        for u in parts(item[2],4)] if item[2] else [_link(item[1],origins)]
        check(len(set(links))==len(links),"List each captured redirect once.")
        kind = (m[1] or "csv").lower()
        source = r.selected(("."+kind,))[0]
        manifest = {"url":links[0],"redirects":links[1:],"bytes":_bounded(item[3],1,2_000_000),
                    "sha256":item[4].lower(),"mime":_TYPES[kind]}
        if m[1]:
            return 103, {"source":source,"manifest":manifest}
        manifest.update(public=True,dataset=m[2],version=m[3],agency=r.literal(m[4],100),date=_day(m[5]),
                        schema=_fields(r,m[6],64))
        return 111, {"source":source,"manifest":manifest}


def _settings(r,command):
    if m := _match(rf"(read|archive|bookmark) (?:this |my |the )?saved (?:article|page) "
                   rf"captured (?:at )?({STAMP})(?: with tags (.+))?",command):
        n = {"read":101,"archive":107,"bookmark":105}[m[1].lower()]
        check(bool(m[3])==(n==105),"Give tags only when bookmarking a saved page.")
        data = {"captured_at":stamp(m[2]).isoformat()}
        if m[3]:
            data["tags"]=labels(m[3],30)
        return n,data
    if m := _match(rf"(?:find|search for) {Q} in saved (pages|papers) dated ({_DATE}) (?:to|through) ({_DATE})",command):
        start,end = _day(m[3]),_day(m[4])
        query = r.literal(m[1],160)
        check(start<=end and 1<=len(set(re.findall(r"[\w-]+",query)))<=12,
              "Use increasing dates and one to twelve search terms.")
        return (102 if m[2].lower()=="pages" else 112), {"query":query,"start":start,"end":end}
    if m := _match(r"(?:extract|read) table (\d{1,2}) with columns (.+?) from (?:the |this )?saved page",command):
        return 108, {"table_index":_bounded(m[1],1,30)-1,"schema":_fields(r,m[2],64)}
    if m := _match(r"(?:review|check) saved page links with recorded statuses (.+)",command):
        return 110, {"responses":m[1]}
    if m := _match(r"(?:compare|extract) saved (product fields|page fields|provider terms) (.+)",command):
        n = {"product fields":106,"page fields":115,"provider terms":117}[m[1].lower()]
        return n, {"fields":_fields(r,m[2])}
    if m := _match(rf"compare saved reports about {Q} on ({_DATE}) for (.+)",command):
        return 113, {"event":r.literal(m[1],150),"event_date":_day(m[2]),"fields":_fields(r,m[3])}
    if _match(r"(?:summarize|quote|extract excerpts from) (?:this |my |the )?saved (?:page|article)",command):
        return 114, {}
    if m := _match(rf"(?:compare|review) saved prices for sku ({ID}) in ([a-z]{{3}})",command):
        return 116, {"sku":m[1],"currency":m[2].upper()}
    if m := _match(rf"(?:review|compare) saved (literature|claims) for {Q} using fields (.+)",command):
        return (118 if m[1].lower()=="literature" else 119), {"question":r.literal(m[2],300),"fields":_fields(r,m[3])}
    if m := _match(rf"(?:build|update) (?:my |a |the )?saved evidence ledger(?: from previous sha-?256 ({HASH}))?"
                   r"(?: retracting (.+))?",command):
        result = {"retract":labels(m[2]) if m[2] else []}
        if m[1]:
            result["previous_sha256"]=m[1].lower()
        return 120, result


def _page(r,n,raw,name,origins):
    base = rf"({ID}) {Q} from ({_LINK}) dated ({_DATE})"
    extra = {106:rf" model {Q}",112:rf" by (.+) in {Q}",120:r"(?: after (.+))?",
             118:rf" (primary|secondary) group ({ID})",119:rf" (primary|secondary) group ({ID})"}.get(n,"")
    item = fixed(raw,base+extra,"Match each capture with an ID, quoted title, source host/path, date and required metadata.")
    source = {"id":item[1],"title":r.literal(item[2],240),"url":_link(item[3],origins),"date":_day(item[4]),"file":name}
    if n==106:
        source["model"]=r.literal(item[5],120)
    if n==112:
        source.update(authors=[r.literal(v,120) for v in parts(item[5],60)],publication=r.literal(item[6],150))
    if n in (118,119):
        source.update(primary=item[5].lower()=="primary",source_group=item[6])
    if n==120:
        source["depends"]=labels(item[5],30) if item[5] else []
    return source


def parse(r):
    header = _match(r"(.+?) from approved https hosts? ([^:]+):\s*(.+)",r.words)
    if not header or not re.search(r"\bsaved\b",header[1],re.I):
        return None
    command,hosts,body = header.groups()
    origins = [_host(v) for v in parts(hosts,16)]
    check(len(set(origins))==len(origins),"List each approved source host once.")
    access = {"origins":origins,"authorized":r.require_permission()}
    if result := _saved_file(r,command,body,origins):
        return result[0],{**access,**result[1]}
    details = _settings(r,command)
    if not details:
        return None
    n,data = details
    names = r.names[:]
    if n==120 and "previous_sha256" in data:
        check(names and names[0].lower().endswith(".json"),"Select the previous ledger JSON first.")
        data["previous"]=names.pop(0)
    sources = rows(body,16,2 if n in (106,113,117,118,119) else 1)
    suffixes = (".htm",".html") if n in (108,110) else (".htm",".html",".txt",".md")
    check(len(names)==len(sources) and all(f.lower().endswith(suffixes) for f in names),
          "Select one saved page per source entry, in the same order.")
    check(n not in (101,105,107,108,110,114) or len(names)==1,"Choose one saved page for this operation.")
    pages = unique([_page(r,n,row,f,origins) for row,f in zip(sources,names)])
    if n==110:
        statuses = []
        origin = "/".join(pages[0]["url"].split("/")[:3])
        for row in parts(data["responses"]):
            status = fixed(row,rf"({_PATH}) ([1-5][0-9]{{2}})","Pair each same-host path with its recorded status.")
            check(status[1].startswith("/") and status[1].isascii(),"Use a same-host source path.")
            statuses.append({"url":origin+status[1],"status":int(status[2])})
        data["responses"]=unique(statuses,"url")
    return n,{**access,**data,"pages":pages}
