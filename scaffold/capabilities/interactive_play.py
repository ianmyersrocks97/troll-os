"""Local game sessions, evidence analysis, declarative mods, route simulation and recorded gameplay."""
from __future__ import annotations

import copy
import itertools
import math
import statistics
import time
from graphlib import CycleError,TopologicalSorter

from . import interactive_chip8
from .core import Blocked, confined
from .interactive_games import (ACTIONS, export, fingerprint, inspect_export, load_game, local_room, moves,
                                play, project, put, read_settings, room_example, sample, store_text, validated)
from .media_audio import RATE, speak, stock_wav, write_sound
from .media_base import checkpoint, consent, digest, ffmpeg, items, local_input, number, probe_file, rights, source, target, text, tools
from .media_images import color, load, save
from .media_video import _clip, _encode, _fixture, _snapshot

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    361:(("play an offline game","start a casual game"),"Local Game Forge session with replayed controller events and a standalone game. Interactive launch is user initiated."),
    362:(("review 4k game performance","check a 4k game preset"),"Analyze supplied UHD gameplay telemetry. Does not launch a commercial title or measure hardware directly."),
    363:(("analyze high refresh gaming","review frame times"),"Measure frame-time distribution against the display refresh target from supplied recordings only."),
    364:(("play a vr game","launch headset gaming"),"Trollie needs an authorized headset, an installed VR game and a connected VR runtime. For a local frame timing example, say 'Demo of tool 363'."),
    365:(("play a local multiplayer game","make a two player game"),"Original local two-keyboard-control game for two players. No physical gamepad setup."),
    366:(("play online multiplayer","join an online game"),"Trollie cannot join without a connected game and authorized account. For a two-player game on one keyboard, say 'Demo of tool 365'."),
    367:(("play lumen relay","play a chip-8 game","emulate a legacy game"),interactive_chip8.LIMITS),
    368:(("start a private game room","run a private match"),"Local authoritative room with named seats and serialized event delivery. No network listener or remote authentication."),
    369:(("install a game mod","apply a game theme"),"Declarative palette changes to an owned local Game Forge project, with rollback."),
    370:(("compare gpu benchmarks","analyze game benchmarks"),"Analyze supplied GPU timing, temperature, memory and driver evidence. Never reports sample data as local hardware readings."),
    371:(("tune game graphics","recommend a graphics preset"),"Select a supplied graphics profile against measured frame-time, quality and resolution evidence. No system writes."),
    372:(("capture gameplay clips","take a screenshot from gameplay"),"Explicitly selected recording and time range only. No live screen access."),
    373:(("analyze a match replay","review a recorded match"),"Recorded directional events and scores from the local Game Forge format."),
    374:(("make a custom game map","edit a game level"),"Validated local Game Forge map editor. Exports an importable project with movement tests."),
    375:(("run a driving simulator","simulate a vehicle path"),"Fixed-step kinematic bicycle simulation and track plot. No driving instruction or physical controls."),
    376:(("analyze gameplay evidence","compare my route with the shortest path"),"Local Game Forge path efficiency, item collection and timestamped movement evidence."),
    377:(("recommend a game build","optimize a loadout"),"Exact enumeration under a budget using owner-supplied permitted stats."),
    378:(("ask my game companion","show games by voice"),"One offline spoken games query and read-only progress summary. No gameplay automation."),
    379:(("build a game mod pack","verify mod compatibility"),"Dependency-ordered, data-only palette packs for Game Forge projects. No executable mods."),
    380:(("make a driving scenario","create a reusable simulator"),"Reusable steering, braking and throttle timelines for the local bicycle model."),
}


