"""Tables, maps and samples supplied in the request. No free-form SQL input."""
from __future__ import annotations

from collections import Counter
import re

from .office_language import _DEC, _Q, _match, _number, _series
from .utilities_language_core import HASH, ID, check, fixed, labels, parts, rows, unique

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_FIELD = r"[a-z][a-z0-9_]{0,39}"
_KINDS = {"text":"text","integer":"int","int":"int","number":"number","bool":"bool","boolean":"bool"}
_COMPARE = {"equals":"eq","differs from":"ne","below":"lt","above":"gt","at least":"ge","at most":"le"}


def _columns(raw):
    schema = {}
    for field in parts(raw,32):
        item = fixed(field,rf"({_FIELD}) (text|integer|int|number|boolean|bool)","Give each column a simple name and scalar type.")
        name = item[1]
        check(name.isascii() and not name.lower().startswith("sqlite_") and name.lower() not in {k.lower() for k in schema},
              "Choose distinct simple field names outside SQLite’s internal namespace.")
        schema[name]=_KINDS[item[2].lower()]
    return schema


def _value(r,token,kind=None):
    if token in r.quoted:
        value,actual = r.literal(token,1000),"text"
    elif token.casefold() in ("true","false"):
        value,actual = token.lower()=="true","bool"
    else:
        check(_match(_DEC,token),"Quote text values and give ordinary numbers or true/false for other cells.")
        value,actual = _number(token),"number" if "." in token else "int"
        check(abs(value)<=1e9,"Use smaller numeric values.")
    check(not kind or kind==actual or kind=="number" and actual=="int","Match each value to its declared column type.")
    return value


def _record(r,line,schema,strict=True):
    values = parts(line,32)
    check(len(values)==len(schema),"Give one value per declared column, in order.")
    return {k:_value(r,v,t if strict else None) for (k,t),v in zip(schema.items(),values)}


def _tables(r):
    w = r.words
    if m := _match(rf"filter supplied rows where ({_FIELD}) (equals|differs from|above|below|at least|at most) "
                   rf"({_Q}|{_DEC}|true|false) sorted by ({_FIELD}) (ascending|descending) with columns (.+?):\s*(.+)",w):
        schema = _columns(m[6])
        check(m[1] in schema and m[4] in schema,"Use declared filter and sort fields.")
        return 141, {"schema":schema,"rows":[_record(r,row,schema) for row in rows(m[7])],"field":m[1],
                     "predicate":_COMPARE[m[2].lower()],"value":_value(r,m[3],schema[m[1]]),
                     "sort":m[4],"descending":m[5].lower()=="descending"}
    if m := _match(rf"(?:(?:build|create) (?:a )?(?:local )?sqlite table|select columns (.+?) from supplied table) "
                   rf"({_FIELD}) with primary key ({_FIELD}) and columns (.+?):\s*(.+)",w):
        schema = _columns(m[4])
        check(m[2].isascii() and not m[2].lower().startswith("sqlite_") and schema.get(m[3]) in ("int","text"),
              "Use a simple table name and one declared integer or text primary key.")
        records = [_record(r,row,schema) for row in rows(m[5])]
        check(len({r[m[3]] for r in records})==len(records),"Use distinct values in the primary key column.")
        data = {"tables":[{"name":m[2],"primary":m[3],"schema":schema,"rows":records}]}
        if not m[1]:
            return 142,data
        selected = labels(m[1],20)
        check(set(selected)<=schema.keys(),"Select only declared column names.")
        # Identifiers are ASCII, grammar checked and sourced wholly from this table.
        columns = ", ".join(f'"{name}"' for name in selected)
        return 143, {**data,"sql":f'SELECT {columns} FROM "{m[2]}" ORDER BY "{m[3]}"'}
    if m := _match(r"(?:check|validate) supplied rows against columns (.+?):\s*(.+)",w):
        schema = _columns(m[1])
        return 145, {"schema":schema,"rows":[_record(r,row,schema,False) for row in rows(m[2])]}
    if m := _match(rf"(?:left join|merge) supplied tables on ({_FIELD}) with left columns (.+?) "
                   r"and right columns (.+?):\s*left (.+?);\s*right (.+)",w):
        data = {"on":m[1]}
        for table,cols,lines in (("left",m[2],m[4]),("right",m[3],m[5])):
            schema = _columns(cols)
            check(schema.get(m[1])=="text","Include the same text key in each table.")
            records = [_record(r,row,schema) for row in rows(lines)]
            seen = {}
            for record in records:
                key = record[m[1]]
                check(_match(ID,key) and seen.get(key,record)==record,"Use simple text keys and resolve conflicting duplicate rows.")
                seen[key]=record
            data[table]=records
        return 146,data
    if m := _match(r"(?:combine|union) supplied records into warehouse columns (.+?):\s*(.+)",w):
        schema = _columns(m[1])
        check(not {"origin","lineage"}.intersection(k.lower() for k in schema),"Origin and lineage are reserved.")
        sources = {}
        for row in rows(m[2],64,2):
            item = fixed(row,rf"({ID}) maps (.+?) to (.+)","Name each source, list its field names and provide the values.")
            names = labels(item[2],32)
            check(len(names)==len(schema),"Give a source column for each destination field.")
            mapping = dict(zip(names,schema))
            current = sources.setdefault(item[1],{"name":item[1],"mapping":mapping,"rows":[]})
            check(current["mapping"]==mapping,"Choose one consistent mapping per source.")
            current["rows"].append(dict(zip(names,_record(r,item[3],schema).values())))
        check(2<=len(sources)<=16,"Use two to sixteen sources.")
        return 159, {"schema":schema,"sources":unique(list(sources.values()),"name")}


