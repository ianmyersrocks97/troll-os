"""Offline production, moderation and broadcasting tools. No provider login, network, microphone or desktop capture."""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
from datetime import datetime,timezone

from .core import Blocked, confined
from .geometry_motion import frames, effect_sample
from .media_audio import RATE, sound, speak, stock_wav, write_sound
from .media_base import cancelled, checkpoint, consent, digest, ffmpeg, items, local_input, number, probe_file, read_json, rights, source, target, text, tools, write_json
from .media_images import color, load, save, size
from .media_video import _caption_check, _captions, _clip, _encode, _encode_frames, _fixture, _raw, _snapshot

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    341:(("join a video meeting","join a conference"),"Trollie has no approved video conference connection. For a browser meeting, say 'Open Firefox', open your invitation there and choose camera and microphone permissions yourself."),
    342:(("share an application window","share a screen"),"Extract the selected window from supplied, consented frames through an explicit stop frame. No desktop access or transmission."),
    343:(("set up a virtual camera","preview a webcam feed"),"Exports a local YUV4MPEG camera stream for a bridge. Driver registration requires an approved device."),
    344:(("record multiple sources","record a split screen"),"Composes two aligned recordings, preserving source timing and lead audio. No live capture."),
    345:(("broadcast a live stream","go live on a streaming platform"),"Trollie cannot broadcast without an approved streaming connection, account and emergency stop. For an offline encoding test, say 'Demo of tool 346'."),
    346:(("test a 4k stream","check 4k encoding"),"Offline 4K H.264 encoding test with measured bitrate, speed and declared uplink headroom. No network test."),
    347:(("record isolated camera tracks","save separate camera sources"),"Synchronized separate outputs from two supplied, aligned recordings. No physical camera control."),
    348:(("route audio","set up a virtual mixer"),"Finite local audio buses with explicit gains. No system audio driver changes."),
    349:(("replace a camera background","segment a webcam feed"),"Timed foreground isolation on recorded frames with a known background color."),
    350:(("switch scenes by triggers","replay scene switching"),"Renders a deterministic two-camera program from timestamped events and manual overrides."),
    351:(("make animated stream alerts","render a stream overlay"),"Bounded animated lower-third alerts on a recorded program."),
    352:(("schedule a social post","send a scheduled post"),"Offline, idempotent draft schedule only. Delivery requires an authorized posting connector."),
    353:(("flag chat for review","moderate chat messages"),"Explicit word and phrase rules with UTF-8 case folding. No messages are removed."),
    354:(("caption a broadcast","make live captions"),"Offline chunked speech recognition on supplied English WAV files. Measures local processing latency, no live stream."),
    355:(("translate chat","translate captions"),"Owner-approved phrasebook only. Unmatched text is marked for human review."),
    356:(("draft a chat reply","respond to a chat question"),"Drafts made from exact approved context excerpts. Never sends a message."),
    357:(("make stream clips","prepare stream highlights"),"Exports owner-selected timestamped clips with fitted captions. No automatic posting."),
    358:(("talk to a local avatar","make a voice avatar"),"Single offline English command, matching approved response, local speech and animated avatar. No continuous microphone."),
    359:(("direct a multi camera production","choose the active camera"),"Measured-motion switching on two recorded angles, manual override and timing report. No OBS connection or learned director."),
    360:(("plan a content campaign","schedule campaign assets"),"Local deduplicated, rights-checked plan for supplied account aliases. No account access or external scheduling."),
}


def _put(root,name,fields):
    write_json(target(root,name),fields)
    return name


def _pair(data,root):
    consent(data)
    names = items(data.get("sources"),2,2)
    if names[0]==names[1]:
        raise ValueError("Choose two different recordings.")
    sources = [frames(root,name) for name in names]
    a,fps,_ = sources[0]
    b,rate,_ = sources[1]
    if a.shape!=b.shape or abs(fps-rate)>.0001 or len(a)<2:
        raise ValueError("Start with two aligned clips at the same resolution, frame rate and duration.")
    return sources


