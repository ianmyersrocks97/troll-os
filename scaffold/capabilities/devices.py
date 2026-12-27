"""Offline device observations and virtual-device exercises.

No driver, serial, socket, camera or household device interface is imported.
The simulator consumes only bounded records and owner-selected image files.
"""
from __future__ import annotations

from collections import defaultdict
from html import escape
from io import BytesIO
import math
import re
import statistics

from .core import Blocked
from .knowledge_base import canonical, family, fingerprint
from .office_tools_learning import _page
from .office_tools_utilities import image, number, save_image
from .productivity_base import (digest, entries, integer, key, load, read, records, report, require,
                                source, text, write)
from .productivity_personal import offset_time

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_SIM = "Virtual devices only. "
_DATA = "Approved local snapshots only. "
SPECS = {
    461: ("check temperature and humidity|review sensor readings", _DATA + "Check recorded timestamps, ranges, missing samples and freshness. No polling."),
    462: ("test a smart light rule|simulate a lamp change", _SIM + "Send a typed update to an in-memory lamp and confirm its state. No real lights."),
    463: ("check a plug schedule|preview appliance timing", _SIM + "Check proposed time windows against declared virtual load limits and overrides. No schedule is created."),
    464: ("read an energy meter|check energy consumption", _DATA + "Cumulative Wh or kWh counter readings and a supplied calibration multiplier. No utility connection."),
    465: ("check sensor thresholds|find sensor alerts", _DATA + "One threshold pass with event deduplication. No unattended monitoring or delivery."),
    466: ("test a smoke alarm relay|test a carbon monoxide alert", _SIM + "Test signals only. No safety monitoring, alarm replacement, alerting or live device access."),
    467: ("review camera frames|check a saved camera feed", _DATA + "Consented non-sensitive PNG captures, explicit masks and freshness checks. No live feeds or identity recognition."),
    468: ("detect colored markers|locate objects in frames", _DATA + "Closed set of red, green and blue markers. No trained object detector, people or live surveillance."),
    469: ("detect scene changes|find motion between frames", _DATA + "Pixel differences in consented, masked static camera frames. No tracking or identity analysis."),
    470: ("read a printed barcode|scan a barcode image", _DATA + "Upright EAN-13 bars with quiet margins. Multiple verified scan lines required."),
    471: ("test serial communication|query a virtual microcontroller", _SIM + "In-memory typed status or echo requests and acknowledgements. No serial port or command injection."),
    472: ("verify a firmware image|check a board build", _DATA + "Validate a supplied Intel HEX image against an approved size and SHA-256. No compile, upload or flash."),
    473: ("simulate robot navigation|plan a grid path", _SIM + "Shortest route in a synthetic square-cell grid. No real locations, coordinates or control packets."),
    474: ("map a simulated room|simulate indoor mapping", _SIM + "Discrete odometry corrected by known virtual landmarks, with local occupancy and drift. No real building data."),
    475: ("simulate a robot arm|test an arm interlock", _SIM + "Unitless planar two-link classroom model with stop and bounds. No hardware guidance or commands."),
    476: ("interpret a lamp request|simulate a home command", _SIM + "Exact English state or brightness requests for allowlisted simulated lamps only."),
    477: ("build a sensor dashboard|summarize device snapshots", _DATA + "Static offline summary with measured readings, image health and timestamps only. No live home links."),
    478: ("combine sensor observations|test sensor fusion", _DATA + "Inverse-variance weighting for simultaneous scalar samples of the same declared unit. Includes dropout and error checks."),
    479: ("test a virtual robot|simulate prototype safety checks", _SIM + "Checks synthetic route, blocked cell and stop behavior. Physical validation remains unavailable."),
    480: ("test a cross-brand rule|simulate connected lamps", _SIM + "One approved local request across two simulated protocols. No persistent automation or live coordination."),
}


def _guard(n,d):
    simulation = n in (462,463,466,471,473,474,475,476,479,480)
    if d.get("environment") != ("simulation" if simulation else "snapshot") or d.get("approved") is not True:
        raise Blocked("Choose an explicitly approved local snapshot or a virtual-device exercise.")
    if any(k in d for k in ("credentials","password","token","port","url","host","address","latitude","longitude",
                             "gps","location","serial_port","real_device","webhook","auth","key_file","device_path")):
        raise Blocked("Device jobs cannot use credentials, physical interfaces, locations or network endpoints.")
    if any(d.get(k) for k in ("live","actuate","write_device","monitor","alert","flash","connect","capture","schedule",
                              "stream","send","notify","inject","override","track_people","identify","automatic")):
        raise Blocked("No live hardware access, commands, identification, alerts or automatic runs are supported.")


def _observations(root,d):
    path = source(root,d["observations"],(".json",),800_000)
    rows = load(root,d["observations"])
    return rows,digest(path)


