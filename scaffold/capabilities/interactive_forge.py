"""Playable games, mesh scenes and repeatable gameplay tests built on the repository's local Game Forge."""
from __future__ import annotations

import json
import math
import random
import time
import zipfile

from .core import confined
from .interactive_games import (ACTIONS, THEMES, export, fingerprint, generated_map, inspect_export, load_game, local_room,
                                moves, play, point, project, put, read_settings, room_example, route, sample, store_text, validated)
from .media_base import checkpoint, consent, digest, items, number, probe_file, read_json, rights, target, text, tools
from .media_images import color, load, save
from .media_video import _encode_frames

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    381:(("create a browser game","make a 2d game"),"Offline HTML adventure on an odd square grid from 7×7 to 21×21, with directional input, scoring, goal and reset."),
    382:(("build a puzzle game","make a maze game"),"An HTML puzzle with 2–6 deterministic mazes on odd square grids from 7×7 to 21×21."),
    383:(("build a 3d scene","make a 3d game level"),"Single 7×7 to 21×21 odd square maze exported as GLB with materials, route and collision model. Hardware frame budget requires a device."),
    384:(("simulate character movement","build a collision controller"),"Fixed-step axis-aligned side-view controller with floor, obstacle and jump."),
    385:(("make game menus","design a hud"),"Responsive Game Forge HUD with pause, resume, restart and navigation controls."),
    386:(("generate a procedural map","generate a maze"),"Seeded game maps on odd square grids from 7×7 to 21×21, with reachability and collectible checks in JSON."),
    387:(("calculate a navigation path","make a navigation mesh"),"Four-neighbour rectangular cell navigation mesh with breadth-first search."),
    388:(("make npc behavior","implement a state machine"),"Finite, event-driven transitions for a single actor. No arbitrary script execution."),
    389:(("create game particles","make a glow shader"),"Original CPU particle field with a radial falloff shader and video preview. No GPU compilation."),
    390:(("save game progress","migrate a game save"),"Local versioned Game Forge save with round-trip, migration and corruption checks."),
    391:(("test multiplayer synchronization","prototype a multiplayer room"),"In-process serialized packet protocol with reconnect and authoritative state. No network listener."),
    392:(("make an augmented reality prototype","anchor an object in a clip"),"Recorded, consented color marker footage with a planar anchor. No device camera."),
    393:(("prototype a vr interaction","replay a controller grab"),"Offline controller-pose replay, proximity selection and grab release. No headset comfort or display claim."),
    394:(("profile a game renderer","optimize sprite rendering"),"Paired CPU sprite rendering with and without off-screen culling. Reports measured times, no guaranteed gain."),
    395:(("build a native game binary","compile a native game","make a terminal maze game"),
         "Offline Go SDK on Windows or Linux only. Creates an unsigned terminal player ZIP with source and a tested replay. 1–6 levels, generated odd grids 7×7 to 21×21 or a rights-confirmed Game Forge project up to 21×21."),
    396:(("generate gameplay code","program a game mechanic"),"Game Forge JavaScript movement, scoring and restart logic from a bounded map and collectible spec."),
    397:(("vary game levels","make game palette variants"),"Seeded level and palette variants with independent reachability and import checks."),
    398:(("automate playtesting","measure game balance"),"The local Game Forge seeded bot harness for grid-based play and collision invariants."),
    399:(("expand my game","package a standalone game"),"Adds a reachable final challenge to an owned Game Forge maze and packages the tested offline build. No native installer or boss AI."),
    400:(("make a complete game","build a multi level game"),"Offline HTML adventure and ZIP with 2–6 levels on odd 7×7 to 21×21 grids, a theme, collectible scoring, restart and play traces."),
}