def _record(n,data,root):
    import numpy as np
    from PIL import Image
    (a,fps,audio),(b,_,aux)=_pair(data,root)
    count = len(a)
    take = number(data.get("stop_frame",count),2,count,integer=True)
    if n==344:
        if a.shape[2]>800:
            raise ValueError("The split-screen width must fit within 1600 pixels.")
        output=_encode_frames(root,"program.mp4",(Image.fromarray(np.hstack([a[i],b[i]])) for i in range(take)),fps,audio)
        files=[output]
    else:
        files=[]
        for i,(clip,track) in enumerate(((a,audio),(b,aux)),1):
            files.append(_encode_frames(root,f"angle-{i}.mp4",map(Image.fromarray,clip[:take]),fps,track))
    plan={"sources":data["sources"],"source_sha256":[digest(confined(root,name)) for name in data["sources"]],
          "fps":fps,"frames":take,"time_origin":0.,"mode":"recorded inputs"}
    return {"files":[*files,_put(root,"sources.json",plan)]}


def _window(data,root):
    from PIL import Image
    consent(data)
    if data.get("preview") is not True:
        raise Blocked("An active meeting and a user-selected window grant are required to transmit a window.")
    video,fps,_=frames(root,data.get("video"))
    count,h,w,_=video.shape
    a,b,x,y = [number(v,0,limit,integer=True) for v,limit in zip(items(data.get("window"),4,4),(w,h,w,h))]
    if min(x-a,y-b)<16 or (x-a)%2 or (y-b)%2:
        raise ValueError("Select a window with positive, even dimensions.")
    stop=number(data.get("stop_frame"),1,count,integer=True)
    clip=_encode_frames(root,"window-preview.mp4",(Image.fromarray(f[b:y,a:x]) for f in video[:stop]),fps)
    return {"files":[clip],"window":data["window"],"stop_frame":stop,"shared":False,"audio":False}


def _bridge(data,root):
    consent(data)
    if data.get("preview") is not True:
        raise Blocked("A registered virtual camera driver and device permission are required.")
    path,meta = _clip(root,data.get("video"),max_seconds=6)
    w,h = size(data.get("size",[320,180]))
    fps = number(data.get("fps"),3,30,integer=True)
    if w%2 or h%2 or w*h*fps*meta["seconds"]>24_000_000:
        raise ValueError("The virtual camera preview exceeds its frame budget.")
    out = target(root,"camera.y4m")
    ffmpeg(*local_input(path),"-an","-vf",f"fps={fps},scale={w}:{h},format=yuv420p","-f","yuv4mpegpipe",out)
    return {"files":[out.name],"registered":False,"size":[w,h],"fps":fps}


def _uhd(data,root):
    path,info = _clip(root,data.get("video"),max_seconds=3)
    if (info["width"],info["height"])!=(3840,2160) or info["fps"]>30:
        raise ValueError("Supply a native UHD test clip of up to three seconds and 30 fps.")
    bandwidth = number(data.get("uplink_mbps"),.1,10000)
    output = target(root,"uplink-sample.mp4")
    start=time.perf_counter()
    ffmpeg(*local_input(path),"-map","0:v:0","-map","0:a:0?",*_encode(output))
    elapsed=time.perf_counter()-start
    secs,v,a = probe_file(output,count=True)
    kbps = 8*output.stat().st_size/(1000*secs)
    report={"frames":int(v["nb_read_frames"]),"kbps":kbps,"measured_encode_seconds":elapsed,
            "fps_processed":int(v["nb_read_frames"])/elapsed,"realtime":elapsed<=secs,
            "within_declared_bandwidth":kbps*1.25<=1000*bandwidth,"network_tested":False}
    return {"files":[output.name,_put(root,"encoder.json",report)]}


