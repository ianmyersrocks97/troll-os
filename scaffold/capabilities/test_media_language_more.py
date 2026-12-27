"""Owner-supplied settings through the same parser, private staging and delivery as a TEE job."""
from __future__ import annotations

import base64
import hashlib
import json
import zipfile

import pytest

from scaffold.capabilities import geometry, interactive, media
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.media_language import ActionError, parse
from scaffold.coordinator import operation_intent

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

TOOLS = {t.number:t for group in (geometry,interactive,media) for t in group.TOOLS}
PLATES = ["plate-0.png", "plate-1.png"]
MARKED = ["marked.mp4"]
SPEECH = ["speech.wav"]
PAIR = ["left.png","right.png"]
SCENES = [
    (260,"Create a reusable photo recipe at 208 by 176 with contrast 1.08, minimum contrast 8 and maximum clipping 75%",
     ["source.png"],{"recipe":{"version":1,"size":[208,176],"contrast":1.08,"min_contrast":8,"max_clip":.75}}),
    (264,"Make a parametric plate 84 by 42 by 6 mm with a 14 mm center hole",[],{"size":[84,42,6],"hole":14}),
    (265,"Draw an assembly drawing of Floor 120x70x4 mm at (0,0,0) and Support 40x20x30 mm at (10,8,4)",[],
     {"parts":[{"name":"Floor","origin":[0,0,0],"size":[120,70,4]},{"name":"Support","origin":[10,8,4],"size":[40,20,30]}]}),
    (269,"Ray trace a purple sphere of radius 0.85 at (0,0) and a gold sphere of radius 0.4 at (-1.2,0.7) at 200x130",[],
     {"spheres":[{"at":[0,0],"radius":.85,"color":"purple"},{"at":[-1.2,.7],"radius":.4,"color":"gold"}],"size":[200,130]}),
    (270,"Render a 6 by 3 by 5 m room with a blue bench 2.2 x 0.6 x 0.8 m centered at (2,0.3,2) at 200x140",[],
     {"room":[6,3,5],"furniture":[{"center":[2,.3,2],"size":[2.2,.6,.8],"color":"blue"}]}),
    (275,"Build a stereo point cloud from my photos with red, green, blue and gold markers, a 120 px focal length and a baseline of 3",
     PAIR,{"focal_px":120,"baseline":3,"left":"left.png","right":"right.png"}),
    (276,"Reconstruct Gaussian splats from my views with red, green, blue and gold markers, 100 px focal length, baseline 2 and a third camera at x=1",
     [*PAIR,"holdout.png"],{"holdout":"holdout.png","camera_x":1,"markers":["red","green","blue","gold"]}),
    (277,"TEE, make a plate 76 by 41 by 3.5 mm with an 8 mm central hole",[],
     {"brief":"plate 76 x 41 x 3.5 mm with 8 mm center hole"}),
    (279,"Simulate a spring slider with a 15 mm bore, a 14 mm rod, 0.15 mm tolerance, spring 4, load 1.1 and 7 mm travel",[],
     {"rod":14,"bore":15,"load":1.1,"tolerance":.15,"spring":4,"travel":7}),
    (280,"I own these assets, make a 3D prop kit with a red 60 cm crystal and a blue 1 m planter",[],
     {"rights":"owned","palette":["red","blue"],"props":[{"kind":"crystal","height":.6,"sides":6},{"kind":"planter","height":1.,"sides":6}]}),
    (281,"Animate a hinge at 15 fps: frame 0 at -35 degrees, frame 6 at 45 degrees and frame 15 at 0 degrees",[],
     {"fps":15,"keys":[[0,-35],[6,45],[15,0]]}),
    (283,"Retarget 2D motion to bone lengths 1.1 and 1.3 with anchor at (2,0): (0,0) (0,1) (1,2); (0,0) (0.5,1) (0.5,2)",[],
     {"anchor":[2,0],"lengths":[1.1,1.3],"motion":[[[0,0],[0,1],[1,2]],[[0,0],[.5,1],[.5,2]]]}),
    (284,"Rig a 2D puppet from body.png and arm.png with an arm pivot at (92,84) and angles -35, 5 and 40 degrees",
     ["arm.png","body.png"],{"body":"body.png","arm":"arm.png","angles":[-35,5,40],"pivot":[92,84]}),
    (286,"With my consent, track arm markers in the video using red shoulder, blue elbow and gold wrist",
     MARKED,{"markers":{"shoulder":"red","elbow":"blue","wrist":"gold"},"consent":True}),
    (287,"I consent, track face and hand markers in this clip with blue nose and gold fingertip",
     MARKED,{"markers":{"nose":"blue","fingertip":"gold"},"consent":True}),
    (296,"Track the red target in this video at depth 3 with a 160 pixel focal length",
     MARKED,{"markers":{"target":"red"},"depth":3,"focal_px":160}),
    (297,'With my consent, animate a pink speaking character from my audio at 10 fps: frames 0 to 30 "The sun is rising."',
     SPEECH,{"color":"pink","fps":10,"consent":True,"cues":[{"start":0,"end":30,"line":"The sun is rising."}]}),
    (298,"With my consent, animate a green reactive avatar from the recording at 12 fps: frames 0-5 neutral; 5-10 happy",
     SPEECH,{"color":"green","consent":True,"cues":[{"start":0,"end":5,"expression":"neutral"},{"start":5,"end":10,"expression":"happy"}]}),
    (299,"I own these images, animate a purple character across my backgrounds at 14 fps for 12 frames each",
     PLATES,{"color":"purple","frames":24,"rights":"owned","shots":[{"background":PLATES[0],"end":12},{"background":PLATES[1],"end":24}]}),
    (300,"I consent, I own these files, create a reusable gold avatar rig from speech and backgrounds at 12 fps with a cut at frame 6",
     [*SPEECH,*PLATES],{"color":"gold","rights":"owned","consent":True,"shots":[{"background":PLATES[0],"end":6},{"background":PLATES[1]}]}),
]