def _game(n,data,root):
    if n==399:
        rights(data)
        game=load_game(root,data.get("project"))
        side=game["grid_w"]
        if side!=game["grid_h"] or len(game["levels"])>=6:
            raise ValueError("Choose an odd square grid with fewer than six levels.")
        added=generated_map(side,data.get("seed"),len(game["levels"]))
        added["name"]=text(data.get("finale"),48)
        game["levels"].append(added)
        game=validated(game)
    else:
        game=project(data)
    if n==382 and game["genre"]!="puzzle":
        raise ValueError("Choose the puzzle genre.")
    if n in (382,400) and len(game["levels"])<2:
        raise ValueError("Include at least two levels for progression.")
    if n==396:
        # Coordinates are the mechanic specification. The trusted Game Forge template supplies the fixed JavaScript.
        old=game["levels"][0]
        requested=items(data.get("collectibles"),1,12)
        cells=[list(point(p,game["grid_w"],game["grid_h"])) for p in requested]
        if (any(p in old["walls"]+[old["goal"],old["spawn"]] for p in cells)
                or len(set(map(tuple,cells)))!=len(cells)):
            raise ValueError("Pick distinct, reachable collectible cells.")
        old["collectibles"]=cells
        game=validated(game)
    files=export(root,game,"adventure")
    if n==385:
        foreground,background=game["palette"]["text"],game["palette"]["surface"]
        def luminance(hexcode):
            rgb=[int(hexcode[i:i+2],16)/255 for i in (1,3,5)]
            return sum(k*(c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4) for k,c in zip((.2126,.7152,.0722),rgb))
        a,b=luminance(foreground),luminance(background)
        contrast=(max(a,b)+.05)/(min(a,b)+.05)
        if contrast<4.5:
            raise ValueError("HUD text does not meet the selected contrast target.")
        files.append(put(root,"hud.json",{"contrast":contrast,"controls":game["controls"],"states":["playing","paused","won","all_clear"]}))
    if n in (399,400):
        from scaffold.game_forge import build_html_game
        html,manifest=build_html_game(game)
        archive=target(root,"release.zip")
        with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr("index.html",html)
            bundle.writestr("game.json",json.dumps(game,ensure_ascii=False))
            bundle.writestr("manifest.webmanifest",json.dumps(manifest,ensure_ascii=False))
            bundle.writestr("PLAY.txt","Open index.html offline. Move with arrows or tap controls. Reach the beacon to progress. R resets the current level.")
        files.append(archive.name)
        files.append(put(root,"release.json",{"levels":len(game["levels"]),"title":game["title"],"rights":data.get("rights","original"),
            "collectibles":[len(r["collectibles"]) for r in game["levels"]],"controls":game["controls"],"network_required":False}))
    return {"files":files}


def _scene(data,root):
    import trimesh as tm
    from PIL import ImageColor
    game=project(data)
    side=game["grid_w"]
    level=game["levels"][0]
    scene=tm.Scene()
    category=[("wall",level["walls"],.8,.95),("player",[level["spawn"]],.45,.5),
              ("goal",[level["goal"]],.3,.65),("collectible",level["collectibles"],.2,.24)]
    all_faces=0
    for label,locations,height,width in category:
        pieces=[]
        for x,z in locations:
            checkpoint()
            shape=tm.creation.box([width,height,width])
            shape.apply_translation([x,height/2,z])
            pieces.append(shape)
        mesh=tm.util.concatenate(pieces)
        mesh.visual.face_colors=[*ImageColor.getrgb(game["palette"][label]),255]
        all_faces+=len(mesh.faces)
        scene.add_geometry(mesh,node_name=label,geom_name=label)
    floor=tm.creation.box([side,.1,side])
    floor.apply_translation([(side-1)/2,-.05,(side-1)/2])
    floor.visual.face_colors=[*ImageColor.getrgb(game["palette"]["surface"]),255]
    scene.add_geometry(floor,node_name="floor",geom_name="floor")
    all_faces+=len(floor.faces)
    if all_faces>number(data.get("max_triangles",6000),128,12000,integer=True):
        raise ValueError("Reduce map size or increase the triangle budget.")
    path=target(root,"level.glb")
    path.write_bytes(scene.export(file_type="glb"))
    info={"up":"Y","units":"m","triangles":all_faces,"level":level,"path":moves(game),"side":side}
    return {"files":[path.name,put(root,"scene.json",info)]}