def _bounds(raw):
    box = _series(raw,4,4)
    w,s,e,n = box
    check(-180<=w<e<=180 and -90<=s<n<=90,"Give west, south, east and north bounds in longitude and latitude.")
    return box


def _samples(r):
    if m := _match(r"(?:check|test|evaluate) (?:a )?(?:local )?centroid classifier with test ids (.+?) "
                   r"on supplied samples:\s*(.+)",r.words):
        tests = labels(m[1])
        samples = []
        for line in rows(m[2],100,5):
            entry = fixed(line,rf"({ID}) class ({ID}) values? (.+)","Give each sample an ID, class and numeric features.")
            samples.append({"id":entry[1],"label":entry[2],"x":_series(entry[3],1,16)})
        unique(samples)
        check(set(tests)<{row["id"] for row in samples} and len({len(row["x"]) for row in samples})==1 and
              len({tuple(row["x"]) for row in samples})==len(samples),"Use distinct equal-length vectors and declared test IDs.")
        train = Counter(row["label"] for row in samples if row["id"] not in tests)
        check(2<=len(train)<=30 and min(train.values())>=2,"Give each training class at least two examples.")
        return 153, {"test_ids":tests,"rows":samples}
    if m := _match(r"(?:match|join) longitude and latitude points to epsg:? ?4326 rectangles:\s*(.+?)"
                   r";\s*points:\s*(.+)",r.words):
        regions,points = [],[]
        for row in rows(m[1]):
            area = fixed(row,rf"({ID}) (.+)","Give each rectangle a name and four bounds.")
            regions.append({"id":area[1],"bounds":_bounds(area[2])})
        for row in rows(m[2]):
            point = fixed(row,rf"({ID}) ({_DEC}),\s*({_DEC})","Use an ID, longitude and latitude.")
            lon,lat = _number(point[2]),_number(point[3])
            check(-180<=lon<=180 and -90<=lat<=90,"Use longitude followed by latitude.")
            points.append({"id":point[1],"lon":lon,"lat":lat})
        return 154, {"points_crs":"EPSG:4326","regions_crs":"EPSG:4326","regions":unique(regions),"points":unique(points)}


def parse(r):
    if not r.names:
        return _tables(r) or _samples(r)
    if m := _match(r"crop (?:this |my |the )?(?:north[- ]up )?epsg:? ?4326 map with bounds (.+?) from pixel "
                   r"(\d{1,6}),\s*(\d{1,6}) to (?:pixel )?(\d{1,6}),\s*(\d{1,6})",r.words):
        box = list(map(int,m.groups()[1:]))
        check(box[0]<box[2] and box[1]<box[3],"Use an increasing pixel box.")
        return 155, {"source":r.selected((".png",))[0],"bounds":_bounds(m[1]),"pixel_box":box,"crs":"EPSG:4326"}
    if m := _match(rf"(?:test|check) supplied samples against (?:my |the )?(?:fixed )?analysis plan "
                   rf"sha-?256 ({HASH}):\s*(.+)",r.words):
        samples = {}
        for row in rows(m[2],40):
            item = fixed(row,rf"({ID}) (.+)","Give each sample a name and at least three numbers.")
            values = _series(item[2],3,300)
            check(item[1] not in samples and len(set(values))>1,"Use distinct sample names and nonconstant values.")
            samples[item[1]]=values
        return 160, {"plan":r.selected((".json",))[0],"plan_sha256":m[1].lower(),"samples":samples}
