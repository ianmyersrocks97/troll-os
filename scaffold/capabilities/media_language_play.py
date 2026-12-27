"""Data-only Game Forge requests, recorded timing analysis and offline simulation."""
from __future__ import annotations

import re

from .media_language import (
    COLOR, MAKE, NUMBER, ActionError, _consent, _ext, _game_side, _int, _num, _one, _pair, _rights,
)
from .media_language_program import QUOTE, _fixed, _literal, _rows
from .media_language_scene import _pieces, _values

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

N = NUMBER
PROJECT = r"(?:(?:my|the|this|selected) )?(?:game(?: forge)?(?: project)?|project|source)"
XYZ = rf"\(\s*([+-]?{N})\s*,\s*([+-]?{N})\s*,\s*([+-]?{N})\s*\)"
NAME = r"[\w-]{1,20}"


def _game_actions(raw, *, session):
    actions = []
    for token in re.split(r"\s*(?:,\s*(?:and |then )?| and | then |; )\s*",raw):
        item = _fixed(token, r"(left|right|up|down|reset|quit)(?: (\d+)(?: times| ?x| steps?)?)?",
                      "Choose left, right, up, down or reset. End a play session with quit.")
        count = _int(item[2] or 1,1,2000,"a movement count")
        if len(actions)+count>2000:
            raise ActionError("Limit the replay to 2,000 actions.")
        actions.extend([item[1].casefold()]*count)
    if (session and (len(actions)<2 or actions[-1]!="quit")) or "quit" in (actions[:-1] if session else actions):
        raise ActionError("A local play session needs moves and one final quit. Omit quit when saving progress.")
    return actions


def _map(raw,names):
    m = re.fullmatch(rf"{MAKE}(?:custom )?(?:game )?map {QUOTE} for {PROJECT} with par (\d+)(?: ticks)?"
                     r"(?: from (?:these )?rows)?:\s*(.+)",raw,re.I)
    if not m:
        return None
    rows = re.split(r"\s*/\s*",m[3].upper())
    if (not 4<=len(rows)<=64 or not 4<=len(rows[0])<=64 or
            any(len(line)!=len(rows[0]) or not re.fullmatch(r"[SG.*#!]+",line) for line in rows)):
        raise ActionError("Use matching map rows separated by / and only S, G, ., *, # or ! cells.")
    coords = {kind:[[x,y] for y,row in enumerate(rows) for x,ch in enumerate(row) if ch==kind] for kind in "SG#!*"}
    if len(coords["S"])!=1 or len(coords["G"])!=1 or sum(len(coords[k]) for k in "#!*")>256:
        raise ActionError("Provide one start S, one goal G and at most 256 walls, hazards and pickups combined.")
    board = {"id":"custom-1","name":_literal(m[1],64),"spawn":coords["S"][0],"goal":coords["G"][0],
             "walls":coords["#"],"hazards":coords["!"],"collectibles":coords["*"],"par_ticks":_int(m[2],10,5000,"par ticks")}
    return 374, {"project":_one(names,"matching Game Forge project"),"map":board}


def _mods(raw,names,rights):
    m = re.fullmatch(rf"(?:{MAKE}|apply (?:a )?)palette (?:mod )?pack for {PROJECT}:\s*(.+)",raw,re.I)
    if not m:
        return None
    mods, slots, used = [], set(), set()
    for line in _rows(m[1],16):
        row = _fixed(line,rf"({NAME})(?: (?:after|requires) ({NAME}))? (?:sets |changes )?"
                     rf"(background|grid|player|goal|walls?|surface|text|accent|collectibles?) (?:to )?({COLOR})",
                     "Name the palette mod, an optional dependency, the game element and its new color.")
        slot = row[3].casefold().removesuffix("s")
        slot = "bg" if slot=="background" else slot
        if row[1].casefold() in used or slot in slots:
            raise ActionError("Use distinct mod names and edit each palette element only once.")
        slots.add(slot)
        used.add(row[1].casefold())
        mod = {"name":row[1],"version":1,"palette":{slot:row[4].casefold()}}
        if row[2]:
            mod["requires"] = [row[2]]
        mods.append(mod)
    if len(mods)<2:
        raise ActionError("Include at least two palette mods.")
    remaining = {m["name"]:set(m.get("requires",[])) for m in mods}
    ready = set()
    while remaining:
        available = {k for k,v in remaining.items() if v<=ready}
        if not available:
            raise ActionError("Every dependency must be present and the order must be free of cycles.")
        ready.update(available)
        for k in available:
            del remaining[k]
    return 379, {"project":_one(names,"Game Forge project"),"rights":_rights(rights),"mods":mods}