def _movement(data,root):
    dt=1/60
    x=y=vx=vy=0.
    width=number(data.get("width",8),4,80)
    wall=number(data.get("wall"),1,width-1)
    height=number(data.get("height",.65),.1,2)
    trace=[]
    for segment in items(data.get("inputs"),hi=80):
        direction=number(segment.get("axis"),-1,1)
        count=number(segment.get("ticks"),1,240,integer=True)
        if len(trace)+count>1800:
            raise ValueError("Choose at most 1,800 controller ticks.")
        for i in range(count):
            if i==0 and segment.get("jump") is True and y<=.00001:
                vy=5.7
            vx=4.*direction
            vy-=13*dt
            old_y=y
            y=max(0.,y+vy*dt)
            predicted=min(width,max(0.,x+vx*dt))
            if old_y>=height and y<=height and wall<predicted<wall+.5:
                y=height
                vy=0.
            if y<height:
                if x<=wall and predicted>wall:
                    predicted=wall
                elif x>=wall+.5 and predicted<wall+.5:
                    predicted=wall+.5
            x=predicted
            if y==0:
                vy=0.
            trace.append([x,y,vx,vy])
    return {"files":[put(root,"controller.json",{"dt":dt,"states":trace,"wall":[wall,wall+.5,height],"width":width})]}


def _nav(n,data,root):
    if n==386:
        game=project(data)
        paths=[moves(game,i) for i in range(len(game["levels"]))]
        return {"files":[put(root,"terrain.json",game),put(root,"paths.json",paths)]}
    w,h=[number(v,2,48,integer=True) for v in items(data.get("size"),2,2)]
    blocked={point(p,w,h) for p in items(data.get("blocked"),0,1000)}
    start,end=[point(data.get(k),w,h) for k in ("start","goal")]
    path=route(w,h,blocked,start,end)
    cells=[]
    for y in range(h):
        for x in range(w):
            if (x,y) in blocked:
                continue
            neighbours=[]
            for dx,dy in ACTIONS.values():
                a,b=x+dx,y+dy
                if 0<=a<w and 0<=b<h and (a,b) not in blocked:
                    neighbours.append(b*w+a)
            cells.append({"id":y*w+x,"corners":[[x,y],[x+1,y],[x+1,y+1],[x,y+1]],"adjacent":neighbours})
    return {"files":[put(root,"navigation.json",{"cells":cells,"path":path})]}


def _fsm(data,root):
    states=[text(s,32) for s in items(data.get("states"),2,30)]
    state=text(data.get("initial"),32)
    if len(set(states))!=len(states) or state not in states:
        raise ValueError("Use distinct states and a declared initial state.")
    transitions={}
    for rule in items(data.get("transitions"),1,128):
        a,event,b=[text(v,32) for v in items(rule,3,3)]
        if a not in states or b not in states or (a,event) in transitions:
            raise ValueError("Unknown state or ambiguous transition.")
        transitions[a,event]=b
    trace=[state]
    events=[text(e,32) for e in items(data.get("events"),hi=200)]
    for event in events:
        state=transitions.get((state,event),state)
        trace.append(state)
    return {"files":[put(root,"behavior.json",{"states":states,"initial":data["initial"],"rules":data["transitions"],"events":events,"trace":trace})]}


def _particles(data,root):
    import numpy as np
    from PIL import Image,ImageColor
    count=number(data.get("particles"),4,120,integer=True)
    frames=number(data.get("frames",18),8,48,integer=True)
    hue=np.asarray(ImageColor.getrgb(color(data.get("color"))))/255.
    rng=np.random.default_rng(number(data.get("seed",0),0,2**31-1,integer=True))
    angles=rng.uniform(0,math.tau,count)
    radius=rng.uniform(20,60,count)
    speed=np.column_stack([np.cos(angles),np.sin(angles)])*radius[:,None]
    y,x=np.ogrid[:128,:160]
    def sprites():
        for i in range(frames):
            checkpoint()
            t=i/(frames-1)
            field=np.zeros((128,160),dtype="float32")
            for u,v in speed:
                dx=x-(80+u*t)
                dy=y-(64+v*t+26*t*t-13*t)
                field+=np.exp(-(dx*dx+dy*dy)/(10-6*t))*(1-.7*t)
            rgb=1-np.exp(-field[:,:,None]*hue[None,None,:]*3)
            yield Image.fromarray(np.rint(255*rgb).astype("uint8"))
    start=time.perf_counter()
    clip=_encode_frames(root,"sparks.mp4",sprites(),15)
    return {"files":[clip],"frames":frames,"ms_per_frame":1000*(time.perf_counter()-start)/frames}


