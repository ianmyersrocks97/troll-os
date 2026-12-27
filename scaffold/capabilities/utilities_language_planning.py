"""Small papers, cited slide decks, manuscript drafts and supplied planning values."""
from __future__ import annotations

import re

from .office_language import _DATE, _bounded, _day, _fixed, _match
from .utilities_language_core import ID, Q, STAMP, check, fixed, labels, parts, rows, stamp, unique

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_MONEY = r"\d{1,8}(?:\.\d{1,2})?"
_PERCENT = r"\d{1,3}(?:\.\d{1,2})?"
_MAIL = r"[a-z0-9._+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+"


def _rate(raw, lower=0, upper=10000):
    basis = _fixed(raw)
    check(lower<=basis<=upper,"Choose a percentage within the supported range.")
    return basis


def _documents(r):
    if m := _match(rf"(?:typeset|make|write) (?:a )?(?:local )?math paper (?:called|titled) {Q}:\s*(.+)",r.words):
        sections = []
        for row in rows(m[2]):
            pair = fixed(row,rf"section {Q} (?:with )?equation {Q}","Give a quoted section title and a simple quoted equation.")
            title,formula = r.literal(pair[1],48),r.literal(pair[2],65)
            check(title.isascii() and not re.search(r"[$\\{}]",title) and re.fullmatch(r"[a-zA-Z0-9 =+\-*/^().]+",formula),
                  "Use an ASCII heading and a simple equation without TeX commands.")
            formula = re.sub(r"(?<![\w.])(\d+)\s*/\s*(\d+)(?![\w.])",lambda x:r"\frac{"+x[1]+"}{"+x[2]+"}",formula)
            sections.append(r"\section{"+title+"}\n$"+formula+"$")
        return 50, {"title":r.literal(m[1],52),"tex":"\n".join(sections)}
    if m := _match(rf"(?:create|build|prepare) (?:a )?(?:five[- ]slide |5[- ]slide )?cited deck "
                   rf"(?:called|titled) {Q}:\s*(.+)",r.words):
        slides,sources = [],{}
        for row in rows(m[2],5,5):
            line = fixed(row,rf"({ID}) {Q} (?:quoting|quotes) {Q}(?: from {Q})?",
                         "Use five source IDs with quoted headings and exact quotations. Optionally include the full source text.")
            quote = r.literal(line[3],72)
            original = r.literal(line[4],1000) if line[4] else quote
            check(quote in original and sources.get(line[1],original)==original,"Match each line to one consistent source.")
            sources[line[1]]=original
            slides.append({"heading":r.literal(line[2],48),"body":[quote],"source":line[1]})
        return 57, {"title":r.literal(m[1],50),"slides":slides,"sources":sources}
    if m := _match(r"(?:assemble|build|draft) (?:a |the )?manuscript version (\d{1,5}) with facts (.+?);\s*chapters:\s*(.+)",r.words):
        facts,chapters = {},[]
        for bit in parts(m[2]):
            pair = fixed(bit,rf"({ID}) (?:is|=) {Q}","Name each fact and quote its value.")
            value = r.literal(pair[2],80)
            check(pair[1] not in facts and not re.search("[{}]",value),"Use unique facts with plain values.")
            facts[pair[1]]=value
        for row in rows(m[3],40):
            item = fixed(row,rf"{Q} (?:has )?{Q}","Quote each chapter heading and scene.")
            scene = r.literal(item[2],2000)
            tags = re.findall(r"\{\{([a-zA-Z0-9_.-]+)\}\}",scene)
            check(tags and set(tags)<=facts.keys() and not re.search(r"[{}]",re.sub(r"\{\{[\w.-]+\}\}","",scene)),
                  "Use at least one named fact in double braces in each chapter.")
            chapters.append({"title":r.literal(item[1],160),"scene":scene})
        return 59, {"version":_bounded(m[1],1,10000),"canon":facts,"chapters":chapters}


