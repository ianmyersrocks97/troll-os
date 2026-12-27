"""Measure program AAC priming on the pinned Windows FFmpeg build using a synthetic pair only."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import soak_probe as soak
from wsl_media import need


def sha(data):
    return hashlib.sha256(data).hexdigest()


def compare(ts, mkv, samples):
    return (len(ts) == len(mkv) + samples*4 and samples == 1024 and len(mkv) >= 12*48000*4
            and ts[samples*4:] == mkv and ts[:4*1024] != mkv[:4*1024])


def run(root, windows):
    need(windows and root.resolve().is_relative_to(Path("D:/outputs")), "Use a Windows test folder on D:")
    os.environ.pop("FFREPORT", None)
    ff = [shutil.which("ffmpeg.exe"),"-nostdin","-v","error","-xerror","-n","-nostats"]
    probe = shutil.which("ffprobe.exe")
    opts = dict(cwd=root,stdin=sp.DEVNULL,creationflags=sp.BELOW_NORMAL_PRIORITY_CLASS,
                check=True,timeout=60,capture_output=True)
    args = soak.sender(12)
    pos = args.index("-re")
    need(args[pos:pos+3] == ["-re","-readrate_initial_burst","0"], "Unexpected rate policy")
    del args[pos:pos+3]
    frame = sp.run([*ff,*args],**opts)
    with (root/"control.ts").open("xb") as f:
        f.write(frame.stdout)
    measurements = []
    default, full = [], []
    for name in ("control.ts","mix.mkv"):
        f = root/name
        first = soak.mix.sha(f)
        pkt = sp.run([probe,"-v","error","-select_streams","a:0","-show_packets","-show_streams",
                      "-of","json",name], **opts)
        meta = json.loads(pkt.stdout)
        audio, = meta["streams"]
        need(not pkt.stderr and audio["channels"] == 2 and audio["sample_rate"] == "48000"
             and audio["codec_name"] == "aac", "Unexpected program")
        packets = meta["packets"]
        skip = [s["skip_samples"] for d in packets for s in d.get("side_data_list", [])
                if s["side_data_type"] == "Skip Samples"]
        for manual, store in ((False,default),(True,full)):
            flags = ["-flags2:a","+skip_manual"] if manual else []
            m = sp.run([*ff,*flags,"-threads:v","1","-i",name,"-map","0:a:0",
                        "-c:a","pcm_s16le","-f","s16le","pipe:1"], **opts)
            need(not m.stderr and len(m.stdout)%4 == 0, "Decode error")
            store.append(m.stdout)
        need(soak.mix.sha(f) == first, "Changed test copy")
        measurements.append(dict(file=name,file_sha256=first,packets=len(packets),skip=skip,
                                 first_pts=packets[0]["pts_time"],samples_default=len(default[-1])//4,
                                 default_sha256=sha(default[-1]),samples_all=len(full[-1])//4,
                                 including_priming_sha256=sha(full[-1])))
    a,b = default
    need(measurements[0]["skip"] == [] and measurements[1]["skip"] == [1024]
         and measurements[0]["packets"] == measurements[1]["packets"]
         and full[0] == full[1] == a and compare(a,b,1024), "AAC comparison changed")
    flips = []
    for index in (0,len(b)//2,len(b)-1):
        changed = bytearray(b)
        changed[index] ^= 1
        need(not compare(a,changed,1024), "Unobserved change")
        flips.append(index)
    need(not any(compare(a,b,k) for k in (0,1023,1025)) and not compare(a,b[:-4],1024),
         "Length controls")
    return dict(verified=True, files=measurements, lead_samples=1024, lead_ms=round(1024/48,6),
                checked_stereo_frames=len(b)//4, altered_bytes_rejected=flips,
                programs_identical_with_priming=True, inputs_unchanged=True,
                script_sha256=soak.mix.sha(Path(__file__)),sender_sha256=soak.mix.sha(HERE/"soak_probe.py"),
                ffmpeg=soak.mix.FF,ffprobe=soak.mix.PROBE,
                scope="Two muxers on one generated signal. The exact prefix is specific to these outputs.")


if __name__ == "__main__":
    need(sys.argv[1:]==["windows"], "Run only on the pinned Windows lab")
    soak.mix.main(run, __doc__)
