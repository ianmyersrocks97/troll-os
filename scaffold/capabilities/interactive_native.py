"""Compile the fixed HIVE maze player with a validated Game Forge board as inert embedded JSON.

Only the bundled Go source and fixed build flags reach the compiler. Imported projects
never supply source text, build hooks, environment variables, arguments or executable paths.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile

from .buildkit import isolated, offline_env
from .core import Blocked, confined
from .interactive_games import ACTIONS, moves, play, project, validated
from .media_base import checkpoint, number, rights, source, target

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MAX_BINARY = 8 << 20

# A single source file independent of all settings, including the title and level names.
PLAYER = r'''// HIVE Lantern Paths. Build with the game.json file next to main.go.
package main

import (
    "bufio"
    _ "embed"
    "encoding/json"
    "fmt"
    "os"
    "strings"
)

//go:embed game.json
var board []byte

type Cell [2]int
type Room struct {
    Name string
    Spawn, Goal Cell
    Walls, Hazards, Collectibles []Cell
}
type Game struct {
    Title string
    GridW int `json:"grid_w"`
    GridH int `json:"grid_h"`
    Levels []Room
    Palette map[string]string
}
type Player struct {
    game Game
    level, saved, caught, steps, blocks, resets int
    position Cell
    cells map[Cell]byte
    status string
    light byte
}

func (p *Player) enter() {
    room := p.game.Levels[p.level]
    p.position, p.status, p.caught = room.Spawn, "playing", 0
    p.cells = make(map[Cell]byte)
    for _, c := range room.Walls { p.cells[c] = '#' }
    for _, c := range room.Hazards { p.cells[c] = '!' }
    for _, c := range room.Collectibles { p.cells[c] = p.light }
    p.cells[room.Goal] = '>'
}

func (p *Player) step(key byte) {
    if key == 'q' { p.status = "closed"; return }
    if key == 'r' {
        p.resets++
        p.enter()
        return
    }
    if key == 'n' && p.status == "goal" {
        p.saved += p.caught
        p.level++
        p.enter()
        return
    }
    if p.status != "playing" { return }
    next := p.position
    switch key {
    case 'w': next[1]--
    case 's': next[1]++
    case 'a': next[0]--
    case 'd': next[0]++
    default: return
    }
    p.steps++
    if next[0] < 0 || next[0] >= p.game.GridW || next[1] < 0 || next[1] >= p.game.GridH || p.cells[next] == '#' {
        p.blocks++
        return
    }
    p.position = next
    switch p.cells[next] {
    case '!':
        p.status = "hazard"
    case '>':
        p.status = "goal"
        if p.level+1 == len(p.game.Levels) { p.status = "won" }
    case p.light:
        p.caught++
        delete(p.cells, next)
    }
}

func (p *Player) apply(line string) bool {
    commands := strings.ToLower(strings.TrimSpace(line))
    if len(commands) == 0 || len(commands) > 4096 || strings.Trim(commands, "wasdrnq") != "" {
        return false
    }
    for i := 0; i < len(commands) && p.status != "closed"; i++ {
        p.step(commands[i])
    }
    return true
}

func (p *Player) show() {
    room := p.game.Levels[p.level]
    fmt.Printf("\n%s    [%d/%d] %s    Lights %d/%d    Total %d\n", p.game.Title,
        p.level+1, len(p.game.Levels), room.Name, p.caught, len(room.Collectibles), p.saved+p.caught)
    border := "+" + strings.Repeat("-", p.game.GridW) + "+"
    fmt.Println(border)
    for y := 0; y < p.game.GridH; y++ {
        row := make([]byte, p.game.GridW)
        for x := range row {
            c := Cell{x,y}
            ch := p.cells[c]
            if ch == 0 { ch = '.' }
            if p.position == c { ch = '@' }
            row[x] = ch
        }
        fmt.Println("|" + string(row) + "|")
    }
    fmt.Println(border)
    switch p.status {
    case "won":
        fmt.Println("You won! R replays the last room. Q exits.")
    case "goal":
        fmt.Println("Beacon reached! N opens the next room. R replays this one.")
    case "hazard":
        fmt.Println("Caught in a hazard. R restarts this room.")
    default:
        fmt.Printf("@ You   %c Light   > Beacon   # Wall   ! Hazard\n", p.light)
    }
    fmt.Print("WASD + Enter to move, R reset, N next, Q quit > ")
}

func main() {
    p := Player{light: '*'}
    if json.Unmarshal(board, &p.game) != nil || len(p.game.Levels) == 0 {
        fmt.Fprintln(os.Stderr, "Invalid embedded board.")
        os.Exit(2)
    }
    switch p.game.Palette["bg"] {
    case "#101a35": p.light = '+'
    case "#e5f5ff": p.light = 'o'
    }
    p.enter()
    if len(os.Args) > 1 {
        if len(os.Args) != 3 || os.Args[1] != "--moves" || !p.apply(os.Args[2]) {
            fmt.Fprintln(os.Stderr, "Use --moves followed by up to 4096 WASDRNQ keys.")
            os.Exit(2)
        }
        json.NewEncoder(os.Stdout).Encode(map[string]any{
            "status": p.status, "level": p.level+1, "levels": len(p.game.Levels),
            "score": p.saved+p.caught, "position": p.position, "steps": p.steps,
            "blocked": p.blocks, "resets": p.resets,
        })
        return
    }
    fmt.Println("Collect lights and reach each beacon. Enter a move or a sequence such as SSDA.")
    scanner := bufio.NewScanner(os.Stdin)
    for p.status != "closed" {
        p.show()
        if !scanner.Scan() { break }
        if !p.apply(scanner.Text()) { fmt.Println("Use only WASD, R, N and Q.") }
    }
    fmt.Println("Thanks for playing.")
}
'''.encode("ascii")

_KEYS = {"up":"w","left":"a","down":"s","right":"d"}
_FIELDS = {"schema_version","title","genre","grid_w","grid_h","levels","palette","controls","description","notes"}
_ROOM_FIELDS = {"id","name","spawn","goal","walls","hazards","collectibles","par_ticks"}


def _json(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",",":"))+"\n").encode("ascii")


def _hash(payload):
    return hashlib.sha256(payload).hexdigest()


def _unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError("Use distinct fields in a Game Forge project.")
        result[key]=value
    return result


def _platform(data):
    host="windows" if os.name=="nt" else "linux" if sys.platform.startswith("linux") else ""
    requested=data.get("target","host")
    if requested not in ("host","windows","linux"):
        raise ValueError("Choose the current Windows or Linux host for a native build.")
    if not host or requested not in ("host",host):
        raise Blocked("Native games must be built and play-tested on the selected Windows or Linux host.")
    return host


def _board(data,root):
    """Validate before preparing a compiler environment. Do not pass through arbitrary metadata."""
    if "project" in data:
        if set(data)-{"project","rights","target"}:
            raise ValueError("A project build takes just the selected JSON file, rights statement and optional host target.")
        rights(data)
        raw=json.loads(source(root,data["project"],(".json",),256<<10).read_text("utf-8"),object_pairs_hook=_unique)
        if (not isinstance(raw,dict) or set(raw)-_FIELDS or not isinstance(raw.get("levels"),list)
                or any(not isinstance(row,dict) or set(row)-_ROOM_FIELDS for row in raw["levels"])):
            raise ValueError("Select a Game Forge JSON project containing only supported data fields.")
        game=validated(raw)
    else:
        if set(data)-{"title","genre","theme","side","levels","seed","target"}:
            raise ValueError("Use a title, genre, theme, side, levels, seed and optional host target. No build settings or code.")
        game=project(data)
    number(len(game["levels"]),1,6,integer=True)
    for key in ("grid_w","grid_h"):
        number(game[key],4,21,integer=True)
    # Only these names are rendered by the terminal. Refuse control characters and markup.
    for label in [game["title"],*(level["name"] for level in game["levels"])]:
        if not label.isprintable() or not re.fullmatch(r"[\w .,'!?:()&+\-–—’]{1,80}",label):
            raise ValueError("Use short printable game and level titles without markup or terminal controls.")
    for level in game["levels"]:
        occupied=level["walls"]+level["collectibles"]+level["hazards"]+[level["spawn"],level["goal"]]
        if len(set(map(tuple,occupied)))!=len(occupied):
            raise ValueError("Choose distinct cells for all objects, the starting point and the beacon.")
    # These optional fields have no gameplay meaning and can contain private author notes.
    return {key:game[key] for key in ("schema_version","title","genre","grid_w","grid_h","levels","palette")}


def _winning_route(game):
    """Derive a safe replay in Python. The compiled player's final state must independently agree."""
    scores=[]
    rooms=[]
    for i,level in enumerate(game["levels"]):
        checkpoint()
        path=moves(game,i)
        outcome=play(game,path,index=i)[-1]
        if outcome["status"]!="won" or outcome["xy"]!=level["goal"]:
            raise ValueError("Every level needs a safe, reachable beacon.")
        rooms.append("".join(_KEYS[k] for k in path))
        scores.append(outcome["score"])
    start=game["levels"][0]["spawn"]
    blocked=next((_KEYS[k] for k in ACTIONS if play(game,[k])[-1]["xy"]==start),"")
    script=blocked+"r"+"n".join(rooms)
    expected={"level":len(rooms),"levels":len(rooms),"status":"won","score":sum(scores),"position":game["levels"][-1]["goal"],
              "blocked":len(blocked),"steps":sum(map(len,rooms))+len(blocked),"resets":1}
    return script,expected