def _savegame(data,root):
    game=load_game(root,data.get("project"))
    if "save" in data:
        envelope=read_settings(root,data["save"])
        version=number(envelope.get("version"),1,2,integer=True)
        body=envelope.get("state")
        if not isinstance(body,dict) or fingerprint(body)!=envelope.get("checksum"):
            raise ValueError("The supplied save is corrupt.")
        if version==1:
            level=body.get("level")
            actions=body.get("moves")
        else:
            if body.get("project")!=fingerprint(game):
                raise ValueError("The save belongs to another project.")
            level=body.get("level")
            actions=body.get("actions")
    else:
        level=data.get("level",0)
        actions=data.get("actions")
    state=play(game,actions,index=level)[-1]
    if "save" in data and version==2 and body.get("position")!=state:
        raise ValueError("Save state disagrees with the restored replay.")
    doc={"project":fingerprint(game),"level":level,"actions":actions,"position":state}
    return {"files":[put(root,"progress.json",{"version":2,"state":doc,"checksum":fingerprint(doc)})]}


def _ar(data,root):
    from .geometry_motion import frames
    from PIL import Image,ImageColor,ImageDraw
    import numpy as np
    consent(data)
    pixels,fps,_=frames(root,data.get("video"))
    tint=np.array(ImageColor.getrgb(color(data.get("marker"))))
    anchors=[]
    def render():
        for row in pixels:
            image=Image.fromarray(row)
            y,x=np.nonzero(abs(row.astype("int16")-tint).max(axis=2)<40)
            marker=None
            if len(x)>10 and max(np.ptp(x),np.ptp(y))<48:
                u,v=round(float(x.mean())),round(float(y.mean()))
                marker=[u,v]
                brush=ImageDraw.Draw(image)
                brush.polygon([(u,v-17),(u+10,v-9),(u,v-2),(u-10,v-9)],fill="#fdc866",outline="#332d35")
            anchors.append(marker)
            yield image
    clip=_encode_frames(root,"anchor.mp4",render(),fps)
    if not any(anchors):
        raise ValueError("No anchor could be placed on this recording.")
    return {"files":[clip,put(root,"anchors.json",anchors)],"camera_opened":False}


def _vr(data,root):
    import numpy as np
    def position(values):
        return np.array([number(v,-5,5) for v in items(values,3,3)],dtype=float)
    obj=position(data.get("object"))
    radius=number(data.get("radius"),.02,.5)
    held=False
    samples=[]
    previous=-1
    for row in items(data.get("poses"),2,1000):
        tick=number(row.get("ms"),previous+1,60000,integer=True)
        grip=row.get("grip")
        if type(grip) is not bool:
            raise ValueError("Supply explicit grip events.")
        hand=position(row.get("xyz"))
        if not grip:
            held=False
        elif not held and np.linalg.norm(obj-hand)<=radius:
            held=True
            offset=obj-hand
        if held:
            obj=hand+offset
        previous=tick
        samples.append({"ms":tick,"held":held,"object":obj.tolist()})
    return {"files":[put(root,"grabs.json",samples)],"hardware_tested":False}



