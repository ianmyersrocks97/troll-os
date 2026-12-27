"""Real local fixtures for all sixty media rows. The owner can repeat these without personal media."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from scaffold.capabilities.core import Blocked, confined
from scaffold.capabilities.media import TOOLS
from scaffold.capabilities.media_base import digest, ffmpeg, probe_file

BY_ID = {tool.number: tool for tool in TOOLS}


# A nonempty invalid request for each operation, independent of its common envelope.
BAD_OPTIONS = {
    241: {"tags": {"source.png": [False]}}, 242: {"crop": [2, 5, 15, 120]},
    243: {"images": ["source.png", "../outside.png"]}, 244: {"brightness": -1},
    245: {"size": [36, 34]}, 246: {"perspective": [1, 0]}, 247: {"threshold": 0},
    248: {"mask": "file:///outside.png"}, 249: {"scale": 8}, 250: {"icons": ["<script>"]},
    251: {"prompt": "unsupported scene"}, 252: {"bleed": -1}, 253: {"seed": True},
    254: {"prompt": "unsupported texture"}, 255: {"right": "other.png:stream"},
    256: {"subject": "Title\nforged line"}, 257: {"margin": 90}, 258: {"palette": ["red", "red"]},
    259: {"rights": "unconfirmed"}, 260: {"recipe": {"version": 2, "size": [16, 16]}},
    301: {"video": "https://invalid.example/sample.mp4"}, 302: {"codec": "h264"},
    303: {"clips": [{"video": "sample.mp4"}, {"video": "other.mp4", "start": 1, "end": .2}]},
    304: {"times": [.25, 3.]}, 305: {"loop": -1}, 306: {"speed": 0}, 307: {"start": -1},
    308: {"saturation": "2,invalid"}, 309: {"video": "C:/outside.mp4"},
    310: {"strength": 120}, 311: {"scale": 5000}, 312: {"fps": 12},
    313: {"other": "../camera-2.mp4"}, 314: {"consent": False}, 315: {"side": 641},
    316: {"criterion": "other"}, 317: {"size": [360, 120]}, 318: {"translation_approved": False},
    319: {"approved_claims": ["Different claim"]}, 320: {"rights": False},
    321: {"tracks": ["low.wav", "audio/../high.flac"]}, 322: {"persist": False},
    323: {"format": "unsupported"}, 324: {"end": .1}, 325: {"noise": "/network/noise.wav"},
    326: {"ratio": 0}, 327: {"tracks": [{"audio": "first.wav"}]}, 328: {"notes": [[128, 0, 1, 80]]},
    329: {"instrument": "external"}, 330: {"rights": False}, 331: {"audio": "source.wav:stream"},
    332: {"consent": False}, 333: {"speakers": ["Same", "Same"]},
    334: {"text": "<include file='outside'/>"}, 335: {"seconds": 800},
    336: {"consent": False}, 337: {"descriptions": [{"start": 0, "end": 3.5, "text": "overrun"}]},
    338: {"grant": ""}, 339: {"sections": [{"source": "notes.txt", "text": "Unsubstantiated claim."}]},
    340: {"mood": "unrecognized"},
}


@pytest.mark.parametrize("rate", [24, 29])
def test_interpolated_video_preserves_duration_and_every_presentation_time(tmp_path, rate):
    from fractions import Fraction
    from scaffold.capabilities.media_video import _uniform_timing
    tool=BY_ID[312]
    data={**tool.example(tmp_path), "fps":rate}
    result=tool.run(data,tmp_path)
    assert tool.verify(data,result,tmp_path)
    path=tmp_path/result["files"][0]
    duration,video,audio=probe_file(path,count=True)
    assert audio and abs(duration-2) <= .065
    assert int(video["nb_read_frames"]) == 2*rate
    assert Fraction(video["avg_frame_rate"]) == rate and float(video["duration"]) == 2
    assert _uniform_timing(path,2*rate,rate) and not _uniform_timing(path,2*rate,rate+1)
    assert not tool.verify(data,{**result,"fps":rate+1},tmp_path)


def test_interpolation_check_rejects_missing_last_duration_and_uneven_pts(tmp_path,monkeypatch):
    from scaffold.capabilities import media_video as module
    stream={"time_base":"1/24000","duration_ts":47000}
    rows=[{"best_effort_timestamp":1000*i} for i in range(48)]
    def probe(*args,**kwargs):
        assert kwargs["probe"]
        return json.dumps({"streams":[stream],"frames":rows}).encode()
    monkeypatch.setattr(module,"ffmpeg",probe)
    assert not module._uniform_timing(tmp_path/"clip.mp4",48,24)
    stream["duration_ts"]=48000
    assert module._uniform_timing(tmp_path/"clip.mp4",48,24)
    rows[23]["best_effort_timestamp"]+=1
    assert not module._uniform_timing(tmp_path/"clip.mp4",48,24)


def test_narration_identifies_the_selected_stock_voice(tmp_path):
    from scaffold.capabilities.media_audio import stock_engine, sound, RATE
    tool = BY_ID[334]
    data = {**tool.example(tmp_path), "engine":stock_engine()}
    try:
        result = tool.run(data,tmp_path)
    except Blocked as missing:
        pytest.skip(str(missing))
    samples,rate = sound(tmp_path,result["files"][0])
    assert samples.shape[1]==1 and rate==RATE and len(samples)>RATE//2
    assert result["engine"]==data["engine"] and tool.verify(data,result,tmp_path)
    other="espeak-ng" if stock_engine()=="sapi5" else "sapi5"
    assert not tool.verify(data, {**result,"engine":other},tmp_path)


def test_linux_narration_missing_pack_and_stop_never_fall_back_to_a_path_tool(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from scaffold.voice import tts,local_speech
    from scaffold.capabilities import media_audio
    from scaffold.capabilities.execution import execute
    calls=[]
    def interrupted(script,*,language,wpm,cancelled):
        assert language=="fr" and wpm==165 and not cancelled()
        calls.append(script)
        raise local_speech.SpeechUnavailable("Missing or cancelled.")
    def forbidden(*args,**kwargs):
        pytest.fail("The Linux stock voice must use the admitted speech helper.")
    monkeypatch.setattr(media_audio,"sys",SimpleNamespace(platform="linux"))
    monkeypatch.setattr(tts,"espeak_pcm",interrupted,raising=False)
    monkeypatch.setattr(media_audio,"_media_process",forbidden)
    data={"text":"Le jardin.","language":"fr","wpm":165}
    with pytest.raises(Blocked,match="eSpeak NG"):
        BY_ID[334].run(data,tmp_path)
    with pytest.raises(InterruptedError):
        execute(BY_ID[334],data,tmp_path,check=lambda:len(calls)>1)
    with pytest.raises(Blocked,match="SAPI5"):
        BY_ID[334].run({**data,"engine":"sapi5"},tmp_path)
    assert calls==[data["text"]]*2 and not _snapshot(tmp_path)


def test_media_inventory():
    assert len(TOOLS) == 60
    assert set(BY_ID) == set(BAD_OPTIONS) == set(range(241, 261)) | set(range(301, 341))
    assert all(t.aliases and t.scope == "bounded" and t.limits.strip() for t in TOOLS)


def _snapshot(root):
    return {path.name: digest(path) if path.is_file() else "unexpected directory" for path in root.iterdir()}


@pytest.mark.parametrize("tool", TOOLS, ids=lambda t: t.id)
def test_real_media_proof_and_rejections(tool, tmp_path):
    try:
        data = tool.example(tmp_path)
    except Blocked as missing:
        pytest.skip(f"Unavailable local fixture dependency: {missing}")
    before = _snapshot(tmp_path)
    original = copy.deepcopy(data)
    with pytest.raises(ValueError):
        tool.run({}, tmp_path)
    with pytest.raises(Blocked):
        tool.run({**data, "publish": True}, tmp_path)
    with pytest.raises((ValueError, FileNotFoundError, Blocked)):
        tool.run({**data, **BAD_OPTIONS[tool.number]}, tmp_path)
    assert _snapshot(tmp_path) == before
    try:
        result = tool.run(data, tmp_path)
    except Blocked as missing:
        pytest.skip(f"Unavailable local runtime: {missing}")
    assert data == original and json.dumps(result, allow_nan=False)
    assert tool.verify(data, result, tmp_path)
    files = result["files"]
    assert not set(before).intersection(files)
    assert _snapshot(tmp_path) == {**before, **result["sha256"]}
    for name in files:
        assert not Path(name).is_absolute() and confined(tmp_path, name).stat().st_size > 0
    withheld = copy.deepcopy(result)
    withheld["files"] = withheld["files"][1:]
    assert not tool.verify(data, withheld, tmp_path)
    with confined(tmp_path, files[0]).open("ab") as stream:
        stream.write(b"tamper")
    assert not tool.verify(data, result, tmp_path)


@pytest.mark.parametrize("n,flag", [(314, "consent"), (318, "consent"), (322, "consent"), (333, "consent"),
                                   (337, "consent"), (338, "consent"), (338, "clone"), (339, "rights")])
def test_consent_and_local_boundaries(tmp_path, n, flag):
    data = BY_ID[n].example(tmp_path)
    before = _snapshot(tmp_path)
    with pytest.raises(Blocked):
        BY_ID[n].run({**data, flag: flag == "clone"}, tmp_path)
    assert _snapshot(tmp_path) == before


def test_bad_later_input_and_occupied_output_leave_no_partial_batch(tmp_path):
    job = BY_ID[243]
    data = job.example(tmp_path)
    damaged = tmp_path / "truncated.png"
    damaged.write_bytes((tmp_path / "other.png").read_bytes()[:13])
    before = _snapshot(tmp_path)
    with pytest.raises((OSError, ValueError)):
        job.run({**data, "images": ["source.png", damaged.name]}, tmp_path)
    assert before == _snapshot(tmp_path)
    occupied = tmp_path / "converted-2.webp"
    occupied.write_bytes(b"do not replace")
    before = _snapshot(tmp_path)
    with pytest.raises(ValueError):
        job.run(data, tmp_path)
    assert before == _snapshot(tmp_path)


def test_encoded_source_and_receipt_must_agree(tmp_path):
    """Re-signing the wrong artifact is insufficient to satisfy independent semantic checks."""
    from PIL import Image
    job = BY_ID[242]
    data = job.example(tmp_path)
    result = job.run(data, tmp_path)
    name = result["files"][0]
    path = confined(tmp_path, name)
    with Image.open(path) as loaded:
        unexpected = loaded.crop((0, 0, 12, 12))
    unexpected.save(path)
    result["sha256"][name] = digest(path)
    assert not job.verify(data, result, tmp_path)


@pytest.mark.parametrize("container, codec", [("mp4", "h264"), ("mkv", "ffv1")])
def test_alternate_transcode_preserves_audio_and_timing(tmp_path, container, codec):
    job = BY_ID[302]
    data = {**job.example(tmp_path), "container": container, "codec": codec}
    result = job.run(data, tmp_path)
    assert job.verify(data, result, tmp_path)
    duration, video, audio = probe_file(confined(tmp_path, result["files"][0]), count=True)
    assert audio and video["codec_name"] == codec and abs(duration - 2) < .08
    assert int(video["nb_read_frames"]) == 24


def test_missing_encoder_is_blocked_without_fallback(tmp_path, monkeypatch):
    from scaffold.audio_pipeline import library
    monkeypatch.setattr(library, "find_ffmpeg_binary", lambda name: None)
    with pytest.raises(Blocked, match="ffmpeg"):
        ffmpeg("-version")
    assert not _snapshot(tmp_path)


@pytest.mark.parametrize("during_delivery", [False, True])
def test_stop_discards_staged_and_partly_moved_image_batch(tmp_path, during_delivery):
    from scaffold.capabilities.execution import cancelled, execute
    tool = BY_ID[243]
    data = tool.example(tmp_path)
    before = _snapshot(tmp_path)
    def check():
        if during_delivery:
            return (tmp_path / "converted-1.webp").exists()
        return any(tmp_path.glob(".media-*/converted-1.webp"))
    with pytest.raises(InterruptedError, match="Stopped"):
        execute(tool, data, tmp_path, check=check)
    assert not cancelled() and _snapshot(tmp_path) == before


def test_stop_reaps_active_ffmpeg_and_keeps_no_partial_file(tmp_path, monkeypatch):
    """Cancel during a real 20-second encoder wait. Only a private synthetic frame is produced."""
    import subprocess
    import time
    from scaffold.audio_pipeline.library import find_ffmpeg_binary
    from scaffold.capabilities import execution
    if not find_ffmpeg_binary("ffmpeg"):
        pytest.skip("The local FFmpeg runtime is unavailable.")
    calls = []
    original = subprocess.Popen
    def observed(*args, **kwargs):
        child = original(*args, **kwargs)
        calls.append((child, time.monotonic()))
        return child
    monkeypatch.setattr(subprocess, "Popen", observed)
    def check():
        return bool(calls and time.monotonic() - calls[0][1] >= .35)
    token = execution._CURRENT_STOP.set(check)
    try:
        with pytest.raises(InterruptedError, match="Stopped"):
            ffmpeg("-re", "-f", "lavfi", "-i", "color=c=black:s=16x16:r=2:d=20",
                   "-f", "null", "-", timeout=25)
    finally:
        execution._CURRENT_STOP.reset(token)
    assert len(calls) == 1 and calls[0][0].poll() is not None
    assert time.monotonic() - calls[0][1] < 4
    assert not _snapshot(tmp_path)


def test_stop_during_frame_generation_removes_temporary_directory(tmp_path):
    from PIL import Image
    from scaffold.capabilities import execution
    from scaffold.capabilities.media_video import _encode_frames
    frames = []
    def sequence():
        for number in range(100):
            frames.append(number)
            yield Image.new("RGB", (24, 24), "#754fe2")
    token = execution._CURRENT_STOP.set(lambda: len(frames) > 2)
    try:
        with pytest.raises(InterruptedError, match="Stopped"):
            _encode_frames(tmp_path, "unfinished.mp4", sequence(), 10)
    finally:
        execution._CURRENT_STOP.reset(token)
    assert frames == [0, 1, 2] and not _snapshot(tmp_path)


def test_invalid_recording_and_remote_playlist_cannot_launch_process(tmp_path, monkeypatch):
    from scaffold.audio_pipeline import library
    def forbidden(*args, **kwargs):
        pytest.fail("These remote or unsupported paths must be refused before decode.")
    monkeypatch.setattr(library, "run_external_media_tool", forbidden)
    for name in ("https://invalid.example/clip.mp4", "//invalid.example/clip.mp4", "../clip.mp4", "clip.m3u8"):
        with pytest.raises((ValueError, FileNotFoundError)):
            BY_ID[301].run({"video": name}, tmp_path)
    assert not _snapshot(tmp_path)


@pytest.mark.parametrize("settings", [{"color":.4},{"brightness":1,"contrast":1,"color":1},{"brightness":1.2,"contrast":1.3,"color":.5}])
def test_grayscale_adjustment_allows_noop_and_rejects_resigned_pixel_tamper(tmp_path,settings):
    from PIL import Image, ImageEnhance
    import numpy as np
    source=Image.fromarray(np.arange(256,dtype="uint8").reshape(16,16)).convert("RGBA")
    source.putpixel((7,8),(41,41,41,0))
    source.save(tmp_path/"gray.png")
    request={"image":"gray.png",**settings}
    job=BY_ID[244]
    result=job.run(request,tmp_path)
    assert job.verify(request,result,tmp_path)
    name=result["files"][0]
    path=tmp_path/name
    with Image.open(path) as image:
        actual=image.convert("RGBA")
    expected=ImageEnhance.Brightness(source).enhance(settings.get("brightness",1))
    expected=ImageEnhance.Contrast(expected).enhance(settings.get("contrast",1))
    expected=ImageEnhance.Color(expected).enhance(settings.get("color",1))
    assert actual.tobytes()==expected.tobytes()
    if settings.get("brightness",1)==1:
        assert actual.tobytes()==source.tobytes()
    for point,channel in [((0,0),0),((7,8),2),((11,12),3)]:
        wrong=actual.copy()
        pixel=list(wrong.getpixel(point))
        pixel[channel]^=1
        wrong.putpixel(point,tuple(pixel))
        wrong.save(path)
        result["sha256"][name]=digest(path)
        assert not job.verify(request,result,tmp_path)


def test_denoise_reference_is_a_bounded_supported_still(tmp_path):
    from PIL import Image
    job=BY_ID[310]
    data=job.example(tmp_path)
    result=job.run(data,tmp_path)
    assert job.verify(data,result,tmp_path)
    (tmp_path/"wrong.ext").write_bytes((tmp_path/data["reference"]).read_bytes())
    assert not job.verify({**data,"reference":"wrong.ext"},result,tmp_path)
    with Image.open(tmp_path/data["reference"]) as image:
        image.resize((2501,1600)).save(tmp_path/"over-limit.png")
    assert not job.verify({**data,"reference":"over-limit.png"},result,tmp_path)


@pytest.mark.parametrize("rate,channels",[(44100,1),(96000,2)])
def test_trim_normalizes_quiet_selection_in_job_only(tmp_path,monkeypatch,rate,channels):
    """A loud prefix and suffix must not affect the selected section's gain."""
    import math
    import numpy as np
    import soundfile
    import subprocess
    import tempfile
    samples=np.full((rate,channels),.7,dtype="float32")
    start,end=rate//4,rate*3//4
    samples[start:end,0]=.005*np.sin(2*math.pi*220*np.arange(end-start)/rate)
    if channels==2:
        samples[start:end,1]=-.5*samples[start:end,0]
    file=tmp_path/"quiet.wav"
    soundfile.write(file,samples,rate,subtype="PCM_16")
    original,_=soundfile.read(file,always_2d=True)
    before=digest(file)
    def forbidden(*args,**kwargs):
        pytest.fail("This bounded PCM edit does not require an external render.")
    new_directory=tempfile.TemporaryDirectory
    def scoped_directory(*args,**kwargs):
        assert Path(kwargs["dir"]).resolve().is_relative_to(tmp_path.resolve())
        return new_directory(*args,**kwargs)
    monkeypatch.setattr(subprocess,"Popen",forbidden)
    monkeypatch.setattr(tempfile,"TemporaryDirectory",scoped_directory)
    job=BY_ID[324]
    data={"audio":file.name,"start":.25,"end":.75,"peak_db":-3}
    result=job.run(data,tmp_path)
    assert job.verify(data,result,tmp_path)
    assert set(_snapshot(tmp_path))=={"quiet.wav","trimmed.wav"} and digest(file)==before
    clip=original[start:end]
    expected=clip*(10**(-3/20)/np.max(np.abs(clip)))
    output,sr=soundfile.read(tmp_path/"trimmed.wav",always_2d=True)
    assert sr==rate and output.shape==(end-start,channels)
    assert np.max(np.abs(output-expected))<.00004
    assert result["source_frames"]==[start,end]
    gains=[op["db"] for op in result["edit_list"] if op["op"]=="gain_db"]
    assert sum(gains)>42 and max(gains)<=36