def _performance(n,data,root):
    evidence=read_settings(root,data.get("recording"))
    if evidence.get("origin") not in ("user-recording","synthetic-fixture"):
        raise ValueError("Declare the origin of the timing data.")
    target_hz=number(data.get("target_hz",60),24,600)
    records=[]
    for row in items(evidence.get("runs"),2 if n in (370,371) else 1,24):
        title=text(row.get("title"),60)
        width,height=[number(d,320,8192,integer=True) for d in items(row.get("resolution"),2,2)]
        if n==362 and [width,height]!=[3840,2160]:
            raise ValueError("Choose a 3840 by 2160 gameplay recording.")
        dt=[number(v,.1,5000) for v in items(row.get("frame_ms"),100,12000)]
        refresh=number(row.get("hz"),24,600)
        slowest=sorted(dt,reverse=True)[:math.ceil(len(dt)/100)]
        average=1000/statistics.fmean(dt)
        low=1000/statistics.fmean(slowest)
        records.append({"title":title,"preset":text(row.get("preset"),36),"resolution":[width,height],"hz":refresh,
                        "average_fps":average,"one_percent_low":low,"peak_vram_mb":number(row.get("vram_mb"),1,200000),
                        "peak_temperature_c":number(row.get("temp_c"),-20,150),"driver":text(row.get("driver"),30),
                        "quality":number(row.get("quality"),0,100),"meets_target":low>=target_hz and refresh>=target_hz})
    if len({r["title"] for r in records})!=1:
        raise ValueError("Compare settings within one title.")
    output={"origin":evidence["origin"],"hardware_polled":False,"runs":records,
            "source":digest(confined(root,data["recording"]))}
    if n==370:
        if len({(r["preset"],tuple(r["resolution"]),r["driver"]) for r in records})!=1:
            raise ValueError("Repeat the same settings and driver to measure variability.")
        rates=[r["average_fps"] for r in records]
        output["coefficient_of_variation"]=statistics.pstdev(rates)/statistics.fmean(rates)
    if n==371:
        eligible=[r for r in records if r["meets_target"]]
        output["choice"]=max(eligible,key=lambda r:(r["quality"],r["one_percent_low"]))["preset"] if eligible else None
    return {"files":[put(root,"timings.json",output)]}


def _local_game(data,root):
    game=load_game(root,data.get("project"))
    commands=data.get("actions")
    trace=play(game,commands)
    if trace[-1]["status"]!="closed":
        raise ValueError("End a bounded play session with quit.")
    return {"files":[*export(root,game,"session"),put(root,"events.json",trace)]}


def _two_player(data,root):
    goal=number(data.get("target"),3,35,integer=True)
    keys=["a","l"]
    progress=[0,0]
    winner=None
    for key in items(data.get("inputs"),hi=150):
        if key not in keys:
            raise ValueError("Use A and L as the two player inputs.")
        i=keys.index(key)
        if winner is None:
            progress[i]+=1
            if progress[i]==goal:
                winner=i
    # Only an integer target is substituted. No supplied code, assets or remote data.
    page="""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<title>Two seeds</title><style>
body{margin:auto;padding:6vw;max-width:800px;font:18px system-ui;background:#102336;color:#eff9de}
main{display:grid;grid-template-columns:1fr 1fr;gap:1rem}button{border:none;border-radius:1rem;padding:1rem;font:inherit;background:#91e3ad;color:#102336;touch-action:manipulation}
main button{min-height:220px;font-size:2rem}#p1{background:#ffcb73}output{display:block;font-size:3rem}
progress{width:90%;accent-color:#245840}button:focus-visible{outline:4px solid white}</style>
<h1>Two seeds</h1><p>Tap your garden or use A and L. The first seed to bloom wins.</p>
<main><button id="p0">Mint · A<output>0</output><progress value="0"></progress></button>
<button id="p1">Amber · L<output>0</output><progress value="0"></progress></button></main>
<p role="status" id="message">Both gardens ready.</p><button id="reset">Restart</button>
<script>
const goal=__GOAL__, players=[document.querySelector('#p0'),document.querySelector('#p1')], message=document.querySelector('#message');
let score=[0,0], winner=-1;
function show(){players.forEach((button,i)=>{button.querySelector('output').textContent=String(score[i]);const bar=button.querySelector('progress');bar.max=goal;bar.value=score[i]});
message.textContent=winner<0?'Both gardens ready.':(winner?'Amber':'Mint')+' blooms first!'}
function step(i){if(winner<0 && ++score[i]>=goal)winner=i;show()}
players.forEach((button,i)=>button.addEventListener('click',()=>step(i)));
document.addEventListener('keydown',event=>{const i=['a','l'].indexOf(event.key.toLowerCase());if(i>=0&&!event.repeat)step(i)});
document.querySelector('#reset').addEventListener('click',()=>{score=[0,0];winner=-1;show()});show();
</script></html>""".replace("__GOAL__",str(goal))
    return {"files":[store_text(root,"two-seeds.html",page),put(root,"round.json",{"goal":goal,"keys":keys,"score":progress,"winner":winner})]}


