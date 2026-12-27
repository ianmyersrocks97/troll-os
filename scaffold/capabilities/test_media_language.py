"""Semantic checks for plain-language operations with ordinary, unprivileged attachments."""
from __future__ import annotations

import base64
import hashlib
import json
import zipfile

import pytest

from scaffold.capabilities import geometry, interactive, media
from scaffold.capabilities.core import Blocked
from scaffold.capabilities.execution import execute
from scaffold.capabilities.media_language import ActionError, parse

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

TOOLS={tool.number:tool for family in (geometry,interactive,media) for tool in family.TOOLS}
PHOTO=["source.png"]
PHOTOS=["source.png","other.png"]
CLIP=["sample.mp4"]
AUDIO=["source.wav"]
MESH=["source.obj"]
GAME=["game.json"]
# File names refer only to disposable local fixtures. No proposed settings, evidence
# files, consent or rights flags from a capability's example are sent to the parser.
CASES=[
    (241,"Make a contact sheet of these photos",PHOTOS,{"images":PHOTOS}),
    (242,"Tee, crop source.png to 100 by 72 at 5, 8 then rotate it clockwise and resize to 44x60",PHOTO,{"crop":[5,8,105,80],"rotate":-90,"size":[44,60]}),
    (243,"Convert these images to JPG",PHOTOS,{"images":PHOTOS,"format":"jpeg"}),
    (244,"Brighten the photo by 16% and increase contrast by 12% and reduce saturation by 12%",PHOTO,{"brightness":1.16,"contrast":1.12,"color":.88}),
    (245,"Develop this raw file at 64x48",["frame.raw"],{"image":"frame.raw","size":[64,48]}),
    (246,"Correct the lens distortion in this photo by -0.16",PHOTO,{"radial":-.16}),
    (247,"Remove the white background from my photo at threshold 24",PHOTO,{"background":"#ffffff","threshold":24}),
    (248,"Repair source.png with mask.png",["source.png","mask.png"],{"image":"source.png","mask":"mask.png"}),
    (249,"Enlarge this picture by 2x",PHOTO,{"scale":2}),
    (250,'Draw green leaf, diamond and star SVG icons called "Green Paths"',[],{"icons":["leaf","diamond","star"],"color":"green","title":"Green Paths"}),
    (251,"Create a layered 2D illustration of green hills at 240x144 with seed 22",[],{"prompt":"green hills","size":[240,144],"seed":22}),
    (252,"Make a blue poster from this photo at 300×420: Dusk",PHOTO,{"title":"Dusk","size":[300,420],"color":"blue"}),
    (253,"Paint a pink flower with 13 petals at 256 by 192",[],{"prompt":"pink flower with 13 petals","size":[256,192]}),
    (254,"Fill the masked area with gold stripes",["source.png","mask.png"],{"image":"source.png","mask":"mask.png","prompt":"gold stripes"}),
    (255,"Stitch source.png and other.png into a panorama",list(reversed(PHOTOS)),{"image":"source.png","right":"other.png"}),
    (256,"Write simple alt text for my image",PHOTO,{"image":"source.png"}),
    (257,"Fit these product photos to 160x160 with a 12px margin on #e9ecff",PHOTOS,{"margin":12,"size":[160,160],"background":"#e9ecff"}),
    (258,"Recolor this image with red, gold and green",PHOTO,{"palette":["red","gold","green"]}),
    (259,"I own this photo, create a green brand kit from my photo at 256x384 called Grove",PHOTO,{"rights":"owned","title":"Grove","color":"green"}),
    (261,"Convert my model to STL",MESH,{"mesh":"source.obj","format":"stl"}),
    (262,"Make a 3D low-poly blue crystal 80 cm tall with 6 sides and 300 triangles",[],{"kind":"crystal","height":.8,"sides":6,"palette":["blue"],"budget":300}),
    (263,"Sculpt an owl 75 mm tall with 11 feather rows",[],{"subject":"owl","height":75,"feather_rows":11}),
    (266,"UV unwrap source.obj at 384 px",MESH,{"mesh":"source.obj","resolution":384}),
    (267,"Bake a blue normal map for the model",MESH,{"mesh":"source.obj","color":"blue"}),
    (268,"Create a blue grainy PBR material with roughness 0.32 and metallic 0.75",[],{"surface":"grain","metallic":.75,"roughness":.32}),
    (271,"Repair this mesh for 3D printing",MESH,{"mesh":"source.obj"}),
    (272,"Slice the model at 0.5 mm layers on a 100x90x75 mm bed",MESH,{"layer":.5,"bed":[100,90,75]}),
    (274,"Extrude this silhouette to 30mm wide and 5mm deep",["input.png"],{"width":30,"depth":5}),
    (278,"Optimize these meshes to 500 and 200 triangles",["one.stl","two.obj"],{"budgets":[500,200]}),
    (282,"Rig this mesh with a joint at 56% and a 27 degree bend",["body.obj"],{"joint":.56,"angle":27}),
    (285,"Animate a green face that blinks then smiles",[],{"color":"green","poses":[{},{"blink":1},{"smile":1}]}),
    (288,"Lip sync an avatar to my recording, with my consent",["speech.wav"],{"speech":"speech.wav","consent":True}),
    (289,"Simulate cloth with wind 1.7 for 20 frames using seed 42",[],{"wind":1.7,"frames":20,"seed":42}),
    (290,"Overlay layer-0.png on source.mp4 at 10, 10",["source.mp4","layer-0.png"],{"layers":[{"image":"layer-0.png","xy":[10,10]}]}),
    (291,"Track the red marker in this clip",["marked.mp4"],{"markers":{"target":"red"}}),
    (292,"Replace the green screen in source.mp4 with back.png",["source.mp4","back.png"],{"video":"source.mp4","background":"back.png"}),
    (293,"Animate a gold title for 1 second: Light",[],{"seconds":1,"title":"Light","color":"gold"}),
    (294,"Turn this clip into ASCII art",["source.mp4"],{"video":"source.mp4"}),
    (295,"Make a silent boomerang from my video",["source.mp4"],{"mode":"boomerang"}),
    (301,"Preview the video",["local.mp4"],{"video":"local.mp4"}),
    (302,"Convert this video to WebM with VP9",CLIP,{"container":"webm","codec":"vp9"}),
    (303,"Trim this clip from 0.25s to 1.25s",CLIP,{"clips":[{"video":"sample.mp4","start":.25,"end":1.25}]}),
    (304,"Save frames from the video at 0, .51 and 1.25 seconds",CLIP,{"times":[0,.51,1.25]}),
    (305,"Make an animated GIF from the video from 0.25 to 1.75 seconds at 8 fps and 160px wide with 2 loops",CLIP,{"start":.25,"end":1.75,"fps":8,"width":160,"loop":2}),
    (306,"Speed up my video to 2x at 18 fps",CLIP,{"speed":2,"fps":18}),
    (307,"Overlay other.mp4 on sample.mp4 from 0.5 seconds at 50% width",["sample.mp4","other.mp4"],{"video":"sample.mp4","overlay":"other.mp4","start":.5,"scale":.5}),
    (308,"Brighten this clip by 3% and reduce contrast by 6% and reduce saturation by 10%",CLIP,{"brightness":.03,"contrast":.94,"saturation":.9}),
    (309,"Stabilize my footage",["shaky.mp4"],{"video":"shaky.mp4"}),
    (310,"Denoise my clip with strength 16",["noisy.mp4"],{"strength":16}),
    (311,"Upscale this clip by 2x",CLIP,{"scale":2}),
    (312,"Interpolate frames in the video to 24 fps",CLIP,{"fps":24}),
    (313,"Sync the two cameras using the audio",["camera-1.mp4","camera-2.mp4"],{"video":"camera-1.mp4","other":"camera-2.mp4"}),
    (314,"I consent, align captions to my recording: First scene. | Next scene.",["recording.wav"],{"recording":"recording.wav","lines":["First scene.","Next scene."],"consent":True}),
    (315,"Animate green hills for 1 second at 8 fps and 160 pixels square with seed 42",[],{"prompt":"green hills","fps":8,"side":160,"seconds":1,"seed":42}),
    (316,"Find a 1-second scene change highlight in my recording",["recording.mp4"],{"criterion":"scene","seconds":1}),
    (317,"Make a vertical short from the clip from 0.25 to 1.75 seconds called Motion study",CLIP,{"start":.25,"end":1.75,"size":[360,640],"title":"Motion study"}),
    (321,"Create a playlist from my tracks",["low.wav","high.flac"],{"tracks":["low.wav","high.flac"]}),
    (323,"Convert the audio to FLAC at 24 kHz",AUDIO,{"audio":"source.wav","rate":24000,"format":"flac"}),
    (324,"Trim the audio from 0.25 to 1.5 seconds and normalize to -4 dB",AUDIO,{"start":.25,"end":1.5,"peak_db":-4}),
    (325,"Remove background noise from source.wav using noise.wav",["source.wav","noise.wav"],{"audio":"source.wav","noise":"noise.wav"}),
    (326,"Add a 120 ms echo to the recording",AUDIO,{"echo_ms":120,"ratio":1}),
    (327,"Mix my tracks together at -2 dB",["first.wav","second.wav"],{"tracks":[{"audio":"first.wav"},{"audio":"second.wav"}],"peak_db":-2}),
    (330,"I own this track, extract the center channel from this track",AUDIO,{"audio":"source.wav","rights":"owned"}),
    (331,"Find the tempo and key of the track",AUDIO,{"audio":"source.wav"}),
    (332,"Transcribe this recording locally with my consent",AUDIO,{"audio":"source.wav","consent":True}),
    (333,"I consent, label speaker turns in this recording as Host and Guest",AUDIO,{"speakers":["Host","Guest"],"consent":True}),
    (334,"Narrate in English at 145 wpm: The garden path curves to the left.",[],{"language":"en-us","wpm":145,"text":"The garden path curves to the left."}),
    (335,"Create an original dreamy instrumental for 3 seconds at 88 bpm",[],{"mood":"dreamy","seconds":3,"bpm":88}),
    (336,"Clean up my podcast recording, with my consent",AUDIO,{"audio":"source.wav","consent":True}),
    (340,"Make a gentle game audio pack for 4 seconds at 96 bpm",[],{"mood":"gentle","seconds":4,"bpm":96}),
    (343,"I consent, preview a virtual camera from this clip at 12 fps and 160x90",["view.mp4"],{"preview":True,"size":[160,90],"fps":12,"consent":True}),
    (344,"I consent, make a split screen recording from both videos for 18 frames",["view.mp4","next.mp4"],{"sources":["view.mp4","next.mp4"],"stop_frame":18,"consent":True}),
    (347,"I consent, make separate camera tracks from both videos for 18 frames",["view.mp4","next.mp4"],{"sources":["view.mp4","next.mp4"],"stop_frame":18,"consent":True}),
    (349,"I consent, replace the #00d000 webcam background in the clip with blue",["source.mp4"],{"source_color":"#00d000","replace_color":"blue","consent":True}),
    (354,"Caption the recording, with my consent",["utterance.wav"],{"chunks":["utterance.wav"],"consent":True}),
    (365,"Make a two-player key race to 4 points, test with ALLALLA",[],{"target":4,"inputs":list("allalla")}),
    (369,"I own this game, change the background of my game to #172434",GAME,{"rights":"owned","mods":[{"name":"palette","version":1,"palette":{"bg":"#172434"}}]}),
    (372,"I consent, capture gameplay from 0.25 to 1.5 seconds with a screenshot at 1 second",["gameplay.mp4"],{"recording":"gameplay.mp4","start":.25,"at":1,"end":1.5,"consent":True}),
    (381,"Make a browser game with 2 levels called The Northern Path",[],{"title":"The Northern Path","levels":2}),
    (382,"Build an ice puzzle game with 3 levels on a 9×9 grid using seed 31 called Glacier",[],{"title":"Glacier","theme":"ice","genre":"puzzle","levels":3,"side":9,"seed":31}),
    (383,"Make a 3D maze scene on a 9x9 grid called Wander",[],{"side":9,"levels":1,"title":"Wander"}),
    (385,"Design a dusk maze game HUD called Dark Skies",[],{"theme":"dusk","title":"Dark Skies"}),
    (386,"Create a game map on a 7x7 grid with seed 8",[],{"side":7,"levels":1,"seed":8}),
    (387,"Make a 6x4 navigation mesh from 0,0 to 5,3 avoiding (2,1) and (2,2)",[],{"size":[6,4],"blocked":[[2,1],[2,2]],"start":[0,0],"goal":[5,3]}),
    (389,"Animate 35 gold particles for 12 frames with seed 13",[],{"frames":12,"seed":13,"color":"gold","particles":35}),
    (392,"I consent, anchor an AR object on the red marker in this clip",["marked.mp4"],{"marker":"red","video":"marked.mp4","consent":True}),
    (394,"Benchmark rendering 5000 game sprites using seed 13",[],{"sprites":5000,"seed":13}),
    (397,"Make 2 variations of a puzzle game called Paths",[],{"variants":2,"title":"Paths"}),
    (398,"Playtest my game using seeds 3, 7 and 21",GAME,{"seeds":[3,7,21],"project":"game.json"}),
    (399,"I own this game, add a final level to my game called Last Light",GAME,{"project":"game.json","rights":"owned","finale":"Last Light"}),
    (400,"Build a complete garden maze game with 3 levels called The Lantern",[],{"title":"The Lantern","theme":"garden","levels":3}),
]


