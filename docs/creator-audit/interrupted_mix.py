"""Simulate loss of the end of a generated four-input MKV. No access to user recordings or devices."""
import datetime
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import four_input as mix
from wsl_media import need


def digest(buf):
    return hashlib.sha256(buf).hexdigest()


def decoded(path):
    stream = mix.raw(path, "-map", "0:v:0", "-fps_mode", "passthrough",
                     "-pix_fmt", "yuv420p", "-f", "framehash", "-hash", "sha256")
    frames = []
    for line in stream.decode("ascii").splitlines():
        if not line or line.startswith("#"):
            continue
        row = [entry.strip() for entry in line.split(",")]
        need(len(row) == 6 and row[0] == "0" and int(row[4]) == 1280 * 720 * 3 // 2
             and re.fullmatch("[0-9a-f]{64}", row[-1]), "Invalid decoded-frame hash")
        frames.append(row[-1])
    audio = [mix.raw(path, "-map", f"0:a:{i}", "-f", "s16le") for i in range(6)]
    return frames, audio


def packets(path):
    doc = json.loads(mix.run("ffprobe", "-v", "error", "-show_packets", "-show_streams",
                             "-show_entries", "packet=stream_index,data_hash:stream=codec_name,channels,sample_rate",
                             "-show_data_hash", "sha256", "-of", "json", path))
    streams = doc["streams"]
    need([s["codec_name"] for s in streams] == ["h264"] + ["aac"] * 6, "Codec or track loss")
    need([s["channels"] for s in streams[1:]] == [2, 1, 1, 1, 1, 1]
         and all(s["sample_rate"] == "48000" for s in streams[1:]), "Channel layout lost")
    groups = [[] for _ in streams]
    for packet in doc["packets"]:
        value = packet["data_hash"]
        need(re.fullmatch("SHA256:[0-9a-f]{64}", value), "Missing packet digest")
        groups[packet["stream_index"]].append(value)
    need(all(groups), "Empty stream")
    return groups


