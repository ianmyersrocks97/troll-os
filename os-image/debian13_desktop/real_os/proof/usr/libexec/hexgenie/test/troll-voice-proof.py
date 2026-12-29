#!/usr/bin/python3 -B
"""Proof for Whisper, the better offline listener.

  troll-voice-proof.py         as root in the proof virtual PC, after the start is complete. About one minute.
  troll-voice-proof.py core    the same listening checks as whoever runs it (whisper/README.md: in WSL, as a normal user)

One line HX_VOICE:{...}; exit 0 only when every part is true. Every voice here is synthetic (eSpeak NG). That proves the
machinery, not a person's own voice, and there is no microphone in either place: both stay NOT_RUN.
"""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time

SAID = ("My microphone was not working in the video call.", "Turn off the camera.",
        "The screen went black after I closed the laptop.")
MORE = ("Please write a letter to the landlord about the broken window in the kitchen.", "Why is my computer so slow today?",
        "Remind me what we said about the budget for the summer trip.", "Read the report and tell me the three most important points.",
        "Copy the files from my old drive to the documents folder.", "How many days are left until the end of March?",
        "I would like a picture of a small boat on a quiet lake at sunrise.", "Make the background darker and move the title to the left.")


def words(text):
    return re.sub(r"[^a-z' ]", " ", text.casefold()).split()


def alike(said, heard):
    from difflib import SequenceMatcher
    return SequenceMatcher(None, words(said), words(heard)).ratio()


def running():
    got = []
    for name in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            if b"troll-listen" in name.read_bytes().split(b"\0")[0]:
                got.append(name.parent.name)
        except OSError:
            pass
    return got