VIDEO = ["sample.mp4"]
VIDEOS = ["sample.mp4","other.mp4"]
VIEW = ["view.mp4"]
ANGLES = ["view.mp4","next.mp4"]
AUDIO = ["source.wav"]
PROGRAMS = [
    (318,'With my consent, dub this clip into Spanish with my approved translation: 0.1 to 1.9 "Hola."',VIDEO,
     {"language":"es","translation_approved":True,"consent":True,"cues":[{"start":.1,"end":1.9,"text":"Hola."}]}),
    (319,'I own these clips, make a blue promo from my clips at 320x180 with my approved headline "Fresh Angles"',VIDEOS,
     {"rights":"owned","color":"blue","headline":"Fresh Angles","approved_claims":["Fresh Angles"],"shots":[{"video":n} for n in VIDEOS]}),
    (320,'I own these clips, create a purple video series "Colour Study" from these clips at 320x180 with episode titles: "Motion"; "Quiet"',VIDEOS,
     {"series":"Colour Study","color":"purple","size":[320,180],"episodes":[{"video":VIDEOS[0],"title":"Motion"},{"video":VIDEOS[1],"title":"Quiet"}]}),
    (322,"I consent, save my mono PCM16 chunks as one WAV at 16 kHz",["one.pcm","two.pcm"],
     {"channels":1,"rate":16000,"pcm_chunks":["one.pcm","two.pcm"],"consent":True,"persist":True}),
    (328,"Write a MIDI note at 96 bpm: pitch 69 at beat 0 for 1 beat with velocity 86",[],
     {"notes":[[69,0,1,86]],"bpm":96}),
    (329,"Play a bell note at 108 bpm: 69 at beat 0.25 for 1.5 beats at velocity 78",[],
     {"notes":[[69,.25,1.5,78]],"instrument":"bell","bpm":108}),
    (337,'I consent, add audio descriptions for my recording in English: 0.2 to 2.9 "The light turns blue."',AUDIO,
     {"recording":"source.wav","language":"en-us","consent":True,"descriptions":[{"start":.2,"end":2.9,"text":"The light turns blue."}]}),
    (338,'I consent, I own this recording, match the pace of my recording with a stock voice for timing only: sample "The local garden opens in the morning."; preview "See you at dawn."',AUDIO,
     {"audio":"source.wav","sample_words":"The local garden opens in the morning.","preview":"See you at dawn.","rights":"owned","consent":True,"grant":"timing only"}),
    (339,'I own these files, make a podcast episode "Lantern Night" from my notes: "The exhibit includes five paper lanterns."',["notes.txt"],
     {"title":"Lantern Night","rights":"owned","sections":[{"source":"notes.txt","text":"The exhibit includes five paper lanterns."}]}),
    (342,"I consent, preview the recorded window from this clip from (8,8) to (168,90) for 15 frames",VIEW,
     {"consent":True,"preview":True,"window":[8,8,168,90],"stop_frame":15}),
    (346,"Check offline 4K encoding on this video against a 45 Mbps budget",["native.mp4"],
     {"uplink_mbps":45,"video":"native.mp4"}),
    (348,"Route my tracks to the master bus at -4 dB and -7 dB",["first.wav","second.wav"],
     {"inputs":{"track1":"first.wav","track2":"second.wav"},"routes":[{"source":"track1","bus":"master","gain_db":-4},{"source":"track2","bus":"master","gain_db":-7}]}),
    (350,"I consent, switch between my recorded angles by frame: frame 5 use camera 2; frame 14 use camera 1",ANGLES,
     {"sources":ANGLES,"events":[{"frame":5,"action":"auto","camera":1},{"frame":14,"action":"auto","camera":0}]}),
    (351,'Overlay animated lower thirds on this video: frames 3-16 "Studio update"',VIEW,
     {"alerts":[{"frame":3,"until":16,"text":"Studio update"}]}),
    (352,'I own these assets, draft a local post schedule for Workshop at 2030-02-11T18:00:00Z: "Lanterns tonight."',[],
     {"draft_only":True,"rights":"owned","account_alias":"Workshop","text":"Lanterns tonight.","at":"2030-02-11T18:00:00Z"}),
    (353,'Check chat messages for "giveaway"; "free coins": "Hello!"; "Free coins here."; "Giveaway"',[],
     {"messages":["Hello!","Free coins here.","Giveaway"],"rules":[{"name":"rule 1","phrase":"giveaway"},{"name":"rule 2","phrase":"free coins"}]}),
    (355,'Translate chat lines using my French phrasebook "Welcome" means "Bienvenue"; "See you" means "À bientôt": "Welcome"; "Maybe tomorrow"',[],
     {"language":"French","translations":[["Welcome","Bienvenue"],["See you","À bientôt"]],"messages":["Welcome","Maybe tomorrow"]}),
    (356,'Draft a chat reply to "When is the workshop?" using my approved replies: workshop = "Meet at noon."; artwork = "See the gallery."',[],
     {"question":"When is the workshop?","context":[{"tags":["workshop"],"answer":"Meet at noon."},{"tags":["artwork"],"answer":"See the gallery."}]}),
    (357,'I own this clip, create vertical highlights from the clip at 144x256: 0.2 to 0.9 "First"; 1 to 1.8 "Next"',VIEW,
     {"rights":"owned","size":[144,256],"moments":[{"start":.2,"end":.9,"caption":"First"},{"start":1,"end":1.8,"caption":"Next"}]}),
    (358,'I consent, answer this active voice turn with a local avatar: when "Open the photo editor" say "Choose the photo tile."',["utterance.wav"],
     {"stop":False,"consent":True,"responses":[{"when":"Open the photo editor","say":"Choose the photo tile."}]}),
    (359,"With my consent, cut between these clips by motion: frame 4 hold camera 2; frame 12 release",ANGLES,
     {"sources":ANGLES,"consent":True,"events":[{"frame":4,"action":"manual","camera":1},{"frame":12,"action":"release"}]}),
    (360,'I own these assets, draft an offline posting plan for Lanterns and Studio at 2030-02-11T17:00:00-07:00: "Studio hours are changing."',[],
     {"draft_only":True,"rights":"owned","posts":[{"account_alias":n,"at":"2030-02-11T17:00:00-07:00","text":"Studio hours are changing."} for n in ("Lanterns","Studio")]}),
]


