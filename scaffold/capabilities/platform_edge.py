"""Offline observation tools and small in-memory device rehearsals. There is no hardware actuation."""
from __future__ import annotations

import math
import platform
import re
import sqlite3
import time
from collections import deque
from contextlib import closing

from .core import Blocked
from .interactive_games import route
from .media_base import cancelled, consent, items, number
from .media_images import color, load, save
from .platform_base import approved, label, labels, pack, report, tag

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

NO_CLIENT = "An Android client and an owner-approved pairing session are required. Trollie cannot grant pairing by voice. Keep pairing codes out of chat. To check this PC's speech support, say 'Demo of tool 611'."
NO_RUNTIME = "Trollie needs an approved Android device runtime with battery and memory readings. To compare task locations locally, say 'Demo of tool 614'."

SPECS = {
    605:(("project sensor events","build a bounded event queue"),"Process a supplied local event log with per-device watermarks and a bounded queue. No live sensor connection."),
    606:(("measure sensor skew","align clock samples"),"Estimate affine clock offset and drift from paired readings. Does not change any clock."),
    607:(("mask a permitted frame","summarize a masked image"),"Apply explicit rectangular privacy masks to one authorized image and report coarse visible color and brightness. No identity or scene recognition."),
    608:(("track a color marker","align marker observations"),"Track a single opaque solid marker in two to four calibrated views using translation offsets. No people, face or identity tracking."),
    609:(("index recorded observations","search observation tags"),"In-memory full-text index on permitted event labels and timestamps. Only matching references are saved in this job."),
    610:(("replay sensor observations","order recorded events"),"Deterministic virtual-clock playback of numeric observations only. No hardware or live timestamps."),
    611:(("list local device capabilities","check local speech support"),"Report this host's local CPU architecture and verified speech backend availability only. No network, USB or microphone discovery."),
    612:(("pair an android client",),NO_CLIENT),
    613:(("run an offline android task",),NO_RUNTIME),
    614:(("select an execution location","choose a local task device"),"Compare supplied device profiles with availability, time, privacy and cost requirements. Recommendation only. No dispatch or egress."),
    615:(("reconcile offline receipts","merge edge results"),"Merge supplied local receipt metadata and flag conflicting identifiers. No external sync or mutation of original receipts."),
    616:(("detect a stale sensor","rehearse a stale input stop"),"Evaluate an isolated stale-data latch on supplied sensor ages. No real alerts or device changes."),
    617:(("plan a tabletop route","simulate a grid robot"),"Plan one token's moves in a toy grid with blocked cells and a step budget. No physical robot, units or control interface."),
    618:(("emulate a light sensor","test device faults"),"In-memory light-reading emulator with scripted outages and fault states only. No hardware connection."),
    619:(("simulate brightness control","test a bounded controller"),"Deterministic toy indicator brightness on supplied samples only. No real device outputs."),
    620:(("summarize device status","review offline assistant fallback"),"Summarize approved supplied device statuses locally, exclude stale or restricted readings and use local fallback. No live devices."),
}


def _event(row):
    return {"source":label(row.get("source")),"at_ms":number(row.get("at_ms"),0,10**14,integer=True),
            "seq":number(row.get("seq"),0,10**9,integer=True),"level":number(row.get("level"),0,1)}


def _projection(data,root):
    consent(data)
    current=number(data.get("now_ms"),0,10**14,integer=True)
    expiry=number(data.get("max_age_ms"),1,3600000,integer=True)
    capacity=number(data.get("capacity"),1,200,integer=True)
    queue=deque(maxlen=capacity)
    previous={}
    rejected={"stale":0,"duplicate_or_reordered":0,"overflow":0}
    start=time.perf_counter()
    for row in items(data.get("events"),hi=1000):
        event=_event(row)
        if not 0<=current-event["at_ms"]<=expiry:
            rejected["stale"]+=1
            continue
        old=previous.get(event["source"])
        if old and (event["seq"]<=old["seq"] or event["at_ms"]<old["at_ms"]):
            rejected["duplicate_or_reordered"]+=1
            continue
        if len(queue)==capacity:
            rejected["overflow"]+=1
        queue.append(event)
        previous[event["source"]]=event
    return report(root,{"queue":list(queue),"rejected":rejected,"elapsed_ms":1000*(time.perf_counter()-start)})