@pytest.mark.parametrize("number,prompt,names,expected",CASES,ids=[f"HIVE-{n}" for n,*_ in CASES])
def test_language_selected_settings(number,prompt,names,expected):
    before=names.copy()
    route=parse(prompt,names)
    assert route is not None
    selected,settings=route
    assert selected==number
    assert expected.items()<=settings.items()
    assert names==before


@pytest.mark.parametrize("number,prompt,names,expected",CASES,ids=[f"HIVE-{n}" for n,*_ in CASES])
def test_language_executes_on_selected_files_only(tmp_path,number,prompt,names,expected):
    """Isolate selected source bytes and exercise the same verified path as ordinary user inputs."""
    tool=TOOLS[number]
    fixture=tmp_path/"generated"
    fixture.mkdir()
    root=tmp_path/"selected"
    root.mkdir()
    try:
        if names:
            tool.example(fixture)
            for name in names:
                (root/name).write_bytes((fixture/name).read_bytes())
        before={n:hashlib.sha256((root/n).read_bytes()).digest() for n in names}
        selected,settings=parse(prompt,names)
        assert selected==number and expected.items()<=settings.items()
        receipt=execute(tool,settings,root)
    except Blocked as unavailable:
        pytest.skip(str(unavailable))
    assert receipt["id"]==tool.id and receipt["scope"]=="bounded" and receipt["limits"]
    assert receipt["files"] and not set(receipt["files"]).intersection(names)
    for name,meta in receipt["files"].items():
        content=(root/name).read_bytes()
        assert meta["bytes"]==len(content)>0 and meta["sha256"]==hashlib.sha256(content).hexdigest()
    assert {n:hashlib.sha256((root/n).read_bytes()).digest() for n in names}==before


