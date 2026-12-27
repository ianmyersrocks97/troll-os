"""Selected synthetic files through TEE planning, approval, execution, and download."""
import base64
import io
import json
import zipfile

import pytest

from scaffold.coordinator.test_operation_intent import USER, client, job
from scaffold.v4_runtime.router import DirectRouter

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


@pytest.fixture(autouse=True)
def no_provider(monkeypatch):
    def unexpected(*args,**kwargs):
        raise AssertionError("A deterministic media request must not call a model router.")
    monkeypatch.setattr(DirectRouter,"_local_choice",unexpected)
    monkeypatch.setattr(DirectRouter,"_post_once",unexpected)


def attachment(name,content):
    return {"name":name,"b64":base64.b64encode(content).decode("ascii")}


def test_tee_spoken_image_dimensions_and_rotation_are_real_pixels(client):
    import numpy as np
    from PIL import Image
    source=Image.fromarray(np.arange(80*120*3,dtype="uint8").reshape(80,120,3))
    stream=io.BytesIO()
    source.save(stream,"PNG")
    file=attachment("Selected study.png",stream.getvalue())
    task,output=job(client,"TEE, rotate the picture ninety degrees clockwise and resize to sixty by ninety pixels",
                    input_files=[file],hidden=(file["name"],file["b64"]))
    assert "HIVE-242" in task["goal"]
    expected=source.convert("RGBA").transpose(Image.Transpose.ROTATE_270).resize((60,90),Image.Resampling.LANCZOS)
    with Image.open(io.BytesIO(output)) as result:
        assert result.format=="PNG" and result.size==(60,90)
        assert result.convert("RGBA").tobytes()==expected.tobytes()


def test_tee_explicit_id_preserves_the_owner_selected_audio_range(client):
    import numpy as np
    import soundfile
    rate=16000
    samples=np.full(rate,.4,dtype=float)
    samples[4000:12000]=.005*np.sin(2*np.pi*430*np.arange(8000)/rate)
    stream=io.BytesIO()
    soundfile.write(stream,samples,rate,format="WAV",subtype="PCM_16")
    file=attachment("Quiet sample.wav",stream.getvalue())
    task,output=job(client,"HIVE-324: Trim the audio from point two five to point seven five seconds and normalize to negative three decibels",
                    input_files=[file],hidden=(file["name"],file["b64"]))
    assert "HIVE-324" in task["goal"]
    result,actual=soundfile.read(io.BytesIO(output))
    assert actual==rate and len(result)==8000
    assert np.max(np.abs(result))==pytest.approx(10**(-3/20),abs=.00005)


def test_tee_actual_video_delivery_preserves_frame_rate_and_size(tmp_path,client):
    from PIL import Image
    from scaffold.capabilities.media_video import _fixture
    file=attachment("Short take.mp4",(tmp_path/_fixture(tmp_path,"fixture.mp4")).read_bytes())
    task,output=job(client,"Make a gif from my video from point two five to one point two five seconds at eight fps and ninety six pixels wide",
                    input_files=[file],hidden=(file["name"],file["b64"]))
    assert "HIVE-305" in task["goal"]
    with Image.open(io.BytesIO(output)) as result:
        assert result.format=="GIF" and result.width==96 and result.n_frames==8


def test_tee_downloadable_game_has_the_requested_title_theme_and_levels(client):
    title="The Winter Trail"
    task,output=job(client,f"Create an ice puzzle game with three levels on a nine by nine grid called {title}",hidden=(title,))
    assert "HIVE-382" in task["goal"]
    with zipfile.ZipFile(io.BytesIO(output)) as archive:
        receipt=json.loads(archive.read("hive-result.json"))
        assert receipt["id"]=="HIVE-382" and receipt["scope"]=="bounded"
        projects=[json.loads(archive.read(name)) for name in archive.namelist() if name.startswith("results/") and name.endswith(".json")]
        game=next(row for row in projects if "grid_w" in row)
        assert game["title"]==title and game["grid_w"]==game["grid_h"]==9 and len(game["levels"])==3
        assert game["palette"]["bg"]=="#e5f5ff"
        assert any(name.endswith(".html") and b"keydown" in archive.read(name) for name in archive.namelist())


def test_tee_chip8_offline_cartridge_and_resume_from_selected_save(client):
    from scaffold.capabilities import interactive_chip8 as chip
    task,output=job(client,"TEE, play a CHIP-8 game")
    assert "HIVE-367" in task["goal"]
    with zipfile.ZipFile(io.BytesIO(output)) as archive:
        assert archive.read("results/lumen-relay.html")==chip._page("")
        assert archive.read("results/lumen-save.json")==chip._save(chip._replay(""),"")
    prefix=chip.WIN[:7]
    current=chip._save(chip._replay(prefix),prefix)
    file=attachment("lumen-save.json",current)
    resumed,second=job(client,"Resume my Lumen Relay save",input_files=[file],hidden=(file["name"],file["b64"]))
    assert "HIVE-367" in resumed["goal"]
    with zipfile.ZipFile(io.BytesIO(second)) as archive:
        assert archive.read("results/lumen-relay.html")==chip._page(prefix)
        assert archive.read("results/lumen-next.json")==current
        assert "results/lumen-save.json" not in archive.namelist()


def test_tee_low_poly_model_uses_selected_height_and_palette(client):
    import trimesh
    task,output=job(client,"Make a three d low-poly blue crystal eighty cm tall with six sides")
    assert "HIVE-262" in task["goal"]
    with zipfile.ZipFile(io.BytesIO(output)) as archive:
        name=next(n for n in archive.namelist() if n.endswith(".glb"))
        model=trimesh.load(io.BytesIO(archive.read(name)),file_type="glb",force="mesh")
        assert model.is_volume and model.extents[1]==pytest.approx(.8,abs=.0001)
        assert list(model.visual.face_colors[0][:3])==[25,121,207]


def test_tee_fails_closed_on_unsupported_or_unapproved_edits(client):
    for prompt,name in [
        ("HIVE-242: Convert my image to PNG","input.jpg"),
        ("Rotate other.png ninety degrees left","input.png"),
        ("Resize this photo to forty by fifty and upload it","input.png"),
        ("Align captions to my audio: with my consent","input.wav"),
        ("Replace the red webcam background with blue","clip.mp4"),
        ("Mix the selected tracks","one.wav"),
        ("I do not consent, transcribe my audio","input.wav"),
    ]:
        response=client.post("/api/comp/intent/compose",headers=USER,json={"text":prompt,"input_files":[attachment(name,b"unread")]})
        assert response.status_code==400, (prompt,response.text[:180])
    assert not list(client.state_dir.rglob("plans/*.json"))