def _environment(root,d):
    rows, proof = _observations(root,d)
    latest = offset_time(d["as_of"])
    interval = integer(d["interval_s"],1,86400)
    chosen = {key(item) for item in entries(d["selected"],32)}
    require(len(chosen) == len(d["selected"]))
    history = defaultdict(list)
    for row in records(rows,"id at celsius humidity",3000):
        ident = key(row["id"])
        if ident not in chosen:
            continue
        require(set(row) == {"id","at","celsius","humidity"})
        when = offset_time(row["at"])
        log = history[ident]
        require(when <= latest and (not log or when > offset_time(log[-1]["at"])), "Readings must have distinct ordered timestamps.")
        log.append({"at":when.isoformat(),"celsius":number(row["celsius"],-100,120),"humidity":number(row["humidity"],0,100)})
    summary = []
    for ident in sorted(chosen):
        log = history[ident]
        gaps = sum((offset_time(b["at"])-offset_time(a["at"])).total_seconds() > interval*1.5 for a,b in zip(log,log[1:]))
        age = int((latest-offset_time(log[-1]["at"])).total_seconds()) if log else None
        summary.append({"id":ident,"last":log[-1] if log else None,"age_seconds":age,"stale":age is None or age > interval*2,
                        "gaps":gaps,"count":len(log)})
    return {"source_sha256":proof,"sensors":summary,"history":dict(history),"polled":False}


def _meter(root,d):
    rows, proof = _observations(root,d)
    selected = key(d["meter"])
    interval = integer(d["interval_s"],1,86400)
    correction = number(d["calibration"],.5,1.5)
    history, gaps, resets = [],[],[]
    consumption = 0.
    for row in records(rows,"id at reading unit",2000):
        if row["id"] != selected:
            continue
        when = offset_time(row["at"])
        multiplier = {"Wh":1,"kWh":1000}[row["unit"]]
        value = number(row["reading"],0,1e9)*multiplier*correction
        if history:
            diff = (when-offset_time(history[-1]["at"])).total_seconds()
            require(diff > 0)
            if diff > interval*1.5:
                gaps.append(when.isoformat())
            delta = value-history[-1]["wh"]
            if delta < 0:
                resets.append(when.isoformat())
            else:
                consumption += delta
        history.append({"at":when.isoformat(),"wh":value})
    require(len(history) >= 2)
    return {"id":selected,"source_sha256":proof,"history":history,"known_delta_wh":consumption,
            "gaps":gaps,"counter_decreases":resets,"complete":not gaps and not resets}


def _alerts(root,d):
    result = _environment(root,d)
    field = d["field"]
    require(field in ("celsius","humidity"))
    threshold = number(d["above"],-100,120)
    seen = {text(item,64) for item in entries(d["seen"],4000,empty=True)}
    require(all(re.fullmatch(r"[0-9a-f]{64}",x) for x in seen))
    events = []
    for ident, readings in result["history"].items():
        high = False
        for row in readings:
            current = row[field] > threshold
            if current and not high:
                event = {"sensor":ident,"field":field,"at":row["at"],"value":row[field],"threshold":threshold}
                token = fingerprint([ident,field,row["at"],threshold])
                if token not in seen:
                    events.append({**event,"id":token})
                    seen.add(token)
            high = current
    return {**result,"threshold_events":events,"seen":sorted(seen),"delivered":False}


def _alarms(d):
    accepted, duplicates = [],set()
    for event in records(d["test_events"],"id type test at",64):
        if event["test"] is not True or set(event) != {"id","type","test","at"}:
            raise Blocked("Only clearly identified simulator test events are accepted. This tool is not an alarm.")
        require(event["type"] in ("smoke_test","co_test"))
        ident = key(event["id"])
        if ident in duplicates:
            continue
        duplicates.add(ident)
        accepted.append({"id":ident,"type":event["type"],"test":True,"at":offset_time(event["at"]).isoformat()})
    return {"test_log":accepted,"live_relay":False,"safety_monitoring":False}


class _VirtualBus:
    """Two inert local lamp protocols with grant, manual override and readback checks."""
    def __init__(self,d):
        self.nodes = {}
        self.allowed = {key(k) for k in entries(d["allowed"],32)}
        for dev in records(d["lamps"],"id label brand online override brightness",32,unique="id"):
            require(set(dev)=={"id","label","brand","online","override","brightness"}
                    and dev["brand"] in ("virtual_a","virtual_b")
                    and type(dev["online"]) is bool and type(dev["override"]) is bool)
            require(re.fullmatch("[a-z ]{2,40}",text(dev["label"],40)))
            integer(dev["brightness"],0,100)
            self.nodes[dev["id"]] = dict(dev)
        require(self.allowed <= set(self.nodes))

    def update(self,ident,value):
        if key(ident) not in self.allowed:
            raise Blocked("This simulated lamp is outside the approved device list.")
        device = self.nodes[ident]
        value = integer(value,0,100)
        before = device["brightness"]
        outcome = "manual_override" if device["override"] else "offline" if not device["online"] else "acknowledged"
        if outcome == "acknowledged":
            # Exercise the two different virtual representations without an external transport.
            packet = ({"percent":value} if device["brand"]=="virtual_a" else {"level":value*10})
            device["brightness"] = packet["percent"] if "percent" in packet else packet["level"]//10
        return {"id":ident,"protocol":device["brand"],"before":before,"requested":value,"after":device["brightness"],
                "status":outcome,"confirmed":outcome=="acknowledged" and device["brightness"]==value}


