"""Offline sound tools. Inputs are job files. Nothing opens a microphone or plays through speakers."""
from __future__ import annotations

import io
import math
import re
import struct
import subprocess
import sys
import wave
from pathlib import Path

from .core import Blocked, confined
from .media_base import (_AUDIO, _VIDEO, _media_process, cancelled, checkpoint, consent, digest, items, number, probe_file,
                         read_json, rights, source, target, text, tools, write_json)

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    321: (("organize my music", "make a local playlist", "preview audio files"),
          "Indexes supplied tracks and renders an audible preview file. Playback is user initiated."),
    322: (("record microphone audio", "save a microphone recording"),
          "Packages a consented PCM16 microphone stream into WAV. A permissioned device must supply the chunks."),
    323: (("convert audio", "convert a wav file", "encode audio as flac"),
          "One mono or stereo file up to 300 seconds and 12 million frames. Exports WAV or FLAC at 16 bits, or Ogg Vorbis, at 8–96 kHz."),
    324: (("trim and normalize audio", "normalize a recording", "trim an audio clip"),
          "One mono or stereo recording up to 300 seconds and 12 million frames. Cut by start and end seconds, peak normalize from −36 to −0.1 dBFS and save a new WAV."),
    325: (("remove audio noise", "reduce background noise"), "Stationary noise with a separate noise-only sample."),
    326: (("equalize a recording", "compress audio", "add an echo"), "Two-band equalizer, compressor and a single delay tap."),
    327: (("mix recordings", "master multiple audio tracks"), "Fixed gains and time offsets with peak normalization."),
    328: (("compose midi", "create a midi sequence", "write midi notes"), "Standard MIDI type 0 from explicit note events, constant tempo."),
    329: (("play a software instrument", "synthesize midi notes"), "Offline polyphonic sine or bell synthesis from MIDI events."),
    330: (("separate vocal stems", "isolate center vocals"), "Center and side separation for stereo mixes with a centered lead and out-of-phase backing."),
    331: (("detect tempo and key", "find the beat"), "Regular onsets and one dominant major or minor triad."),
    332: (("transcribe speech", "dictate a command"), "Offline English recognition on a supported local system. Up to 30 seconds of consented mono or stereo audio at 8–96 kHz, exported as JSON."),
    333: (("identify speaker turns", "split speaker channels"), "Consented stereo interviews with one assigned speaker per channel."),
    334: (("narrate text", "read text aloud", "generate spoken narration"), "Standard offline system speech. Pronunciation requires listening review."),
    335: (("compose original music", "create a music study"), "Original procedural stereo studies in the local studio's four moods."),
    336: (("edit a podcast", "clean up a podcast recording"), "Trims leading and trailing silence and normalizes peaks, preserving all internal speech."),
    337: (("make an audio description", "narrate accessibility cues"), "Times owner-written descriptions against the supplied recording. Human review of visual grounding."),
    338: (("prepare a consented voice workflow", "build a narration preset"),
          "Consented sample quality check and speech-rate matching with a stock voice. No identity cloning or model training."),
    339: (("produce a podcast episode", "make a podcast from notes"), "A sourced spoken digest of exact excerpts from supplied notes."),
    340: (("create a game soundtrack", "make a game sound library"), "A procedural loop with two original synthesized interface sounds."),
}
MAX_FRAMES = 12_000_000
RATE = 16000


def sound(root, name):
    import numpy as np
    import soundfile as sf
    path = source(root, name, _AUDIO)
    try:
        with sf.SoundFile(str(path)) as f:
            if f.channels not in (1, 2) or not 8000 <= f.samplerate <= 96000 or not 0 < f.frames <= min(f.samplerate*300, MAX_FRAMES):
                raise ValueError("Use mono/stereo audio up to five minutes and twelve million sample frames.")
            samples = f.read(dtype="float32", always_2d=True)
            if not len(samples) or not np.isfinite(samples).all():
                raise ValueError("Invalid decoded samples.")
            return samples, f.samplerate
    except sf.LibsndfileError as exc:
        raise ValueError("The local decoder cannot read this audio file.") from exc