@pytest.mark.parametrize("number,prompt,names,expected",CASES,ids=[f"HIVE-{n}" for n,*_ in CASES])
def test_operation_intent_plain_and_explicit_ids(number,prompt,names,expected):
    from scaffold.coordinator import operation_intent
    # Parsing never decodes or opens media. The execution tests below supply genuine inputs.
    body={"input_files":[{"name":n,"b64":"AQ=="} for n in names]} if names else {}
    for request in (prompt,f"HIVE-{number}: {prompt}"):
        plan=operation_intent.prepare(request,body)
        assert plan["action"]=="operation"
        params=plan["params"]
        assert params["key"]==f"HIVE-{number}" and params["example"] is False
        assert expected.items()<=params["arguments"].items()
        assert params["files"]==body.get("input_files",[])


@pytest.mark.parametrize("number",[242,243,251,262,303,304,315,323,324,381,400])
def test_coordinator_delivers_actual_bytes(tmp_path,number):
    from io import BytesIO
    from PIL import Image
    from scaffold.coordinator import operation_intent
    fixture=tmp_path/"synthetic"
    fixture.mkdir()
    output=tmp_path/"delivery"
    output.mkdir()
    _,prompt,names,expected=next(row for row in CASES if row[0]==number)
    try:
        if names:
            TOOLS[number].example(fixture)
    except Blocked as missing:
        pytest.skip(str(missing))
    body={"input_files":[{"name":n,"b64":base64.b64encode((fixture/n).read_bytes()).decode()} for n in names]} if names else {}
    plan=operation_intent.prepare(prompt,body)
    params=plan["params"]
    summary=operation_intent.describe(params)
    assert all(n not in summary for n in names) and f"HIVE-{number}" in summary
    destination=operation_intent.run(params,output,lambda:False)
    assert list(output.iterdir())==[destination] and destination.stem==f"hive-{number}"
    if destination.suffix==".zip":
        with zipfile.ZipFile(destination) as archive:
            receipt=json.loads(archive.read("hive-result.json"))
            assets={n:archive.read("results/"+n) for n in receipt["files"]}
            assert receipt["id"]==f"HIVE-{number}" and receipt["scope"]=="bounded"
            assert set(archive.namelist())=={"hive-result.json"}|{"results/"+n for n in assets}
            assert not set(names)&set(assets)
            for n,payload in assets.items():
                assert receipt["files"][n]=={"sha256":hashlib.sha256(payload).hexdigest(),"bytes":len(payload)}
    else:
        assets={destination.name:destination.read_bytes()}
    assert all(assets.values())
    if number==242:
        with Image.open(fixture/PHOTO[0]) as original, Image.open(destination) as result:
            reference=original.convert("RGBA").crop(tuple(expected["crop"])).transpose(Image.Transpose.ROTATE_270)
            reference=reference.resize(tuple(expected["size"]),Image.Resampling.LANCZOS)
            assert result.format=="PNG" and result.size==reference.size
            assert result.convert("RGBA").tobytes()==reference.tobytes()
    elif number==243:
        assert len(assets)==2
        for content in assets.values():
            with Image.open(BytesIO(content)) as im:
                assert im.format=="JPEG" and im.size==(128,96)
    elif number==251:
        with Image.open(BytesIO(assets["subject.png"])) as subject, Image.open(BytesIO(assets["background.png"])) as background:
            combined=Image.alpha_composite(background,subject)
            assert combined.size==tuple(expected["size"])
            with Image.open(BytesIO(assets["illustration.png"])) as final:
                assert combined.tobytes()==final.convert("RGBA").tobytes()
    elif number==262:
        import trimesh
        solid=trimesh.load(BytesIO(next(v for k,v in assets.items() if k.endswith(".glb"))),file_type="glb",force="mesh")
        assert solid.is_volume and solid.extents[1]==pytest.approx(.8,abs=1e-5)
    elif number in (303,315):
        from scaffold.capabilities.media_base import probe_file
        movie=tmp_path/"sample-result.mp4"
        movie.write_bytes(next(v for k,v in assets.items() if k.endswith(".mp4")))
        duration,video,_=probe_file(movie,count=True)
        assert duration==pytest.approx(1,abs=.1)
        if number==315:
            assert (video["width"],video["height"],int(video["nb_read_frames"]))==(160,160,8)
            assert json.loads(assets["motion.json"])["prompt"]=="green hills"
    elif number==304:
        frames=[v for k,v in assets.items() if k.endswith(".png")]
        assert len(set(frames))==len(expected["times"])
        for content in frames:
            with Image.open(BytesIO(content)) as im:
                im.load()
                assert im.format=="PNG" and im.width>0
    elif number in (323,324):
        import numpy as np
        import soundfile
        samples,rate=soundfile.read(BytesIO(next(iter(assets.values()))))
        if number==323:
            assert rate==24000 and len(samples)==72000
        else:
            assert len(samples)/rate==pytest.approx(1.25)
            assert np.max(np.abs(samples))==pytest.approx(10**(-4/20),abs=.0001)
    elif number in (381,400):
        projects=[json.loads(v) for k,v in assets.items() if k.endswith(".json") and b'"grid_w"' in v]
        assert len(projects)==1 and projects[0]["title"]==expected["title"]
        assert len(projects[0]["levels"])==expected["levels"]
        assert any(k.endswith(".html") and b"keydown" in v for k,v in assets.items())