def _clocks(data,root):
    consent(data)
    pairs=[]
    for row in items(data.get("pairs"),3,500):
        x,y=items(row,2,2)
        pairs.append((number(x,0,10**14),number(y,0,10**14)))
    if any(a>=c or b>=d for (a,b),(c,d) in zip(pairs,pairs[1:])):
        raise ValueError("Supply strictly increasing timestamp pairs in milliseconds.")
    mean_x,mean_y=(math.fsum(p[i] for p in pairs)/len(pairs) for i in range(2))
    variance=math.fsum((x-mean_x)**2 for x,_ in pairs)
    slope=math.fsum((x-mean_x)*(y-mean_y) for x,y in pairs)/variance
    offset=mean_y-slope*mean_x
    aligned=[x*slope+offset for x,_ in pairs]
    return report(root,{"offset_ms":offset,"drift_ppm":1e6*(slope-1),"corrected_ms":aligned,
                        "max_residual_ms":max(abs(a-p[1]) for a,p in zip(aligned,pairs)),"clock_changed":False})


def _summary(data,root):
    from PIL import Image
    import numpy as np
    consent(data)
    if data.get("save_masked") is not True:
        raise Blocked("Confirm saving the redacted image locally.")
    frame=load(root,data.get("frame"),pixels=2_000_000)
    mask=np.array(frame.getchannel("A"))<255
    for box in items(data.get("masks"),hi=100):
        x,y,w,h=items(box,4,4)
        x=number(x,0,frame.width-1,integer=True)
        y=number(y,0,frame.height-1,integer=True)
        w=number(w,1,frame.width-x,integer=True)
        h=number(h,1,frame.height-y,integer=True)
        mask[y:y+h,x:x+w]=True
    pixels=np.array(frame.convert("RGB"))
    pixels[mask]=0
    visible=pixels[~mask]
    if not visible.size:
        raise ValueError("No visible region remains to summarize.")
    rgb=visible.mean(axis=0)
    hue="neutral" if max(rgb)-min(rgb)<12 else ("red","green","blue")[int(np.argmax(rgb))]
    body={"masked_pixels":int(mask.sum()),"visible_pixels":len(visible),"dominant_channel":hue,
          "brightness":round(float(rgb@np.array([.2126,.7152,.0722])),3)}
    return report(root,body,save(root,"masked.png",Image.fromarray(pixels)))


def _tracking(data,root):
    import numpy as np
    from PIL import ImageColor
    consent(data)
    if data.get("objects_only") is not True:
        raise Blocked("This operation is only for a simple colored object marker.")
    marker=color(data.get("marker"))
    rgba=ImageColor.getcolor(marker,"RGBA")
    calibrated={}
    for row in items(data.get("cameras"),2,4):
        camera=label(row["id"])
        if camera in calibrated:
            raise ValueError("Use distinct camera aliases.")
        calibrated[camera]=[number(k,-4096,4096) for k in items(row["offset"],2,2)]
    track=[]
    for bundle in items(data.get("frames"),2,20):
        stamp=number(bundle.get("at_ms"),0,3600000,integer=True)
        views=bundle["views"]
        if set(views)!=set(calibrated) or track and stamp<=track[-1]["at_ms"]:
            raise ValueError("Supply the same calibrated cameras in strictly increasing time order.")
        points=[]
        for camera,(dx,dy) in calibrated.items():
            frame=load(root,views[camera],pixels=500000)
            y,x=np.nonzero(np.all(np.asarray(frame)==rgba,axis=2))
            if len(x)<4 or len(x)>4096 or len(x)!=(int(x.max()-x.min())+1)*(int(y.max()-y.min())+1):
                raise ValueError("Each view must contain a single rectangular marker of the declared color.")
            points.append([float(x.mean()-dx),float(y.mean()-dy)])
        x,y=map(float,np.mean(points,axis=0))
        disagreement=max(math.dist(point,[x,y]) for point in points)
        if disagreement>2:
            raise ValueError("Camera disagreement exceeds two pixels. Review your calibration.")
        track.append({"at_ms":stamp,"position":[x,y],"max_error_px":disagreement})
    return report(root,{"marker":marker,"track":track,"views":len(calibrated),"frames_saved":0})


