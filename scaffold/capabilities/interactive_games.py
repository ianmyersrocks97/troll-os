"""Reusable local Game Forge operations. All maps and edits are data, never user-supplied programs."""
from __future__ import annotations

from collections import deque
from copy import deepcopy
import hashlib
import json
import random
import re

from .core import confined
from .media_base import checkpoint, items, number, read_json, source, target, text, write_json
from .media_images import color

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

ACTIONS = {"left":(-1,0),"right":(1,0),"up":(0,-1),"down":(0,1)}
THEMES = {
    "garden":{"bg":"#eef6ef","surface":"#e4f0e7","grid":"#c5daca","text":"#163634","accent":"#31736e","wall":"#396656",
              "player":"#b34647","collectible":"#d09418","goal":"#226d8b"},
    "dusk":{"bg":"#101a35","surface":"#141e38","grid":"#22304b","text":"#f8efde","accent":"#ffa268","wall":"#5e739c",
            "player":"#ff9c65","collectible":"#f8ce64","goal":"#6ce1c3"},
    "ice":{"bg":"#e5f5ff","surface":"#f1fbff","grid":"#c1e0ef","text":"#1a3443","accent":"#055f8d","wall":"#5992a3",
           "player":"#992e4a","collectible":"#e99f22","goal":"#205394"},
}


def put(root,name,value):
    write_json(target(root,name),value)
    return name


def store_text(root,name,value):
    with target(root,name).open("x",encoding="utf-8",newline="\n") as out:
        out.write(value)
    return name