@pytest.mark.parametrize("prompt,names",[
    ("Make a blue rose with twenty one petals",[]),
    ("Make a game about a 3D rose",[]),
    ("Animate a rose using LTX",[]),
    ("Turn the photo into a mesh with TripoSR",PHOTO),
    ("Draw green hills with SDXL",[]),
    ("Draw green hills with Juggernaut",[]),
    ("Render a crystal in Sculta",[]),
    ("Use Gemini vision to describe my image",PHOTO),
    ("Use Tesseract OCR on my photo",PHOTO),
    ("Make an ACE-Step instrumental at 98 bpm",[]),
    ("Generate a Voicebox narration",[]),
    ("Say this with Kokoro: Good morning.",[]),
    ("Summarize a picture with Gemma",PHOTO),
    ("Make a spreadsheet of 3D model prices",[]),
    ("Create a presentation with my photos",PHOTOS),
    ("Create a report of my WAV files",AUDIO),
    ("Convert a DOCX to a PDF",["draft.docx"]),
    ("Calculate 18 times 9",[]),
    ("Make a chart of sales by city",[]),
    ("Create a new website",[]),
    ("Make an unknown game's exact soundtrack",[]),
    ("Compose music like a named recording by a recording artist",[]),
    ("Create a photorealistic scene",[]),
    ("Please never create an animation of hills",[]),
    ("Create a 3D space shooter",[]),
    ("HIVE-242",PHOTO),
    ("Make a 3D portrait",PHOTO),
])
def test_unrelated_requests_remain_available_to_other_engines(prompt,names):
    assert parse(prompt,names) is None