def _keywords(value):
    entries=items(value,hi=24)
    if not all(isinstance(v,str) and re.fullmatch("[A-Za-z0-9]{1,32}",v) for v in entries):
        raise ValueError("Choose short alphanumeric search terms.")
    return [v.casefold() for v in entries]


def _search(data,root):
    consent(data)
    approved(data)
    allowed=labels(data.get("allow"))
    query=_keywords(data.get("query"))
    seen=set()
    with closing(sqlite3.connect(":memory:")) as db:
        try:
            db.execute("CREATE VIRTUAL TABLE observations USING fts5(alias UNINDEXED, at_ms UNINDEXED, tags)")
        except sqlite3.OperationalError as exc:
            raise Blocked("The local SQLite runtime lacks full-text indexing support.") from exc
        for row in items(data.get("observations"),hi=500):
            key=label(row["id"])
            if key not in allowed:
                continue
            if key in seen:
                raise ValueError("Observation identifiers must be distinct.")
            seen.add(key)
            stamp=number(row["at_ms"],0,10**14,integer=True)
            db.execute("INSERT INTO observations VALUES(?,?,?)",(key,stamp," ".join(_keywords(row["tags"]))))
        if set(allowed)!=seen:
            raise ValueError("An approved observation is missing.")
        rows=db.execute("SELECT alias,at_ms FROM observations WHERE observations MATCH ? ORDER BY at_ms,alias",
                        (" AND ".join('"'+term+'"' for term in query),)).fetchall()
    return report(root,{"matches":[{"id":key,"at_ms":stamp} for key,stamp in rows],"indexed":len(seen),
                        "unapproved_indexed":0,"persistent_index":False})


def _replay(data,root):
    consent(data)
    scale=number(data.get("speed"),.125,16)
    events=sorted((_event(row) for row in items(data.get("events"),hi=1000)),key=lambda x:(x["at_ms"],x["source"],x["seq"]))
    if len({(r["source"],r["seq"]) for r in events})!=len(events):
        raise ValueError("Remove duplicate replay keys.")
    start=events[0]["at_ms"]
    timeline=[{**e,"replay_ms":(e["at_ms"]-start)/scale} for e in events]
    return report(root,{"events":timeline,"digest":tag(timeline),"actuations":0,"clock":"virtual"})


def _devices(data,root):
    from scaffold.voice.local_speech import readiness
    approved(data)
    if data.get("scope")!="this-host":
        raise Blocked("Discovery is limited to the local CPU and speech stack.")
    available=readiness(cancelled=cancelled)
    architecture=platform.machine()
    if not architecture:
        raise Blocked("Could not determine this device's architecture.")
    return report(root,{"platform":platform.system(),"cpu_architecture":architecture,"speech":available["engine"],
                        "speech_ready":available["ready"],"speech_input":"PCM16 WAV" if available["ready"] else None,
                        "devices_opened":0,"network_queries":0})


def _location(data,root):
    from scaffold.harmonia.egress import check_egress
    approved(data)
    classification=data.get("classification")
    if classification not in ("P0","P1","P2"):
        raise ValueError("Choose P0, P1 or P2.")
    deadline=number(data.get("deadline_ms"),0,3600000)
    budget=number(data.get("budget"),0,10**6)
    viable=[]
    rejected=[]
    seen=set()
    for candidate in items(data.get("profiles"),hi=24):
        key=label(candidate["id"])
        location=candidate["location"]
        if key in seen or location not in ("edge","workstation","service"):
            raise ValueError("Use a distinct alias and a recognized location for every profile.")
        seen.add(key)
        latency=number(candidate["latency_ms"],0,3600000)
        cost=number(candidate["cost"],0,10**6)
        here=location=="workstation"
        try:
            if not here and data.get("consider_external") is not True:
                raise PermissionError
            check_egress("profile-preview",classification,is_local=here,route_max_class="P2")
        except PermissionError:
            why="privacy"
        else:
            if candidate.get("available") is not True or candidate.get("approved") is not True:
                why="unavailable"
            elif latency>deadline or cost>budget:
                why="resource limit"
            else:
                viable.append((cost,latency,not here,key))
                continue
        rejected.append({"id":key,"reason":why})
    return report(root,{"recommended":min(viable)[-1] if viable else None,"rejected":rejected,"dispatched":False,"spent":0})