def _compiler(host):
    paths=((Path("C:/Program Files/Go/bin/go.exe"),) if host=="windows" else (Path("/usr/bin/go"),Path("/usr/local/go/bin/go")))
    go=next((path for path in paths if path.is_file()),None)
    if go is None:
        raise Blocked("Install the locally approved Go SDK on this host before building native games.")
    return go


def _compile(host,board,script,expected,stage):
    compiler=_compiler(host)
    filename="lantern.exe" if host=="windows" else "lantern"
    with tempfile.TemporaryDirectory(dir=stage,prefix=".game-sdk-") as folder:
        work=Path(folder).resolve(strict=True)
        env=offline_env(work)
        env.update(GOWORK="off",GOENV="off",GOTOOLCHAIN="local",GOPROXY="off",GOSUMDB="off",
                   GOPATH=str(work/"gp"),GOCACHE=str(work/"cache"),GOTELEMETRY="off",
                   CGO_ENABLED="0",GO111MODULE="off",GOMAXPROCS="2")
        (work/"main.go").write_bytes(PLAYER)
        (work/"game.json").write_bytes(_json(board))
        output=work/filename
        built=isolated([compiler,"build","-p=2","-trimpath","-buildvcs=false","-ldflags=-s -w",
                        "-o",output,"main.go"],work,env,240)
        if built.returncode:
            raise Blocked("The host Go SDK could not compile the bundled game template offline.")
        checkpoint()
        binary=source(work,filename,max_bytes=MAX_BINARY).read_bytes()
        if not binary.startswith(b"MZ" if host=="windows" else b"\x7fELF"):
            raise ValueError("The host compiler did not produce a native executable.")
        def smoke(*args):
            checkpoint()
            if source(work,filename,max_bytes=MAX_BINARY).read_bytes()!=binary:
                raise ValueError("The newly built game changed before the smoke test.")
            return isolated([output,*args],work,env,20)
        opened=smoke()
        if (opened.returncode or b"WASD" not in opened.stdout or b"@" not in opened.stdout
                or board["title"].encode("utf-8") not in opened.stdout):
            raise ValueError("The terminal game did not show the expected opening board.")
        replay=smoke("--moves",script)
        if replay.returncode or json.loads(replay.stdout)!=expected:
            raise ValueError("The compiled game did not finish the independent winning replay.")
        if smoke("--moves","?").returncode!=2:
            raise ValueError("The native player did not refuse an invalid key.")
        return filename,binary