def _profile(data,root):
    from PIL import Image,ImageDraw
    import statistics
    count=number(data.get("sprites"),100,30000,integer=True)
    rng=random.Random(number(data.get("seed"),0,2**31-1,integer=True))
    points=[(rng.randrange(-960,960),rng.randrange(-600,600),rng.randrange(2,13)) for _ in range(count)]
    def render(cull):
        picture=Image.new("RGB",(320,180),"#12283b")
        d=ImageDraw.Draw(picture)
        calls=0
        started=time.perf_counter_ns()
        for x,y,r in points:
            if cull and (x+r<0 or x-r>=320 or y+r<0 or y-r>=180):
                continue
            d.ellipse((x-r,y-r,x+r,y+r),fill="#eec65a")
            calls+=1
        return picture,calls,time.perf_counter_ns()-started
    observed=[]
    for index in range(4):
        checkpoint()
        values={mode:render(mode) for mode in ([True,False] if index%2 else [False,True])}
        observed.append([values[False][2],values[True][2]])
    original,calls,_=values[False]
    optimized,visible,_=values[True]
    if original.tobytes()!=optimized.tobytes():
        raise ValueError("Culling changed the image.")
    times=[statistics.median(r) for r in zip(*observed)]
    report={"paired_ns":observed,"median_ns":times,"ratio":times[0]/max(1,times[1]),"total":calls,"drawn":visible}
    return {"files":[save(root,"baseline.png",original),save(root,"culled.png",optimized),put(root,"profile.json",report)]}


def _variants(data,root):
    count=number(data.get("variants"),2,3,integer=True)
    groups=[]
    for i,theme in enumerate(list(THEMES)[:count]):
        game=project({**data,"theme":theme,"seed":number(data.get("seed"),0,2**31-12,integer=True)+i})
        groups.extend(export(root,game,f"variant-{i+1}"))
    return {"files":groups}


def _test(data,root):
    from scaffold.game_forge.playtest_harness import run_playtest
    game=load_game(root,data.get("project"))
    seeds=[number(v,0,2**31-1,integer=True) for v in items(data.get("seeds"),1,12)]
    if len(set(seeds))!=len(seeds):
        raise ValueError("Specify distinct bot seeds.")
    reports=[run_playtest(game,seeds=seeds,level_index=i,max_ticks=1024) for i,_ in enumerate(game["levels"])]
    return {"files":[put(root,"playtests.json",reports)]}


def run(n,data,root):
    if n in (381,382,385,396,399,400):
        return _game(n,data,root)
    if n==383:
        return _scene(data,root)
    if n==384:
        return _movement(data,root)
    if n in (386,387):
        return _nav(n,data,root)
    if n==388:
        return _fsm(data,root)
    if n==389:
        return _particles(data,root)
    if n==390:
        return _savegame(data,root)
    if n==391:
        return {"files":[put(root,"protocol.json",local_room(data))],"network_opened":False}
    if n==392:
        return _ar(data,root)
    if n==393:
        return _vr(data,root)
    if n==394:
        return _profile(data,root)
    if n==395:
        from .interactive_native import run as build_game
        return build_game(data,root)
    if n==397:
        return _variants(data,root)
    if n==398:
        return _test(data,root)
    raise ValueError("Unknown development operation.")