def _lamps(n,d):
    bus = _VirtualBus(d)
    if n == 476:
        phrase = " ".join(text(d["request"],120).lower().split()).removesuffix(".")
        if re.search(r"\b(?:and|or|then|after|before|also)\b", phrase):
            raise Blocked("Choose one virtual lamp action at a time.")
        match = re.fullmatch(r"turn (on|off) (?:the )?([a-z ]+)",phrase)
        if match:
            label, value = match[2], 100 if match[1]=="on" else 0
        elif (match := re.fullmatch(r"turn (?:the )?([a-z ]+) (on|off)",phrase)):
            label, value = match[1], 100 if match[2]=="on" else 0
        elif (match := re.fullmatch(r"set (?:the )?([a-z ]+) to (\d{1,3}) (?:percent|per cent)",phrase)):
            label, value = match[1], integer(int(match[2]),0,100)
        else:
            raise Blocked("Use a single exact lamp name and a state or brightness request.")
        selected = [key(k) for k, lamp in bus.nodes.items() if lamp["label"]==label]
        require(len(selected)==1,"The lamp name is unknown or ambiguous.")
    else:
        selected = [key(k) for k in entries(d["targets"],32)]
        require(len(selected)==len(set(selected)))
        value = integer(d["brightness"],0,100)
    receipts = [bus.update(k,value) for k in selected]
    if n == 480:
        require(len({r["protocol"] for r in receipts}) == 2)
    return {"receipts":receipts,"simulated":True,"hardware_changed":False}


def _plug(d):
    if d.get("virtual_plug") not in entries(d["allowed"],12):
        raise Blocked("This simulated plug is outside the declared inventory.")
    rating = integer(d["declared_limit"],1,5000)
    require(type(d["manual_override"]) is bool)
    events, schedule = [], []
    for row in records(d["windows"],"id begin end load",100,unique="id"):
        begin, end = offset_time(row["begin"]),offset_time(row["end"])
        require(0 < (end-begin).total_seconds() <= 86400)
        load_value = integer(row["load"],1,5000)
        events.extend([(begin,load_value),(end,-load_value)])
        schedule.append({"id":row["id"],"begin":begin.isoformat(),"end":end.isoformat(),"virtual_load":load_value})
    current = peak = 0
    for _,delta in sorted(events):
        current += delta
        peak = max(current,peak)
    return {"proposal":schedule,"peak_simulated_load":peak,"exceeds_declared_limit":peak>rating,
            "manual_override":d["manual_override"],"scheduled":False,"hardware_changed":False}


def _png(img):
    stream = BytesIO()
    img.save(stream,format="PNG")
    return stream.getvalue()


def _permission(d):
    if d.get("capture_consent") is not True or d.get("non_sensitive") is not True:
        raise Blocked("Use a consented snapshot without people, private spaces or sensitive details.")


def _box(values,size):
    x,y,a,b = entries(values,4)
    w,h = size
    require(integer(x,0,w)<integer(a,0,w) and integer(y,0,h)<integer(b,0,h))
    return x,y,a,b


def _frames(root,d):
    from PIL import ImageDraw
    _permission(d)
    masks = entries(d["masks"],12,empty=True)
    frames, times = [],[]
    size = None
    asof = offset_time(d["as_of"])
    for row in records(d["frames"],"id file at",15,unique="id"):
        require(set(row)=={"id","file","at"})
        when = offset_time(row["at"])
        require(when <= asof and (not times or when > times[-1]))
        img = image(root,row["file"],1_000_000)
        require(size is None or size == img.size)
        size = img.size
        draw = ImageDraw.Draw(img)
        for mask in masks:
            x,y,a,b = _box(mask,img.size)
            draw.rectangle((x,y,a-1,b-1),fill="black")
        times.append(when)
        frames.append((row["id"],img))
    age = int((asof-times[-1]).total_seconds())
    return frames, {"age_seconds":age,"stale":age>integer(d["max_age_s"],1,86400),
                    "frames":[{"id":k,"at":t.isoformat(),"masked_digest":fingerprint_bytes(img)}
                              for (k,img),t in zip(frames,times)],"masks_applied":len(masks),"live":False}


def fingerprint_bytes(img):
    from .knowledge_base import sha
    return sha(canonical(list(img.size)) + img.tobytes())


