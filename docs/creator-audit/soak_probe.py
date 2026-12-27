"""Finite Windows-only CPU recording test with generated signals and an in-memory transport.
No camera, user media, OBS frontend, GPU, public endpoint or T3 configuration changes.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import four_input as mix
import host_probe as host
from wsl_media import need

MONO = time.monotonic
CLOCK = host.utc


def media_graph(seconds):
    # Independent moving tiles, each with a distinct visual marker.
    c = []
    for i, color in enumerate(("red", "lime", "blue", "yellow")):
        c.append(f"testsrc2=size=640x360:rate=30:duration={seconds},hue=h={70*i},"
                 f"drawbox=x=260:y=120:w=120:h=120:c={color}:t=fill[v{i}]")
    c += ["[v0][v1]hstack[top]", "[v2][v3]hstack[bottom]", "[top][bottom]vstack[out0]"]
    for i, hz in enumerate(mix.FREQ):
        filt = f"sine=frequency={hz}:sample_rate=48000:duration={seconds}"
        if i >= 3:
            filt += f",asplit[in{i}]"
        c.append(filt+f"[out{i+2}]")
    c.append("[in3][in4]amix=inputs=2[out1]")
    return ";".join(c)


def sender(seconds):
    return ["-filter_threads", "2", "-progress", "pipe:2", "-stats_period", "1", "-re",
            "-readrate_initial_burst", "0", "-f", "lavfi", "-i", media_graph(seconds),
            "-t", str(seconds), "-map", "0", "-flags", "+global_header",
            "-c:v", "libx264", "-threads:v", "2", "-preset", "ultrafast", "-crf", "22",
            "-maxrate:v", "3300k", "-bufsize:v", "6600k", "-pix_fmt", "yuv420p", "-g", "60",
            "-c:a", "aac", "-threads:a", "1", "-ar", "48000", "-b:a", "112k", "-ac:a:0", "2",
            "-f", "tee", "[f=matroska]mix.mkv|"
            "[select=0,1:f=mpegts:bsfs/v=dump_extra=freq=keyframe:onfail=ignore]pipe:1"]


def decoder(live):
    # Map every stream on the pipe, then compare with only video plus program on disk.
    inputs = ["-analyzeduration", "1000000", "-f", "mpegts", "-i", "pipe:0", "-map", "0"] if live else [
        "-i", "mix.mkv", "-map", "0:v:0", "-map", "0:a:0"]
    return ["-filter_threads", "2", "-progress", "pipe:2", "-stats_period", "1",
            # Include priming at both decoders. The MKV skip flag is verified, never edited.
            "-threads:v", "2", "-flags2:a", "+skip_manual", "-hwaccel", "none", *inputs,
            "-fps_mode", "passthrough",
            "-vf", "scale=160:90:flags=area", "-pix_fmt", "rgb24", "-threads:v", "1",
            "-c:v", "rawvideo", "-c:a", "pcm_s16le", "-f", "streamhash", "-hash", "sha256", "pipe:1"]


def parse_hashes(data):
    lines = data.decode("ascii").splitlines()
    need(len(lines) == 2, "Expected exactly two streams on the program path")
    result = []
    for tag, line in zip(("0,v", "1,a"), lines):
        m = re.fullmatch(tag+r",SHA256=([0-9a-f]{64})", line)
        need(m, "Expected video and program sound")
        result.append(m[1])
    return result


def progress(handle, records, other, started):
    # Do not keep arbitrary FFmpeg diagnostic text in the shared measurements.
    for buf in handle:
        line = buf.decode("utf-8", errors="replace").strip()
        if re.fullmatch(r"frame=\s*\d+", line):
            records.append([round(MONO()-started, 3), int(line.split("=")[1])])
        elif not re.match(r"^(?:fps|stream_\d+_\d+_q|bitrate|total_size|out_time(?:_us|_ms)?|"
                          r"dup_frames|drop_frames|speed|progress)=", line):
            if line:
                other.append(line[:160])


def t3(ps, started):
    t = MONO()
    result = {"s": round(t-started, 3), "utc": CLOCK(), "owner": False, "page": False}
    try:
        listeners = [c for c in ps.net_connections(kind="tcp4")
                     if c.status == "LISTEN" and c.laddr.port == 3773]
        if len(listeners) == 1 and listeners[0].pid:
            exe = Path(ps.Process(listeners[0].pid).exe())
            if exe.resolve() == host.EXE.resolve():
                result["owner"] = True
                result["page"] = host.local_html("127.0.0.1") == {"http": 200, "html": True, "t3": True}
    except Exception as exc:
        result["error"] = type(exc).__name__
    return dict(result, seconds=round(MONO()-t, 3))


def cadence(series, seconds):
    need(len(series) >= seconds//3 and series[-1][1] == 30*seconds, "Missing output or wrong frame count")
    need(all(t2 >= t1 and 0 <= a <= b <= 30*seconds for (t1,a),(t2,b) in zip(series,series[1:])),
         "Progress moved backwards")
    stamps, last = [0], 0
    for t, f in series:
        if f > last:
            stamps.append(t)
            last = f
    gap = max(b-a for a,b in zip(stamps,stamps[1:]))
    return dict(samples=len(series), frames=last, first_advance=stamps[1],
                last_advance=stamps[-1], max_s_between_advances=round(gap,3),
                no_long_gap=gap <= 6.0)


def inspect_tracks(root, seconds, ff, probe):
    path = root/"mix.mkv"
    m = sp.run([probe, "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
               capture_output=True, timeout=45, check=True, stdin=sp.DEVNULL)
    need(not m.stderr, "Probe errors")
    info = json.loads(m.stdout)
    packets = sp.run([probe, "-v", "error", "-select_streams", "a:0", "-read_intervals", "%+0.25",
                      "-show_packets", "-of", "json", path], stdin=sp.DEVNULL, capture_output=True,
                     timeout=30, check=True)
    first = json.loads(packets.stdout)["packets"][0]
    markers = [(s["skip_samples"], s["discard_padding"]) for s in first.get("side_data_list", [])
               if s.get("side_data_type") == "Skip Samples"]
    need(not packets.stderr and markers == [(1024,0)] and first["pts_time"] == "-0.021000",
         "Review changes in program AAC timing before comparing samples")
    v, *a = info["streams"]
    need((v["codec_name"], v["width"], v["height"], v["avg_frame_rate"], v["pix_fmt"])
         == ("h264", 1280, 720, "30/1", "yuv420p"), "Video layout")
    need([x["channels"] for x in a] == [2,1,1,1,1,1] and
         all(x["codec_name"] == "aac" and x["sample_rate"] == "48000" for x in a), "Audio layout")
    span = float(info["format"]["duration"])
    need(abs(span-seconds) < .1, "Recording duration mismatch")
    checks = []
    for offset in [1, seconds//2, seconds-2]:
        window = []
        for idx, bus in enumerate(mix.BUS):
            for channel in range(a[idx]["channels"]):
                cmd = [*ff, "-filter_threads", "1", "-threads:v", "1", "-ss", str(offset), "-i", path,
                       "-t", "1.25", "-map", f"0:a:{idx}", "-af", f"pan=mono|c0=c{channel}",
                       "-f", "s16le", "pipe:1"]
                sample = sp.run(cmd, stdin=sp.DEVNULL, capture_output=True,
                                creationflags=sp.BELOW_NORMAL_PRIORITY_CLASS, timeout=30, check=True)
                need(not sample.stderr, "Audio decode")
                # Matroska seeks start on packet boundaries. Inspect 48,000 actual samples.
                samples = len(sample.stdout)//2
                need(48000 <= samples <= 64096, f"Unexpected seek sample length {samples}")
                window.append(dict(mix.check_bus(sample.stdout[:96000], 1, bus), available=samples))
        # Sample four spatial markers, independently of the live/replay hash comparison.
        cmd = [*ff, "-filter_threads", "1", "-threads:v", "1", "-ss", str(offset), "-i", path,
               "-map", "0:v:0", "-frames:v", "1", "-vf", "scale=160:90:flags=area",
               "-pix_fmt", "rgb24", "-threads:v", "1", "-f", "rawvideo", "pipe:1"]
        rgb = sp.run(cmd, stdin=sp.DEVNULL, capture_output=True,
                     creationflags=sp.BELOW_NORMAL_PRIORITY_CLASS, timeout=30, check=True)
        need(len(rgb.stdout) == 160*90*3 and not rgb.stderr, "Picture decode")
        points = [3*(y*160+x) for y in [22,67] for x in [40,120]]
        ids = "".join(mix.identify(rgb.stdout[i:i+3]) for i in points)
        need(ids == "ABCD", "Camera marker error")
        checks.append({"start_s": offset, "signals": window, "layout": ids})
    return {"seconds":span, "audio_streams":len(a), "rate":48000, "size":path.stat().st_size,
            "mkv_skip_samples":markers[0][0], "first_pts":first["pts_time"], "compare_includes_priming":True,
            "sampled":checks, "sha256":mix.sha(path)}


def finish(p):
    if p is not None:
        if p.poll() is None:
            p.terminate()
            p.wait(timeout=15)
        for f in (p.stdin, p.stdout, p.stderr):
            if f and not f.closed:
                f.close()


def drive(root, windows, seconds):
    ps = host.check_runtime()
    need(windows and root.resolve().is_relative_to(Path("D:/outputs")) and
         not (root/"mix.mkv").exists() and ps.virtual_memory().available >= 8 << 30,
         "Use a fresh private D:/outputs folder and leave 8 GiB RAM")
    os.environ.pop("FFREPORT", None)
    ff = [shutil.which("ffmpeg.exe"), "-nostdin", "-loglevel", "error", "-xerror", "-nostats", "-n"]
    probe = shutil.which("ffprobe.exe")
    need(mix.sha(Path(ff[0])) == mix.FF and mix.sha(Path(probe)) == mix.PROBE, "Media tool digest")
    options = dict(cwd=root, stderr=sp.PIPE, stdout=sp.PIPE, creationflags=sp.BELOW_NORMAL_PRIORITY_CLASS)
    tools = {f: mix.sha(HERE/f) for f in (Path(__file__).name,"four_input.py","host_probe.py",
                                         "media_probe.py","wsl_media.py")}
    p = q = None
    threads, send, take, errors, checks = [], [], [], [], []
    period = 15 if seconds == 1800 else 3
    stamp, started = CLOCK(), MONO()
    due = 0
    try:
        p = sp.Popen([*ff, *sender(seconds)], stdin=sp.DEVNULL, **options)
        q = sp.Popen([*ff, *decoder(True)], stdin=p.stdout, **options)
        p.stdout.close()
        for proc, vec in [(p, send), (q, take)]:
            a = threading.Thread(target=progress, args=(proc.stderr, vec, errors, started), daemon=True)
            a.start()
            threads.append(a)
        while p.poll() is None:
            elapsed = MONO()-started
            need(elapsed < seconds+120 and q.poll() is None, "Unexpected timing or early receiver exit")
            movie = root/"mix.mkv"
            need(shutil.disk_usage(root).free > 8 << 30 and
                 (not movie.exists() or movie.stat().st_size < 1400 << 20) and
                 ps.virtual_memory().available > 4 << 30, "Storage or memory guard")
            if elapsed >= due:
                sample = t3(ps, started)
                checks.append(sample)
                due += period
                if len(checks) == 1 or len(checks) % 4 == 0:
                    print(json.dumps({"progress_s":round(elapsed), "tx":send[-1:] or [], "rx":take[-1:] or [],
                                      "page":sample["page"]}), file=sys.stderr, flush=True)
            time.sleep(.3)
        p.wait(timeout=12)
        q.wait(timeout=30)
        for a in threads:
            a.join(timeout=10)
        need(not any(t.is_alive() for t in threads), "Unfinished progress relay")
        if p.returncode or q.returncode or errors:
            print("Encoder/receiver diagnostic",p.returncode,q.returncode,errors[:3],file=sys.stderr)
            raise ValueError("Incomplete local stream")
        actual = parse_hashes(q.stdout.read())
        wall = round(MONO()-started,3)
        end_utc = CLOCK()
    finally:
        finish(p)
        finish(q)
    post = t3(ps, started)
    tx, rx = cadence(send,seconds), cadence(take,seconds)
    meta = inspect_tracks(root,seconds,ff,probe)
    replay = sp.run([*ff, *decoder(False)], stdin=sp.DEVNULL, timeout=max(90,seconds), **options)
    again = []
    import io
    progress(io.BytesIO(replay.stderr), again, errors, started)
    need(replay.returncode==0 and not errors and again and again[-1][1]==seconds*30,
         "File replay error or frame count changed")
    expected = parse_hashes(replay.stdout)
    need(meta["sha256"]==mix.sha(root/"mix.mkv"), "File changed during verification")
    matches = actual == expected
    t3ok = (len(checks) >= seconds//period and all(x["owner"] and x["page"] for x in checks+[post])
            and max(y["s"]-x["s"] for x,y in zip(checks, checks[1:]+[post])) <= period+6)
    passed = (tx["no_long_gap"] and rx["no_long_gap"] and matches and t3ok
              and seconds-1 <= wall <= seconds+10)
    return dict(verified=passed, requested_s=seconds, start=stamp, end=end_utc, wall_s=wall,
                sender=tx, receiver=rx, t3=checks, post=post, page_checks_met=t3ok, file=meta,
                program_live=actual, program_replay=expected, program_hashes_matched=matches,
                frames_replayed=again[-1][1], transfer=[send,take], scripts=tools,
                ffmpeg=mix.FF, ffprobe=mix.PROBE,
                scope="Generated 720p30, six tracks. MPEG-TS pipe, program stereo only. SHA-256 on every 160x90 RGB and PCM program sample. Local T3 page only.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", required=True, choices=["smoke","half-hour"])
    mode = ap.parse_args().run
    duration = 12 if mode == "smoke" else 1800
    sys.argv[1:] = ["windows"]
    flags = []
    def exercise(root, windows):
        r = drive(root,windows,duration)
        flags.append(r["verified"])
        return r
    mix.main(exercise)
    if flags != [True]:
        raise SystemExit(1)