def test_stop_after_audio_normalization_discards_render(tmp_path,monkeypatch):
    from scaffold.capabilities import media_audio
    from scaffold.capabilities.execution import execute
    job=BY_ID[324]
    data=job.example(tmp_path)
    before=_snapshot(tmp_path)
    normalized=media_audio.normalized
    stopped=False
    def cancel_after_normalize(*args):
        nonlocal stopped
        signal=normalized(*args)
        stopped=True
        return signal
    monkeypatch.setattr(media_audio,"normalized",cancel_after_normalize)
    with pytest.raises(InterruptedError):
        execute(job,data,tmp_path,check=lambda:stopped)
    assert _snapshot(tmp_path)==before


def test_stock_speech_96khz_resamples_before_local_recognition(tmp_path,monkeypatch):
    import io
    import wave
    import numpy as np
    from scaffold.voice import local_speech
    from scaffold.capabilities.media_audio import change_rate, sound, write_sound
    job=BY_ID[332]
    try:
        data=job.example(tmp_path)
    except Blocked as missing:
        pytest.skip(str(missing))
    samples,sr=sound(tmp_path,data["audio"])
    stereo=np.repeat(samples[:,:1],2,axis=1)
    recorded=change_rate(stereo,sr,96000)
    data["audio"]=write_sound(tmp_path,"stereo-96.wav",recorded,96000)
    observed=[]
    native=local_speech.transcribe_bytes
    def capture_header(audio,*args,**kwargs):
        with wave.open(io.BytesIO(audio),"rb") as stream:
            observed.append((stream.getframerate(),stream.getnchannels(),stream.getsampwidth(),stream.getnframes()))
        return native(audio,*args,**kwargs)
    monkeypatch.setattr(local_speech,"transcribe_bytes",capture_header)
    try:
        result=job.run(data,tmp_path)
    except Blocked as missing:
        pytest.skip(str(missing))
    assert len(observed)==1
    rate,channels,size,frames=observed[0]
    assert rate==local_speech.RATE and channels==1 and size==2
    assert abs(frames/rate-len(recorded)/96000)<=1/rate
    assert job.verify(data,result,tmp_path)
    assert result["text"].lower().strip(" .!")=="open the photo editor"