def _reconcile(data,root):
    approved(data)
    allowed=set(labels(data.get("devices")))
    stored={}
    duplicates=0
    conflicts=set()
    for row in items(data.get("receipts"),hi=500):
        device=label(row["device"])
        key=label(row["id"])
        state=row["state"]
        checksum=row["sha256"]
        if device not in allowed:
            raise Blocked("One or more receipts are outside the permitted devices.")
        if state not in ("done","failed","cancelled") or not re.fullmatch("[a-f0-9]{64}",checksum):
            raise ValueError("A final receipt must have a known state and output digest.")
        value={"device":device,"state":state,"sha256":checksum}
        if key not in stored:
            stored[key]=value
        elif stored[key]==value:
            duplicates+=1
        else:
            conflicts.add(key)
    ready={k:v for k,v in stored.items() if k not in conflicts}
    return report(root,{"merged":ready,"duplicates":duplicates,"conflicts":sorted(conflicts),"synced":False})


def _latch(data,root):
    consent(data)
    maximum=number(data.get("max_age_ms"),0,3600000)
    stopped=False
    outcomes=[]
    for row in items(data.get("samples"),hi=500):
        fresh=row.get("connected") is True and number(row.get("age_ms"),0,10**9)<=maximum
        if not fresh or row.get("stop") is True:
            stopped=True
        elif row.get("reviewed_resume") is True:
            stopped=False
        outcomes.append("halted" if stopped else "ready")
    return report(root,{"outcomes":outcomes,"alerts":outcomes.count("halted"),"actuations":0})


def _simulation(data):
    if data.get("mode")!="simulation" or set(data)&{"endpoint","port","bus","host","device","driver","physical","hardware"}:
        raise Blocked("Select an isolated rehearsal without a hardware target.")


def _grid(data,root):
    _simulation(data)
    width,height=(number(v,2,32,integer=True) for v in items(data.get("grid"),2,2))
    def point(value):
        x,y=items(value,2,2)
        return number(x,0,width-1,integer=True),number(y,0,height-1,integer=True)
    start=point(data["start"])
    goal=point(data["goal"])
    obstacles={point(p) for p in items(data.get("blocked"),lo=0,hi=200)}
    moves=number(data.get("max_moves"),0,1024,integer=True)
    path=route(width,height,obstacles,start,goal)
    if len(path)-1>moves:
        raise ValueError("The toy board has no route within the move budget.")
    return report(root,{"positions":path,"moves":len(path)-1,"board":"tabletop","actuations":0})


def _emulate(data,root):
    _simulation(data)
    if data.get("model")!="virtual-light":
        raise ValueError("Use the built-in light reading rehearsal.")
    current=None
    trace=[]
    online=True
    for row in items(data.get("script"),hi=200):
        event=row.get("event")
        if event=="disconnect":
            online=False
            current=None
        elif event=="connect":
            online=True
            current=None
        elif event=="fault":
            current=None
        elif event=="reading":
            sample=number(row.get("value"),0,100,integer=True)
            if online:
                current=sample
        elif event!="read":
            raise ValueError("Unknown light rehearsal event.")
        state="offline" if not online else "no signal" if current is None else "available"
        trace.append({"event":event,"state":state,"sample":current if event=="read" else None})
    return report(root,{"trace":trace,"hardware_connected":False})