def fingerprint(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def read_settings(root,name):
    return read_json(source(root,name,(".json",),1<<20))


def point(value,w,h):
    return tuple(number(v,0,limit-1,integer=True) for v,limit in zip(items(value,2,2),(w,h)))


def route(w,h,blocked,start,goal):
    if start in blocked or goal in blocked:
        raise ValueError("Choose an accessible spawn and destination.")
    queue=deque([start])
    parent={start:None}
    while queue:
        x,y=queue.popleft()
        if (x,y)==goal:
            path=[]
            p=goal
            while p is not None:
                path.append(list(p))
                p=parent[p]
            return path[::-1]
        for dx,dy in ACTIONS.values():
            p=x+dx,y+dy
            if 0<=p[0]<w and 0<=p[1]<h and p not in blocked and p not in parent:
                parent[p]=(x,y)
                queue.append(p)
    raise ValueError("There is no traversable path to the goal.")


def generated_map(side,seed,level=0):
    """Randomized depth-first maze, guaranteed connected, with rewards along a shortest safe path."""
    # A 21×21 perfect maze uses 242 walls plus three pickups. Side 23 exceeds
    # Game Forge's per-level entity limit before any game objects are added.
    side=number(side,7,21,integer=True)
    if side%2==0:
        raise ValueError("Choose an odd maze side from 7 to 21.")
    rng=random.Random(number(seed,0,2**31-1,integer=True))
    start=(1,1)
    stack=[start]
    floor={start}
    while stack:
        x,y=stack[-1]
        choices=[(x+2*dx,y+2*dy) for dx,dy in ACTIONS.values() if 0<x+2*dx<side-1 and
                 0<y+2*dy<side-1 and (x+2*dx,y+2*dy) not in floor]
        if not choices:
            stack.pop()
            continue
        nx,ny=rng.choice(choices)
        floor.update({(nx,ny),((x+nx)//2,(y+ny)//2)})
        stack.append((nx,ny))
    walls={(x,y) for x in range(side) for y in range(side)}-floor
    goal=(side-2,side-2)
    path=route(side,side,walls,start,goal)
    pickups=[path[int(len(path)*i/4)] for i in (1,2,3)]
    return {"id":f"grove-{level+1}","name":f"Path {level+1}","spawn":list(start),"goal":list(goal),
            "walls":[list(p) for p in sorted(walls)],"hazards":[],"collectibles":pickups,"par_ticks":max(10,len(path)*2)}


def project(data):
    from scaffold.game_forge import validate_game_project
    side=number(data.get("side",11),7,21,integer=True)
    levels=number(data.get("levels",2),1,6,integer=True)
    seed=number(data.get("seed",1),0,2**31-7,integer=True)
    genre=data.get("genre","puzzle")
    theme=data.get("theme","garden")
    if genre not in ("puzzle","topdown") or theme not in THEMES:
        raise ValueError("Choose a puzzle or topdown game and a garden, dusk or ice theme.")
    body={"title":text(data.get("title"),64),"genre":genre,"grid_w":side,"grid_h":side,
          "description":"Find the beacon and collect the three lights along the way.",
          "levels":[generated_map(side,seed+i,i) for i in range(levels)],"palette":dict(THEMES[theme])}
    if "accent" in data:
        body["palette"]["player"]=color(data["accent"])
    return validate_game_project(body)


def validated(raw):
    from scaffold.game_forge import validate_game_project
    game=validate_game_project(raw)
    if game["genre"] not in ("puzzle","topdown","arcade"):
        raise ValueError("Choose a grid-based Game Forge project.")
    return game


def load_game(root,name):
    return validated(read_settings(root,name))


def sample(root):
    game=project({"title":"Orchard Lights","seed":23,"side":9,"levels":2})
    return put(root,"game.json",game)


def moves(game,index=0):
    lvl=game["levels"][index]
    path=route(game["grid_w"],game["grid_h"],set(map(tuple,lvl["walls"]+lvl["hazards"])),tuple(lvl["spawn"]),tuple(lvl["goal"]))
    inverse={v:k for k,v in ACTIONS.items()}
    return [inverse[(x2-x,y2-y)] for (x,y),(x2,y2) in zip(path,path[1:])]


def play(game,commands,*,index=0):
    """Replay validated directional events with wall, hazard, restart and item handling."""
    level=game["levels"][number(index,0,len(game["levels"])-1,integer=True)]
    walls=set(map(tuple,level["walls"]))
    hazards=set(map(tuple,level["hazards"]))
    prizes=set(map(tuple,level["collectibles"]))
    seen=set()
    position=tuple(level["spawn"])
    status="playing"
    rows=[]
    for tick,action in enumerate(items(commands,1,2000)):
        if action=="reset":
            position=tuple(level["spawn"])
            seen.clear()
            status="playing"
        elif action=="quit":
            status="closed"
        elif action not in ACTIONS:
            raise ValueError("Choose a direction, reset or quit.")
        elif status=="playing":
            dx,dy=ACTIONS[action]
            next_pos=position[0]+dx,position[1]+dy
            if 0<=next_pos[0]<game["grid_w"] and 0<=next_pos[1]<game["grid_h"] and next_pos not in walls:
                position=next_pos
                if position in prizes:
                    seen.add(position)
                if position in hazards:
                    status="hazard"
                elif list(position)==level["goal"]:
                    status="won"
        rows.append({"tick":tick,"action":action,"xy":list(position),"score":len(seen),"status":status})
        if status=="closed":
            break
    return rows


def regression(game):
    from scaffold.game_forge.playtest_harness import run_playtest
    out=[]
    for i,lvl in enumerate(game["levels"]):
        checkpoint()
        path=moves(game,i)
        records=play(game,path+["reset"],index=i)
        check=run_playtest(game,seeds=[17,73],level_index=i,max_ticks=4096)
        if (not check["reachable"] or not check["collision_invariants_ok"] or records[-2]["status"]!="won" or
                records[-1]["xy"]!=lvl["spawn"] or records[-1]["score"]!=0):
            raise ValueError("Level regression failed for movement, collision, goal or restart.")
        out.append({"id":lvl["id"],"path":path,"score":records[-2]["score"],"reset_position":records[-1]["xy"],
                    "replay_sha256":check["replay_sha256"]})
    return out


def export(root,game,stem="game"):
    from scaffold.game_forge import build_html_game
    game=validated(game)
    checks=regression(game)
    html,manifest=build_html_game(game)
    return [store_text(root,stem+".html",html),put(root,stem+"-project.json",game),put(root,stem+"-tests.json",checks)]


def inspect_export(root,names):
    from scaffold.game_forge import STRICT_GAME_CSP
    html=confined(root,names[0]).read_text(encoding="utf-8")
    state=read_settings(root,names[1])
    test_results=read_settings(root,names[2])
    body=re.search(r'<script id="game-data" type="application/json">(.*?)</script>',html,re.DOTALL)
    if not body or json.loads(body[1])!=state or STRICT_GAME_CSP not in html or "btn-reset" not in html or "btn-next" not in html:
        return False
    if len(state["levels"])!=len(test_results):
        return False
    for i,row in enumerate(test_results):
        decoded=play(state,row["path"]+["reset"],index=i)
        if (decoded[-2]["status"]!="won" or row["score"]!=decoded[-2]["score"] or
                decoded[-1]["xy"]!=row["reset_position"] or decoded[-1]["score"]):
            return False
    return True


def local_room(data):
    """Two independent clients exchange data-only JSON events with an authoritative local board."""
    roster = [text(v,20) for v in items(data.get("players"),2,4)]
    if len(set(roster))!=len(roster):
        raise ValueError("Player identifiers must be distinct.")
    width=number(data.get("width",9),4,20,integer=True)
    joined=set()
    positions={name:i for i,name in enumerate(roster)}
    held={}
    log=[]
    state="open"
    for step,message in enumerate(items(data.get("events"),2,256)):
        packet=json.loads(json.dumps(message,allow_nan=False))
        name=packet.get("player")
        verb=packet.get("action")
        if name not in positions or state=="closed":
            raise ValueError("Unknown seat or closed room.")
        if verb=="join" and name not in joined:
            joined.add(name)
        elif verb=="leave" and name in joined:
            joined.remove(name)
        elif verb=="close" and name==roster[0] and name in joined:
            state="closed"
            joined.clear()
        elif verb in ("left","right") and name in joined:
            x=positions[name]+ACTIONS[verb][0]
            if 0<=x<width and x not in positions.values():
                positions[name]=x
        else:
            raise ValueError("Reject out-of-order input, an invalid action or an unauthorized close.")
        snapshot={"sequence":step,"positions":dict(positions),"online":sorted(joined),"state":state}
        wire=json.dumps(snapshot,sort_keys=True)
        for peer in joined:
            held[peer]=json.loads(wire)
        if state=="closed":
            held.clear()
        log.append({**snapshot,"delivered_to":sorted(joined),"peers_agree":all(held[p]==snapshot for p in joined)})
    if state!="closed":
        raise ValueError("Include a final close event from the room owner.")
    return log


def room_example():
    return {"players":["Dawn","Dusk"],"width":8,"events":[{"player":p,"action":v} for p,v in
            [("Dawn","join"),("Dusk","join"),("Dusk","right"),("Dusk","leave"),("Dawn","right"),
             ("Dusk","join"),("Dusk","right"),("Dawn","close")]]}