def core():
    import numpy as np
    import resource
    from scaffold.voice import local_speech as speech, system_voice, whisper_local as whisper
    out, facts = {}, {}
    folders = [tempfile.gettempdir(), "/dev/shm", "/var/tmp"]
    before = {f: sorted(os.listdir(f)) for f in folders if os.access(f, os.R_OK)}

    def part(name, check):
        try:
            out[name] = check()
        except Exception as exc:
            out[name] = repr(exc)[:200]

    def refused(pcm, why):
        try:
            return "a draft: " + speech.transcribe_bytes(pcm, request_draft=True)["text"]
        except ValueError as exc:
            return why in str(exc) or str(exc)

    clips = [system_voice.espeak_pcm(line) for line in SAID]
    second = 2 * speech.RATE

    def ready():
        t = time.monotonic()
        status = speech.readiness()
        facts.update(status=status, first_check_s=round(time.monotonic() - t, 2))
        return status["ready"] is True and status["engine"] == speech._WHISPER

    def hears():
        rows = [speech.transcribe_bytes(clip, request_draft=True) for clip in clips]
        facts["heard"] = [(r["text"], r["elapsed_ms"], r["duration_s"]) for r in rows]
        return all(r["engine"] == speech._WHISPER and r["review_before_plan"] is True and r["persisted_audio"] is False
                   and "listener_note" not in r and alike(s, r["text"]) > .8 for s, r in zip(SAID, rows))

    def guided():
        got = speech.transcribe_bytes(system_voice.espeak_pcm("what is six times four"), guided=True)
        facts["guided"] = [got["text"], got["elapsed_ms"]]
        return got["engine"] == speech._LINUX and got["text"] == "what is six times four"

    def noise():
        rng = np.random.default_rng(3)
        hiss = np.clip(rng.normal(0, 700, 4 * speech.RATE), -32768, 32767).astype("<i2").tobytes()
        return refused(bytes(4 * second), "didn't hear") is True and refused(hiss, "didn't hear")

    def very_long():
        pcm = b"".join(clip + bytes(second // 4) for clip in clips + [system_voice.espeak_pcm(line) for line in MORE])
        if len(pcm) < 30 * second:
            return "the long recording is too short"
        pcm = pcm[:30 * second]
        got = speech.transcribe_bytes(pcm, request_draft=True)
        facts["thirty_seconds"] = [got["elapsed_ms"], len(got["text"].split())]
        return len(got["text"].split()) > 50 and refused(pcm + bytes(second), "30 seconds")

    def stop():
        ended, t = threading.Event(), time.monotonic()
        threading.Timer(.4, ended.set).start()
        try:
            speech.transcribe_bytes(clips[0], request_draft=True, cancelled=ended.is_set)
            return "it answered after STOP"
        except InterruptedError:
            facts["stop_s"] = round(time.monotonic() - t - .4, 2)
            return facts["stop_s"] < 1.5 and not running()

    def fallback(change, says):
        kept = dict(whisper.FILES)
        try:
            change()
            whisper._intact.cache_clear()
            got = speech.transcribe_bytes(clips[1], request_draft=True)
            return got["engine"] == speech._LINUX and says in got.get("listener_note", "") or got
        finally:
            whisper.FILES.clear(), whisper.FILES.update(kept), whisper._intact.cache_clear()

    def damaged():
        return fallback(lambda: whisper.FILES.update({whisper._MODEL: (whisper.FILES[whisper._MODEL][0], "0" * 64)}), "damaged")

    def missing():
        return fallback(lambda: whisper.FILES.update({whisper._MODEL + ".gone": (1, "0" * 64)}), "missing")

    for name, check in (("ready", ready), ("hears", hears), ("guided_unchanged", guided), ("silence_and_noise", noise),
                        ("very_long", very_long), ("stop_mid_way", stop), ("damaged_model", damaged), ("missing_file", missing)):
        part(name, check)
    out["nothing_kept"] = all(sorted(os.listdir(f)) == rows for f, rows in before.items())
    facts["most_memory_mib"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024
    return {"parts": out, "facts": facts}


def machine():
    """As the sealed core itself, then through its socket as Trollie's window does it."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("troll_proof", Path(__file__).with_name("troll-proof.py"))
    proof = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(proof)
    inside = ("import importlib.util, json; s = importlib.util.spec_from_file_location('v', %r); m = importlib.util.module_from_spec(s); "
              "s.loader.exec_module(m); print(json.dumps(m.core()))" % __file__)
    row = proof.as_core(inside, 400)
    parts = row.setdefault("parts", {"core": row.get("error", "no answer")})
    try:
        spoken = proof.core("POST", "/api/voice/speak", {"text": SAID[1], "max_sentences": 1})
        parts["reads_aloud"] = spoken.get("spoken_audio") is True and spoken.get("persisted_audio") is False
        tasks = len(proof.core("GET", "/api/tasks").get("tasks", ()))
        generation = proof.core("GET", "/api/health")["speech_input"]["generation"]
        heard = proof.core("POST", "/api/voice/utterance", {"mode": "draft", "generation": generation, "sample_rate": 16000,
                                                            "audio_b64": spoken["audio_b64"]})
        row.setdefault("facts", {})["through_the_core"] = [heard.get("text"), heard.get("engine"), heard.get("elapsed_ms")]
        parts["draft_through_the_core"] = heard.get("engine") == "whisper-base.en" and alike(SAID[1], heard["text"]) > .7
        parts["a_draft_starts_nothing"] = len(proof.core("GET", "/api/tasks").get("tasks", ())) == tasks
    except Exception as exc:
        parts["through_the_core"] = repr(exc)[:200]
    folder = "/usr/share/hexgenie/models/whisper-base.en"
    parts["no_compiler"] = not any(os.path.exists("/usr/bin/" + n) for n in ("gcc", "g++", "cc", "c++", "make", "cmake"))
    parts["licence"] = "MIT" in Path("/usr/share/doc/troll-listen/copyright").read_text() and os.listdir(folder) == ["ggml-base.en.bin"]
    row["not_run"] = ["a real microphone", "a person's own voice", "sound from a real loudspeaker"]
    return row


if __name__ == "__main__":
    result = core() if sys.argv[1:] == ["core"] else machine()
    line = "HX_VOICE:" + json.dumps(result)
    print(line, flush=True)
    if sys.argv[1:] != ["core"]:
        try:
            Path("/dev/ttyS0").write_text(line + "\n")
        except OSError:
            pass
    sys.exit(0 if result.get("parts") and all(v is True for v in result["parts"].values()) else 1)