def _brightness(data,root):
    _simulation(data)
    aim=number(data.get("target"),0,1)
    slew=number(data.get("change_limit"),.01,.25)
    value=0.
    stopped=False
    levels=[]
    for row in items(data.get("observations"),hi=200):
        if not isinstance(row,dict) or set(row)-{"light","state"}:
            raise ValueError("Only the declared observation fields are allowed.")
        state=row.get("state")
        if state not in ("fresh","stop","stale","fault"):
            raise ValueError("Unknown observation state.")
        if state!="fresh":
            stopped=True
        if stopped:
            value=0.
        else:
            light=number(row.get("light"),0,1)
            step=max(-slew,min(slew,(aim-light)*.5))
            value=max(0.,min(1.,value+step))
        levels.append(value)
    return report(root,{"levels":levels,"latched":stopped,"actuations":0})


def _assistant(data,root):
    approved(data)
    consent(data)
    if data.get("goal")!="status" or data.get("stop") is not False:
        raise Blocked("This operation accepts only an active local status request.")
    devices=set(labels(data.get("approved_devices")))
    max_age=number(data.get("max_age_ms"),0,3600000)
    max_latency=number(data.get("limit_ms"),0,60000)
    seen=set()
    retained=[]
    offline=[]
    for row in items(data.get("devices"),hi=64):
        key=label(row.get("id"))
        if key not in devices:
            raise Blocked("A status entry was not approved for this job.")
        if key in seen:
            raise ValueError("Use distinct device aliases.")
        seen.add(key)
        if (row.get("online") is not True or number(row["age_ms"],0,10**9)>max_age
                or number(row["latency_ms"],0,60000)>max_latency):
            offline.append(key)
            continue
        if row.get("class")=="P2" and row.get("status") in ("idle","busy","ready"):
            retained.append({"device":key,"status":row["status"]})
    return report(root,{"summary":retained,"unavailable":sorted(offline),"excluded":len(seen)-len(retained)-len(offline),
                        "mode":"local fallback" if not retained else "local summary","external_calls":0,"actuations":0})


def run(n,data,root):
    if n in (612,613):
        raise Blocked(NO_CLIENT if n==612 else NO_RUNTIME)
    operations={605:_projection,606:_clocks,607:_summary,608:_tracking,609:_search,610:_replay,611:_devices,
                614:_location,615:_reconcile,616:_latch,617:_grid,618:_emulate,619:_brightness,620:_assistant}
    return operations[n](data,root)