def change_rate(samples, old, new):
    if old == new:
        return samples
    import numpy as np
    from scipy.signal import resample_poly
    if len(samples) * new / old > MAX_FRAMES:
        raise ValueError("The resampled track would be too long.")
    common = math.gcd(old, new)
    return np.asarray(resample_poly(samples, new//common, old//common, axis=0), dtype="float32")


def write_sound(root, name, samples, rate):
    import numpy as np
    import soundfile as sf
    if not 0 < len(samples) <= MAX_FRAMES or not np.isfinite(samples).all():
        raise ValueError("Empty, excessively long or invalid sound.")
    path = target(root, name)
    suffix = path.suffix.lower()
    options = {".wav": ("WAV", "PCM_16"), ".flac": ("FLAC", "PCM_16"), ".ogg": ("OGG", "VORBIS")}
    fmt, subtype = options[suffix]
    with path.open("xb") as stream:
        sf.write(stream, np.clip(samples, -1, 1), rate, format=fmt, subtype=subtype)
    return name


def peak(values):
    import numpy as np
    return float(np.max(np.abs(values), initial=0.))


def normalized(samples, db):
    highest = peak(samples)
    if highest < .0001:
        raise ValueError("Cannot normalize a silent recording.")
    return samples * (10 ** (number(db, -36, -.1) / 20) / highest)


def voice_windows(mono, rate, *, gap=.22, floor_db=-42):
    """Measure activity in 10 ms windows and bridge short gaps within a word."""
    import numpy as np
    step = max(1, round(rate * .01))
    frames = np.pad(mono, (0, (-len(mono)) % step)).reshape(-1, step)
    energy = np.sqrt(np.mean(frames**2, axis=1))
    active = np.flatnonzero(energy > 10 ** (floor_db / 20))
    if not len(active):
        return []
    groups = np.split(active, np.flatnonzero(np.diff(active) > max(1, round(gap*rate/step))) + 1)
    return [(int(group[0]*step), min(len(mono), int((group[-1]+1)*step))) for group in groups if len(group) >= 2]


def stock_engine():
    if sys.platform == "win32":
        return "sapi5"
    if sys.platform == "linux":
        return "espeak-ng"
    raise Blocked("Use the admitted Windows SAPI5 or Linux eSpeak NG stock voice.")


def stock_pcm(voice, script):
    """Accept only a real stock voice and the normal 16 kHz PCM contract."""
    from scaffold.voice.local_speech import SpeechUnavailable
    checkpoint()
    try:
        pcm = voice.synthesize_pcm(script, cancelled=cancelled)
    except SpeechUnavailable as exc:
        checkpoint()
        raise Blocked("No admitted stock system voice is ready.") from exc
    checkpoint()
    if voice.last_engine != stock_engine():
        raise Blocked("A real stock voice is required. Fallback tones cannot supply a speech sample.")
    if type(pcm) is not bytes or len(pcm) % 2 or not RATE//8 <= len(pcm) <= RATE*2*120:
        raise ValueError("The stock voice returned an invalid PCM16 sample.")
    return pcm


def stock_wav(script):
    from scaffold.voice.tts import LocalOfflineTTS, pcm_to_wav
    return pcm_to_wav(stock_pcm(LocalOfflineTTS(), script), RATE)


def speak(script, *, language="en-us", wpm=150, rate=RATE, engine="auto"):
    """Use a real stock system voice. A non-speech fallback cannot satisfy this adapter."""
    import numpy as np
    script = text(script, 1200)
    if "<" in script or ">" in script or "[[" in script or "]]" in script:
        raise ValueError("Use plain spoken text.")
    if language not in ("en-us", "en-gb", "fr", "de", "es", "it", "pt-br"):
        raise ValueError("Choose one of the supported stock voice languages.")
    wpm = number(wpm, 95, 235, integer=True)
    if engine not in ("auto", "sapi5", "espeak-ng"):
        raise ValueError("Choose an offline stock voice.")
    checkpoint()
    exe = Path("C:/Program Files/eSpeak NG/espeak-ng.exe")
    if sys.platform == "linux":
        if engine == "sapi5":
            raise Blocked("Windows SAPI5 is unavailable on Linux.")
        from scaffold.voice.local_speech import SpeechUnavailable
        from scaffold.voice.tts import espeak_pcm
        try:
            pcm = espeak_pcm(script, language=language, wpm=wpm, cancelled=cancelled)
        except SpeechUnavailable as exc:
            checkpoint()
            raise Blocked("The admitted eSpeak NG stock voice is unavailable.") from exc
        sr, engine = RATE, "espeak-ng"
    elif (sys.platform == "win32" and engine != "sapi5" and exe.is_file()
          and exe.resolve(strict=True) == exe):
        try:
            result = _media_process([exe, "-v", language, "-s", str(wpm), "--stdout", "--stdin"],
                                    payload=script.encode("utf-8"), timeout=30)
        except subprocess.TimeoutExpired as exc:
            raise Blocked("The local speech renderer timed out.") from exc
        if result.returncode or not result.stdout.startswith(b"RIFF"):
            raise Blocked("The requested eSpeak NG stock voice is unavailable.")
        with wave.open(io.BytesIO(result.stdout)) as wav:
            if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
                raise ValueError("Unexpected speech sample format.")
            sr = wav.getframerate()
            pcm = wav.readframes(sr*120)
        engine = "espeak-ng"
    elif language == "en-us" and engine != "espeak-ng":
        from scaffold.voice.tts import LocalOfflineTTS
        speech = LocalOfflineTTS(rate=round((wpm-150)/18))
        pcm = stock_pcm(speech, script)
        sr, engine = RATE, speech.last_engine
    else:
        raise Blocked("eSpeak NG with this language is unavailable.")
    checkpoint()
    mono = np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768
    mono = change_rate(mono, sr, rate)
    if peak(mono) < .01:
        raise Blocked("The local speech engine returned no audible speech.")
    return normalized(mono, -3), engine


def placed_speech(cues, seconds, language):
    """Render each supplied line at its own position. Refuse overruns instead of truncating words."""
    import numpy as np
    seconds = number(seconds, .1, 300)
    track = np.zeros(round(seconds*RATE), dtype="float32")
    timeline, previous = [], 0
    for cue in items(cues, hi=40):
        checkpoint()
        if not isinstance(cue, dict):
            raise ValueError("Use start, end and text for each cue.")
        start = number(cue.get("start"), previous, seconds)
        end = number(cue.get("end"), start+.08, seconds)
        line = text(cue.get("text"), 400)
        sound_data, engine = speak(line, language=language, wpm=number(cue.get("wpm", 158), 95, 235, integer=True))
        a, b = round(start*RATE), round(end*RATE)
        if len(sound_data) > b-a:
            raise ValueError("A spoken line exceeds its time slot. Shorten it or provide a longer slot.")
        track[a:a+len(sound_data)] = sound_data
        timeline.append({"start": start, "end": end, "text": line, "engine": engine, "spoken_seconds": len(sound_data)/RATE})
        previous = end
    return track, timeline


def _playlist(data, root):
    import numpy as np
    from scaffold.audio_pipeline.library import PlaybackQueue
    paths = items(data.get("tracks"), hi=24)
    queue = PlaybackQueue(max_items=len(paths), workspace_root=root)
    catalog, clips = [], []
    for name in paths:
        clip, sr = sound(root, name)
        if name.startswith("#"):
            raise ValueError("Playlist entries cannot start with a comment marker.")
        tags = [text(t, 48) for t in items(data.get("tags", {}).get(name, []), 0, 20)]
        metadata = {"file": name, "channels": clip.shape[1], "rate": sr, "frames": len(clip), "tags": tags,
                    "sha256": digest(source(root, name))}
        queue.add({"path": str(source(root, name)), **metadata})
        catalog.append(metadata)
        clips.append(change_rate(clip[:sr*3].mean(axis=1), sr, RATE))
    write_json(target(root, "tracks.json"), catalog)
    with target(root, "playlist.m3u8").open("x", encoding="utf-8") as stream:
        stream.write("#EXTM3U\n" + "\n".join(paths) + "\n")
    return {"files": [write_sound(root, "preview.wav", np.concatenate(clips), RATE), "tracks.json", "playlist.m3u8"], "queued": len(queue)}


def _capture(data, root):
    consent(data)
    if data.get("persist") is not True:
        raise Blocked("Saving microphone audio needs an explicit recording grant.")
    chunks = items(data.get("pcm_chunks"), hi=240)
    rate = number(data.get("rate"), 8000, 48000, integer=True)
    channels = number(data.get("channels", 1), 1, 2, integer=True)
    paths = [source(root, name, (".pcm",), max_bytes=2 << 20) for name in chunks]
    if any(p.stat().st_size % (2*channels) for p in paths) or sum(p.stat().st_size for p in paths) > 2*channels*rate*60:
        raise ValueError("Supply aligned PCM16 frames totaling no more than one minute.")
    path = target(root, "recording.wav")
    with path.open("xb") as file, wave.open(file, "wb") as dst:
        dst.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
        for p in paths:
            dst.writeframesraw(p.read_bytes())
    return {"files": [path.name], "source": "permissioned-pcm-stream", "channels": channels, "rate": rate}


def _normalize_trim(data, root):
    samples, rate = sound(root, data.get("audio"))
    start = number(data.get("start"), 0, len(samples)/rate)
    end = number(data.get("end"), start+1/rate, len(samples)/rate)
    db = number(data.get("peak_db", -3), -36, -.1)
    a, b = round(start*rate), round(end*rate)
    selection = samples[a:b]
    checkpoint()
    edited = normalized(selection, db)
    checkpoint()
    name = write_sound(root, "trimmed.wav", edited, rate)
    # Preserve the edit history. Each gain operation in that format is capped at +36 dB.
    gain = db - 20*math.log10(peak(selection))
    count = max(1, math.ceil(gain/36))
    ops = [{"op":"trim", "start_s":start, "end_s":end}]
    ops.extend({"op":"gain_db", "db":gain/count} for _ in range(count))
    return {"files": [name], "source_frames": [a,b], "edit_list": ops}


def _clean(samples, noise, sr):
    import numpy as np
    from scipy.signal import stft, istft
    width = 512
    if min(len(noise), len(samples)) < width:
        raise ValueError("Supply at least 512 signal and noise frames.")
    _, _, profile = stft(noise.mean(axis=1), fs=sr, nperseg=width, noverlap=384)
    floor = np.median(abs(profile), axis=1)[:, None]
    result = []
    for channel in samples.T:
        checkpoint()
        _, _, spectrum = stft(channel, fs=sr, nperseg=width, noverlap=384)
        gain = np.clip(1 - 1.4*floor/np.maximum(abs(spectrum), 1e-8), .03, 1)
        _, clean = istft(spectrum * gain, fs=sr, nperseg=width, noverlap=384)
        result.append(clean[:len(samples)])
    return np.stack(result, axis=1)


def _effects(samples, sr, data):
    from scipy.signal import butter, sosfilt
    cutoff = number(data.get("crossover_hz", 450), 60, sr/2-1)
    low = sosfilt(butter(2, cutoff, fs=sr, output="sos"), samples, axis=0)
    bass = 10 ** (number(data.get("bass_db", 0), -24, 18)/20)
    high = 10 ** (number(data.get("treble_db", 0), -24, 18)/20)
    output = low*bass + (samples-low)*high
    threshold = 10 ** (number(data.get("threshold_db", -9), -48, 0)/20)
    ratio = number(data.get("ratio", 3), 1, 16)
    output /= (1 + (abs(output)/threshold) ** 2) ** ((1 - 1/ratio)/2)
    delay = round(sr*number(data.get("echo_ms", 0), 0, 1000)/1000)
    if delay:
        output[delay:] += output[:-delay].copy()*number(data.get("echo_gain", .2), 0, .8)
    return output / max(1, peak(output)/.98)


def _mix(root, data):
    import numpy as np
    rate = number(data.get("rate", 44100), 8000, 48000, integer=True)
    tracks = items(data.get("tracks"), 2, 12)
    mix = np.zeros((0, 2), "float32")
    offsets = []
    for track in tracks:
        if not isinstance(track, dict):
            raise ValueError("Choose each track, its gain and start offset.")
        signal, sr = sound(root, track.get("audio"))
        signal = change_rate(signal, sr, rate)
        start = round(number(track.get("start", 0), 0, 120)*rate)
        end = start+len(signal)
        if end > MAX_FRAMES:
            raise ValueError("The mix exceeds the local rendering budget.")
        if end > len(mix):
            mix = np.pad(mix, ((0, end-len(mix)), (0, 0)))
        mix[start:end] += signal * 10 ** (number(track.get("gain_db", 0), -60, 12)/20)
        offsets.append(start)
    master = normalized(mix, data.get("peak_db", -2))
    return {"files": [write_sound(root, "master.wav", master, rate)], "offset_frames": offsets, "frames": len(master)}


def _events(data):
    bpm = number(data.get("bpm", 120), 30, 260, integer=True)
    events = []
    for note in items(data.get("notes"), hi=512):
        pitch, start, beats, velocity = items(note, 4, 4)
        a = round(number(start, 0, 200)*480)
        b = a + round(number(beats, 1/480, 64)*480)
        if b*60/(bpm*480) > 120:
            raise ValueError("The sequence must fit within two minutes.")
        events.append((number(pitch, 0, 127, integer=True), a, b, number(velocity, 1, 127, integer=True)))
    return bpm, events


def _varint(n):
    value = bytearray([n & 127])
    n >>= 7
    while n:
        value.insert(0, (n & 127) | 128)
        n >>= 7
    return bytes(value)


def _midi(data, root):
    bpm, notes = _events(data)
    events = sorted([(start, 0x90, pitch, velocity) for pitch, start, end, velocity in notes] +
                    [(end, 0x80, pitch, 0) for pitch, start, end, velocity in notes])
    track = bytearray(b"\x00\xff\x51\x03"+round(60_000_000/bpm).to_bytes(3, "big"))
    previous = 0
    for tick, status, pitch, velocity in events:
        track.extend(_varint(tick-previous)+bytes([status, pitch, velocity]))
        previous = tick
    track.extend(b"\x00\xff\x2f\x00")
    path = target(root, "sequence.mid")
    with path.open("xb") as stream:
        stream.write(b"MThd" + struct.pack(">IHHH", 6, 0, 1, 480) + b"MTrk" + struct.pack(">I", len(track)) + track)
    return {"files": [path.name], "bpm": bpm, "note_count": len(notes)}


def _synth(data, root):
    import numpy as np
    bpm, notes = _events(data)
    instrument = data.get("instrument", "sine")
    if instrument not in ("sine", "bell"):
        raise ValueError("Choose sine or bell synthesis.")
    sr = 44100
    per_tick = sr*60/(480*bpm)
    output = np.zeros(round(max(n[2] for n in notes)*per_tick))
    for pitch, a, b, velocity in notes:
        checkpoint()
        start, end = round(a*per_tick), round(b*per_tick)
        t = np.arange(end-start)/sr
        hz = 440 * 2 ** ((pitch - 69)/12)
        osc = np.sin(math.tau*hz*t)
        if instrument == "bell":
            osc = (osc + .25*np.sin(math.tau*(2.01*hz)*t)) * np.exp(-3*t)
        envelope = np.clip(np.minimum(t, t[-1]-t)*300, 0, 1)
        output[start:end] += velocity/127 * osc * envelope
    return {"files": [write_sound(root, "instrument.wav", normalized(output, -2), sr)], "instrument": instrument}


def _analyze(samples, sr):
    import numpy as np
    from scipy.signal import find_peaks
    mono = samples.mean(axis=1)
    step = round(sr*.01)
    if len(mono) < sr:
        raise ValueError("Supply at least one second of rhythmic, pitched audio.")
    envelope = np.sqrt(np.mean(mono[:len(mono)//step*step].reshape(-1, step)**2, axis=1))
    onset = np.diff(envelope, prepend=0)
    threshold = max(1e-5, float(onset.max())*.4)
    peaks, _ = find_peaks(onset, distance=16, height=threshold, prominence=threshold)
    if len(peaks) < 3:
        raise ValueError("No reliable series of beats was detected.")
    bpm = float(60*sr/(step * np.median(np.diff(peaks))))
    window = mono[:sr*15]
    spec = abs(np.fft.rfft(window * np.hanning(len(window))))
    bins = np.fft.rfftfreq(len(window), 1/sr)
    valid = (bins > 55) & (bins < 1800)
    chroma = np.bincount(np.rint(69 + 12*np.log2(bins[valid]/440)).astype(int) % 12,
                         weights=spec[valid]**2, minlength=12)
    if chroma.max() <= 1e-6:
        raise ValueError("No reliable pitched content was detected.")
    candidates = [(sum(chroma[(key+d)%12] for d in (0, third, 7)), key, quality)
                  for key in range(12) for third, quality in ((3,"minor"), (4,"major"))]
    _, key, quality = max(candidates)
    return {"bpm": round(bpm, 2), "beats": [round(float(i*step/sr), 4) for i in peaks],
            "key": "C C# D D# E F F# G G# A A# B".split()[key] + " " + quality}


def _recognize(samples, sr, root, *, desktop_commands=False):
    import numpy as np
    from scaffold.voice.local_speech import RATE as speech_rate, SpeechUnavailable, transcribe_bytes
    from scaffold.voice.tts import pcm_to_wav
    if len(samples) > sr*30:
        raise ValueError("Choose up to thirty seconds of speech.")
    checkpoint()
    mono = samples.mean(axis=1)
    if sr > 48000:
        mono = change_rate(mono, sr, speech_rate)
        sr = speech_rate
    # libsndfile decodes signed PCM16 as sample / 32768. Preserve its low bit.
    pcm = np.clip(np.rint(mono * 32768), -32768, 32767).astype("<i2").tobytes()
    checkpoint()
    try:
        transcript = transcribe_bytes(pcm_to_wav(pcm, sr), cancelled=cancelled, desktop_commands=desktop_commands)
    except SpeechUnavailable as exc:
        checkpoint()
        raise Blocked(str(exc)) from exc
    checkpoint()
    if not transcript.get("text", "").strip() or not transcript.get("offline"):
        raise Blocked("The offline system recognizer could not resolve this utterance.")
    name = "transcript.json"
    write_json(target(root, name), transcript)
    return {"files": [name], "text": transcript["text"], "engine": transcript["engine"]}


def _spoken_episode(data, root):
    import numpy as np
    title = text(data.get("title"), 100)
    sections = items(data.get("sections"), hi=12)
    lines = [{"text": title, "source": None}]
    for row in sections:
        if not isinstance(row, dict):
            raise ValueError("Each excerpt needs a local source file.")
        doc = source(root, row.get("source"), (".txt", ".md"), 1 << 20)
        excerpt = text(row.get("text"), 480)
        if excerpt not in doc.read_text(encoding="utf-8"):
            raise ValueError("An excerpt does not appear in its cited source.")
        lines.append({"text": excerpt, "source": row["source"], "sha256": digest(doc)})
    pieces, offset = [], 0
    for line in lines:
        checkpoint()
        segment, engine = speak(line["text"])
        line.update(start=offset/RATE, end=(offset+len(segment))/RATE, engine=engine)
        gap = np.zeros(RATE//4, "float32")
        pieces.extend([segment, gap])
        offset += len(segment) + len(gap)
    write_json(target(root, "script.json"), lines)
    return {"files": [write_sound(root, "episode.wav", np.concatenate(pieces), RATE), "script.json"]}


def _score(n, data, root):
    import numpy as np
    from scaffold.creative.design import ActionError
    from scaffold.creative.rose_studio import create
    params = {"seconds": number(data.get("seconds", 4), 2, 60, integer=True),
              "bpm": number(data.get("bpm", 96), 45, 180, integer=True),
              "mood": text(data.get("mood", "gentle"), 16)}
    if params["mood"] not in ("gentle", "dark", "upbeat", "dreamy"):
        raise ValueError("Choose gentle, dark, upbeat or dreamy music.")
    path = target(root, "study.wav")
    try:
        rendered = create("music", params, path.parent, cancelled)
    except ActionError:
        checkpoint()
        raise
    checkpoint()
    if path.resolve() != rendered.resolve():
        raise ValueError("The studio returned an unexpected track.")
    files = [path.name]
    if n == 340:
        for name, duration, base, sweep in [("select.wav", .12, 510, 490), ("dismiss.wav", .18, 360, -260)]:
            checkpoint()
            t = np.linspace(0, duration, round(44100*duration), endpoint=False)
            output = .44*np.sin(math.tau*(base*t + .5*sweep*t*t/duration))*np.sin(np.pi*t/duration)**2
            files.append(write_sound(root, name, output, 44100))
    manifest = {"engine": "scaffold.creative.instrumental", "settings": params, "files": files[:],
                "origin": "original procedural score", "samples": "no external samples",
                "review": ["check cue timing", "listen for clipping", "check loop transition"]}
    write_json(target(root, "cues.json"), manifest)
    return {"files": [*files, "cues.json"]}


def run(n, data, root):
    import numpy as np
    if n == 321:
        return _playlist(data, root)
    if n == 322:
        return _capture(data, root)
    if n == 324:
        return _normalize_trim(data, root)
    if n == 327:
        return _mix(root, data)
    if n == 328:
        return _midi(data, root)
    if n == 329:
        return _synth(data, root)
    if n in (335, 340):
        return _score(n, data, root)
    if n == 334:
        mono, engine = speak(data.get("text"), language=data.get("language", "en-us"), wpm=data.get("wpm", 150),
                             engine=data.get("engine", "auto"))
        return {"files": [write_sound(root, "narration.wav", mono, RATE)], "engine": engine}
    if n == 339:
        rights(data)
        return _spoken_episode(data, root)
    if n in (332, 333, 336, 337, 338):
        consent(data)
    if n == 337:
        recording = source(root, data.get("recording"), {**_VIDEO, **_AUDIO})
        seconds = probe_file(recording)[0]
        timeline, cues = placed_speech(data.get("descriptions"), seconds, data.get("language", "en-us"))
        write_json(target(root, "descriptions.json"), {"cues": cues, "source_sha256": digest(recording)})
        return {"files": [write_sound(root, "descriptions.wav", timeline, RATE), "descriptions.json"]}
    samples, sr = sound(root, data.get("audio"))
    if n == 323:
        fmt = data.get("format")
        if fmt not in ("wav", "flac", "ogg"):
            raise ValueError("Choose WAV, FLAC or Ogg Vorbis.")
        rate = number(data.get("rate", sr), 8000, 96000, integer=True)
        return {"files": [write_sound(root, "converted."+fmt, change_rate(samples, sr, rate), rate)]}
    if n == 325:
        noise, other_sr = sound(root, data.get("noise"))
        filtered = _clean(samples, change_rate(noise, other_sr, sr), sr)
        return {"files": [write_sound(root, "cleaned.wav", filtered, sr)]}
    if n == 326:
        return {"files": [write_sound(root, "effects.wav", _effects(samples, sr, data), sr)]}
    if n == 330:
        rights(data)
        if samples.shape[1] != 2:
            raise ValueError("This separation needs a stereo input.")
        mid = samples.mean(axis=1)
        side = samples - mid[:,None]
        if min(peak(mid), peak(side)) < .001:
            raise ValueError("The stereo input lacks a distinct center or side signal.")
        return {"files": [write_sound(root, "center.wav", mid, sr), write_sound(root, "backing.wav", side, sr)]}
    if n == 331:
        report = _analyze(samples, sr)
        write_json(target(root, "analysis.json"), report)
        return {"files": ["analysis.json"], **report}
    if n == 332:
        return _recognize(samples, sr, root, desktop_commands=data.get("desktop_commands"))
    if n == 333:
        labels = [text(name, 48) for name in items(data.get("speakers"), 2, 2)]
        if samples.shape[1] != 2 or len(set(labels)) != 2:
            raise ValueError("Choose a stereo recording with one assigned channel per speaker.")
        turns = [{"speaker": labels[i], "start": a/sr, "end": b/sr} for i in range(2)
                 for a, b in voice_windows(samples[:, i], sr)]
        if not turns:
            raise ValueError("No active speaker windows were found.")
        turns.sort(key=lambda turn: turn["start"])
        write_json(target(root, "turns.json"), turns)
        return {"files": ["turns.json"], "turns": turns}
    if n == 336:
        ranges = voice_windows(np.abs(samples).max(axis=1), sr, floor_db=number(data.get("threshold_db", -48), -72, -24))
        if not ranges:
            raise ValueError("No speech above the selected threshold.")
        start, end = max(0, ranges[0][0] - sr//12), min(len(samples), ranges[-1][1] + sr//12)
        edited = normalized(samples[start:end], data.get("peak_db", -3))
        return {"files": [write_sound(root, "podcast.wav", edited, sr)], "source_frames": [start, end]}
    if n == 338:
        rights(data)
        grant = text(data.get("grant"), 160)
        script = text(data.get("sample_words"), 500)
        active = voice_windows(samples.mean(axis=1), sr)
        if not active or peak(samples) >= .9999:
            raise ValueError("The sample must have audible, unclipped speech.")
        duration = (active[-1][1] - active[0][0]) / sr
        if duration < .6:
            raise ValueError("A longer sample is needed to estimate speech rate.")
        wpm = min(235, max(95, round(60*len(script.split())/duration)))
        rendered, engine = speak(data.get("preview"), wpm=wpm)
        preset = {"engine": engine, "wpm": wpm, "grant": grant, "rights": data["rights"], "identity_clone": False,
                  "sample_sha256": digest(source(root, data["audio"])), "active_seconds": duration}
        write_json(target(root, "speech-preset.json"), preset)
        return {"files": [write_sound(root, "speech-preview.wav", rendered, RATE), "speech-preset.json"]}
    raise ValueError("Unknown audio tool.")


def _check_midi(data, payload):
    bpm, notes = _events(data)
    if (payload[:14] != b"MThd\x00\x00\x00\x06\x00\x00\x00\x01\x01\xe0"
            or payload[14:18] != b"MTrk" or int.from_bytes(payload[18:22],"big") != len(payload)-22
            or payload[22:26] != b"\x00\xff\x51\x03" or int.from_bytes(payload[26:29], "big") != round(60_000_000/bpm)):
        return False
    pos, tick, actual = 29, 0, []
    while pos < len(payload)-4:
        delta = 0
        for _ in range(4):
            part = payload[pos]
            pos += 1
            delta = delta*128 + (part & 127)
            if part < 128:
                break
        tick += delta
        actual.append((tick, *payload[pos:pos+3]))
        pos += 3
    expected = sorted([(a, 144, p, vel) for p, a, b, vel in notes] + [(b, 128, p, 0) for p, a, b, vel in notes])
    return payload[pos:] == b"\x00\xff\x2f\x00" and actual == expected


def verify(n, data, result, root):
    import numpy as np
    files = result["files"]
    first = confined(root, files[0])
    if n == 328:
        return _check_midi(data, first.read_bytes())
    if n == 331:
        info = read_json(first)
        beats = info["beats"]
        if (len(beats) < 3 or beats != sorted(set(beats)) or info["bpm"] != result["bpm"]
                or abs(60 / np.median(np.diff(beats)) - info["bpm"]) > 1 or info["key"] != result["key"]):
            return False
        return ("reference_bpm" not in data or abs(info["bpm"]-data["reference_bpm"]) <= 1) and (
            "reference_key" not in data or info["key"] == data["reference_key"])
    if n == 332:
        doc = read_json(first)
        words = lambda v: re.findall(r"[a-z0-9]+", v.lower())
        return (doc["offline"] is True and doc["text"] == result["text"] and bool(words(doc["text"]))
                and ("reference_text" not in data or words(doc["text"]) == words(data["reference_text"])))
    if n == 333:
        turns = read_json(first)
        if turns != result["turns"] or not turns:
            return False
        samples, sr = sound(root, data["audio"])
        if any(not 0 <= row["start"] < row["end"] <= len(samples)/sr or row["speaker"] not in data["speakers"] for row in turns):
            return False
        if "reference_turns" in data:
            pairs = zip(turns, data["reference_turns"])
            return len(turns) == len(data["reference_turns"]) and all(row["speaker"] == expected[0]
                and max(abs(row["start"] - expected[1]), abs(row["end"] - expected[2])) <= .04 for row, expected in pairs)
        return True
    output, rate = sound(root, files[0])
    if n == 321:
        meta = read_json(confined(root, files[1]))
        playlist = confined(root, files[2]).read_text(encoding="utf-8").splitlines()
        return (playlist == ["#EXTM3U", *data["tracks"]] and result["queued"] == len(meta) == len(data["tracks"])
                and all(row["file"] == name and row["sha256"] == digest(source(root, name)) and
                        row["frames"] == len(sound(root, name)[0]) for row, name in zip(meta, data["tracks"]))
                and rate == RATE and len(output) == sum(math.ceil(min(row["frames"], row["rate"]*3) * RATE/row["rate"]) for row in meta))
    if n == 322:
        with wave.open(str(first)) as track:
            return (data["consent"] is data["persist"] is True and track.getframerate() == data["rate"]
                    and track.getnchannels() == data.get("channels", 1) and track.getsampwidth() == 2
                    and track.readframes(track.getnframes()) == b"".join(source(root, f).read_bytes() for f in data["pcm_chunks"]))
    if n == 327:
        offsets = [round(t.get("start", 0)*rate) for t in data["tracks"]]
        lengths = []
        for t in data["tracks"]:
            x, sr = sound(root, t["audio"])
            lengths.append(math.ceil(len(x)*rate/sr))
        return (len(output) == max(a+b for a,b in zip(offsets,lengths)) and result["offset_frames"] == offsets
                and abs(peak(output) - 10**(data.get("peak_db", -2)/20)) < .0001)
    if n == 329:
        bpm, notes = _events(data)
        duration = max(b for _,_,b,_ in notes)*60/(480*bpm)
        first_onset = min(a for _,a,_,_ in notes)*60/(480*bpm)
        return (abs(len(output)/rate - duration) < .001 and abs(np.argmax(abs(output[:,0])>.001)/rate - first_onset) < .02
                and .1 < peak(output) < 1)
    if n in (334, 338):
        if n == 338:
            preset = read_json(confined(root, files[1]))
            if (preset["grant"] != data["grant"].strip() or preset["identity_clone"] or not 95 <= preset["wpm"] <= 235
                    or preset["sample_sha256"] != digest(source(root, data["audio"]))):
                return False
            engine = preset["engine"]
        else:
            engine = result["engine"]
            if data.get("engine","auto") not in ("auto",engine):
                return False
            if engine == "sapi5" and data.get("language","en-us") != "en-us":
                return False
        if sys.platform == "linux" and engine != "espeak-ng":
            return False
        return engine in ("sapi5", "espeak-ng") and rate == RATE and len(output) > 1600 and .01 < peak(output) < 1
    if n in (335, 340):
        meta = read_json(confined(root, files[-1]))
        if (meta["files"] != files[:-1] or meta["origin"] != "original procedural score" or rate != 44100
                or output.shape != (rate * data.get("seconds", 4), 2) or not .02 < peak(output) < .98):
            return False
        if n == 340:
            if len(files) != 4 or peak(output[0]-output[-1]) > .001:
                return False
            for name in files[1:-1]:
                signal, sr = sound(root, name)
                if sr != rate or len(signal)/sr > 1 or peak(signal) < .01 or peak(signal[0]-signal[-1]) > .001:
                    return False
        return True
    if n == 337:
        manifest = read_json(confined(root, files[1]))
        cues = manifest["cues"]
        recording = source(root, data["recording"])
        return (manifest["source_sha256"] == digest(recording) and abs(len(output)/rate-probe_file(recording)[0]) < .01
                and len(cues) == len(data["descriptions"]) and all(cue["text"] == asked["text"].strip() and
                cue["start"] == asked["start"] and cue["spoken_seconds"] <= asked["end"] - asked["start"] + .001
                and peak(output[round(cue["start"]*rate):round(cue["end"]*rate)]) > .01 for cue, asked in zip(cues,data["descriptions"])))
    if n == 339:
        script = read_json(confined(root, files[1]))
        return (len(script) == len(data["sections"])+1 and all(row["text"] == expected["text"].strip()
                and row["text"] in source(root, row["source"]).read_text(encoding="utf-8")
                and row["sha256"] == digest(source(root, row["source"])) and peak(output[round(rate*row["start"]):round(rate*row["end"])]) > .01
                for row, expected in zip(script[1:], data["sections"])))
    samples, sr = sound(root, data["audio"])
    if n == 323:
        return (rate == data.get("rate", sr) and first.suffix == "."+data["format"]
                and len(output) == math.ceil(len(samples)*rate/sr) and output.shape[1] == samples.shape[1])
    if n in (324, 336):
        if n == 324:
            a, b = [round(data[k]*sr) for k in ("start", "end")]
            if result["source_frames"] != [a,b] or output.shape[1] != samples.shape[1]:
                return False
        else:
            a, b = result["source_frames"]
            if peak(samples[:a]) > 10**(data.get("threshold_db", -48)/20)*3 or peak(samples[b:]) > 10**(data.get("threshold_db", -48)/20)*3:
                return False
        return (rate == sr and len(output) == b-a and
                np.allclose(output, normalized(samples[a:b], data.get("peak_db", -3)), atol=.0001))
    if n == 325:
        if "clean_reference" in data:
            clean, _ = sound(root, data["clean_reference"])
            return np.mean((output-clean)**2) < np.mean((samples-clean)**2)
        return output.shape == samples.shape and 0 < peak(output) <= 1 and not np.allclose(output, samples)
    if n == 326:
        if output.shape != samples.shape or peak(output) > .99 or np.allclose(output, samples):
            return False
        if "check_hz" in data:
            def ratio(x):
                spec = abs(np.fft.rfft(x[:,0]))
                i, j = [round(f*len(x)/sr) for f in data["check_hz"]]
                return spec[i]/max(1e-8,spec[j])
            return ratio(output) > ratio(samples)
        return True
    if n == 330:
        backing, other_sr = sound(root, files[1])
        if sr != other_sr or not np.allclose(output+backing, samples, atol=.0001):
            return False
        if "reference_center" in data:
            center, _ = sound(root, data["reference_center"])
            return np.allclose(center, output, atol=.0001)
        return True
    return False


def example(n, root):
    import numpy as np
    sr = RATE
    t = np.arange(sr*3)/sr
    low = .17*np.sin(math.tau*165*t)
    high = .11*np.sin(math.tau*2200*t)
    signal = low + high
    if n == 321:
        write_sound(root, "low.wav", low, sr)
        write_sound(root, "high.flac", high, sr)
        return {"tracks": ["low.wav", "high.flac"], "tags": {"low.wav": ["calibration"]}}
    if n == 322:
        raw = np.rint(signal*32767).astype("<i2").tobytes()
        target(root, "one.pcm").write_bytes(raw[:sr])
        target(root, "two.pcm").write_bytes(raw[sr:])
        return {"consent": True, "persist": True, "pcm_chunks": ["one.pcm", "two.pcm"], "rate": sr, "channels": 1}
    if n == 327:
        write_sound(root, "first.wav", low, sr)
        write_sound(root, "second.wav", high, sr)
        return {"tracks": [{"audio": "first.wav"}, {"audio": "second.wav", "gain_db": -3, "start": .25}], "rate": sr, "peak_db": -2}
    if n in (328, 329):
        return {"notes": [[69, .25, .5, 82], [69, 1.5, .5, 60]], "bpm": 100, "instrument": "bell"}
    if n == 334:
        return {"text": "The garden path curves to the left.", "language": "en-us", "wpm": 140}
    if n in (335, 340):
        return {"mood": "gentle", "seconds": 4, "bpm": 96}
    if n == 337:
        write_sound(root, "source.wav", low, sr)
        return {"recording": "source.wav", "consent": True, "descriptions": [{"start": .35, "end": 2.85, "text": "A blue circle appears."}]}
    if n == 339:
        excerpt = "The exhibit includes five paper lanterns."
        target(root, "notes.txt").write_text(excerpt, encoding="utf-8")
        return {"title": "Workshop notes.", "sections": [{"source": "notes.txt", "text": excerpt}], "rights": "owned"}
    data = {"audio": "source.wav"}
    if n == 323:
        data.update(rate=24000, format="flac")
    elif n == 324:
        data.update(start=.25, end=1.5, peak_db=-3)
    elif n == 325:
        noise = .1*np.sin(math.tau*3762*t) + np.random.default_rng(91).normal(0, .009, len(t))
        write_sound(root, "noise.wav", noise[:sr], sr)
        write_sound(root, "clean.wav", signal, sr)
        signal = signal+noise
        data.update(noise="noise.wav", clean_reference="clean.wav")
    elif n == 326:
        data.update(bass_db=5, treble_db=-5, threshold_db=-9, ratio=2, echo_ms=120, echo_gain=.14, check_hz=[165,2200])
    elif n == 330:
        center, _ = speak("A test of the center channel.")
        center = center[:len(t)]*.55
        write_sound(root, "center-reference.wav", center, sr)
        signal = np.column_stack((center+low[:len(center)], center-low[:len(center)]))
        data.update(reference_center="center-reference.wav", rights="owned")
    elif n == 331:
        signal = sum(.09*np.sin(math.tau*hz*t) for hz in (261.6256, 329.6276, 391.9954))
        for onset in np.arange(.2, 3, .5):
            a = round(onset*sr)
            signal[a:a+400] += .55*np.cos(math.tau*500*t[:400])*np.exp(-50*t[:400])
        data.update(reference_key="C major", reference_bpm=120)
    elif n == 332:
        phrase = "Open the photo editor."
        target(root, "source.wav").write_bytes(stock_wav(phrase))
        data.update(consent=True, reference_text=phrase, desktop_commands=True)
        return data
    elif n == 333:
        signal = np.column_stack((low*((t>=.3)&(t<1)), high*((t>=1.2)&(t<2.5))))
        data.update(consent=True, speakers=["Host", "Guest"], reference_turns=[["Host", .3, 1.], ["Guest", 1.2, 2.5]])
    elif n in (336, 338):
        words = "The local garden opens in the morning."
        speech, _ = speak(words)
        signal = np.pad(speech, (sr//2, sr//2))
        data.update(consent=True)
        if n == 338:
            data.update(rights="owned", grant="Synthetic stock voice for local timing checks", sample_words=words,
                        preview="The gates are open.")
    write_sound(root, "source.wav", signal, sr)
    return data


TOOLS = tools(SPECS, run, example, verify)