def _planning(r):
    w = r.words
    if m := _match(rf"(?:list|check|estimate|calculate) (?:my |the )?subscription renewals as of ({_DATE}):\s*(.+)",w):
        records = []
        for line in rows(m[2]):
            item = fixed(line,rf"({ID}) (monthly|yearly|annual) (?:from|since) ({_DATE}) at ({_MONEY}) (active|cancelled)",
                         "Give each subscription a name, billing period, first date, amount and status.")
            records.append({"id":item[1],"months":1 if item[2].lower()=="monthly" else 12,"start":_day(item[3]),
                            "price_cents":_fixed(item[4]),"cancelled":item[5].lower()=="cancelled"})
        return 73, {"as_of":_day(m[1]),"subscriptions":unique(records)}
    if m := _match(rf"apply (?:my |the )?(?:progressive )?tax schedule ({ID}) to ({_MONEY}):\s*(.+)",w):
        brackets = []
        for line in rows(m[3],32):
            step = fixed(line,rf"({_PERCENT})% (?:through ({_MONEY})|on the rest)",
                         "Use cumulative bracket limits, ending with a percentage on the rest.")
            ceiling = _fixed(step[2]) if step[2] else None
            last = brackets[-1]["through_cents"] if brackets else 0
            check(last is not None and (ceiling is None or ceiling>last),"Use increasing limits and one open final bracket.")
            brackets.append({"through_cents":ceiling,"rate_bps":_rate(step[1])})
        check(brackets[-1]["through_cents"] is None,"Include a final percentage on the rest.")
        return 74, {"rule_version":m[1],"base_cents":_fixed(m[2]),"brackets":brackets}
    if m := _match(r"(?:make|create|build) (?:a |the )?(?:price|margin) scenario workbook:\s*(.+)",w):
        cases = []
        for line in rows(m[1],60,2):
            row = fixed(line,rf"({ID}) (\d{{1,7}}) units? at ({_MONEY}) (?:each )?costing ({_MONEY}) each (?:and |with )?({_MONEY}) fixed",
                        "List each case name, units, price per unit, cost per unit and fixed expenses.")
            cases.append({"name":row[1],"units":_bounded(row[2],1,10**6),"price_cents":_fixed(row[3]),
                          "unit_cost_cents":_fixed(row[4]),"fixed_cents":_fixed(row[5])})
        return 75, {"cases":unique(cases,"name")}
    if m := _match(rf"(?:build|create|make) (?:a )?cash[- ]flow workbook (?:opening|starting) (?:at|with) (-?{_MONEY}) "
                   rf"(?:with|and) a ({_PERCENT})% (?:revenue|receipts|income) reduction:\s*(.+)",w):
        months = []
        prior = None
        for line in rows(m[3],120):
            item = fixed(line,rf"(\d{{4}}-\d{{2}}) ({_MONEY}) in (?:and )?({_MONEY}) out",
                         "List each consecutive month in YYYY-MM format with its receipts and outlays.")
            _day(item[1]+"-01")
            index = 12*int(item[1][:4])+int(item[1][5:])
            check(prior is None or prior+1==index,"Use consecutive months in time order.")
            prior = index
            months.append({"period":item[1],"in_cents":_fixed(item[2]),"out_cents":_fixed(item[3])})
        return 78, {"opening_cents":_fixed(m[1]),"stress_reduction_bps":_rate(m[2]),"months":months}
    if m := _match(r"(?:categorize|classify|group) (?:the |my )?spending by merchant with rules (.+?):\s*(.+)",w):
        rules,tx = {},[]
        for bit in parts(m[1]):
            entry = fixed(bit,rf"{Q} (?:to|as) {Q}","Quote a merchant and category in each rule.")
            merchant = r.literal(entry[1],128)
            check(merchant not in rules,"Choose one rule per merchant.")
            rules[merchant]=r.literal(entry[2],100)
        for line in rows(m[2]):
            entry = fixed(line,rf"({ID}) ({_DATE}) {Q} (-?{_MONEY})",
                          "Give each transaction an ID, date, quoted merchant and amount.")
            tx.append({"id":entry[1],"date":_day(entry[2]),"merchant":r.literal(entry[3],128),"cents":_fixed(entry[4])})
        return 79, {"merchant_rules":rules,"transactions":unique(tx)}
    if m := _match(r"forecast (?:my |the )?monthly sales for (\d{1,2}) months? from (.+?) with growth (.+)",w):
        values = parts(m[2],120,3)
        check(all(_match(_MONEY,v) for v in values),"Use three or more monthly sales amounts.")
        scenarios = []
        for part in parts(m[3],12,2):
            pair = fixed(part,rf"({ID}) (-?{_PERCENT})%","Give at least two named growth percentages.")
            scenarios.append({"id":pair[1],"growth_bps":_rate(pair[2],-10000,5000)})
        return 80, {"history_cents":[_fixed(v) for v in values],"months":_bounded(m[1],1,36),"scenarios":unique(scenarios)}