def test_spoken_quantities_in_quoted_content_stay_literal():
    number, data = parse('I own both clips, create a video series "Three D" from my clips at three hundred twenty by '
                         'one hundred eighty pixels with titles: "Four Seconds"; "Five Times"',VIDEOS)
    assert number==320 and data["series"]=="Three D" and data["size"]==[320,180]
    assert [row["title"] for row in data["episodes"]]==["Four Seconds","Five Times"]
    number, data = parse('Draft a chat reply to "Open in three D?" using approved replies: open = "Use 3D."',[])
    assert number==356 and data["question"]=="Open in three D?"


@pytest.mark.parametrize("prompt,names",[
    ('Dub this clip into French with my approved translation: 0 to 1 "Hello"',VIDEO),
    ('Make a gold promo from my clips with my approved headline "Show"',VIDEOS),
    ('I own these clips, make a video series "Days" from my clips with titles: "One"; "One"',VIDEOS),
    ("Save my mono PCM16 files as WAV at 16 kHz",["voice.pcm"]),
    ("Make a MIDI note at 120 bpm: 128 for 1 beat",[]),
    ("Play a bell note at 80 bpm: 69 for 90 beats",[]),
    ('I consent, add audio descriptions for this recording: 0-2 "First"; 1-3 "Second"',AUDIO),
    ('I consent, match the pace of my recording with a stock voice for timing only: sample "One."; preview "Two."',AUDIO),
    ('I own these files, make a podcast "Unverified" from my notes: "One"; "Two"',["notes.txt"]),
    ("Route my tracks to a master bus at +50 dB",AUDIO),
    ("I consent, switch between these clips: frame 5 use camera 3",ANGLES),
    ("I consent, cut between my clips by motion: frame 4 release",ANGLES),
    ('I own these assets, draft a local post schedule for Work and work at 2030-02-11T12:30:00Z: "Hi"',[]),
    ('I own these assets, draft a local post schedule for Work at 2030-02-30T14:00:00Z: "Hi"',[]),
    ('I own this clip, make captioned highlight clips from this video at 300x120: 1 to 2 "Short"',VIEW),
    ('I consent, answer this active voice turn with a local avatar: when "Hello" say "Yes"; when "Hello!" say "No"',SPEECH),
])
def test_invalid_program_settings_or_missing_grant(prompt,names):
    with pytest.raises(ActionError):
        parse(prompt,names)