def _mixer(data,root):
    import numpy as np
    from graphlib import TopologicalSorter,CycleError
    inputs = data.get("inputs")
    if not isinstance(inputs,dict) or not 1<=len(inputs)<=8:
        raise ValueError("Choose one to eight recorded sources.")
    signals,parents={},{}
    for name,file in inputs.items():
        label=text(name,32)
        samples,sr=sound(root,file)
        if sr!=RATE or len(samples)>8*sr:
            raise ValueError("Use 16 kHz audio, up to eight seconds.")
        signals[label]=samples.mean(axis=1)
        parents[label]=[]
    routes=items(data.get("routes"),1,20)
    for row in routes:
        src,dst=[text(row.get(key),32) for key in ("source","bus")]
        if dst in signals:
            raise ValueError("A source cannot be used as a destination.")
        parents.setdefault(dst,[]).append((src,number(row.get("gain_db",0),-50,12)))
    if "master" not in parents or "master" in signals or any(src not in parents for rows in parents.values() for src,_ in rows):
        raise ValueError("Every route must use a named source and feed a master bus.")
    try:
        order=list(TopologicalSorter({name:[s for s,_ in rows] for name,rows in parents.items()}).static_order())
    except CycleError as exc:
        raise ValueError("The requested routes form an audio feedback loop.") from exc
    length=max(map(len,signals.values()))
    for name in order:
        if name not in signals:
            bus=np.zeros(length)
            for src,db in parents[name]:
                bus[:len(signals[src])]+=signals[src]*10**(db/20)
            if np.abs(bus).max()>1:
                raise ValueError("Reduce gains to prevent clipping.")
            signals[name]=bus
    report={"routes":routes,"order":order,"driver_changes":False,"peak":float(abs(signals["master"]).max())}
    return {"files":[write_sound(root,"mix.wav",signals["master"],RATE),_put(root,"routing.json",report)]}


def _matte(data,root):
    from PIL import Image,ImageColor
    import numpy as np
    consent(data)
    video,fps,audio=frames(root,data.get("video"))
    bg=np.asarray(ImageColor.getrgb(color(data.get("source_color"))))
    replaced=np.asarray(ImageColor.getrgb(color(data.get("replace_color"))))
    threshold=number(data.get("threshold",42),5,180)
    timings=[]
    def images():
        for i,pixels in enumerate(video):
            start=time.perf_counter()
            d=np.linalg.norm(pixels-bg,axis=2)
            mask=np.clip((d-threshold)/24,0,1)
            result=pixels*mask[:,:,None]+replaced*(1-mask[:,:,None])
            if not i:
                save(root,"mask.png",Image.fromarray(np.rint(mask*255).astype("uint8")))
            timings.append(1000*(time.perf_counter()-start))
            yield Image.fromarray(np.rint(result).astype("uint8"))
    clip=_encode_frames(root,"keyed.mp4",images(),fps,audio)
    return {"files":[clip,"mask.png"],"p95_ms":float(np.percentile(timings,95)),"frames":len(timings)}


def _switch(n,data,root):
    from PIL import Image
    import numpy as np
    start=time.perf_counter()
    (a,fps,audio),(b,_,_)=_pair(data,root)
    events=items(data.get("events"),0,128)
    planned={}
    for item in events:
        frame=number(item.get("frame"),0,len(a)-1,integer=True)
        action=item.get("action")
        if action not in ("auto","manual","release"):
            raise ValueError("Use an auto cue, manual override or release.")
        camera=number(item.get("camera",0),0,1,integer=True)
        planned.setdefault(frame,[]).append((action,camera))
    shot=0
    manual=False
    rows=[]
    for i in range(len(a)):
        reason="hold"
        if n==359 and i and not manual:
            strengths=[float(abs(c[i].astype("float32")-c[i-1]).mean()) for c in (a,b)]
            if max(strengths)>1.25 and abs(strengths[0]-strengths[1])>.4:
                shot=int(np.argmax(strengths))
                reason="motion"
        for action,camera in planned.get(i,[]):
            if action=="release":
                manual=False
                reason=action
            elif action=="manual" or not manual:
                shot=camera
                manual=action=="manual"
                reason=action
        rows.append({"frame":i,"camera":shot,"manual":manual,"reason":reason})
    elapsed=time.perf_counter()-start
    clip=_encode_frames(root,"switch.mp4",(Image.fromarray((a,b)[r["camera"]][r["frame"]]) for r in rows),fps,audio)
    return {"files":[clip,_put(root,"switch.json",rows)],"analysis_ms":elapsed*1000,"obs_controlled":False}



