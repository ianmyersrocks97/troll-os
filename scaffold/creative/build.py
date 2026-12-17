"""Private WO-11/12 acceptance fixture. Run with the W28 interpreter and -IB."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from scaffold.creative.voice import PIN, RECEIPT, narration, require, speak

BLENDER = Path("C:/Program Files/Blender Foundation/Blender 4.5/blender.exe")
TOOLS = {BLENDER:"72705e52bef8b8cf6a23459f82a37824d4fe1c1851050ec1ba028edba5e7a0dd",
         "ffmpeg":"05f4251bce9293c2ab492cb17ca7724a0ffd0d06c881ba2ee83b82a89c2fc740",
         "ffprobe":"51e0780cd881f83749b029ed716cbb841c2eac6289f418050f2f2961b158896b"}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def approved():
    return not any(os.path.lexists(p) for p in (ROOT/"STOP", ROOT/"ledger/overseer/STOP"))


def run(folder, executable, *args, timeout=150, guard=None):
    require(approved(), "STOP")
    binary = executable if isinstance(executable, Path) else Path(shutil.which(executable))
    require(binary.resolve() == binary and sha(binary) == TOOLS[executable], "tool drift")
    env = {k:v for k,v in os.environ.items() if k.upper() in ("SYSTEMROOT","WINDIR","SYSTEMDRIVE")}
    env.update(PATH=str(binary.parent)+r";C:\Windows\System32", BLENDER_USER_RESOURCES=str(folder),
               TMP=str(folder), TEMP=str(folder), PYTHONDONTWRITEBYTECODE="1")
    start = time.monotonic()
    with tempfile.TemporaryFile(dir=folder) as log:
        if guard:
            guard()
        with subprocess.Popen([binary,*args], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                              stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            try:
                while proc.poll() is None:
                    if guard:
                        guard()
                    require(approved() and time.monotonic()-start <= timeout, "stop or timeout")
                    time.sleep(.015 if guard else .1)
                if guard:
                    guard()
            except BaseException:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
                raise
        log.seek(0)
        output = log.read().decode(errors="replace")
    require(proc.returncode == 0, output[-900:])
    return output


def build():
    require(approved() and ROOT == Path.cwd() and sys.flags.isolated and sys.dont_write_bytecode
            and Path(sys.executable) == Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe"),
            "use W28 interpreter -IB at integration root")
    artifacts = ROOT/"artifacts"
    require(artifacts.resolve() == artifacts, "indirect staging")
    artifacts.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="notes-film-",dir=artifacts))
    print(folder, flush=True)
    # Never read an instruction or speech string from untrusted prose.
    try:
        narration(RECEIPT.read_bytes() + b" ")
    except ValueError:
        pass
    else:
        raise ValueError("forged event accepted")
    quiet = speak(folder, mute=True)
    require(not list(folder.iterdir()), "mute created output")
    audio = speak(folder)
    cancelled = speak(folder, interrupt=True)
    require(cancelled["duration_s"] < audio["duration_s"], "purge failed")
    blender = ["--background","--factory-startup","--disable-autoexec","--offline-mode"]
    script = ["-t","6","--python-exit-code","3","--python",HERE/"calendar_scene.py","--"]
    run(folder, BLENDER, *blender, *script, "create", folder)
    scene = folder/"deadline.blend"
    before = sha(scene)
    start = time.monotonic()
    run(folder, BLENDER, *blender, scene, *script, "render", folder)
    elapsed = time.monotonic()-start
    require(before == sha(scene), "reopen rewrote scene")
    frames = [folder/f"shot-{i}.png" for i in (1,50,106)]
    require(len({sha(p) for p in frames}) == 3, "duplicate shots")
    movie = folder/"notes.mp4"
    # Match the three camera cuts to the bound voice. The last wide view holds through the final sentence.
    args = []
    for image, seconds in zip([*frames, frames[0]], (2.5, 1.75, 1.75, 6), strict=True):
        args.extend(("-loop","1","-framerate","24","-t",str(seconds),"-i",image))
    run(folder,"ffmpeg","-nostdin","-loglevel","error","-n",*args,"-i",folder/"narration.wav",
        "-filter_complex","[0:v][1:v][2:v][3:v]concat=n=4:v=1:a=0,format=yuv420p[v]",
        "-map","[v]","-map","4:a","-c:v","libx264","-crf","17","-preset","fast","-threads","4",
        "-c:a","aac","-b:a","96k","-movflags","+faststart",movie)
    streams = json.loads(run(folder,"ffprobe","-v","error","-show_streams","-of","json",movie))["streams"]
    video, sound = streams
    require((video["codec_name"],video["width"],video["height"],video["nb_frames"]) == ("h264",1600,900,"288")
            and sound["codec_name"] == "aac" and abs(float(sound["duration"])-audio["duration_s"]) < .1
            and float(video["duration"]) >= float(sound["duration"]), "unexpected AV streams")
    run(folder,"ffmpeg","-nostdin","-v","error","-xerror","-i",movie,"-f","null","-")
    evidence = dict(orders=["Pantheon/WO-11","Pantheon/WO-12"], event=PIN, scope="private fixture",
                    origin="OBS", renderer="Blender 4.5.10 Cycles CPU, 6 threads", reopened=True,
                    seconds_render_and_reopen=elapsed, audio=audio, muted=quiet, interrupted=cancelled,
                    verified_frames=288, gpu_job=None, first_audible_sample=None,
                    checker_seat=None, release=None, tools={str(k):v for k,v in TOOLS.items()},
                    files={p.name:sha(p) for p in (scene, *frames, movie, folder/"narration.wav",folder/"interrupt.wav")},
                    source={p.name:sha(p) for p in (HERE/"calendar_scene.py", HERE/"voice.py", Path(__file__))})
    with (folder/"receipt.json").open("x",encoding="utf8") as out:
        json.dump(evidence,out,indent=2)
    print("Verified", movie, flush=True)


if __name__ == "__main__":
    build()