@pytest.mark.parametrize("prompt,names",[
    ('I consent, dub this video into Spanish: 0-2 "Hola"',VIDEO),
    ('I own these clips, make a promo from my clips with headline "Show"',VIDEOS),
    ('Schedule this post on my live account at 12:30',[]),
    ('Read my private chat and reply automatically',[]),
    ('Turn on my camera and stream in 4K',[]),
    ('Open the microphone and record for ten minutes',[]),
    ('Write the rest of a famous recording as MIDI',[]),
    ('Generate a video using LTX from a promo',[]),
    ('Turn this note into a PDF',["notes.txt"]),
])
def test_unsupported_programs_are_not_inferred(prompt,names):
    assert parse(prompt,names) is None


GAME = ["game.json"]
FRAMES = ["frames.json"]
REPLAY = ["game.json","inputs.json"]
PLAY = [
    (361,"Play my game locally with moves: right, down, reset, left and quit", GAME,
     {"project":"game.json","actions":["right","down","reset","left","quit"]}),
    (362,"Check my 4K gameplay from this recording against 90 fps",FRAMES,
     {"recording":"frames.json","target_hz":90}),
    (363,"Review frame pacing from my timings against a 120 Hz target",FRAMES,{"recording":"frames.json","target_hz":120}),
    (368,"Simulate a local game room for Ink and Clay on 10 spaces: Ink joins; Clay joins; Clay moves right; Ink closes",[],
     {"width":10,"players":["Ink","Clay"],"events":[{"player":p,"action":a} for p,a in [("Ink","join"),("Clay","join"),("Clay","right"),("Ink","close")]]}),
    (370,"Measure GPU timing consistency from my timing runs against 110 fps",FRAMES,{"recording":"frames.json","target_hz":110}),
    (371,"Choose the best graphics preset from my timing runs for 80 fps",FRAMES,{"recording":"frames.json","target_hz":80}),
    (373,"Validate the replay inputs.json against game.json",REPLAY,{"project":"game.json","replay":"inputs.json"}),
    (374,'Make a custom map "Orchard Cut" for my game with par 48 from rows: ######### / #S......# / #..*....# / #.......# / #..#....# / #...!...# / #....*..# / #......G# / #########',GAME,
     {"project":"game.json"}),
    (375,"Simulate a bicycle with a 2.4 m wheelbase: throttle 65% for 60 ticks; throttle 45% steer -20% for 90 ticks; brake 100% for 60 ticks",[],
     {"wheelbase":2.4,"controls":[{"throttle":.65,"ticks":60},{"throttle":.45,"steer":-.2,"ticks":90},{"brake":1.,"ticks":60}]}),
    (376,"Analyze my replay efficiency for my game project using my input log",REPLAY,{"project":"game.json","replay":"inputs.json"}),
    (377,"Choose a game loadout from my permitted stats version Forest-2 with a budget of 9: Cap costs 2 scores 4 or Hood costs 5 scores 9; Boots cost 5 score 8 or Sandals cost 2 score 1",[],
     {"permitted":True,"version":"Forest-2","budget":9}),
    (378,"I consent, read my game status for level 2 using my recorded request in read-only mode",["command.wav","game.json"],
     {"read_only":True,"level":1,"consent":True,"project":"game.json","speech":"command.wav"}),
    (379,"I own this game, create a palette mod pack for my game: Sky sets background to blue; Glow after Sky sets player to gold",GAME,
     {"rights":"owned","mods":[{"name":"Sky","version":1,"palette":{"bg":"blue"}},{"name":"Glow","version":1,"palette":{"player":"gold"},"requires":["Sky"]}]}),
    (380,"Create a reusable driving scenario with a 2.8 m wheelbase: throttle 80% for 60 ticks; brake 20% steer 40% for 45 ticks",[],
     {"wheelbase":2.8,"controls":[{"throttle":.8,"ticks":60},{"brake":.2,"steer":.4,"ticks":45}]}),
    (384,"Simulate a platformer jump on a 10 unit stage with a 0.8 unit wall at x=3: right for 55 ticks; jump right for 120 ticks",[],
     {"width":10,"wall":3,"height":.8,"inputs":[{"ticks":55,"axis":1},{"ticks":120,"axis":1,"jump":True}]}),
    (388,"Build NPC behavior starting in idle: idle on greet goes to follow; follow on leave goes to idle; events greet, wait and leave",[],
     {"initial":"idle","states":["idle","follow"],"events":["greet","wait","leave"],"transitions":[["idle","greet","follow"],["follow","leave","idle"]]}),
    (390,"Upgrade game.json with v1.json",["v1.json","game.json"],{"project":"game.json","save":"v1.json"}),
    (391,"Replay an offline multiplayer reconnect for North and South on 12 cells: North joins; South joins; South leaves; South joins; North closes",[],
     {"players":["North","South"],"width":12,"events":[{"player":p,"action":a} for p,a in [("North","join"),("South","join"),("South","leave"),("South","join"),("North","close")]]}),
    (393,"Replay an offline VR grab at (0,1,0) with radius 0.3: 0 ms grip at (0,1,0); 80 ms hold at (0.3,1,0.2); 150 ms release at (0.3,1,0.2)",[],
     {"object":[0,1,0],"radius":.3,"poses":[{"ms":0,"xyz":[0,1,0],"grip":True},{"ms":80,"xyz":[.3,1,.2],"grip":True},{"ms":150,"xyz":[.3,1,.2],"grip":False}]}),
    (396,'Build an ice maze game "Cold Lanterns" on a 9x9 grid with collectibles at (3,1) and (5,3) using seed 58',[],
     {"title":"Cold Lanterns","side":9,"theme":"ice","collectibles":[[3,1],[5,3]],"seed":58}),
]