def _mods(n,data,root):
    rights(data)
    game=load_game(root,data.get("project"))
    original=copy.deepcopy(game)
    options=items(data.get("mods"),2 if n==379 else 1,16)
    mods={}
    for raw in options:
        if not isinstance(raw,dict) or set(raw)-{"name","version","requires","palette"}:
            raise ValueError("Use only declarative palette mods.")
        key=text(raw.get("name"),36)
        if key in mods or raw.get("version")!=1:
            raise ValueError("Choose a unique mod name and supported schema version.")
        needs=[text(v,36) for v in items(raw.get("requires",[]),0,10)]
        palette=raw.get("palette")
        if not isinstance(palette,dict) or not palette or set(palette)-set(game["palette"]):
            raise ValueError("Use registered palette slots.")
        mods[key]={"requires":needs,"palette":{k:color(v) for k,v in palette.items()}}
    try:
        order=list(TopologicalSorter({name:mod["requires"] for name,mod in mods.items()}).static_order())
    except CycleError as exc:
        raise ValueError("Circular mod dependencies.") from exc
    if set(order)!=set(mods):
        raise ValueError("A required mod is missing.")
    touched=set()
    for key in order:
        palette=mods[key]["palette"]
        if touched.intersection(palette):
            raise ValueError("Two mods change the same palette slot.")
        touched.update(palette)
        game["palette"].update(palette)
    plan={"base":fingerprint(original),"result":fingerprint(game),"order":order,"mods":mods}
    return {"files":[*export(root,game,"modded"),put(root,"rollback.json",original),put(root,"mods.json",plan)]}


def _capture(data,root):
    consent(data)
    video,info=_clip(root,data.get("recording"))
    start=number(data.get("start"),0,info["seconds"])
    end=number(data.get("end"),start+.25,min(info["seconds"],start+30))
    at=number(data.get("at"),start,end-1/info["fps"])
    frame=round(at*info["fps"])
    shot=_snapshot(video,frame,target(root,"moment.png"))
    name=target(root,"moment.mp4")
    ffmpeg(*local_input(video),"-ss",start,"-t",end-start,"-map","0:v:0","-map","0:a:0?",*_encode(name))
    return {"files":[name.name,shot],"frame":frame,"screen_opened":False}


def _replay(n,data,root):
    game=load_game(root,data.get("project"))
    recorded=read_settings(root,data.get("replay"))
    index=number(recorded.get("level"),0,len(game["levels"])-1,integer=True)
    events=items(recorded.get("events"),1,1800)
    rows=play(game,[event.get("input") for event in events],index=index)
    if len(rows)!=len(events):
        raise ValueError("Replay contains inputs after quit.")
    times=-1
    for row,entry in zip(rows,events):
        times=number(entry.get("ms"),times+1,24*3600*1000,integer=True)
        row["ms"]=times
        if "score" in entry and row["score"]!=entry["score"]:
            raise ValueError("A recorded score disagrees with the replayed game.")
    doc={"level":index,"events":rows,"source":digest(confined(root,data["replay"]))}
    if n==376:
        shortest=moves(game,index)
        won=next((event for event in rows if event["status"]=="won"),None)
        doc.update(minimum_moves=len(shortest),completion_ms=won["ms"] if won else None,
                   excess_actions=won["tick"]+1-len(shortest) if won else None,
                   stalls_ms=[v["ms"] for u,v in zip(rows,rows[1:]) if v["xy"]==u["xy"] and u["status"]=="playing"])
    return {"files":[put(root,"analysis.json",doc)]}