def _game_files(raw,names,rights):
    q = raw.casefold()
    if m := re.fullmatch(rf"(?:play|rehearse|replay) {PROJECT} (?:locally |offline )?(?:with |using )?(?:moves)?[: ]+(.+)",q):
        # Keep open-ended games and other engines available if no replay was requested.
        if re.match(r"^(?:left|right|down|up|reset|quit)\b",m[1]):
            return 361, {"project":_one(names,"Game Forge project"),"actions":_game_actions(m[1],session=True)}
    if m := re.fullmatch(rf"(?:save|checkpoint) (?:my )?(?:progress (?:on|in) )?level (\d+) (?:of|in|for) {PROJECT}"
                         r" (?:with|after) (?:the )?(?:moves[: ]+)?(.+)",q):
        return 390, {"project":_one(names,"Game Forge project"),"level":_int(m[1],1,100,"a level number")-1,
                     "actions":_game_actions(m[2],session=False)}
    if re.fullmatch(rf"(?:restore|validate|upgrade|migrate) {PROJECT} (?:from|with|and) (?:my |the |this )?(?:save|save file|source)",q):
        game,save = _pair(names,"files, the Game Forge project followed by its save")
        return 390, {"project":game,"save":save}
    if m := re.fullmatch(r"(?:check|analyze|review|measure|compare|recommend|choose) (?:the |my |a )?"
                         r"(4k gameplay|uhd gameplay|gameplay frame times|frame pacing|gpu timing consistency|"
                         r"graphics preset|best graphics preset)(?: (?:using|in|from|with) (?:my |the |these |this )?"
                         r"(?:timing runs|timings|frame data|recording|source))? (?:against|for|at) (?:a )?"
                         r"(\d+)\s*(?:hz|fps)(?: target)?",q):
        key = m[1]
        n = (362 if "gameplay" in key and "frame" not in key else 370 if "gpu" in key else
             371 if "preset" in key else 363)
        return n, {"recording":_one(names,"game timing JSON file"),"target_hz":_int(m[2],24,600,"a display rate")}
    if m := re.fullmatch(rf"(validate|verify|check|analyze|measure|review) (?:the |my |this )?"
                         rf"(?:game )?replay( efficiency| path| scores)? (?:with|against|for|in|from) {PROJECT}"
                         r"(?: (?:and|using) (?:my |the )?(?:replay file|input log|source))?",q):
        project,replay = _pair(names,"files, the Game Forge project followed by the input log")
        n = 376 if m[2] in (" efficiency"," path") or m[1] in ("analyze","measure","review") else 373
        return n, {"project":project,"replay":replay}
    if m := re.fullmatch(r"(?:verify|validate|check|analyze) (?:the )?replay source (?:against|for) (?:the )?(?:game )?source",q):
        replay,project = _pair(names,"replay and project JSON files")
        return (376 if q.startswith("analyze") else 373), {"project":project,"replay":replay}
    return _map(raw,names) or _mods(raw,names,rights)


def _room(raw):
    match = re.fullmatch(r"(?:simulate|replay|test) (?:a |an |the )?(?:local |offline )"
                         r"(game room|multiplayer reconnect|multiplayer room) (?:with|for) (.+?) "
                         r"(?:on|across) (\d+) (?:spaces|cells|columns):\s*(.+)",raw,re.I)
    if not match:
        return None
    players = _pieces(match[2],4)
    roster = {p.casefold():p for p in players}
    if len(roster)!=len(players) or len(players)<2 or not all(re.fullmatch(NAME,p) for p in players):
        raise ActionError("Name two to four distinct local player seats.")
    history, active, left = [], set(), set()
    reconnect = False
    for row in _rows(match[4],256):
        item = _fixed(row,rf"({NAME}) (joins?|leaves?|(?:moves? )?(?:left|right)|closes?)",
                      "List the seat and one action for each event. The first seat closes the room.")
        player = roster.get(item[1].casefold())
        action = item[2].casefold().split()[-1].removesuffix("s")
        if not player or history and history[-1]["action"]=="close":
            raise ActionError("Only listed players may act, and no actions may follow the room closing.")
        if action=="join" and player not in active:
            reconnect |= player in left
            active.add(player)
        elif action=="leave" and player in active:
            active.remove(player)
            left.add(player)
        elif player not in active or action=="join" or action=="close" and player!=players[0]:
            raise ActionError("Use joined seats and let the room owner close the session.")
        history.append({"player":player,"action":action})
    if history[-1]["action"]!="close" or set(players)!=active|left:
        raise ActionError("Each seat must join, and the owner must close the room at the end.")
    if match[1].casefold()=="multiplayer reconnect" and not reconnect:
        raise ActionError("Include a player leaving and joining again for a reconnect test.")
    return (368 if match[1].casefold()=="game room" else 391), {
        "players":players,"width":_int(match[3],4,20,"the board width"),"events":history}