def compare(original, sample):
    full, original_audio, original_packets = original
    kept, audio, received_packets = sample
    need(len(full) == len(set(full)) == 180 and 0 < len(kept) < 180, "Unexpected frame count")
    need(len(audio) == len(original_audio) == 6 and len(received_packets) == len(original_packets) == 7,
         "Missing tracks")
    prefix = next((i for i, (a, b) in enumerate(zip(full, kept)) if a != b), len(kept))
    index = {value: i for i, value in enumerate(full)}
    positions = [index.get(f, -1) for f in kept]
    ordered = positions[0] == 0 and all(a < b for a, b in zip(positions, positions[1:]))
    same_audio = [len(b) > 0 and a.startswith(b) for a, b in zip(original_audio, audio)]
    same_packets = [bool(b) and a[:len(b)] == b for a, b in zip(original_packets, received_packets)]
    counts = [len(channel) // width for channel, width in zip(audio, [4, 2, 2, 2, 2, 2])]
    return dict(decoded_frames=len(kept), exact_leading_frames=prefix,
                last_original_index=positions[-1], present_in_order=ordered,
                video_prefix_unchanged=prefix == len(kept), audio_prefix_unchanged=same_audio,
                audio_samples_per_channel=counts, compressed_prefix_unchanged=same_packets,
                packet_counts=[len(seq) for seq in received_packets],
                shortest_decoded_audio_in_frame_units=min(counts) * 30 // 48000,
                decoded_frame_list_sha256=digest("".join(kept).encode("ascii")),
                decoded_audio_sha256=[digest(buf) for buf in audio])


def timeline(path, data):
    # Matroska often rounds timestamps to milliseconds. Use decoded PTS and
    # sample counts, not file length, advertised duration or audio packet count.
    doc = json.loads(mix.run("ffprobe", "-v", "error", "-threads", "2", "-show_frames",
                             "-show_entries", "frame=stream_index,best_effort_timestamp_time,nb_samples",
                             "-of", "json", path))
    return time_ranges(doc["frames"], data)


def time_ranges(rows, data):
    times = [[] for _ in range(7)]
    counts = [0] * 6
    for row in rows:
        index = row["stream_index"]
        need(0 <= index <= 6, "Unexpected track")
        begin = Fraction(row["best_effort_timestamp_time"])
        if index:
            count = row["nb_samples"]
            need(type(count) is int and count > 0, "Missing audio samples")
            counts[index - 1] += count
            duration = Fraction(count, 48000)
        else:
            duration = Fraction(1, 30)  # only this fixed test pattern
        track = times[index]
        need(not track or (track[-1][0] < begin and abs(track[-1][1] - begin) <= Fraction(2, 1000)),
             "Timestamp gap, overlap or reordering")
        track.append((begin, begin + duration))
    need(len(times[0]) == data["decoded_frames"] and all(times)
         and counts == data["audio_samples_per_channel"], "Decoder results disagree")
    first = max(t[0][0] for t in times)
    last = min(t[-1][1] for t in times)
    usable = [i for i, (start, end) in enumerate(times[0][:data["exact_leading_frames"]])
              if first <= start and end <= last]
    need(usable and usable == list(range(usable[0], usable[-1] + 1)), "No continuous overlap")
    return dict(start_ms=[round(float(t[0][0] * 1000), 3) for t in times],
                end_ms=[round(float(t[-1][1] * 1000), 3) for t in times],
                first_full_frame=usable[0], end_frame_exclusive=usable[-1] + 1,
                full_frames_with_all_audio=len(usable))


def negative_controls():
    source = ([str(i) for i in range(180)], [bytes([i]) * 8 for i in range(6)],
              [[i, i + 1] for i in range(7)])
    frames, audio, payload = source[0][:6], [a[:2] for a in source[1]], [p[:1] for p in source[2]]
    good = compare(source, (frames, audio, payload))
    need(good["present_in_order"] and good["video_prefix_unchanged"] and all(good["audio_prefix_unchanged"])
         and all(good["compressed_prefix_unchanged"]), "Control rejected")
    gap = compare(source, (frames[:3] + frames[4:], audio, payload))
    need(gap["exact_leading_frames"] == 3 and not gap["video_prefix_unchanged"] and gap["present_in_order"],
         "Missing picture not detected")
    for bad in (frames[:3] + ["unknown"], frames[::-1], frames + frames[-1:]):
        need(not compare(source, (bad, audio, payload))["present_in_order"], "Changed picture accepted")
    for bad in (audio[::-1], audio[:5] + [b""]):
        need(not all(compare(source, (frames, bad, payload))["audio_prefix_unchanged"]), "Audio loss missed")
    need(not all(compare(source, (frames, audio, payload[:-1] + [[100]]))["compressed_prefix_unchanged"]),
         "Changed compressed payload accepted")


    rows = [dict(stream_index=0, best_effort_timestamp_time=x) for x in ("0.021", "0.054", "0.088")]
    rows.extend(dict(stream_index=i, best_effort_timestamp_time="0", nb_samples=4800) for i in range(1, 7))
    data = dict(decoded_frames=3, exact_leading_frames=3, audio_samples_per_channel=[4800] * 6)
    need(time_ranges(rows, data)["full_frames_with_all_audio"] == 2, "Invalid complete-frame count")
    for changed in (rows[:-1], [rows[1], rows[0], *rows[2:]],
                    [rows[0], dict(rows[1], best_effort_timestamp_time="0.071"), *rows[2:]]):
        try:
            time_ranges(changed, data)
        except (RuntimeError, ValueError):
            continue
        raise AssertionError("Incomplete or discontinuous clocks accepted")


def exercise(folder, windows):
    negative_controls()
    t0 = datetime.datetime.now(datetime.timezone.utc)
    source = folder / "whole.mkv"
    mix.record(source)
    whole = mix.inspect(source, "recording")
    reference = (*decoded(source), packets(source))
    results = []
    size = source.stat().st_size
    for pct in (0, 20, 55, 90):
        incomplete = folder / f"partial-{pct}.mkv"
        recovered = folder / f"recovered-{pct}.mkv"
        copied = size * pct // 100 if pct else 64
        with incomplete.open("xb") as stream, source.open("rb") as original:
            stream.write(original.read(copied))
        before = mix.sha(incomplete)
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-n", "-i", str(incomplete),
               "-map", "0:v:0", "-map", "0:a?", "-c", "copy", str(recovered)]
        run = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        need(mix.sha(incomplete) == before and mix.sha(source) == whole["sha256"], "Source mutation")
        if not pct:
            need(run.returncode and not recovered.exists(), "Invalid header-only copy accepted")
            continue
        need(run.returncode == 0 and recovered.is_file(), "Remux did not finish")
        data = compare(reference, (*decoded(recovered), packets(recovered)))
        need(all(data["compressed_prefix_unchanged"]) and all(data["audio_prefix_unchanged"])
             and data["present_in_order"], "A recovered stream changed content or ordering")
        data.update(percentage_of_bytes=pct, input_bytes=copied, partial_sha256=before,
                    recovered_sha256=mix.sha(recovered), premature_end=b"ended prematurely" in run.stderr,
                    remux_rc=run.returncode)
        data["clock"] = timeline(recovered, data)
        results.append(data)
    need(all(a["decoded_frames"] < b["decoded_frames"] for a, b in zip(results, results[1:])),
         "Longer input yielded fewer pictures")
    return dict(start_utc=t0.isoformat(), bench_code_sha256=mix.sha(Path(mix.__file__)),
                script_sha256=mix.sha(Path(__file__)), ffmpeg=mix.run("ffmpeg", "-version").splitlines()[0],
                header_only_refused=True, controls_passed=10, inputs_unchanged=True, whole=whole, recovered=results,
                scope="Independent synthetic files per bench. Byte truncation only. No device, GPU, network or power loss.")


if __name__ == "__main__":
    mix.main(exercise, __doc__)