def _overlay(data,root):
    from PIL import Image,ImageDraw,ImageFont
    video,fps,audio=frames(root,data.get("video"))
    count,h,w,_=video.shape
    if w<128 or h<72:
        raise ValueError("Select a larger program frame.")
    cues=[]
    point=max(9,min(22,h//9))
    font=ImageFont.load_default(size=point)
    for row in items(data.get("alerts"),hi=12):
        start=number(row.get("frame"),0,count-3,integer=True)
        end=number(row.get("until"),start+3,count,integer=True)
        label=text(row.get("text"),48)
        width=math.ceil(font.getlength(label))+24
        if width>w-12 or cues and start<cues[-1]["until"]:
            raise ValueError("Shorten or separate the alert messages.")
        cues.append({"frame":start,"until":end,"width":width,"text":label})
    def rendered():
        for i,pixels in enumerate(video):
            frame=Image.fromarray(pixels)
            for cue in cues:
                a,b=cue["frame"],cue["until"]
                if a<=i<b:
                    step=min(1.,(i-a+1)/3,(b-i)/3)
                    left=6+round((1-step)*8)
                    right=min(w-4,left+cue["width"])
                    draw=ImageDraw.Draw(frame)
                    top=h-3*point
                    draw.rounded_rectangle((left,top,right,h-4),radius=5,fill="#14364b")
                    draw.rectangle((left+3,top+4,left+6,h-8),fill="#f3ba42")
                    draw.text((left+12,top+point//2),cue["text"],font=font,fill="white")
            yield frame
    name=_encode_frames(root,"alerts.mp4",rendered(),fps,audio)
    return {"files":[name,_put(root,"alerts.json",cues)]}


def _schedule(n,data,root):
    if data.get("draft_only") is not True:
        raise Blocked("Delivery requires an authorized posting connector and a fresh publication grant.")
    rights(data)
    requests = [data] if n==352 else items(data.get("posts"),2,50)
    rows={}
    for item in requests:
        alias=text(item.get("account_alias"),48)
        if not re.fullmatch(r"[a-zA-Z0-9][\w.-]{0,47}",alias):
            raise ValueError("Use a local account alias without tokens or contact details.")
        post=text(item.get("text"),1000)
        moment=datetime.fromisoformat(text(item.get("at"),48))
        if moment.tzinfo is None:
            raise ValueError("Each schedule item requires an explicit UTC offset.")
        when=moment.astimezone(timezone.utc).isoformat()
        payload={"account_alias":alias,"text":post,"utc":when,"asset":item.get("asset")}
        if payload["asset"]:
            payload["asset_sha256"]=digest(source(root,payload["asset"],(".mp4",".png",".jpg",".webp",".wav")))
        key=hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        rows[key]={"id":key,"state":"draft",**payload}
    result={"delivery":"disabled","rights":data["rights"],"posts":sorted(rows.values(),key=lambda row:row["utc"]),
            "duplicates_removed":len(requests)-len(rows)}
    return {"files":[_put(root,"schedule.json",result)],"delivered":False}


def _chat(n,data,root):
    if n==353:
        rules=[]
        for row in items(data.get("rules"),hi=32):
            phrase=text(row.get("phrase"),64).casefold()
            rules.append((text(row.get("name"),32),re.compile(r"(?<!\w)"+re.escape(phrase)+r"(?!\w)")))
        flags=[]
        for i,message in enumerate(items(data.get("messages"),hi=200)):
            message=text(message,500).casefold()
            matches=[name for name,pattern in rules if pattern.search(message)]
            if matches:
                flags.append({"index":i,"rules":matches,"action":"review"})
        return {"files":[_put(root,"flags.json",flags)],"removed":0}
    if n==355:
        started=time.perf_counter()
        table={}
        for pair in items(data.get("translations"),hi=120):
            original,translated=items(pair,2,2)
            source_text=text(original,300).casefold()
            if source_text in table:
                raise ValueError("Resolve duplicate phrasebook entries.")
            table[source_text]=text(translated,300)
        messages=[text(s,300) for s in items(data.get("messages"),hi=120)]
        output=[]
        for message in messages:
            candidate=table.get(message.casefold())
            output.append({"source":message,"translation":candidate,"review":candidate is None})
        translation={"language":text(data.get("language"),32),"messages":output}
        return {"files":[_put(root,"translations.json",translation)],"elapsed_ms":(time.perf_counter()-started)*1000}
    query=set(re.findall(r"\w+",text(data.get("question"),400).casefold()))
    choices=[]
    for i,item in enumerate(items(data.get("context"),hi=24)):
        line = text(item.get("answer"),300)
        tags = {text(tag,32).casefold() for tag in items(item.get("tags"),hi=16)}
        choices.append((len(tags & query),-i,line))
    score,neg_i,draft=max(choices)
    if score==0:
        raise ValueError("No approved context matched this question.")
    row={"context_index":-neg_i,"draft":draft,"state":"awaiting review","sent":False}
    return {"files":[_put(root,"reply.json",row)]}


def _local_words(root,name,*,desktop_commands=False):
    from scaffold.voice.local_speech import SpeechUnavailable, transcribe_bytes
    wav=source(root,name,(".wav",),3<<20)
    audio=wav.read_bytes()
    checkpoint()
    try:
        report=transcribe_bytes(audio,cancelled=cancelled,desktop_commands=desktop_commands)
    except SpeechUnavailable as exc:
        checkpoint()
        raise Blocked(str(exc)) from exc
    checkpoint()
    if not report["offline"] or not report["text"].strip():
        raise Blocked("No usable local speech transcript.")
    return report


def _live_caption(data,root):
    consent(data)
    cues=[]
    start=time.perf_counter()
    offset=0.
    for name in items(data.get("chunks"),hi=8):
        checkpoint()
        transcript=_local_words(root,name,desktop_commands=data.get("desktop_commands"))
        end=offset+float(transcript["duration_s"])
        cues.append({"start":offset,"end":end,"text":transcript["text"]})
        offset=end
    elapsed=time.perf_counter()-start
    return {"files":_captions(root,cues,"local"),"segments":cues,"elapsed_ms":1000*elapsed,
            "realtime_factor":elapsed/offset,"live":False}


def _clips(data,root):
    from .media_video import _banner
    rights(data)
    path,info=_clip(root,data.get("video"))
    canvas=size(data.get("size",[360,640]))
    if canvas[0]*16!=canvas[1]*9:
        raise ValueError("Choose a 9:16 crop.")
    rows=[]
    for i,row in enumerate(items(data.get("moments"),1,6),1):
        start=number(row.get("start"),0,info["seconds"])
        end=number(row.get("end"),start+.5,min(info["seconds"],start+30))
        title=text(row.get("caption"),60)
        rows.append({"start":start,"end":end,"caption":title,"file":f"clip-{i}.mp4"})
    files=[]
    for i,row in enumerate(rows,1):
        seconds=row["end"]-row["start"]
        _banner(root,path,target(root,row["file"]),row["caption"],"gold",canvas=canvas,start=row["start"],duration=seconds)
        cue=[{"start":0,"end":seconds,"text":row["caption"]}]
        files.extend([row["file"],*_captions(root,cue,f"clip-{i}")])
    return {"files":[*files,_put(root,"moments.json",rows)]}


def _dialogue(data,root):
    from .geometry_motion import face
    from PIL import Image
    import numpy as np
    consent(data)
    if data.get("stop") is not False:
        raise Blocked("This avatar needs an explicit active turn and a clear stop state.")
    start=time.perf_counter()
    transcript=_local_words(root,data.get("speech"),desktop_commands=data.get("desktop_commands"))
    def normalize(v):
        return re.findall(r"\w+",text(v).casefold())
    rows=items(data.get("responses"),hi=16)
    matched=next((row for row in rows if normalize(row.get("when"))==normalize(transcript["text"])),None)
    if matched is None:
        raise ValueError("No approved local response matches the spoken command.")
    line=text(matched.get("say"),90)
    checkpoint()
    signal,engine=speak(line)
    checkpoint()
    if len(signal)>8*RATE:
        raise ValueError("Use a response up to eight seconds long.")
    wav=write_sound(root,"reply.wav",signal,RATE)
    # This file was rendered into the current job's output stage, never the user input tree.
    video=target(root,"avatar.mp4")
    wave=confined(video.parent,wav)
    latency=(time.perf_counter()-start)*1000
    def animate():
        for i in range(math.ceil(len(signal)*12/RATE)):
            checkpoint()
            segment=signal[round(i*RATE/12):round((i+1)*RATE/12)]
            mouth=min(1.,float(np.max(abs(segment),initial=0.))*2)
            portrait=face(data.get("color","blue"),0,.4,mouth)
            bg=Image.new("RGBA",(160,144),"#c6dfdf")
            bg.alpha_composite(portrait,(20,12))
            yield bg
    clip=_encode_frames(root,video.name,animate(),12,wave)
    report={"heard":transcript["text"],"reply":line,"offline":True,"voice":engine,
            "response_ms":latency,"turns":1,"state":"stopped","external_actions":0}
    return {"files":[clip,wav,_put(root,"turn.json",report)]}


def run(n,data,root):
    if any(key in data for key in ("token","access_token","stream_key","password","endpoint","url","api_key")):
        raise Blocked("This offline tool does not accept account credentials or network endpoints.")
    if n==341:
        raise Blocked("No admitted conference provider, interactive microphone grant or active meeting is available.")
    if n==342:
        return _window(data,root)
    if n==343:
        return _bridge(data,root)
    if n in (344,347):
        return _record(n,data,root)
    if n==345:
        from scaffold.adapters_factory.f15_video_nle import BroadcastBlockedError,refuse_broadcast
        try:
            refuse_broadcast()
        except BroadcastBlockedError as exc:
            raise Blocked("The live broadcast connector requires an explicit F15 grant. No stream was opened.") from exc
        raise Blocked("This offline adapter cannot open a live stream.")
    if n==346:
        return _uhd(data,root)
    if n==348:
        return _mixer(data,root)
    if n==349:
        return _matte(data,root)
    if n in (350,359):
        return _switch(n,data,root)
    if n==351:
        return _overlay(data,root)
    if n in (352,360):
        return _schedule(n,data,root)
    if n in (353,355,356):
        return _chat(n,data,root)
    if n==354:
        return _live_caption(data,root)
    if n==357:
        return _clips(data,root)
    if n==358:
        return _dialogue(data,root)
    raise ValueError("Unknown production operation.")



def verify(n,data,result,root):
    import numpy as np
    names=result["files"]
    first=confined(root,names[0])
    if n in (341,345):
        return False
    if n==343:
        w,h=data.get("size",[320,180])
        with first.open("rb") as stream:
            header=stream.readline().decode("ascii")
            if f"W{w} H{h} F{data['fps']}:1" not in header or "C420" not in header:
                return False
            total=0
            while marker:=stream.readline():
                if not marker.startswith(b"FRAME") or len(stream.read(w*h*3//2))!=w*h*3//2:
                    return False
                total+=1
        return not result["registered"] and total>0 and abs(total-_clip(root,data["video"])[1]["seconds"]*data["fps"])<1.1
    if n==348:
        output,sr=sound(root,names[0])
        meta=read_json(confined(root,names[1]))
        if sr!=RATE or meta["driver_changes"] or not .001<meta["peak"]<=1:
            return False
        # Propagate gain backwards from the master to each actual source.
        weights={"master":1.}
        for bus in reversed(meta["order"]):
            for route in data["routes"]:
                if route["bus"]==bus:
                    name=route["source"]
                    weights[name]=weights.get(name,0.)+weights.get(bus,0.)*10**(route.get("gain_db",0)/20)
        expected=np.zeros(len(output))
        for label,name in data["inputs"].items():
            signal,rate=sound(root,name)
            expected[:len(signal)] += signal.mean(axis=1)*weights.get(label,0.)
        return np.allclose(output[:,0],expected,atol=.0001)
    if n in (352,360):
        doc=read_json(first)
        requested=[data] if n==352 else data["posts"]
        rows=doc["posts"]
        if result["delivered"] or doc["delivery"]!="disabled" or len({p["id"] for p in rows})!=len(rows):
            return False
        expected={(p["account_alias"],p["text"],datetime.fromisoformat(p["at"]).astimezone(timezone.utc).isoformat(),p.get("asset")) for p in requested}
        rendered={(p["account_alias"],p["text"],p["utc"],p.get("asset")) for p in rows}
        return expected==rendered and all(p["state"]=="draft" for p in rows) and len(rows)+doc["duplicates_removed"]==len(requested)
    if n==353:
        flags=read_json(first)
        indices=[row["index"] for row in flags]
        return result["removed"]==0 and all(row["action"]=="review" for row in flags) and indices==data.get("reference_flags",indices)
    if n==354:
        cues=result["segments"]
        actual=" ".join(re.findall("[a-z0-9]+"," ".join(c["text"] for c in cues).lower()))
        return (not result["live"] and result["elapsed_ms"]>0 and _caption_check(root,names,cues)
                and actual==data.get("reference_words",actual) and len(cues)==len(data["chunks"]))
    if n==355:
        rows=read_json(first)["messages"]
        table={a.casefold():b for a,b in data["translations"]}
        return len(rows)==len(data["messages"]) and all(row["source"]==line and row["translation"]==table.get(line.casefold())
                and row["review"]==(line.casefold() not in table) for row,line in zip(rows,data["messages"]))
    if n==356:
        row=read_json(first)
        return (not row["sent"] and row["state"]=="awaiting review" and row["draft"]==data["context"][row["context_index"]]["answer"]
                and row["context_index"]==data.get("reference_index",row["context_index"]))
    if n==357:
        moments=read_json(confined(root,names[-1]))
        if len(moments)!=len(data["moments"]) or len(names)!=1+3*len(moments):
            return False
        for i,(expected,row) in enumerate(zip(data["moments"],moments)):
            duration,v,_=probe_file(confined(root,row["file"]),count=True)
            span=expected["end"]-expected["start"]
            cue=[{"start":0,"end":span,"text":expected["caption"]}]
            if (abs(duration-span)>.12 or int(v["nb_read_frames"])<1 or v["width"]*16!=v["height"]*9 or
                    not _caption_check(root,names[3*i+1:3*i+3],cue)):
                return False
        return True
    if n==358:
        report=read_json(confined(root,names[-1]))
        duration,v,a=probe_file(first,count=True)
        samples,sr=sound(root,names[1])
        return (a and abs(duration-len(samples)/sr)<.11 and report["state"]=="stopped" and report["response_ms"]>0 and
                report["external_actions"]==0 and report["reply"] in [r["say"] for r in data["responses"]] and
                len(_raw(first,rate=12))==int(v["nb_read_frames"]))
    if n==346:
        meta=read_json(confined(root,names[1]))
        duration,v,_=probe_file(first,count=True)
        return (not meta["network_tested"] and v["codec_name"]=="h264" and (v["width"],v["height"])==(3840,2160)
                and int(v["nb_read_frames"])==meta["frames"] and math.isclose(meta["kbps"],first.stat().st_size*8/1000/duration))
    output,fps,audio=frames(root,names[0])
    if n in (344,347,350,359):
        (a,rate,_),(b,_,_)=_pair(data,root)
        if abs(rate-fps)>.01:
            return False
        if n in (344,347):
            count=data.get("stop_frame",len(a))
            if n==344:
                return len(output)==count and abs(output.astype(float)-np.concatenate([a[:count],b[:count]],axis=2)).mean()<10
            other,rate2,_=frames(root,names[1])
            return (len(output)==len(other)==count and abs(rate2-fps)<.01 and
                    max(abs(output.astype(float)-a[:count]).mean(),abs(other.astype(float)-b[:count]).mean())<10)
        trace=read_json(confined(root,names[1]))
        if (len(trace)!=len(output) or len(trace)!=len(a) or result["obs_controlled"] or
                "reference_cameras" in data and [r["camera"] for r in trace]!=data["reference_cameras"]):
            return False
        return all(r["frame"]==i and np.mean(abs(output[i].astype(float)-(a,b)[r["camera"]][i]))<10 for i,r in enumerate(trace))
    original,rate,_=frames(root,data["video"])
    if n==342:
        x,y,right,bottom=data["window"]
        return (not audio and not result["shared"] and len(output)==data["stop_frame"]
                and np.mean(abs(output.astype(float)-original[:len(output),y:bottom,x:right]))<10)
    if n==349:
        final=np.asarray(load(root,names[1]).convert("L"))>=128
        if "reference_mask" in data:
            expected=np.asarray(load(root,data["reference_mask"]).convert("L"))>=128
            if np.mean(final!=expected)>.02:
                return False
        return (len(output)==len(original) and result["p95_ms"]>0 and final.any() and (~final).any()
                and np.mean(abs(output[0].astype(float)-original[0])[final])<12)
    if n==351:
        alerts=read_json(confined(root,names[1]))
        if len(output)!=len(original) or len(alerts)!=len(data["alerts"]):
            return False
        delta=np.abs(output.astype(float)-original).mean(axis=(1,2,3))
        for i,mean in enumerate(delta):
            active=any(row["frame"]<=i<row["until"] for row in data["alerts"])
            if (active and mean<1.) or (not active and mean>4.):
                return False
        return True
    return False


def voice_sample(root):
    name="utterance.wav"
    target(root,name).write_bytes(stock_wav("Open the photo editor."))
    return name


def example(n,root):
    if n in (341,345):
        return {"mode":"offline-check"}
    if n in (352,360):
        row={"text":"The garden is open.","at":"2030-06-18T09:00:00-07:00","account_alias":"workshop"}
        defaults={"draft_only":True,"rights":"owned"}
        return ({**row,**defaults} if n==352 else {**defaults,"posts":[row,{**row,"account_alias":"garden"},row.copy()]})
    if n==353:
        return {"messages":["Tiny acorn","Bring SPAM here.","Spammer","Free coins today"],
                "rules":[{"name":"spam","phrase":"spam"},{"name":"promotion","phrase":"free coins"}],"reference_flags":[1,3]}
    if n==355:
        return {"messages":["Hello","Thank you","Unmatched"],"translations":[["Hello","Bonjour"],["Thank you","Merci"]],"language":"fr"}
    if n==356:
        return {"question":"Where is the gallery?","context":[{"tags":["colors"],"answer":"Use the color menu."},
                {"tags":["gallery"],"answer":"Open the gallery from the home screen."}],"reference_index":1}
    if n in (354,358):
        phrase=voice_sample(root)
        if n==354:
            return {"consent":True,"chunks":[phrase],"desktop_commands":True,"reference_words":"open the photo editor"}
        return {"speech":phrase,"consent":True,"stop":False,"desktop_commands":True,"responses":[{"when":"open the photo editor","say":"The editor is in your toolbox."}]}
    if n==348:
        from .media_audio import example as audio_example
        audio_example(327,root)
        return {"inputs":{"one":"first.wav","two":"second.wav"},"routes":[{"source":"one","bus":"monitor","gain_db":-3},
                {"source":"monitor","bus":"master","gain_db":-1},{"source":"two","bus":"master","gain_db":-2}]}
    if n==349:
        sample=effect_sample(292,root)
        return {"video":sample["video"],"consent":True,"source_color":"#00d000","replace_color":"blue","reference_mask":"truth.png"}
    if n==346:
        return {"video":_fixture(root,"native.mp4",large=True),"uplink_mbps":50}
    video=_fixture(root,"view.mp4")
    if n in (344,347,350,359):
        second=_fixture(root,"next.mp4",pattern="color=c=teal")
        row={"sources":[video,second],"consent":True}
        if n in (344,347):
            return {**row,"stop_frame":18}
        return {**row,"events":[{"frame":6,"action":"manual","camera":1},{"frame":8,"action":"auto","camera":0},
                {"frame":14,"action":"release"},{"frame":14,"action":"auto","camera":0}],"reference_cameras":[0]*6+[1]*8+[0]*10}
    return {"video":video,**{
        342:{"preview":True,"window":[12,12,172,94],"stop_frame":12,"consent":True},
        343:{"preview":True,"size":[160,90],"fps":12,"consent":True},
        351:{"alerts":[{"frame":4,"until":16,"text":"Garden open"}]},
        357:{"rights":"owned","size":[144,256],"moments":[{"start":.25,"end":1.,"caption":"Scene one"},{"start":1.,"end":1.75,"caption":"Scene two"}]},
    }[n]}


TOOLS=tools(SPECS,run,example,verify)