def verify(n,data,result,root):
    import numpy as np
    names=result["files"]
    first=confined(root,names[0])
    if n==395:
        from .interactive_native import verify as inspect_game
        return inspect_game(data,result,root)
    if n in (381,382,385,396,399,400):
        if not inspect_export(root,names):
            return False
        game=read_settings(root,names[1])
        if n==385:
            report=read_settings(root,names[3])
            page=first.read_text(encoding="utf-8")
            return report["contrast"]>=4.5 and all(key in page for key in ("hud-level","hud-items","btn-pause","btn-reset","btn-next","viewport"))
        if n==396:
            return game["levels"][0]["collectibles"]==data["collectibles"] and "function tryMove" in first.read_text(encoding="utf-8")
        if n in (399,400):
            with zipfile.ZipFile(confined(root,names[3])) as z:
                if (set(z.namelist())!={"index.html","game.json","PLAY.txt","manifest.webmanifest"} or
                        json.loads(z.read("game.json"))!=game or z.read("index.html")!=first.read_bytes() or z.testzip() is not None):
                    return False
            report=read_settings(root,names[4])
            if report["levels"]!=len(game["levels"]) or report["network_required"]:
                return False
            if n==399:
                return game["levels"][:-1]==load_game(root,data["project"])["levels"] and game["levels"][-1]["name"]==data["finale"]
        return game==project(data)
    if n==383:
        from .geometry_mesh import read_glb_scene
        scene,_=read_glb_scene(root,names[0],max_bytes=4_000_000)
        meta=read_settings(root,names[1])
        return (set(scene.geometry)=={"wall","player","goal","collectible","floor"} and
                sum(len(m.faces) for m in scene.geometry.values())==meta["triangles"]<=data.get("max_triangles",6000)
                and np.allclose(scene.extents[[0,2]],[meta["side"]]*2) and play(project(data),meta["path"])[-1]["status"]=="won")
    if n==384:
        obj=read_settings(root,names[0])
        states=np.asarray(obj["states"])
        x,y=states[:,0],states[:,1]
        a,b,h=obj["wall"]
        if np.any((a<x)&(x<b)&(y<h)) or x.min()<0 or x.max()>obj["width"] or y.min()<0:
            return False
        return (len(x)==sum(r["ticks"] for r in data["inputs"]) and
                ("reference_end" not in data or np.allclose([x[-1],y[-1]],data["reference_end"]) and y.max()>h and np.any(x==a)))
    if n==386:
        game=load_game(root,names[0])
        paths=read_settings(root,names[1])
        return game==project(data) and all(play(game,p,index=i)[-1]["status"]=="won" for i,p in enumerate(paths))
    if n==387:
        doc=read_settings(root,names[0])
        w,h=data["size"]
        path=doc["path"]
        cells={c["id"]:c for c in doc["cells"]}
        if len(cells)!=w*h-len({tuple(p) for p in data["blocked"]}) or path[0]!=data["start"] or path[-1]!=data["goal"]:
            return False
        return all(abs(x-a)+abs(y-b)==1 and [x,y] not in data["blocked"] and b*w+a in cells[y*w+x]["adjacent"]
                   for (x,y),(a,b) in zip(path,path[1:]))
    if n==388:
        obj=read_settings(root,names[0])
        states=obj["trace"]
        if states[0]!=data["initial"] or len(states)!=len(data["events"])+1:
            return False
        for a,b,e in zip(states,states[1:],data["events"]):
            expected=next((z for x,y,z in data["transitions"] if x==a and y==e),a)
            if b!=expected:
                return False
        return states==data.get("reference",states)
    if n==389:
        from .media_video import _raw
        visual=_raw(first,80,64,15)
        return (len(visual)==result["frames"] and np.std(visual)>4 and np.mean(abs(visual[-1].astype(float)-visual[0]))>.1
                and result["ms_per_frame"]>0)
    if n==390:
        saved=read_settings(root,names[0])
        body=saved["state"]
        game=load_game(root,data["project"])
        return (saved["version"]==2 and saved["checksum"]==fingerprint(body) and body["project"]==fingerprint(game)
                and play(game,body["actions"],index=body["level"])[-1]==body["position"])
    if n==391:
        trace=read_settings(root,names[0])
        if trace[-1]["state"]!="closed" or result["network_opened"]:
            return False
        for row,packet in zip(trace,data["events"]):
            if not row["peers_agree"] or (packet["action"]=="join" and packet["player"] not in row["online"]):
                return False
            if packet["action"]=="leave" and packet["player"] in row["online"]:
                return False
        return len(trace)==len(data["events"])
    if n==392:
        from .geometry_motion import frames
        original,rate,_=frames(root,data["video"])
        overlay,observed,_=frames(root,names[0])
        anchors=read_settings(root,names[1])
        if len(anchors)!=len(original) or rate!=observed or result["camera_opened"] or len(overlay)!=len(original):
            return False
        if "reference" in data:
            for anchor,known in zip(anchors,data["reference"]):
                if (anchor is None)!=(known is None) or anchor and np.linalg.norm(np.array(anchor)-known)>1.5:
                    return False
        return np.mean(abs(overlay.astype(float)-original))>.3
    if n==393:
        trace=read_settings(root,names[0])
        return (len(trace)==len(data["poses"]) and not result["hardware_tested"]
                and all(not row["held"] or inp["grip"] for row,inp in zip(trace,data["poses"]))
                and ("reference_end" not in data or np.allclose(trace[-1]["object"],data["reference_end"])))
    if n==394:
        base,edited=[load(root,name) for name in names[:2]]
        record=read_settings(root,names[2])
        return (base.tobytes()==edited.tobytes() and record["total"]==data["sprites"] and
                0<=record["drawn"]<record["total"] and np.all(np.asarray(record["paired_ns"])>0))
    if n==397:
        games=[load_game(root,names[i+1]) for i in range(0,len(names),3)]
        return (len(games)==data["variants"] and len({fingerprint(g["palette"]) for g in games})==len(games)
                and len({fingerprint(g["levels"]) for g in games})==len(games)
                and all(inspect_export(root,names[i:i+3]) for i in range(0,len(names),3)))
    if n==398:
        from scaffold.game_forge.playtest_harness import run_playtest
        reports=read_json(first)
        game=load_game(root,data["project"])
        return len(reports)==len(game["levels"]) and all(r["replay_sha256"]==run_playtest(game,seeds=data["seeds"],level_index=i,max_ticks=1024)["replay_sha256"]
                and r["collision_invariants_ok"] and 0<=r["completion_rate"]<=1 for i,r in enumerate(reports))
    return False