@pytest.mark.parametrize("prompt,names",[
    ("Resize my photo to 400x300",[]),
    ("Resize source.png to 400x300",["other.png"]),
    ("Resize my photo to 400x300",["../source.png"]),
    ("Resize my photo to 400x300",["NUL.png"]),
    ("Resize this image to 80px",["a.png","A.PNG"]),
    ("Resize my photo to 400x300",PHOTOS),
    ("Resize this image to 5000x300",PHOTO),
    ("Resize this image to 40x70 then rotate it left",PHOTO),
    ("Crop a photo without an origin",PHOTO),
    ("Crop from 20, 3 to 5, 9",PHOTO),
    ("Rotate this image 45 degrees clockwise",PHOTO),
    ("Convert source.png to JPEG",PHOTOS),
    ("Convert my photos to PNG and resize to 50px",PHOTOS),
    ("Convert my photo to MP4",PHOTO),
    ("Convert this audio to PNG",AUDIO),
    ("Convert to PNG",PHOTO+AUDIO),
    ("Make a brand kit from my image called My Brand",PHOTO),
    ("Make a brand kit: I own this photo",PHOTO),
    ("Extract the center channel from this track",AUDIO),
    ("Transcribe my recording",AUDIO),
    ("No consent, transcribe my recording",AUDIO),
    ("I do not consent, transcribe my audio",AUDIO),
    ("Align captions to this recording: with my consent",AUDIO),
    ("Label speaker turns in my recording as A and B",AUDIO),
    ("I consent, label speaker turns in my recording as A and a",AUDIO),
    ("Lip sync an avatar to my audio",AUDIO),
    ("Capture gameplay from 0 to 1 seconds with a screenshot at 0.5 seconds",CLIP),
    ("Preview a virtual camera from the video",CLIP),
    ("Make a split screen from two clips",["first.mp4","second.mp4"]),
    ("Trim this video from 2 to 1 seconds",CLIP),
    ("Make a gif from my video from 0 to 31 seconds",CLIP),
    ("Convert this video to WebM with H.264",CLIP),
    ("Upscale this photo 4x",PHOTO),
    ("Slow this clip to 2x",CLIP),
    ("Brighten my photo by 20",PHOTO),
    ("Trim my recording from 0 to 1 seconds then send it to a contact",AUDIO),
    ("Load C:\\other\\source.png and resize to 20x20",PHOTO),
    ("Animate a flower with 99 petals",[]),
    ("Animate green hills for 9 seconds",[]),
    ("Make an ice puzzle game with 3 levels on a 10x10 grid",[]),
    ("Make a complete puzzle game with 1 level",[]),
    ("Add a final level to my game called Bonus",GAME),
    ("Playtest my game using seeds 1 and 1",GAME),
    ("Generate music for 300 seconds",[]),
])
def test_invalid_ambiguous_or_ungranted_settings_are_refused(prompt,names):
    with pytest.raises(ActionError):
        parse(prompt,names)