def test_owner_map_preserves_coordinates_and_save_actions():
    request = next(row for row in PLAY if row[0]==374)
    _,settings = parse(request[1],request[2])
    board = settings["map"]
    assert board["spawn"]==[1,1] and board["goal"]==[7,7] and board["name"]=="Orchard Cut"
    assert board["hazards"]==[[4,5]] and board["collectibles"]==[[3,2],[5,6]] and board["par_ticks"]==48
    assert [3,4] in board["walls"]
    assert parse("Save level 2 of my game after moves right 3 times then down",GAME)==(
        390,{"project":GAME[0],"level":1,"actions":["right","right","right","down"]})


@pytest.mark.parametrize("prompt,names",[
    ("Play my game locally with moves: right, left",GAME),
    ("Play my game locally with moves: right, quit, reset, quit",GAME),
    ("Save level 0 of this game after moves right and up",GAME),
    ("Check my 4K gameplay against 900 fps",FRAMES),
    ("Simulate a local game room for Ana and Max on 5 cells: Ana joins; Max joins; Max closes",[]),
    ("Simulate a local multiplayer reconnect for Ana and Max on 5 cells: Ana joins; Max joins; Ana closes",[]),
    ('Make a map "Trap" for my game with par 40: #### / #SS# / #.G# / ####',GAME),
    ("Read my game status at level 2 using my recorded query read-only",["command.wav","game.json"]),
    ("Apply a palette pack for the game: Sky sets wall to green; Sun sets player to gold",GAME),
    ("I own this game, apply a palette pack for my game: Sky after Sun sets wall to blue; Sun after Sky sets player to pink",GAME),
    ("Simulate a bicycle with a 2 m wheelbase: throttle 150% for 40 ticks",[]),
    ("Choose my loadout from my permitted stats version 2 for 4 points: Cap costs 5 scores 1; Boots cost 6 score 2",[]),
    ("Simulate a platformer jump on a 10 unit level with a 1 unit wall at 11: right for 40 ticks",[]),
    ("Build NPC behavior starting in idle: idle on see goes to flee; idle on see goes to follow; events see",[]),
    ("Test offline VR grab at (0,0,0) with radius 0.2: 5 ms grip at (0,0,0); 5 ms release at (0,0,0)",[]),
    ('Make an ice maze game "Map" on a 23 by 23 grid with pickups at (3,1)',[]),
    ('Make an ice maze game "Map" on a 9 by 9 grid with pickups at (1,1)',[]),
])
def test_unsafe_or_ambiguous_game_commands(prompt,names):
    with pytest.raises(ActionError):
        parse(prompt,names)