def _drive(data,root):
    from PIL import Image,ImageDraw
    version=number(data.get("version",1),1,1,integer=True)
    wheelbase=number(data.get("wheelbase"),.5,5)
    dt=1/60
    x=y=angle=speed=0.
    rows=[]
    start=time.perf_counter()
    controls=items(data.get("controls"),hi=32)
    for action in controls:
        throttle=number(action.get("throttle",0),0,1)
        brake=number(action.get("brake",0),0,1)
        steer=number(action.get("steer",0),-1,1)*.55
        limit=number(action.get("ticks"),1,360,integer=True)
        if len(rows)+limit>1800:
            raise ValueError("Choose a scenario up to 30 seconds long.")
        for _ in range(limit):
            speed=max(0.,speed+(4*throttle-7*brake-.04*speed**2)*dt)
            angle+=speed/wheelbase*math.tan(steer)*dt
            x+=speed*math.cos(angle)*dt
            y+=speed*math.sin(angle)*dt
            rows.append([x,y,angle,speed])
    elapsed=time.perf_counter()-start
    if len(rows)<2 or max(r[3] for r in rows)<.01:
        raise ValueError("Supply a movement timeline.")
    canvas=Image.new("RGB",(420,320),"#e2ebe4")
    draw=ImageDraw.Draw(canvas)
    xs,ys=zip(*[r[:2] for r in rows])
    span=max(.001,(max(xs)-min(xs))/380,(max(ys)-min(ys))/280)
    track=[(20+(x-min(xs))/span,300-(y-min(ys))/span) for x,y in zip(xs,ys)]
    draw.line(track,fill="#155361",width=4)
    for (x,y),fill in ((track[0],"#f2bd41"),(track[-1],"#ab5141")):
        draw.ellipse((x-6,y-6,x+6,y+6),fill=fill)
    scenario={"version":version,"wheelbase":wheelbase,"controls":controls}
    replay={"scenario_sha256":fingerprint(scenario),"step_seconds":dt,"states":rows}
    return {"files":[put(root,"scenario.json",scenario),put(root,"trajectory.json",replay),save(root,"track.png",canvas)],
            "mean_update_ms":1000*elapsed/len(rows)}


def _build(data,root):
    if data.get("permitted") is not True:
        raise Blocked("Confirm the supplied game statistics are permitted to use.")
    version=text(data.get("version"),40)
    budget=number(data.get("budget"),1,100000,integer=True)
    slots=items(data.get("slots"),2,6)
    choices=[]
    for slot in slots:
        candidates=[]
        for item in items(slot,1,6):
            candidates.append({"name":text(item.get("name"),40),"cost":number(item.get("cost"),0,100000,integer=True),
                               "score":number(item.get("score"),0,100000)})
        choices.append(candidates)
    best=None
    for build in itertools.product(*choices):
        cost=sum(item["cost"] for item in build)
        score=sum(item["score"] for item in build)
        if cost<=budget and (best is None or (score,-cost)>(best["score"],-best["cost"])):
            best={"version":version,"items":list(build),"score":score,"cost":cost}
    if not best:
        raise ValueError("No valid build fits the supplied budget.")
    return {"files":[put(root,"loadout.json",best)]}


def _companion(data,root):
    from .interactive_stream import _local_words
    consent(data)
    if data.get("read_only") is not True:
        raise Blocked("The game companion is read-only.")
    game=load_game(root,data.get("project"))
    index=number(data.get("level"),0,len(game["levels"])-1,integer=True)
    start=time.perf_counter()
    words=_local_words(root,data.get("speech"),desktop_commands=True)["text"].casefold().strip(" .!")
    if words not in ("show games","show the games","show my games","show game"):
        raise ValueError("The offline status command is 'show games'.")
    level=game["levels"][index]
    summary=f"Level {index+1} of {len(game['levels'])}. There are {len(level['collectibles'])} items."
    checkpoint()
    sound,engine=speak(summary)
    checkpoint()
    record={"heard":words,"answer":summary,"response_ms":1000*(time.perf_counter()-start),"engine":engine,
            "read_only":True,"actions":[]}
    return {"files":[write_sound(root,"status.wav",sound,RATE),put(root,"status.json",record)]}


def run(n,data,root):
    if n==361:
        return _local_game(data,root)
    if n in (362,363,370,371):
        return _performance(n,data,root)
    if n in (364,366):
        raise Blocked(SPECS[n][1])
    if n==365:
        return _two_player(data,root)
    if n==367:
        return interactive_chip8.run(data,root)
    if n==368:
        return {"files":[put(root,"room.json",local_room(data))],"network_opened":False}
    if n in (369,379):
        return _mods(n,data,root)
    if n==372:
        return _capture(data,root)
    if n in (373,376):
        return _replay(n,data,root)
    if n==374:
        game=load_game(root,data.get("project"))
        game["levels"]=[data.get("map")]
        return {"files":export(root,validated(game),"map")}
    if n in (375,380):
        return _drive(data,root)
    if n==377:
        return _build(data,root)
    if n==378:
        return _companion(data,root)
    raise ValueError("Unknown play operation.")