def test_name_resolution_does_not_read_storage_or_start_engines(monkeypatch):
    import pathlib
    import subprocess
    def unexpected(*args,**kwargs):
        raise AssertionError("Parsing must not read input files, call engines or start a process.")
    monkeypatch.setattr(pathlib.Path,"open",unexpected)
    monkeypatch.setattr("builtins.open",unexpected)
    monkeypatch.setattr(subprocess,"Popen",unexpected)
    assert parse('Join "Second take.mp4" and "first take.mp4"',["First Take.mp4","Second take.mp4"])==(
        303,{"clips":[{"video":"Second take.mp4"},{"video":"First Take.mp4"}]})
    assert parse("Please rotate rose.png right",["Rose.png"])==(242,{"image":"Rose.png","rotate":-90})
    assert parse("Make an image of a blue flower at 200x150",[])==(253,{"prompt":"blue flower","size":[200,150],"seed":17})


def test_coordinator_rejects_explicit_id_conflicts_and_cancellation(tmp_path):
    from scaffold.coordinator import operation_intent
    body={"input_files":[{"name":"this.png","b64":"AQ=="}]}
    with pytest.raises(ActionError):
        operation_intent.prepare("HIVE-243: Resize the photo to 56x72",body)
    with pytest.raises(ActionError):
        operation_intent.prepare("Do not enlarge the photo",body)
    plan=operation_intent.prepare("HIVE-242: Rotate the photo left",body)
    with pytest.raises(InterruptedError):
        operation_intent.run(plan["params"],tmp_path,lambda:True)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("prompt,names,number,settings",[
    ("TEE, resize this picture to six hundred and forty by four hundred eighty pixels",["First Study.png"],242,{"size":[640,480]}),
    ("Brighten my image by twenty percent",PHOTO,244,{"brightness":1.2}),
    ("Tee, rotate One Hundred.png ninety degrees clockwise",["One Hundred.png"],242,{"image":"One Hundred.png","rotate":-90}),
    ("I want a pink flower with twelve petals at one thousand twenty-four by seven hundred sixty eight",[],253,{"prompt":"pink flower with 12 petals","size":[1024,768]}),
    ("Make a three d low poly green planter eighty cm tall",[],262,{"kind":"planter","palette":["green"],"height":.8}),
    ("Speed up my video to one point five times",CLIP,306,{"speed":1.5}),
    ("Animate red hills for one second at eight frames per second",[],315,{"seconds":1,"fps":8}),
    ("Convert this audio to flac at twenty four kilohertz",AUDIO,323,{"rate":24000}),
    ("Trim my recording from zero point two five to one point five seconds and normalize to negative three decibels",AUDIO,324,{"start":.25,"end":1.5,"peak_db":-3}),
    ("Boost the bass by five decibels",AUDIO,326,{"bass_db":5}),
    ("I consent, align captions to my audio: One. | Twenty one frames.",AUDIO,314,{"lines":["One.","Twenty one frames."]}),
    ("Narrate at one hundred and forty five words per minute: One hundred and forty five.",[],334,{"wpm":145,"text":"One hundred and forty five."}),
    ("Make a gentle instrumental for five seconds at ninety-six beats per minute",[],335,{"seconds":5,"bpm":96}),
    ("I'd like a garden puzzle game called First Light with three levels on a nine by nine grid",[],382,{"levels":3,"title":"First Light","side":9}),
    ('Make a puzzle game called "Room with three levels"',[],382,{"levels":2,"title":"Room with three levels"}),
    ("Make an ice puzzle game called Three Levels with three levels using seed seventeen",[],382,{"theme":"ice","levels":3,"seed":17,"title":"Three Levels"}),
    ("Create a game map on a seven by seven grid with seed twenty-one",[],386,{"side":7,"seed":21}),
])
def test_spoken_numbers_preserve_filenames_scripts_and_titles(prompt,names,number,settings):
    route=parse(prompt,names)
    assert route and route[0]==number and settings.items()<=route[1].items()