def example(n,root):
    brief={"title":"Orchard Lights","genre":"puzzle","levels":2,"side":9,"seed":32,"theme":"dusk"}
    if n in (381,382,383,385,386,400):
        return brief
    if n==384:
        return {"width":8,"wall":2,"height":.7,"inputs":[{"ticks":42,"axis":1},{"ticks":120,"axis":1,"jump":True}],"reference_end":[8,0]}
    if n==387:
        return {"size":[8,7],"blocked":[[3,y] for y in range(5)],"start":[1,1],"goal":[6,2]}
    if n==388:
        return {"states":["idle","follow","rest"],"initial":"idle",
                "transitions":[["idle","wave","follow"],["follow","arrive","rest"],["rest","leave","idle"]],
                "events":["wave","wait","arrive","leave"],"reference":["idle","follow","follow","rest","idle"]}
    if n==389:
        return {"particles":48,"seed":11,"color":"gold"}
    if n==390:
        name=sample(root)
        state={"level":0,"moves":moves(load_game(root,name))[:5]}
        old=put(root,"v1.json",{"version":1,"state":state,"checksum":fingerprint(state)})
        return {"project":name,"save":old}
    if n==391:
        return room_example()
    if n==392:
        from .geometry_motion import marker_sample
        sample_data=marker_sample(291,root)
        return {"consent":True,"video":sample_data["video"],"marker":"red",
                "reference":[point["target"] for point in sample_data["reference"]]}
    if n==393:
        return {"object":[0,1,0],"radius":.2,"poses":[{"ms":0,"xyz":[0,1,0],"grip":True},
                {"ms":50,"xyz":[.4,1,.2],"grip":True},{"ms":100,"xyz":[.4,1,.2],"grip":False},
                {"ms":150,"xyz":[1.,1,0],"grip":False}],"reference_end":[.4,1,.2]}
    if n==394:
        return {"sprites":5000,"seed":13}
    if n==395:
        return brief
    if n==396:
        return {**brief,"collectibles":project(brief)["levels"][0]["collectibles"][:2]}
    if n==397:
        return {**brief,"variants":2}
    if n==398:
        return {"project":sample(root),"seeds":[3,7,21,29]}
    if n==399:
        return {"project":sample(root),"rights":"owned","seed":432,"finale":"The last garden"}
    raise ValueError("Unknown development example.")


TOOLS=tools(SPECS,run,example,verify)