def verify(n,data,result,root):
    if n==367:
        return interactive_chip8.verify(data,result,root)
    from PIL import Image
    from .media_audio import sound
    import numpy as np
    names=result["files"]
    if n in (361,369,374,379):
        if not inspect_export(root,names):
            return False
        base=load_game(root,data["project"])
        actual=read_settings(root,names[1])
        if n==361:
            timeline=read_settings(root,names[3])
            return actual==base and timeline[-1]["status"]=="closed" and timeline==play(base,data["actions"])
        if n==374:
            return actual["levels"]==[data["map"]]
        plan=read_settings(root,names[-1])
        rollback=read_settings(root,names[-2])
        if fingerprint(actual)!=plan["result"] or rollback!=base or fingerprint(rollback)!=plan["base"]:
            return False
        for mod in data["mods"]:
            if not all(actual["palette"][slot]==color(shade) for slot,shade in mod["palette"].items()):
                return False
            if any(plan["order"].index(dep)>=plan["order"].index(mod["name"]) for dep in mod.get("requires",[])):
                return False
        return rollback["levels"]==actual["levels"]
    if n in (362,363,370,371):
        doc=read_settings(root,names[0])
        recording=read_settings(root,data["recording"])
        if doc["origin"]!=recording["origin"] or doc["hardware_polled"] or len(doc["runs"])!=len(recording["runs"]):
            return False
        for measured,report in zip(recording["runs"],doc["runs"]):
            times=sorted(measured["frame_ms"])
            slow=times[-math.ceil(len(times)*.01):]
            if (not math.isclose(1000*len(slow)/sum(slow),report["one_percent_low"]) or
                    not math.isclose(1000*len(times)/sum(times),report["average_fps"]) or report["driver"]!=measured["driver"]):
                return False
        if n==370:
            return math.isclose(doc["coefficient_of_variation"],np.std([r["average_fps"] for r in doc["runs"]])/np.mean([r["average_fps"] for r in doc["runs"]]))
        if n==371:
            return doc["choice"]==data.get("reference_preset",doc["choice"])
        return True
    if n==365:
        row=read_settings(root,names[1])
        page=confined(root,names[0]).read_text(encoding="utf-8")
        counts=[0,0]
        for key in data["inputs"]:
            counts[row["keys"].index(key)]+=1
            if max(counts)==data["target"]:
                break
        winner=counts.index(max(counts)) if max(counts)==data["target"] else None
        return row["score"]==counts and row["winner"]==winner and f"const goal={data['target']}" in page and "keydown" in page and "reset" in page
    if n==368:
        log=read_settings(root,names[0])
        return (not result["network_opened"] and log[-1]["state"]=="closed" and not log[-1]["online"] and
                all(row["sequence"]==i and row["peers_agree"] and len(set(row["positions"].values()))==len(data["players"])
                    for i,row in enumerate(log)))
    if n==372:
        seconds,v,_=probe_file(confined(root,names[0]),count=True)
        path,info=_clip(root,data["recording"])
        with Image.open(confined(root,names[1])) as photo:
            return (not result["screen_opened"] and abs(seconds-(data["end"]-data["start"]))<.12 and
                    _snapshot(path,round(data["at"]*info["fps"]))==photo.convert("RGB").tobytes() and int(v["nb_read_frames"])>0)
    if n in (373,376):
        doc=read_settings(root,names[0])
        recording=read_settings(root,data["replay"])
        level=load_game(root,data["project"])["levels"][recording["level"]]
        for original,out in zip(recording["events"],doc["events"]):
            if (original["ms"]!=out["ms"] or original.get("score",out["score"])!=out["score"] or
                    out["xy"] in level["walls"] or out["action"]!=original["input"]):
                return False
        if n==376 and "reference_extra" in data:
            return doc["excess_actions"]==data["reference_extra"] and doc["completion_ms"]==recording["events"][-1]["ms"]
        return len(recording["events"])==len(doc["events"]) and digest(confined(root,data["replay"]))==doc["source"]
    if n in (375,380):
        spec=read_settings(root,names[0])
        trace=read_settings(root,names[1])
        movement=np.asarray(trace["states"])
        return (spec["controls"]==data["controls"] and trace["scenario_sha256"]==fingerprint(spec)
                and len(movement)==sum(row["ticks"] for row in data["controls"]) and np.isfinite(movement).all()
                and np.allclose(np.linalg.norm(np.diff(movement[:,:2],axis=0),axis=1),movement[1:,3]/60)
                and result["mean_update_ms"]>0 and load(root,names[2]).size==(420,320))
    if n==377:
        chosen=read_settings(root,names[0])
        return (chosen["version"]==data["version"] and len(chosen["items"])==len(data["slots"]) and
                all(item in slot for item,slot in zip(chosen["items"],data["slots"])) and chosen["cost"]<=data["budget"]
                and chosen["score"]==sum(x["score"] for x in chosen["items"])==data.get("reference_score",chosen["score"]))
    if n==378:
        report=read_settings(root,names[1])
        samples,sr=sound(root,names[0])
        return (not report["actions"] and report["read_only"] and report["response_ms"]>0 and sr==RATE and
                np.max(abs(samples))>.01 and f"Level {data['level']+1}" in report["answer"])
    return False