def example(n,root):
    if n in (605,610):
        sample=lambda source,seq,at:{"source":source,"seq":seq,"at_ms":at,"level":.5}
        events=[sample("desk",1,890),sample("hall",1,900),sample("desk",2,900),sample("desk",3,930)]
        if n==605:
            events.extend([sample("desk",2,910),sample("hall",2,300)])
            return {"consent":True,"capacity":3,"now_ms":1000,"max_age_ms":150,"events":events}
        return {"consent":True,"events":events[::-1],"speed":2}
    if n==606:
        return {"consent":True,"pairs":[[x,12.5+x*1.00021] for x in (30,130,260,400,800,4000)],
                "reference":{"offset_ms":12.5,"drift_ppm":210}}
    if n==607:
        from PIL import Image,ImageDraw
        frame=Image.new("RGB",(96,64),"#2066ca")
        ImageDraw.Draw(frame).rectangle((8,8,27,29),fill="#ed7a15")
        return {"consent":True,"frame":save(root,"frame.png",frame),"masks":[[6,6,24,26]],"save_masked":True,"reference":"blue"}
    if n==608:
        from PIL import Image,ImageDraw
        cameras=[{"id":"left","offset":[1,2]},{"id":"right","offset":[12,-2]}]
        trajectory=[[14,14],[17,13],[20,14],[23,15]]
        frames=[]
        for i,(px,py) in enumerate(trajectory):
            views={}
            for camera in cameras:
                dx,dy=camera["offset"]
                x,y=px+dx,py+dy
                frame=Image.new("RGB",(60,40),"#001b29")
                ImageDraw.Draw(frame).rectangle((x-2,y-2,x+2,y+2),fill="#ff7300")
                views[camera["id"]]=save(root,f'{camera["id"]}-{i}.png',frame)
            frames.append({"at_ms":i*125,"views":views})
        return {"consent":True,"objects_only":True,"marker":"#ff7300","cameras":cameras,"frames":frames,"reference":trajectory}
    if n==609:
        return {"authorized":True,"consent":True,"allow":["A","B"],"query":["blue","planter"],"observations":[
            {"id":"A","at_ms":600,"tags":["blue","planter"]},{"id":"B","at_ms":100,"tags":["red","planter"]},
            {"id":"C","at_ms":1000,"tags":["blue","planter"]}]}
    if n==611:
        return {"authorized":True,"scope":"this-host"}
    if n in (612,613):
        return {"mode":"offline-check"}
    if n==614:
        profiles=[{"id":key,"location":kind,"latency_ms":ms,"cost":price,"available":True,"approved":True}
                  for key,kind,ms,price in (("desk","workstation",120,0),("tablet","edge",40,0),("cloud","service",20,2))]
        return {"authorized":True,"classification":"P0","deadline_ms":200,"budget":0,"consider_external":True,"profiles":profiles}
    if n==615:
        rec={"id":"v1","device":"tablet","state":"done","sha256":tag({"page":1})}
        return {"authorized":True,"devices":["tablet"],"receipts":[rec,rec.copy(),{**rec,"id":"v2"},
                {**rec,"id":"v2","state":"failed","sha256":tag({"page":2})}]}
    if n==616:
        good={"age_ms":12,"connected":True}
        return {"consent":True,"max_age_ms":250,"samples":[good,{"connected":False},good,
                {**good,"reviewed_resume":True},{**good,"age_ms":500},{**good,"age_ms":600,"reviewed_resume":True}]}
    if n==617:
        return {"mode":"simulation","grid":[6,4],"start":[0,0],"goal":[5,0],"blocked":[[2,0],[2,1]],"max_moves":10}
    if n==618:
        return {"mode":"simulation","model":"virtual-light","script":[{"event":"reading","value":70},{"event":"read"},
                {"event":"fault"},{"event":"read"},{"event":"disconnect"},{"event":"reading","value":99},
                {"event":"read"},{"event":"connect"},{"event":"read"},{"event":"reading","value":25},{"event":"read"}]}
    if n==619:
        return {"mode":"simulation","target":.6,"change_limit":.15,"observations":[{"state":"fresh","light":0},
                {"state":"fresh","light":.2},{"state":"fresh","light":.8},{"state":"fault"},{"state":"fresh","light":.1}]}
    if n==620:
        return {"authorized":True,"consent":True,"goal":"status","stop":False,"approved_devices":["hall","desk","tablet"],
                "max_age_ms":1200,"limit_ms":200,"devices":[{"id":"hall","online":False},
                    {"id":"desk","online":True,"age_ms":120,"latency_ms":20,"class":"P0","status":"private"},
                    {"id":"tablet","online":True,"age_ms":120,"latency_ms":300,"class":"P2","status":"idle"}]}
    raise ValueError("Unknown edge operation.")