def _loadout(raw):
    match = re.fullmatch(r"(?:choose|optimize|pick|recommend) (?:the |my |a )?(?:game )?loadout (?:from|using) "
                         r"(?:my )?permitted stats (?:version )?([\w.-]{1,40}) (?:with (?:a )?budget (?:of )?|for )(\d+)"
                         r"(?: points| coins)?:\s*(.+)",raw,re.I)
    if not match:
        return None
    slots = []
    for row in _rows(match[3],6):
        choices = []
        for option in re.split(" or ",row,flags=re.I):
            item = _fixed(option,r"([\w -]{1,40}?) costs? (\d+) (?:and )?scores? (\d+(?:\.\d{1,5})?)",
                          "List alternatives using ‘or’, with the cost and score of each, and separate slots with semicolons.")
            choices.append({"name":item[1],"cost":_int(item[2],0,100000,"an item cost"),"score":_num(item[3],0,100000,"an item score")})
        if len(choices)>6:
            raise ActionError("Choose up to six alternatives per slot.")
        slots.append(choices)
    budget = _int(match[2],1,100000,"a total budget")
    if len(slots)<2 or sum(min(x["cost"] for x in row) for row in slots)>budget:
        raise ActionError("Provide two to six slots that can fit within the budget.")
    return 377, {"version":match[1],"permitted":True,"budget":budget,"slots":slots}


def _drive(q):
    m = re.fullmatch(rf"(?:simulate (?:a |the )?(?:bicycle|vehicle)|{MAKE}(reusable) (?:driving|bicycle|vehicle) scenario) "
                     rf"with (?:a )?({N})\s*m wheelbase:\s*(.+)",q)
    if not m:
        return None
    controls = []
    for step in _rows(m[3],32):
        match = _fixed(step,rf"(throttle|brake) ({N})%(?: (?:and )?steer ([+-]?{N})%)? for (\d+) ticks?",
                       "Give a throttle or brake percentage, optional steering percentage and number of ticks.")
        value = {"ticks":_int(match[4],1,360,"a tick count"),match[1]:_num(match[2],0,100,"pedal percentage")/100}
        if match[3]:
            value["steer"] = _num(match[3],-100,100,"steering percentage")/100
        controls.append(value)
    if not 2<=sum(c["ticks"] for c in controls)<=1800 or not any(c.get("throttle",0)>0 for c in controls):
        raise ActionError("The simulation needs throttle input and 2 to 1,800 total ticks.")
    return (380 if m[1] else 375), {"wheelbase":_num(m[2],.5,5,"a wheelbase in metres"),"controls":controls}


def _movement(q):
    m = re.fullmatch(rf"(?:test|simulate|replay) (?:a |the )?(?:platformer|side[- ]view) (?:jump|movement|collision) "
                     rf"(?:on|in) (?:a )?({N}) (?:unit|tile) (?:stage|level) with (?:a )?({N}) (?:unit|tile) wall at (?:x=?)?({N}):\s*(.+)",q)
    if not m:
        return None
    width = _num(m[1],4,80,"a stage width")
    inputs = []
    for row in _rows(m[4],80):
        step = _fixed(row,r"(jump )?(left|right|still|wait) for (\d+) ticks?",
                      "Specify left, right or wait for each segment. Add jump before a direction when needed.")
        entry = {"axis":{"left":-1,"right":1}.get(step[2],0),"ticks":_int(step[3],1,240,"a tick count")}
        if step[1]:
            entry["jump"]=True
        inputs.append(entry)
    if sum(step["ticks"] for step in inputs)>1800:
        raise ActionError("Choose at most 1,800 controller ticks.")
    return 384, {"width":width,"height":_num(m[2],.1,2,"a wall height"),"wall":_num(m[3],1,width-1,"a wall position"),
                 "inputs":inputs}