def example(n,root):
    if n in (362,363,370,371):
        row={"title":"Local fixture","driver":"sample-1","preset":"balanced","vram_mb":5100,"temp_c":59,
             "frame_ms":[7.8]*118+[9.,9.2],"quality":76,"hz":144,"resolution":[3840,2160]}
        runs=[row]
        if n==370:
            runs.append({**row,"frame_ms":[8.1]*120})
        elif n==371:
            runs.append({**row,"frame_ms":[17.5]*120,"preset":"fine","quality":92})
        name=put(root,"frames.json",{"origin":"synthetic-fixture","runs":runs})
        return {"recording":name,"target_hz":90,"reference_preset":"balanced"}
    if n in (364,366):
        return {"mode":"offline-check"}
    if n==365:
        return {"target":4,"inputs":["a","l","l","a","l","l","a"]}
    if n==367:
        return {**interactive_chip8.CONFIG, "keys":interactive_chip8.WIN}
    if n==368:
        return room_example()
    if n in (369,379):
        mods=[{"name":"night","version":1,"palette":{"bg":"#172434"}}]
        if n==379:
            mods.append({"name":"stars","version":1,"palette":{"player":"gold"},"requires":["night"]})
        return {"project":sample(root),"mods":mods[::-1],"rights":"owned"}
    if n==372:
        return {"recording":_fixture(root,"gameplay.mp4"),"consent":True,"start":.25,"at":1.,"end":1.5}
    if n in (375,380):
        return {"wheelbase":2.5,"controls":[{"throttle":.7,"ticks":60},{"throttle":.6,"steer":.6,"ticks":108},{"brake":1.,"ticks":64}]}
    if n==377:
        return {"version":"sample-v1","permitted":True,"budget":8,"slots":[
            [{"name":"Cloak","cost":1,"score":2},{"name":"Robe","cost":4,"score":6}],
            [{"name":"Sandals","cost":2,"score":3},{"name":"Boots","cost":5,"score":5}]],"reference_score":9}
    name=sample(root)
    game=load_game(root,name)
    if n==361:
        return {"project":name,"actions":[*moves(game),"reset","quit"]}
    if n in (373,376):
        path=["left",*moves(game)]
        events=[{"input":x,"ms":(i+1)*80,"score":row["score"]} for i,(x,row) in enumerate(zip(path,play(game,path)))]
        return {"project":name,"replay":put(root,"inputs.json",{"level":0,"events":events}),"reference_extra":1}
    if n==374:
        from .interactive_games import generated_map
        return {"project":name,"map":generated_map(9,77)}
    if n==378:
        target(root,"command.wav").write_bytes(stock_wav("Show games."))
        return {"project":name,"level":1,"speech":"command.wav","consent":True,"read_only":True}
    raise ValueError("Unknown play example.")


TOOLS=tools(SPECS,run,example,verify)