CASES = [*SCENES,*PROGRAMS,*PLAY]


@pytest.mark.parametrize("number,prompt,names,expected",CASES,ids=[f"HIVE-{n}" for n,*_ in CASES])
def test_owner_input_prompt_and_number_agree(number,prompt,names,expected):
    selected = list(names)
    key = f"HIVE-{number}"
    actual, settings = parse(prompt,selected)
    assert actual==number and expected.items()<=settings.items()
    assert selected==names
    body = {"input_files":[{"name":name,"b64":"AQ=="} for name in names]} if names else {}
    for request in (prompt,f"{key}: {prompt}"):
        proposal = operation_intent.prepare(request,body)
        assert proposal["action"]=="operation"
        assert proposal["params"]=={"key":key,"arguments":settings,"files":body.get("input_files",[]),"example":False}


def _inputs(number, names, path):
    """Make only synthetic attachments. Never pass a fixture's settings or grants to the parser."""
    if not names:
        return {}
    TOOLS[number].example(path)
    if number==297:
        from .media_audio import sound,write_sound
        import numpy as np
        # A three-second owner recording makes the explicit frame range portable between stock voices.
        audio,rate = sound(path,"speech.wav")
        assert len(audio)<=3*rate
        padded = np.pad(audio,((0,3*rate-len(audio)),(0,0)))
        write_sound(path,"padded.wav",padded,rate)
        (path/"speech.wav").write_bytes((path/"padded.wav").read_bytes())
    return {"input_files":[{"name":name,"b64":base64.b64encode((path/name).read_bytes()).decode()} for name in names]}


