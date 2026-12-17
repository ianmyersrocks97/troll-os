"""Read-only checker for an existing private render. No Blender, synthesis, output or model calls."""
from pathlib import Path
import json
import math
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scaffold.creative.build import ROOT, TOOLS, PIN, approved, require, sha
from scaffold.creative.voice import RECEIPT, narration


def check(name):
    require(re.fullmatch(r"notes-film-[a-z0-9_]{8}", name) and approved(), "invalid build")
    folder = ROOT/"artifacts"/name
    require(folder.resolve() == folder, "indirect staging")
    meta = folder/"receipt.json"
    require(meta.resolve() == meta and meta.stat().st_size < 16384, "receipt scope")
    record = json.loads(meta.read_bytes())
    require(record["event"] == PIN and record["audio"]["line"] == narration(RECEIPT.read_bytes()), "wrong event")
    expected = {"deadline.blend","shot-1.png","shot-50.png","shot-106.png","notes.mp4","narration.wav","interrupt.wav"}
    require(set(record["files"]) == expected, "wrong export")
    for entry in expected:
        path = folder/entry
        require(path.resolve() == path and path.is_file() and path.stat().st_size <= 16 << 20
                and sha(path) == record["files"][entry], "unexpected file")
    ffmpeg = Path(shutil.which("ffmpeg"))
    require(ffmpeg.resolve() == ffmpeg and sha(ffmpeg) == TOOLS["ffmpeg"], "decoder drift")

    def decode(source, *args):
        require(approved(), "STOP")
        demuxer = {".mp4":"mov", ".wav":"wav", ".png":"png_pipe"}[Path(source).suffix]
        return subprocess.check_output([ffmpeg,"-v","error","-nostdin","-xerror","-protocol_whitelist","file,pipe",
                                        "-f",demuxer,"-i",folder/source,*args,"pipe:1"], timeout=30,
                                       stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)

    def picture(source, timestamp):
        return decode(source,"-ss",str(timestamp),"-an","-frames:v","1","-vf","scale=320:180",
                      "-pix_fmt","rgb24","-f","rawvideo")

    errors = []
    for second, frame in ((1,1),(3,50),(5,106),(10,1)):
        actual = picture("notes.mp4",second)
        original = picture(f"shot-{frame}.png",0)
        require(len(actual) == len(original) == 320*180*3, "decoded frame size")
        error = sum(abs(x-y) for x,y in zip(original,actual,strict=True))/len(actual)
        require(error < 5, "wrong camera view")
        errors.append(round(error,3))

    def signal(source):
        return memoryview(decode(source,"-vn","-ar","8000","-ac","1","-t","12","-f","s16le")).cast("h")

    pcm, encoded = signal("narration.wav"), signal("notes.mp4")
    require(80000 < len(pcm) <= 96000 and abs(len(encoded)-len(pcm)) <= 800, "unexpected audio length")
    match = sum(a*b for a,b in zip(pcm,encoded))/math.sqrt(sum(a*a for a in pcm)*sum(b*b for b in encoded))
    require(match > .94, "dub mismatch")
    return dict(scope="local decode", event=record["audio"]["line"]["event"],
                frame_mean_absolute_errors=errors, narration_correlation=round(match,5))


if __name__ == "__main__":
    print(json.dumps(check(sys.argv[1])))
