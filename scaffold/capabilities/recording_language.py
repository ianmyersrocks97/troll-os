"""Plain requests for recording checks, signal timing and the listening gates (631-640, 661-662).

Whole-sentence matches only. Attached files supply data; their contents never choose a tool.
"""
from __future__ import annotations

from pathlib import PurePath
import re

from scaffold.creative.design import ActionError

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

# Editable examples for the tool picker, merged into coordinator/tool_requests.py.
REQUESTS = {f"HIVE-{n}": row for n, row in {
    631: ("Find frozen stretches in this recording", ("camera.mp4",)),
    632: ("Log the blackouts in this recording", ("program.mp4",)),
    633: ("Find microphone dropouts in these tracks", ("host.wav", "guest.wav")),
    634: ("Check the borders of this screen recording", ("screen.mp4",)),
    635: ("Is this capture interlaced or progressive?", ("capture.mkv",)),
    636: ("Measure the gesture response delay in these signals", ("signals.json",)),
    637: ("Estimate the clock drift from these sync taps", ("taps.json",)),
    638: ("Find persistent interference in this idle recording", ("idle.wav",)),
    639: ("Find shared vibration in these sensor streams", ("streams.json",)),
    640: ("Check these triggers for double hits", ("envelope.json",)),
    661: ("Find the wake phrase in stream.wav using phrase.wav", ("stream.wav", "phrase.wav")),
    662: ("Would speech in mic.wav interrupt playback?", ("mic.wav",)),
}.items()}

_THESE = r"(?:this|these|the|my)(?: attached| selected)?"
_RECORDING = rf"{_THESE} (?:(?:camera|program|screen|legacy) )?(?:recording|video|clip|capture|track|feed)"
_FILE = r"[\"“']?([^\"“”']{1,120}?\.(?:wav|flac))[\"”']?"
_VIDEO = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi")


def _need(condition, message):
    if not condition:
        raise ActionError(message)


def _one(names, suffixes, what):
    _need(len(names) == 1 and PurePath(names[0]).suffix.lower() in suffixes, f"Attach one {what}.")
    return names[0]


def _named(names, wanted):
    found = {name.casefold(): name for name in names}
    _need(wanted.strip().casefold() in found, f"Attach {wanted.strip()}.")
    return found[wanted.strip().casefold()]


def parse(words, names):
    s = re.sub(r"^(?:(?:can|could|would|will) you )?(?:please )?", "", " ".join(words.split()).rstrip("?!."),
               flags=re.I)

    def match(pattern):
        return re.fullmatch(pattern, s, re.I)

    for number, pattern in (
            (631, rf"find (?:the )?(?:frozen|stuck) (?:stretches|frames|feed|parts|intervals) in {_RECORDING}"),
            (632, rf"(?:log|find|list) (?:the )?(?:blackouts|black (?:screens|intervals|parts)) in {_RECORDING}"),
            (634, rf"(?:check|audit|find) (?:the )?(?:black )?borders (?:of|in|on) {_RECORDING}"),
            (635, rf"is {_RECORDING} interlaced(?: or progressive)?|check {_RECORDING} for interlacing")):
        if match(pattern):
            return number, {"video": _one(names, _VIDEO, "video recording")}
    if match(rf"find (?:the )?(?:(?:microphone|mic) )?dropouts in {_THESE} (?:(?:microphone|mic) )?"
             r"(?:tracks?|recordings?)"):
        _need(names and all(PurePath(n).suffix.lower() in (".wav", ".flac") for n in names),
              "Attach the separate microphone tracks as WAV or FLAC files.")
        return 633, {"tracks": list(names)}
    for number, pattern in (
            (636, rf"measure (?:the )?gesture (?:response )?delay (?:in|from) {_THESE} signals"),
            (637, rf"(?:estimate|measure) (?:the )?clock drift (?:in|from) {_THESE} (?:sync )?taps"),
            (639, rf"(?:find|check for) shared vibration in {_THESE} (?:sensor )?streams"),
            (640, rf"check {_THESE} (?:clap |button )?triggers for double (?:hits|triggers)")):
        if match(pattern):
            return number, {"signals": _one(names, (".json",), "signals file in JSON")}
    if match(rf"find (?:the )?persistent interference in {_THESE} (?:idle )?(?:microphone )?recording"):
        return 638, {"audio": _one(names, (".wav", ".flac"), "idle recording as WAV or FLAC")}
    if m := match(rf"find (?:the )?wake phrase (?:activations )?in {_FILE} using {_FILE}"):
        audio, first = _named(names, m[1]), _named(names, m[2])
        examples = [n for n in names if n != audio]
        _need(first in examples, "The recording and its wake phrase example must be different files.")
        return 661, {"audio": audio, "examples": examples}
    if m := match(rf"would speech in {_FILE} interrupt (?:the )?playback(?: compared with {_FILE})?"):
        data = {"mic": _named(names, m[1])}
        if m[2]:
            data["playback_only"] = _named(names, m[2])
        _need(set(names) == set(data.values()), "Attach only the files named in the request.")
        return 662, data
    return None
