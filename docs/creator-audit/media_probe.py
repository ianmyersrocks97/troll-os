"""Exercise FFmpeg on synthetic footage only. Nonzero exit if a requested route fails."""
import argparse
import hashlib
import json
import platform
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

RATE = 30
SIZE = "1280x720"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def clean(s,root):
    return re.sub(r"0x[0-9a-fA-F]{6,}", "<addr>",s.replace(str(root),"<temp>"))[:450]


def run(*args):
    p = subprocess.run(list(map(str, args)), stdin=subprocess.DEVNULL, capture_output=True,
                       encoding="utf-8", errors="replace", timeout=120)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout or f"exit {p.returncode}")[-512:])
    return p.stdout


def ff(*args):
    return run("ffmpeg", "-v", "error", "-nostdin", "-n", "-filter_threads", 2, *args)


def inspect(path, video, audio, seconds):
    streams = json.loads(run("ffprobe", "-v", "error", "-count_frames", "-show_streams",
                             "-of", "json", path))["streams"]
    if [s["codec_name"] for s in streams] != [video, audio, audio]:
        raise ValueError("Wrong codecs or lost an audio track")
    frames = int(streams[0]["nb_read_frames"])
    if frames != RATE * seconds or any(s["sample_rate"] != "48000" or
            abs(float(s["duration"]) - seconds) > 0.05 for s in streams[1:]):
        raise ValueError("Frame count, sample rate or audio duration mismatch")
    ff("-xerror", "-i", path, "-map", "0:v:0", "-map", "0:a", "-f", "null", "-")
    # Decoding two distinct tones catches empty and duplicated track routing.
    hashes = []
    for track in (0, 1):
        samples = subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", str(path),
                    "-map", f"0:a:{track}", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60, check=True).stdout
        if len(samples) < 2 * 48000 * seconds - 2048 or not any(samples):
            raise ValueError("Empty or truncated audio")
        hashes.append(hashlib.sha256(samples).hexdigest())
    if hashes[0] == hashes[1]:
        raise ValueError("Duplicated audio")
    return dict(frames=frames, video=video, pixel_format=streams[0]["pix_fmt"],
                audio=audio, distinct_tracks=2, size=path.stat().st_size, decode="PASS")


def video_hash(path):
    return ff("-i", path, "-map", "0:v:0", "-c:v", "copy", "-f", "hash", "-hash", "sha256", "-").strip()


def exercise(folder, gpu=False, seconds=3):
    started = time.monotonic()
    records = {}
    header = dict(system=platform.system(), os_release=platform.release(), frame_size=SIZE,
                  fps=RATE, seconds=seconds, utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  ffmpeg=run("ffmpeg", "-version").splitlines()[0],
                  ffprobe=run("ffprobe", "-version").splitlines()[0])
    modes = [("libx264", "h264"), ("libx265", "hevc")]
    if gpu:
        modes += [("h264_nvenc", "h264"), ("hevc_nvenc", "hevc"), ("av1_nvenc", "av1")]
    for enc, codec in modes:
        row = records[enc] = {}
        src = folder / f"{enc}.mp4"
        hw = enc.endswith("_nvenc")
        opts = ["-gpu", "0", "-preset", "p4", "-b:v", "5M"] if hw else ["-preset", "ultrafast", "-threads", "2"]
        if enc == "libx265":
            opts += ["-x265-params", "pools=2:frame-threads=2:log-level=error"]
        try:
            ff("-f", "lavfi", "-i", f"testsrc2=size={SIZE}:rate={RATE}:duration={seconds}",
               "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={seconds}",
               "-f", "lavfi", "-i", f"sine=frequency=880:sample_rate=48000:duration={seconds}",
               "-map", "0:v:0", "-map", "1:a:0", "-map", "2:a:0",
               "-c:v", enc, *opts, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", src)
            row["encode"] = inspect(src, codec, "aac", seconds)
            if hw:
                ff("-xerror", "-hwaccel", "cuda", "-hwaccel_device", "0",
                   "-hwaccel_output_format", "cuda", "-i", src, "-map", "0:v:0",
                   "-vf", "hwdownload,format=nv12", "-f", "null", "-")
                row["cuda_decode"] = "PASS"
            if codec != "av1":
                mov = folder / f"{enc}-pcm.mov"
                ff("-i", src, "-map", "0:v:0", "-map", "0:a?", "-c:v", "copy",
                   "-c:a", "pcm_s24le", "-ar", "48000", mov)
                row["pcm_mov"] = inspect(mov, codec, "pcm_s24le", seconds)
                if video_hash(src) != video_hash(mov):
                    raise ValueError("Video payload changed in copy step")
                row["unchanged_video"] = True
                master = folder / f"{enc}-dnxhr.mov"
                ff("-i", src, "-map", "0:v:0", "-map", "0:a?", "-c:v", "dnxhd",
                   "-profile:v", "dnxhr_hqx", "-pix_fmt", "yuv422p10le", "-threads", "2",
                   "-c:a", "pcm_s24le", "-ar", "48000", master)
                row["mezzanine"] = inspect(master, "dnxhd", "pcm_s24le", seconds)
                delivery = folder / f"{enc}-delivery.mp4"
                ff("-i", master, "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264",
                   "-threads", "2", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                   "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", delivery)
                row["delivery"] = inspect(delivery, "h264", "aac", seconds)
            row["result"] = "PASS"
        except (ValueError, KeyError, OSError, RuntimeError, subprocess.SubprocessError) as error:
            row.update(result="FAIL", error=str(error).replace(str(folder), "<temp>")[:520])
    return dict(**header, results=records, wall_seconds=round(time.monotonic()-started, 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nvenc", action="store_true", help="also require GPU 0 NVENC and NVDEC")
    parser.add_argument("--seconds", choices=range(1, 11), type=int, default=3)
    parser.add_argument("--keep", type=Path, help="create a new directory and keep test clips")
    args = parser.parse_args()
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        parser.error("Both ffmpeg and ffprobe required")
    if args.keep:
        args.keep.mkdir(mode=0o700, exist_ok=False)
        report = exercise(args.keep, args.nvenc, args.seconds)
    else:
        with tempfile.TemporaryDirectory(prefix="hx-media-") as td:
            report = exercise(Path(td), args.nvenc, args.seconds)
    print(json.dumps(report, sort_keys=True))
    return 0 if all(r["result"] == "PASS" for r in report["results"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