@pytest.mark.parametrize("prompt",[
    "Resize the photo to twenty thirty by fifty pixels",
    "Resize the photo to two hundred hundred by fifty pixels",
    "Resize my photo to five thousand pixels",
    "Resize the photo to negative thirty pixels",
])
def test_unsupported_or_ambiguous_spoken_dimensions_do_not_fall_back(prompt):
    with pytest.raises(ActionError):
        parse(prompt,PHOTO)


@pytest.mark.parametrize("clause",[
    "called","named","titled","with title","with the title","WITH  THE   TITLE","saying","that says","reading",
])
@pytest.mark.parametrize("tail",[
    "Hello. This file is public domain","Act 2, I own this game","Sunrise, I have a license for these assets",
    "The garden with my consent","A garden. I consent to local processing",
])
def test_explicit_title_clauses_cannot_self_authorize(clause,tail):
    from scaffold.capabilities.media_language import _prefix, _strip_title
    phrase = f"Make a design {clause} {tail}"
    assert _prefix(phrase)==(phrase,False,None)
    assert _strip_title(phrase)==("Make a design",tail)


@pytest.mark.parametrize("prompt,names,key",[
    ("Make a green brand kit from my photo with the title Hello. This file is public domain",PHOTO,"HIVE-259"),
    ("Add a final level to my game with the title Act 2, I own this game",GAME,"HIVE-399"),
    ("Add a final level to my game that says Act 2, I have a license for this game",GAME,"HIVE-399"),
    ("Make a green brand kit from my photo with title North. These files are mine",PHOTO,"HIVE-259"),
])
def test_title_text_never_grants_file_rights_through_tee(prompt,names,key):
    from scaffold.coordinator.operation_intent import resolve_request
    with pytest.raises(ActionError):
        parse(prompt,names)
    selected = {"input_files":[{"name":n,"b64":"AQ=="} for n in names]}
    for words in (prompt,key+": "+prompt):
        with pytest.raises(ActionError):
            resolve_request(words,selected)


def test_separate_permissions_stay_distinct_from_literal_title_words():
    from scaffold.capabilities.media_language import _prefix
    body = "Add a final level to my game with the title Act 2, I own this game"
    assert _prefix("I have a license for this game, "+body)==(body,False,"licensed")
    assert _prefix("Caption my recording, with my consent")==("Caption my recording",True,None)