def _readme(filename,host):
    start=(".\\" if host=="windows" else "./")+filename
    return f"""HIVE | Lantern Paths | {host.title()} console game

Unpack the archive and open a terminal in that folder.
Inspect main.go and game.json first. Only run software you built yourself from reviewed files.
The executable is unsigned. It needs no installer, local server, network or additional assets.
On Linux, restore the executable bit if needed with chmod +x lantern.
Start the game with {start}

Use W A S D, then press Enter. A sequence of keys can be entered together.
You are @. Move through the maze, collect the lights and reach >.
Avoid ! and walls marked #. N advances after a goal. R restarts the room. Q exits.
The theme determines the light symbol. Garden uses *, ice uses o and dusk uses +.

The reproducible winning input and expected score are in replay.json.
Try {start} --moves followed by that key sequence.
game.json contains the embedded Game Forge layout. Editing it will not change the compiled player.
""".encode("ascii")


def _proof(host,filename,binary,board,script,expected):
    return {"version":1,"host":host,"player":filename,"binary_sha256":_hash(binary),"source_sha256":_hash(PLAYER),
            "project_sha256":_hash(_json(board)),"moves":script,"result":expected,"network":False,"signed":False}


def run(data,root):
    board=_board(data,root)
    host=_platform(data)
    script,expected=_winning_route(board)
    destination=target(root,"native-game.zip")
    filename,binary=_compile(host,board,script,expected,destination.parent)
    proof=_proof(host,filename,binary,board,script,expected)
    files={"README.txt":_readme(filename,host),"main.go":PLAYER,"game.json":_json(board),"replay.json":_json(proof),filename:binary}
    with zipfile.ZipFile(destination,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as archive:
        for name,content in files.items():
            checkpoint()
            entry=zipfile.ZipInfo(name)
            entry.create_system=3
            entry.external_attr=(0o100755 if name==filename else 0o100644)<<16
            archive.writestr(entry,content,compress_type=zipfile.ZIP_DEFLATED,compresslevel=3)
    return {"files":[destination.name],"binary_sha256":proof["binary_sha256"],"host":host,"won":expected["levels"]}


def verify(data,result,root):
    """Validate inert bytes only. A downloaded or modified game is never launched for verification."""
    if result["files"]!=["native-game.zip"]:
        return False
    board=_board(data,root)
    host=_platform(data)
    script,expected=_winning_route(board)
    filename="lantern.exe" if host=="windows" else "lantern"
    path=confined(root,"native-game.zip")
    with zipfile.ZipFile(path,"r") as archive:
        names=archive.namelist()
        if len(names)!=5 or set(names)!={"README.txt","main.go","game.json","replay.json",filename}:
            return False
        for entry in archive.infolist():
            if (not 0<entry.file_size<=(MAX_BINARY if entry.filename==filename else 256<<10)
                    or entry.external_attr>>16!=(0o100755 if entry.filename==filename else 0o100644)):
                return False
        if (archive.read("main.go")!=PLAYER or archive.read("game.json")!=_json(board)
                or archive.read("README.txt")!=_readme(filename,host)):
            return False
        checkpoint()
        binary=archive.read(filename)
        proof=_proof(host,filename,binary,board,script,expected)
        return (binary.startswith(b"MZ" if host=="windows" else b"\x7fELF")
                and result["binary_sha256"]==proof["binary_sha256"] and result["host"]==host
                and result["won"]==expected["levels"] and archive.read("replay.json")==_json(proof))