@pytest.mark.parametrize("number,prompt,names,expected",CASES,ids=[f"HIVE-{n}" for n,*_ in CASES])
def test_new_request_executes_through_coordinator(tmp_path,number,prompt,names,expected):
    fixture = tmp_path/"fixtures"
    fixture.mkdir()
    out = tmp_path/"out"
    out.mkdir()
    try:
        body = _inputs(number,names,fixture)
        before = {n:(fixture/n).read_bytes() for n in names}
        proposal = operation_intent.prepare(prompt,body)["params"]
        assert proposal["key"]==f"HIVE-{number}" and not proposal["example"]
        assert expected.items()<=proposal["arguments"].items()
        destination = operation_intent.run(proposal,out,lambda:False)
    except Blocked as missing:
        pytest.skip(str(missing))
    assert list(out.iterdir())==[destination] and destination.stem==f"hive-{number}" and destination.stat().st_size>0
    assert before=={n:(fixture/n).read_bytes() for n in names}
    if destination.suffix==".zip":
        with zipfile.ZipFile(destination) as archive:
            receipt = json.loads(archive.read("hive-result.json"))
            assert receipt["id"]==proposal["key"] and receipt["scope"]=="bounded"
            assert set(archive.namelist())=={"hive-result.json"}|{"results/"+n for n in receipt["files"]}
            for name,meta in receipt["files"].items():
                actual = archive.read("results/"+name)
                assert meta=={"bytes":len(actual),"sha256":hashlib.sha256(actual).hexdigest()}


@pytest.mark.parametrize("prompt,names",[
    ("Make a plate 20 by 10 by 1 mm with a 12 mm center hole",[]),
    ("Make a prop kit with a red 15 cm crystal and a blue 30 cm planter",[]),
    ("Render a 4x3x4 m room with a gold box 2x1x1 m at (0,0,0) at 200x140",[]),
    ("Simulate a slider with a 10 mm bore, a 10 mm rod, 0.2 mm tolerance, spring 2, load 1 and 3 mm travel",[]),
    ("Reconstruct a stereo point cloud from my images with red, blue and blue markers, 100 px focal length, baseline 2",PAIR),
    ("Animate a joint at 15 fps: frame 1 at 10 degrees, frame 2 at 30 degrees",[]),
    ("Rig a puppet with pivot at (45,20) and angles 0 and 120 degrees",PAIR),
    ("Track body markers in this video with red shoulder, blue elbow and gold wrist",MARKED),
    ("I consent, track body markers in this video with red shoulder, blue elbow and red wrist",MARKED),
    ("Animate a blue speaking avatar with this recording at 12 fps: 0-5 \"I consent\"",SPEECH),
    ("I consent, animate a blue reactive avatar with this recording at 12 fps: 0-5 happy; 4-6 sad",SPEECH),
    ("Create a reusable avatar rig from speech and backgrounds at 12 fps with a cut at frame 6",[*SPEECH,*PLATES]),
    ("I own these assets, animate a red avatar over my backgrounds at 12 fps for 70 frames each",PLATES),
])
def test_ambiguous_or_unauthorized_creation_is_refused(prompt,names):
    with pytest.raises(ActionError):
        parse(prompt,names)