def _personal(r):
    w = r.words
    if m := _match(r"(?:find|propose|check) (?:a )?(\d{1,3})[- ]minute meeting from "
                   r"(?:the )?authorized availability windows:\s*(.+)",w):
        people = []
        for row in rows(m[2],30,2):
            item = fixed(row,rf"({ID}) ([a-zA-Z_]+(?:/[a-zA-Z_-]+){{0,2}}) ({STAMP}) to ({STAMP})",
                         "Give each attendee a label, time zone and free interval with UTC offsets.")
            start,end = stamp(item[3]),stamp(item[4])
            check(start<end,"Use a later availability end time.")
            people.append({"id":item[1],"zone":item[2],"authorized":r.require_permission(),
                           "free":[{"start":start.isoformat(),"end":end.isoformat()}]})
        return 90, {"minutes":_bounded(m[1],1,480),"attendees":unique(people)}
    if m := _match(rf"(?:label (?:these )?supplied messages when (sender|subject) contains {Q} as {Q}|"
                   rf"(summarize|extract excerpts from) (?:this )?supplied correspondence|"
                   rf"draft (?:a )?local reply {Q} to ({_MAIL}) from (?:this )?supplied correspondence):\s*(.+)",w):
        messages = []
        for row in rows(m[7]):
            item = fixed(row,rf"({ID}) from ({_MAIL}) subject {Q} body {Q}",
                         "Supply an ID, sender, quoted subject and quoted body for each message.")
            check(len(item[2])<=160,"Use a short, single sender address.")
            messages.append({"id":item[1],"sender":item[2],"subject":r.literal(item[3],120),"body":r.literal(item[4],1000)})
        data = {"messages":unique(messages),"selected_ids":[msg["id"] for msg in messages]}
        if m[1]:
            return 91, {**data,"rules":[{"field":m[1].lower(),"contains":r.literal(m[2],80),"label":r.literal(m[3],35)}]}
        if m[4]:
            return 92, data
        check(messages[-1]["sender"].lower()==m[6].lower(),"Use the last sender for a local reply draft.")
        return 93, {**data,"recipient":m[6],"reply":r.literal(m[5],1000)}
    if m := _match(rf"(?:rank|search) (?:the |my |these )?supplied notes for {Q} with (?:a )?limit (?:of )?(\d{{1,2}})"
                   r"(?: and aliases (.+?))?:\s*(.+)",w):
        notes,aliases = [],{}
        for bit in parts(m[3]) if m[3] else ():
            pair = fixed(bit,rf"({ID}) (?:means|as) ({ID})","Give each word a single concept alias.")
            check(pair[1].lower() not in aliases,"Use unique alias labels.")
            aliases[pair[1].lower()]=pair[2]
        for row in rows(m[4]):
            entry = fixed(row,rf"({ID}) {Q}","Choose a short note ID and quote the note.")
            body = r.literal(entry[2],1500)
            check(re.search(r"\w",body),"Each note needs at least one word.")
            notes.append({"id":entry[1],"text":body})
        return 96, {"notes":unique(notes),"selected_ids":[note["id"] for note in notes],
                    "query":r.literal(m[1]),"aliases":aliases,"limit":_bounded(m[2],1,50)}
    if m := _match(r"prepare (?:a )?local workflow permitting (notes|checklists|notes and checklists):\s*(.+)",w):
        r.require_permission()
        grants = (["save_note"] if "notes" in m[1].lower() else [])+(["save_checklist"] if "checklists" in m[1].lower() else [])
        steps = []
        for line in rows(m[2],25):
            item = fixed(line,rf"({ID}) (?:note {Q}|checklist (.+))","Give each note or checklist a unique step ID.")
            if item[2]:
                step = {"id":item[1],"action":"save_note","text":r.literal(item[2],1500)}
            else:
                tasks = []
                for bit in parts(item[3]):
                    task = fixed(bit,rf"({ID}) (open|done) {Q}","Specify an ID, open or done, and a quoted task.")
                    tasks.append({"id":task[1],"done":task[2].lower()=="done","task":r.literal(task[3])})
                step = {"id":item[1],"action":"save_checklist","items":unique(tasks)}
            check(step["action"] in grants,"Use only the actions explicitly permitted in this request.")
            steps.append(step)
        return 100, {"grants":grants,"steps":unique(steps)}


def parse(r):
    if r.names:
        if m := _match(rf"(?:check|compare|verify) (?:the |this |my )?scanned invoice against "
                       rf"(?:number |id )?(\d{{1,12}}) (?:and |with )?(?:total )?({_MONEY})",r.words):
            return 76, {"source":r.selected((".png",".jpg",".jpeg"))[0],"expected_invoice":m[1],"expected_cents":_fixed(m[2])}
        return None
    return _documents(r) or _planning(r) or _personal(r)