def verify(n,d,b,files,root):
    if n!=607 and files:
        return False
    if n==605:
        chosen=[]
        counts={"stale":0,"duplicate_or_reordered":0,"overflow":0}
        for r in d["events"]:
            if not 0<=d["now_ms"]-r["at_ms"]<=d["max_age_ms"]:
                counts["stale"]+=1
            elif any(old["source"]==r["source"] and (old["seq"]>=r["seq"] or old["at_ms"]>r["at_ms"]) for old in chosen):
                counts["duplicate_or_reordered"]+=1
            else:
                chosen.append(_event(r))
        counts["overflow"]=max(0,len(chosen)-d["capacity"])
        return b["queue"]==chosen[-d["capacity"]:] and b["rejected"]==counts and b["elapsed_ms"]>=0
    if n==606:
        actual=d["pairs"]
        predicted=[x*(1+b["drift_ppm"]*1e-6)+b["offset_ms"] for x,_ in actual]
        return (not b["clock_changed"] and len(b["corrected_ms"])==len(actual)
                and all(math.isclose(a,c,abs_tol=.0001) for a,c in zip(predicted,b["corrected_ms"]))
                and math.isclose(max(abs(v-y) for v,(_,y) in zip(b["corrected_ms"],actual)),b["max_residual_ms"],abs_tol=.0001)
                and all(math.isclose(b[k],v,abs_tol=.0001) for k,v in d.get("reference",{}).items()))
    if n==607:
        from PIL import ImageDraw, ImageChops
        import numpy as np
        frame=load(root,d["frame"])
        mask=frame.getchannel("A").point(lambda x:255 if x<255 else 0)
        for x,y,w,h in d["masks"]:
            ImageDraw.Draw(mask).rectangle((x,y,x+w-1,y+h-1),fill=255)
        redacted=frame.convert("RGB")
        redacted.paste((0,0,0),mask=mask)
        copy=load(root,files[0])
        count=mask.histogram()[255]
        visible=frame.width*frame.height-count
        rgb=np.array(redacted,dtype="float64").sum(axis=(0,1))/visible
        brightness=.2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2]
        channel="neutral" if max(rgb)-min(rgb)<12 else ("red","green","blue")[int(np.argmax(rgb))]
        return (files==["masked.png"] and frame.size==copy.size and copy.getchannel("A").getextrema()==(255,255)
                and not ImageChops.difference(redacted,copy.convert("RGB")).getbbox()
                and b["dominant_channel"]==d.get("reference",channel)==channel and abs(b["brightness"]-brightness)<=.001
                and b["masked_pixels"]==count and b["visible_pixels"]==visible)
    if n==608:
        from PIL import ImageColor
        marker=ImageColor.getcolor(color(d["marker"]),"RGBA")
        if (len(b["track"])!=len(d["frames"]) or b["views"]!=len(d["cameras"]) or b["frames_saved"] or b["marker"]!=color(d["marker"])):
            return False
        for i,(point,bundle) in enumerate(zip(b["track"],d["frames"])):
            x,y=point["position"]
            if point["at_ms"]!=bundle["at_ms"] or point["max_error_px"]>2 or ("reference" in d and math.dist((x,y),d["reference"][i])>.01):
                return False
            measured=[]
            for camera in d["cameras"]:
                image=load(root,bundle["views"][camera["id"]])
                dx,dy=camera["offset"]
                # Scan source pixels directly rather than relying on detector output.
                import numpy as np
                row,col=np.where((np.asarray(image)==marker).all(axis=-1))
                measured.append([float(col.min()+col.max())/2-dx,float(row.min()+row.max())/2-dy])
            expected=[sum(v[j] for v in measured)/len(measured) for j in range(2)]
            if math.dist(expected,[x,y])>.001 or not math.isclose(max(math.dist(p,[x,y]) for p in measured),point["max_error_px"],abs_tol=.001):
                return False
        return True
    if n==609:
        terms=set(_keywords(d["query"]))
        expected=[{"id":r["id"],"at_ms":r["at_ms"]} for r in d["observations"] if r["id"] in d["allow"] and terms<=set(_keywords(r["tags"]))]
        expected.sort(key=lambda r:(r["at_ms"],r["id"]))
        return b=={"indexed":len(d["allow"]),"matches":expected,"persistent_index":False,"unapproved_indexed":0}
    if n==610:
        keys=[(r["at_ms"],r["source"],r["seq"]) for r in b["events"]]
        if not keys or keys!=sorted(keys) or len(keys)!=len(d["events"]):
            return False
        events={(_event(r)["source"],r["seq"]):_event(r) for r in d["events"]}
        return (b["actuations"]==0 and b["clock"]=="virtual" and b["digest"]==tag(b["events"])
                and all(_event(r)==events[(r["source"],r["seq"])] and r["replay_ms"]==(r["at_ms"]-keys[0][0])/d["speed"] for r in b["events"]))
    if n==611:
        from scaffold.voice.local_speech import readiness
        backend=readiness(cancelled=cancelled)
        return (b["platform"]==platform.system() and b["cpu_architecture"]==platform.machine() and b["speech"]==backend["engine"]
                and b["speech_ready"]==backend["ready"] and b["speech_input"]==("PCM16 WAV" if backend["ready"] else None)
                and b["devices_opened"]==b["network_queries"]==0)
    if n==614:
        from scaffold.harmonia.egress import is_offline_switch_active
        candidates=[]
        for r in d["profiles"]:
            here=r["location"]=="workstation"
            if not here and (d.get("consider_external") is not True or d["classification"]!="P2" or is_offline_switch_active()):
                continue
            if r.get("approved") is True and r.get("available") is True and r["latency_ms"]<=d["deadline_ms"] and r["cost"]<=d["budget"]:
                candidates.append((r["cost"],r["latency_ms"],not here,r["id"]))
        expected=min(candidates)[-1] if candidates else None
        rejected={r["id"] for r in d["profiles"]}-{c[-1] for c in candidates}
        return (b["recommended"]==expected and {r["id"] for r in b["rejected"]}==rejected and not b["dispatched"] and b["spent"]==0)
    if n==615:
        groups={}
        for r in d["receipts"]:
            groups.setdefault(r["id"],[]).append({k:r[k] for k in ("device","state","sha256")})
        conflicts=sorted(k for k,v in groups.items() if any(r!=v[0] for r in v))
        ready={k:v[0] for k,v in groups.items() if k not in conflicts}
        return b=={"merged":ready,"conflicts":conflicts,"duplicates":sum(v.count(v[0])-1 for v in groups.values()),"synced":False}
    if n==616:
        last_stop=-1
        last_start=-1
        outcomes=[]
        for i,r in enumerate(d["samples"]):
            if r.get("connected") is not True or r["age_ms"]>d["max_age_ms"] or r.get("stop") is True:
                last_stop=i
            elif r.get("reviewed_resume") is True:
                last_start=i
            outcomes.append("halted" if last_stop>last_start else "ready")
        return b=={"outcomes":outcomes,"alerts":outcomes.count("halted"),"actuations":0}
    if n==617:
        p=b["positions"]
        return (p[0]==d["start"] and p[-1]==d["goal"] and b["moves"]==len(p)-1<=d["max_moves"] and b["actuations"]==0
                and all([x,y] not in d["blocked"] and 0<=x<d["grid"][0] and 0<=y<d["grid"][1] for x,y in p)
                and all(math.dist(a,c)==1 for a,c in zip(p,p[1:])))
    if n==618:
        trace=b["trace"]
        if b["hardware_connected"] or len(trace)!=len(d["script"]):
            return False
        current=None
        online=True
        for request,response in zip(d["script"],trace):
            event=request["event"]
            if event in ("disconnect","connect"):
                online=event=="connect"
                current=None
            if event=="fault":
                current=None
            if online and event=="reading":
                current=request["value"]
            state="offline" if not online else "no signal" if current is None else "available"
            if response!={"event":event,"state":state,"sample":current if event=="read" else None}:
                return False
        return True
    if n==619:
        if b["actuations"] or len(b["levels"])!=len(d["observations"]):
            return False
        stopped=False
        prev=0.
        for r,v in zip(d["observations"],b["levels"]):
            stopped=stopped or r["state"]!="fresh"
            if stopped:
                if v!=0:
                    return False
            else:
                limit=d["change_limit"]
                raw=prev+(d["target"]-r["light"])/2
                if not math.isclose(v,min(1.,prev+limit,max(0.,prev-limit,raw)),abs_tol=1e-7):
                    return False
            prev=v
        return b["latched"]==stopped
    if n==620:
        available=[r for r in d["devices"] if r.get("online") is True and r["age_ms"]<=d["max_age_ms"] and r["latency_ms"]<=d["limit_ms"]]
        reports=[{"device":r["id"],"status":r["status"]} for r in available if r.get("class")=="P2" and r.get("status") in ("idle","busy","ready")]
        return b=={"summary":reports,"unavailable":sorted(r["id"] for r in d["devices"] if r not in available),
                   "excluded":len(available)-len(reports),"mode":"local summary" if reports else "local fallback",
                   "external_calls":0,"actuations":0}
    return False


TOOLS=pack(SPECS,run,example,verify)