@pytest.mark.parametrize("number",[335,340])
def test_stop_in_real_score_renderer_surfaces_interruption(tmp_path,monkeypatch,number):
    from scaffold.creative import rose_studio
    from scaffold.capabilities.execution import execute
    create=rose_studio.create
    rendering=False
    def watch(*args,**kwargs):
        nonlocal rendering
        rendering=True
        return create(*args,**kwargs)
    monkeypatch.setattr(rose_studio,"create",watch)
    job=BY_ID[number]
    with pytest.raises(InterruptedError,match="Stopped"):
        execute(job,job.example(tmp_path),tmp_path,check=lambda:rendering)
    assert rendering and not _snapshot(tmp_path)


def test_studio_action_error_without_stop_is_preserved(tmp_path,monkeypatch):
    from scaffold.creative import rose_studio
    from scaffold.creative.design import ActionError
    def failure(*args,**kwargs):
        raise ActionError("Instrument failed.")
    monkeypatch.setattr(rose_studio,"create",failure)
    job=BY_ID[335]
    with pytest.raises(ActionError,match="Instrument failed"):
        job.run(job.example(tmp_path),tmp_path)
    assert not _snapshot(tmp_path)


def test_stop_reaps_native_speech_recognizer_before_publication(tmp_path,monkeypatch):
    """Cancel once the actual offline recognizer owns a live process and a PCM input pipe."""
    import contextlib
    import time
    from scaffold.capabilities import process_lease
    from scaffold.capabilities.execution import execute
    from scaffold.voice import local_speech
    job=BY_ID[332]
    try:
        data=job.example(tmp_path)
    except Blocked as missing:
        pytest.skip(str(missing))
    ready=local_speech.readiness()
    if not ready["ready"]:
        pytest.skip(ready["reason"])
    before=_snapshot(tmp_path)
    calls=[]
    launch=process_lease.launch
    @contextlib.contextmanager
    def observed(*args,**kwargs):
        with launch(*args,**kwargs) as process:
            if process.stdin is not None:
                calls.append((process,time.monotonic()))
            yield process
    monkeypatch.setattr(process_lease,"launch",observed)
    with pytest.raises(InterruptedError,match="Stopped"):
        execute(job,data,tmp_path,check=lambda:bool(calls))
    assert len(calls)==1 and calls[0][0].poll() is not None
    assert time.monotonic()-calls[0][1]<4 and _snapshot(tmp_path)==before