def _behavior(q):
    m = re.fullmatch(rf"{MAKE}(?:npc|character) (?:behavior|behaviour|state machine) starting (?:in|at) ({NAME}):\s*"
                     r"(.+);\s*(?:events|test events) (.+)",q)
    if not m:
        return None
    states = [m[1]]
    transitions = []
    known = set()
    for line in _rows(m[2],128):
        entry = _fixed(line,rf"({NAME}) on ({NAME}) (?:goes to|to|->) ({NAME})",
                       "Give the current state, triggering event and destination for each rule.")
        a,trigger,b = entry.groups()
        if (a,trigger) in known:
            raise ActionError("Only one destination is allowed for each state and event.")
        known.add((a,trigger))
        transitions.append([a,trigger,b])
        for state in (a,b):
            if state not in states:
                states.append(state)
    events = _pieces(m[3],200)
    if not 2<=len(states)<=30 or not all(re.fullmatch(NAME,event) for event in events):
        raise ActionError("Describe two to thirty states and provide test events by name.")
    return 388, {"states":states,"initial":m[1],"transitions":transitions,"events":events}


def _grab(q):
    m = re.fullmatch(rf"(?:simulate|test|replay) (?:an? )?offline (?:vr|controller) grab at {XYZ} with radius ({N}):\s*(.+)",q)
    if not m:
        return None
    poses = []
    for row in _rows(m[5],240):
        key = _fixed(row,rf"(\d+)\s*ms (grip|hold|release|open) at {XYZ}",
                     "Supply increasing times in ms, grip or release, and a 3D controller position.")
        poses.append({"ms":_int(key[1],poses[-1]["ms"]+1 if poses else 0,60000,"the next timestamp"),
                      "grip":key[2] in ("grip","hold"),"xyz":_values(key.group(3,4,5),-5,5,"a hand position")})
    if len(poses)<2 or not any(p["grip"] for p in poses) or poses[-1]["grip"]:
        raise ActionError("Include a grip followed by a release for an offline grab test.")
    return 393, {"object":_values(m.group(1,2,3),-5,5,"a target position"),
                 "radius":_num(m[4],.02,.5,"a grab radius"),"poses":poses}


def _collectibles(raw):
    m = re.fullmatch(rf"{MAKE}(?:(garden|dusk|ice) )?(?:maze|puzzle) game {QUOTE} on (?:a |an )?(\d+)\s*(?:x|×|by)\s*(\d+)"
                     r"(?: grid)? with (?:pickups|collectibles) at (.+?)(?: (?:with |using )?seed (\d+))?",raw,re.I)
    if not m:
        return None
    side = _game_side(m[3],m[4])
    cells = []
    for target in re.split(r"(?:,?\s+and\s+|,\s*(?=\())",m[5]):
        point = _fixed(target,r"\((\d+),\s*(\d+)\)","Supply each collectible as an (x,y) grid cell.")
        pair = [_int(x,1,side-2,"an interior coordinate") for x in point.groups()]
        if pair in cells or pair in ([1,1],[side-2,side-2]) or all(c%2==0 for c in pair) or len(cells)>=12:
            raise ActionError("Choose up to twelve distinct open cells away from the start and exit.")
        cells.append(pair)
    return 396, {"title":_literal(m[2],64),"side":side,"theme":(m[1] or "garden").casefold(),
                 "levels":1,"genre":"puzzle","seed":_int(m[6] or 23,0,2**31-7,"a seed"),"collectibles":cells}


def parse(raw,names,kinds,consent,rights):
    q = raw.casefold()
    if not names:
        return (_room(raw) or _loadout(raw) or _drive(q) or _movement(q) or _behavior(q)
                or _grab(q) or _collectibles(raw.replace("“",'"').replace("”",'"')))
    if kinds=={"json"}:
        return _game_files(raw,names,rights)
    if kinds=={"json","wav"}:
        if m := re.fullmatch(r"(?:check|read|review) (?:my |the )?game status (?:at|for|on) level (\d+) "
                             r"(?:using|from) (?:my |this |the )?recorded (?:query|request) (?:in )?read[- ]only(?: mode)?",q):
            return 378, {"project":_one([n for n in names if _ext(n)=="json"],"Game Forge project"),
                         "speech":_one([n for n in names if _ext(n)=="wav"],"spoken query"),
                         "level":_int(m[1],1,100,"a level number")-1,"consent":_consent(consent),"read_only":True}
    return None