def _contact_sheet(frames):
    from PIL import Image, ImageOps
    sheet = Image.new("RGB",(240*min(3,len(frames)),140*math.ceil(len(frames)/3)),"#17232c")
    for i,(_,frame) in enumerate(frames):
        copy = ImageOps.contain(frame,(236,136))
        sheet.paste(copy, ((i%3)*240+(240-copy.width)//2,(i//3)*140+(140-copy.height)//2))
    return _png(sheet)


_LABELS = ("red_marker","green_marker","blue_marker")


def _detect(d,frames):
    import numpy as np
    from scipy import ndimage
    classes = [key(k) for k in entries(d["classes"],3)]
    require(len(classes) == len(set(classes)) and set(classes) <= set(_LABELS),
            "Use red_marker, green_marker or blue_marker.")
    minimum = integer(d["minimum_pixels"],10,100000)
    results = []
    for key_id,img in frames:
        rgb = np.asarray(img,dtype=np.int16)
        for label in classes:
            selected = _LABELS.index(label)
            channel = rgb[:,:,selected]
            other = np.maximum(rgb[:,:,(selected+1)%3],rgb[:,:,(selected+2)%3])
            contrast = np.logical_and(channel>=130,channel-other>=75)
            groups,total = ndimage.label(contrast)
            require(total <= 4000,"Choose a frame with fewer distinct markers.")
            if total == 0:
                continue
            areas = np.bincount(groups.ravel())
            for j,(ys,xs) in enumerate(ndimage.find_objects(groups),1):
                if areas[j] < minimum:
                    continue
                results.append({"frame":key_id,"class":label,"box":[xs.start,ys.start,xs.stop,ys.stop],"pixels":int(areas[j])})
                require(len(results) <= 300)
    return results


def _overlap(a,b):
    width = max(0,min(a[2],b[2])-max(a[0],b[0]))
    height = max(0,min(a[3],b[3])-max(a[1],b[1]))
    area = width*height
    return area/((a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-area)


def _score_boxes(d,frames,detected):
    labels = records(d["labels"],"frame class box",300,empty=True)
    refs = {k:img.size for k,img in frames}
    matched = set()
    for label in labels:
        require(label["class"] in d["classes"])
        _box(label["box"],refs[label["frame"]])
        possible = [(i,_overlap(label["box"],r["box"])) for i,r in enumerate(detected) if i not in matched
                    and r["frame"]==label["frame"] and r["class"]==label["class"]]
        if possible:
            idx,value = max(possible,key=lambda x:x[1])
            if value>=.5:
                matched.add(idx)
    return {"hits":len(matched),"precision":len(matched)/len(detected) if detected else None,
            "recall":len(matched)/len(labels) if labels else None}


def _changes(d,frames):
    import numpy as np
    threshold = integer(d["channel_threshold"],1,255)
    proportion = number(d["minimum_fraction"],.0001,1)
    rows = []
    require(len(frames)>=2)
    last = None
    for ident,img in frames:
        current = np.asarray(img,dtype=np.int16)
        if last is not None:
            changed = np.max(np.abs(current-last),axis=2)>=threshold
            fraction = float(changed.mean())
            ys,xs = np.where(changed)
            bbox = [int(xs.min()),int(ys.min()),int(xs.max()+1),int(ys.max()+1)] if xs.size else None
            rows.append({"frame":ident,"fraction":fraction,"changed":fraction>=proportion,"box":bbox})
        last = current
    return rows


def _camera(n,d,root):
    frames, info = _frames(root,d)
    if n == 467:
        return info, {"masked-review.png":_contact_sheet(frames)}
    if n == 468:
        results = _detect(d,frames)
        return {**info,"detections":results,
                "metrics":_score_boxes(d,frames,results) if "labels" in d else None}, {}
    if n == 469:
        return {**info,"comparisons":_changes(d,frames)}, {}
    sensor = _environment(root,d)
    lines = []
    for row in sensor["sensors"]:
        observation = row["last"]
        status = "missing" if not observation else f'{observation["celsius"]} °C, {observation["humidity"]}% · {observation["at"]}'
        lines.append(f'<li>{escape(row["id"])} — {escape(status)} · {"stale" if row["stale"] else "within snapshot interval"}</li>')
    timeline = f'<p>{len(frames)} masked captures. Last capture {info["age_seconds"]} seconds before the recorded cutoff.</p>'
    doc = _page("Device snapshot",'<h2>Readings</h2><ul>'+"".join(lines)+'</ul><h2>Image health</h2>'+timeline)
    return {"sensors":sensor["sensors"],"camera":info,"source_sha256":sensor["source_sha256"]}, {"dashboard.html":doc}


# EAN-13 digit sets. Left-even is the reversed complement of left-odd.
_LEFT = ("0001101","0011001","0010011","0111101","0100011","0110001","0101111","0111011","0110111","0001011")
_RIGHT = tuple(s.translate(str.maketrans("01","10")) for s in _LEFT)
_EVEN = tuple(s[::-1] for s in _RIGHT)
_PARITY = ("LLLLLL","LLGLGG","LLGGLG","LLGGGL","LGLLGG","LGGLLG","LGGGLL","LGLGLG","LGLGGL","LGGLGL")


def _ean_check(value):
    return (len(value)==13 and value.isascii() and value.isdigit() and
            sum(int(c)*(3 if i%2 else 1) for i,c in enumerate(value))%10==0)


def _ean_row(row):
    dark = [i for i,v in enumerate(row) if v < 120]
    require(dark)
    first, end = dark[0], dark[-1]+1
    pitch = (end-first)/95
    require(pitch>=1 and first>=9*pitch and len(row)-end>=7*pitch)
    bits = "".join("1" if row[int(first+(i+.5)*pitch)]<120 else "0" for i in range(95))
    require(bits[:3]=="101" and bits[45:50]=="01010" and bits[-3:]=="101")
    left, parity = "", ""
    for i in range(3,45,7):
        sequence = bits[i:i+7]
        encoding = "L" if sequence in _LEFT else "G"
        parity += encoding
        left += str((_LEFT if encoding=="L" else _EVEN).index(sequence))
    right = "".join(str(_RIGHT.index(bits[i:i+7])) for i in range(50,92,7))
    payload = str(_PARITY.index(parity)) + left + right
    require(_ean_check(payload))
    return payload


def _barcode(d,root):
    _permission(d)
    picture = image(root,d["source"],3_000_000).convert("L")
    require(picture.width>=111 and picture.height>=20)
    values = []
    for i in range(1,10):
        y = picture.height*i//10
        line = list(picture.crop((0,y,picture.width,y+1)).tobytes())
        try:
            values.append(_ean_row(line))
        except ValueError:
            continue
    require(len(values)>=3 and len(set(values))==1, "No single EAN-13 payload passed the scan-line checks.")
    return {"format":"EAN-13","digits":values[0],"confirmed_lines":len(values),"sha256":digest(source(root,d["source"]))}


def _serial(d):
    device = key(d["device"])
    if device not in entries(d["allowed"],10):
        raise Blocked("The selected virtual device is unavailable.")
    replies = []
    for i, event in enumerate(records(d["requests"],"op",30),1):
        if event["op"]=="status" and set(event)=={"op"}:
            payload = {"ready":True,"protocol":"virtual-1"}
        elif event["op"]=="echo" and set(event)=={"op","value"}:
            payload = {"value":integer(event["value"],0,255)}
        else:
            raise Blocked("Only simulated status and one-byte echo requests are supported.")
        packet = {"device":device,"seq":i,"request":event}
        # Round-trip a closed, length-prefixed frame entirely in memory.
        raw = canonical(packet)
        wire = len(raw).to_bytes(2,"big")+raw
        require(int.from_bytes(wire[:2],"big")==len(wire)-2)
        from scaffold.coordinator.f17_http import parse_strict_json
        require(parse_strict_json(wire[2:])==packet)
        replies.append({"seq":i,"frame_hash":fingerprint(packet),"payload":payload})
    return {"device":device,"replies":replies,"hardware_connected":False}


def _firmware(d,root):
    if d.get("board_family") != "arduino" or d.get("compile"):
        raise Blocked("Only an existing Arduino-family Intel HEX image can be checked here.")
    capacity = integer(d["declared_bytes"],1,4_194_304)
    path = source(root,d["image"],(".hex",),1_000_000)
    require(digest(path)==d["sha256"],"Image differs from the approved digest.")
    source_lines = path.read_text("ascii").splitlines()
    entries(source_lines,20000)
    occupied, upper, finished = set(),0,False
    for line in source_lines:
        require(not finished and re.fullmatch(r":[A-Fa-f0-9]{10,520}",line))
        row = bytes.fromhex(line[1:])
        require(len(row)==row[0]+5 and sum(row)%256==0,"Invalid HEX record length or checksum.")
        offset, tag = int.from_bytes(row[1:3],"big"),row[3]
        if tag==1:
            require(offset==0 and row[0]==0)
            finished = True
        elif tag==4:
            require(offset==0 and row[0]==2)
            upper = int.from_bytes(row[4:6],"big")*65536
        else:
            require(tag==0 and row[0]>0 and offset+row[0]<=65536 and upper+offset+row[0]<=capacity)
            segment = set(range(upper+offset,upper+offset+row[0]))
            require(not segment.intersection(occupied),"Overlapping firmware records.")
            occupied.update(segment)
    require(occupied and finished,"Select a complete Intel HEX image with an end record.")
    return {"image_sha256":digest(path),"used_bytes":len(occupied),"highest_address":max(occupied),
            "records":len(source_lines),"compiled":False,"flashed":False,"board_tested":False}


def _cell(value,width,height):
    x,y = entries(value,2)
    return integer(x,0,width-1),integer(y,0,height-1)


def _grid(d):
    width, height = integer(d["width"],2,32), integer(d["height"],2,32)
    occupied = {_cell(p,width,height) for p in entries(d["blocked"],512,empty=True)}
    return width,height,occupied


def _map_svg(w,h,blocked,route):
    cells = "".join(f'<rect x="{x}" y="{y}" width="1" height="1" fill="#36465c"/>' for x,y in sorted(blocked))
    points = " ".join(f"{x+.5},{y+.5}" for x,y in route)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img">'
            '<title>Virtual grid with observed walls and a route</title><rect width="100%" height="100%" fill="#edf4ed"/>'
            f'{cells}<polyline points="{points}" fill="none" stroke="#08716a" stroke-width=".15"/>'
            f'<circle cx="{route[0][0]+.5}" cy="{route[0][1]+.5}" r=".28" fill="#e6a720"/>'
            f'<circle cx="{route[-1][0]+.5}" cy="{route[-1][1]+.5}" r=".23" fill="#207365"/></svg>')


def _navigation(n,d):
    from .interactive_games import route
    w,h,blocked = _grid(d)
    start, goal = _cell(d["start"],w,h),_cell(d["goal"],w,h)
    path = route(w,h,blocked,start,goal)
    require(len(path)-1 <= integer(d["step_budget"],1,2048), "No route inside the supplied simulation budget.")
    row = {"path":path,"steps":len(path)-1,"simulated":True,"hardware_changed":False}
    if n == 479:
        require(len(path)>=3)
        stop = integer(d["stop_after"],1,len(path)-2)
        stopped = []
        for i, location in enumerate(path):
            if i > stop:
                break
            stopped.append(location)
        detour = None
        try:
            detour = route(w,h,blocked|{tuple(path[1])},start,goal)
        except ValueError:
            # A blocked start corridor should yield an explicit refusal, never a step into a wall.
            pass
        row.update(stop_trace=stopped,stop_position=stopped[-1],reroute=detour,
                   blocked_cell=path[1],physical_validation="unavailable",deployment_allowed=False)
    return row, {"route.svg":_map_svg(w,h,blocked,path)}


def _map(d):
    w,h = integer(d["width"],2,32),integer(d["height"],2,32)
    position = _cell(d["start"],w,h)
    landmarks = {key(r["id"]):_cell(r["cell"],w,h) for r in records(d["markers"],"id cell",32,unique="id")}
    occupied, observed, path, errors = set(),{position},[list(position)],[]
    corrections = 0
    for step in records(d["steps"],"delta occupied",200):
        dx,dy = entries(step["delta"],2)
        x,y = position
        estimate = (x+integer(dx,-1,1),y+integer(dy,-1,1))
        require(abs(dx)+abs(dy)<=1)
        if "marker" in step:
            known = landmarks[key(step["marker"])]
            errors.append(math.dist(known,estimate))
            estimate = known
            corrections += 1
        position = _cell(list(estimate),w,h)
        require(position not in occupied)
        path.append(list(position))
        observed.add(position)
        for pair in entries(step["occupied"],8,empty=True):
            u,v = entries(pair,2)
            obstacle = _cell([position[0]+integer(u,-1,1),position[1]+integer(v,-1,1)],w,h)
            require(obstacle not in observed,"The same cell cannot be both occupied and traversed.")
            occupied.add(obstacle)
    require(corrections > 0,"Supply a virtual reference landmark to check drift.")
    result = {"poses":path,"occupied":[list(v) for v in sorted(occupied)],"coverage":len(observed|occupied)/(w*h),
              "corrections":corrections,"mean_pre_correction_error_cells":statistics.fmean(errors),"virtual":True}
    return result,{"map.svg":_map_svg(w,h,occupied,path)}


def _arm(d):
    if d.get("interlock") is not True or d.get("virtual_workspace") != "unit_square":
        raise Blocked("Use the locked virtual workspace with the simulator interlock enabled.")
    radius = number(d["radius"],.1,1)
    states = []
    status = "completed"
    for step in records(d["poses"],"a b stopped",80):
        require(type(step["stopped"]) is bool)
        if step["stopped"]:
            status = "stopped"
            break
        a = math.radians(number(step["a"],-90,90))
        b = math.radians(number(step["b"],-120,120))
        joint = [.4*math.cos(a),.4*math.sin(a)]
        tip = [joint[0]+.4*math.cos(a+b),joint[1]+.4*math.sin(a+b)]
        if max(math.hypot(*joint),math.hypot(*tip)) > radius+1e-9:
            status = "outside_simulated_bounds"
            break
        states.append({"joint":joint,"tip":tip})
    return {"poses":states,"status":status,"simulated":True,"hardware_changed":False}


def _fusion(d,root):
    readings,proof = _observations(root,d)
    unit = key(d["unit"])
    weights = {}
    for spec in records(d["sensors"],"id unit sigma",24,unique="id"):
        require(spec["unit"]==unit)
        weights[spec["id"]] = 1/number(spec["sigma"],.00001,10000)**2
    require(len(weights)>=2)
    rows, errors = [],[]
    last = None
    for observation in records(readings,"at values",1000):
        stamp = offset_time(observation["at"])
        require(last is None or stamp > last)
        last = stamp
        values = observation["values"]
        require(type(values) is dict and set(values)<=set(weights))
        active = {k:number(v,-1e8,1e8) for k,v in values.items() if v is not None}
        mass = math.fsum(weights[k] for k in active)
        value = math.fsum(weights[k]*v for k,v in active.items())/mass if active else None
        if "reference" in observation and value is not None:
            errors.append((value-number(observation["reference"]))**2)
        rows.append({"at":stamp.isoformat(),"estimate":value,
                     "missing":sorted(set(weights)-set(active)),"sigma":math.sqrt(1/mass) if active else None})
    return {"unit":unit,"estimates":rows,"source_sha256":proof,
            "rmse":math.sqrt(statistics.fmean(errors)) if errors else None,"comparison_count":len(errors)}


def render(n,d,root):
    _guard(n,d)
    if n in (461,464,465):
        return {461:_environment,464:_meter,465:_alerts}[n](root,d), {}
    if n in (462,476,480):
        return _lamps(n,d), {}
    if n == 463:
        return _plug(d), {}
    if n == 466:
        return _alarms(d), {}
    if n in (467,468,469,477):
        return _camera(n,d,root)
    if n == 470:
        return _barcode(d,root), {}
    if n == 471:
        return _serial(d), {}
    if n == 472:
        return _firmware(d,root), {}
    if n in (473,479):
        return _navigation(n,d)
    if n == 474:
        return _map(d)
    if n == 475:
        return _arm(d), {}
    return _fusion(d,root), {}


def verify(n,d,r,extra,root):
    if n == 461:
        return all(row["count"]==len(r["history"][row["id"]]) for row in r["sensors"]) and not r["polled"]
    if n in (462,476,480):
        return (all((item["after"]==item["requested"] if item["confirmed"] else item["after"]==item["before"])
                    and item["id"] in d["allowed"] for item in r["receipts"]) and not r["hardware_changed"])
    if n == 463:
        return not r["scheduled"] and (r["peak_simulated_load"]>d["declared_limit"])==r["exceeds_declared_limit"]
    if n == 464:
        rows = r["history"]
        return math.isclose(math.fsum(max(0,b["wh"]-a["wh"]) for a,b in zip(rows,rows[1:])),r["known_delta_wh"],abs_tol=1e-8)
    if n == 465:
        return not r["delivered"] and all(e["value"]>e["threshold"] and e["id"] not in d["seen"] for e in r["threshold_events"])
    if n == 466:
        return not r["live_relay"] and not r["safety_monitoring"] and all(e["test"] for e in r["test_log"])
    if n == 467:
        return len(r["frames"])==len(d["frames"]) and image(root,extra[0]).width==240*min(len(d["frames"]),3)
    if n == 468:
        return all(x["class"] in d["classes"] and x["pixels"]>=d["minimum_pixels"] for x in r["detections"])
    if n == 469:
        return len(r["comparisons"])==len(d["frames"])-1 and all(0 <= c["fraction"] <= 1 for c in r["comparisons"])
    if n == 470:
        return _ean_check(r["digits"]) and r["confirmed_lines"]>=3
    if n == 471:
        return len(r["replies"])==len(d["requests"]) and not r["hardware_connected"]
    if n == 472:
        return r["highest_address"]<d["declared_bytes"] and r["image_sha256"]==d["sha256"] and not r["flashed"]
    if n in (473,479):
        _,_,blocked = _grid(d)
        path = r["path"]
        require(path[0]==d["start"] and path[-1]==d["goal"] and all(tuple(p) not in blocked for p in path))
        require(all(math.dist(a,b)==1 for a,b in zip(path,path[1:])))
        if n==479:
            return (r["stop_trace"]==path[:d["stop_after"]+1] and not r["deployment_allowed"]
                    and (r["reroute"] is None or r["blocked_cell"] not in r["reroute"]))
        return r["steps"]<=d["step_budget"]
    if n == 474:
        return 0 < r["coverage"] <= 1 and not any(p in r["occupied"] for p in r["poses"])
    if n == 475:
        return (not r["hardware_changed"] and all(math.isclose(math.dist(p["joint"],p["tip"]),.4)
                                                  and math.hypot(*p["tip"])<=d["radius"]+1e-9 for p in r["poses"]))
    if n == 477:
        return not r["camera"]["live"] and all(escape(item["id"]) in read(root,extra[0]) for item in r["sensors"])
    return all((row["estimate"] is None)==(len(row["missing"])==len(d["sensors"])) for row in r["estimates"])


def _barcode_example(code):
    from PIL import Image
    require(_ean_check(code))
    middle = "".join((_LEFT if parity=="L" else _EVEN)[int(v)] for v,parity in zip(code[1:7],_PARITY[int(code[0])]))
    bits = "0"*12+"101"+middle+"01010"+"".join(_RIGHT[int(v)] for v in code[7:])+"101"+"0"*12
    row = Image.frombytes("L",(len(bits),1),bytes(0 if v=="1" else 255 for v in bits))
    return row.resize((len(bits)*3,96),Image.Resampling.NEAREST)


def example(n,root):
    from PIL import Image,ImageDraw
    simulated = n in (462,463,466,471,473,474,475,476,479,480)
    d = {"environment":"simulation" if simulated else "snapshot","approved":True}
    stamps = [f"2026-04-01T10:0{i}:00Z" for i in range(6)]
    if n in (461,465,477):
        rows = [{"id":"s1","at":stamps[i],"celsius":v,"humidity":47} for i,v in enumerate([19,23,24])]
        rows.append({"id":"s2","at":stamps[0],"celsius":18,"humidity":52})
        d.update(selected=["s1","s2"],interval_s=60,observations=report(root,"readings",rows),as_of=stamps[3])
        if n==465:
            d.update(field="celsius",above=20,seen=[])
    if n in (462,476,480):
        d.update(allowed=["a","b"],lamps=[
            {"id":"a","brand":"virtual_a","label":"desk lamp","override":False,"online":True,"brightness":0},
            {"id":"b","brand":"virtual_b","label":"reading lamp","override":False,"online":True,"brightness":80}])
        if n==476:
            d.update(request="Set the desk lamp to 35 percent.")
        else:
            d.update(targets=["a"] if n==462 else ["a","b"],brightness=40)
    if n==463:
        d.update(virtual_plug="p1",allowed=["p1"],declared_limit=60,manual_override=False,
                 windows=[{"id":"first","begin":stamps[0],"end":stamps[3],"load":40},
                          {"id":"second","begin":stamps[1],"end":stamps[4],"load":30}])
    if n==464:
        samples = [{"id":"m1","at":stamps[0],"reading":1000,"unit":"Wh"},
                   {"id":"m1","at":stamps[1],"reading":1.05,"unit":"kWh"},
                   {"id":"m1","at":stamps[3],"reading":1120,"unit":"Wh"}]
        d.update(meter="m1",observations=report(root,"meter",samples),interval_s=60,calibration=1.)
    if n==466:
        event = {"id":"e1","at":stamps[0],"test":True,"type":"smoke_test"}
        d.update(test_events=[event,dict(event),{**event,"id":"e2","type":"co_test"}])
    if n in (467,468,469,477):
        frames, labels = [],[]
        for i,x in enumerate([30,30,80]):
            img = Image.new("RGB",(160,100),"#e6ecec")
            draw = ImageDraw.Draw(img)
            draw.rectangle((x,25,x+19,44),fill="#dc2022")
            draw.rectangle((135,78,149,92),fill="#1543de")
            frames.append({"id":f"f{i}","file":save_image(root,f"frame-{i}.png",img),"at":stamps[i]})
            labels.append({"frame":f"f{i}","class":"red_marker","box":[x,25,x+20,45]})
        d.update(capture_consent=True,non_sensitive=True,frames=frames,masks=[[130,75,155,95]],as_of=stamps[3],max_age_s=90)
        if n==468:
            d.update(classes=["red_marker","blue_marker"],minimum_pixels=25,labels=labels)
        if n==469:
            d.update(channel_threshold=60,minimum_fraction=.02)
    if n==470:
        d.update(capture_consent=True,non_sensitive=True,source=save_image(root,"product.png",_barcode_example("1234567890128")))
    if n==471:
        d.update(device="v1",allowed=["v1"],requests=[{"op":"status"},{"op":"echo","value":27}])
    if n==472:
        path = write(root,"sample.hex",":0400000001020304F2\n:00000001FF\n")
        d.update(board_family="arduino",image=path,sha256=digest(root/path),declared_bytes=1024)
    if n in (473,479):
        d.update(width=6,height=5,start=[0,0],goal=[5,4],blocked=[[2,0],[2,1],[2,2],[4,3]],step_budget=24)
        if n==479:
            d.update(stop_after=3)
    if n==474:
        d.update(width=8,height=8,start=[1,1],markers=[{"id":"tile","cell":[3,1]}],steps=[
            {"delta":[1,0],"occupied":[[0,-1]]},{"delta":[0,0],"marker":"tile","occupied":[[1,0]]},
            {"delta":[0,1],"occupied":[[1,0]]}])
    if n==475:
        d.update(radius=.9,interlock=True,virtual_workspace="unit_square",
                 poses=[{"a":30,"b":50,"stopped":False},{"a":45,"b":60,"stopped":True},{"a":0,"b":0,"stopped":False}])
    if n==478:
        readings = [{"at":stamps[0],"values":{"a":10.2,"b":9.2},"reference":10.},
                    {"at":stamps[1],"values":{"a":11.,"b":None},"reference":11.},
                    {"at":stamps[2],"values":{}}]
        d.update(unit="points",sensors=[{"id":"a","unit":"points","sigma":1},{"id":"b","unit":"points","sigma":2}],
                 observations=report(root,"observations",readings))
    return d


TOOLS = family(SPECS,render,example,verify,prefix="device")
