"""Supplemental private proof on disposable guests only.

Send fixed synthetic requests exactly as typed. Every approval goes through the
native dialog. Re-open the same outputs after the signed rollback. The test
does not record, authorize a caller or change any release gate.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import struct
import sys
import wave
import zipfile

ROOT = Path("/usr/libexec/hexgenie/test")
STAMP = Path("/var/lib/hexgenie/focus6-proof/creations.json")
LOCK = "ec04184e932c305138d83e20acff0373ae639ca8df5ae4a309e30d5f9426dc1b"
CASES = {
    "draw": ("draw a two dimensional coral rose with twenty petals", "rose.png"),
    "game": ("make a game about a blue rose with twelve petals", "night-garden.html"),
    "song": ("make gentle music at one hundred and five beats per minute for four seconds", "study.wav"),
    "movie": ("make a 2 second movie of a yellow rose", "bloom.mp4"),
    "example": ("run an example of tool number two hundred forty two", "hive-242.png"),
    "document": ("word document garden: the blue rose opens at dawn.", "document.docx"),
}
ID = re.compile(r"genie-[a-f0-9]{32}")


def require(ok, label):
    if not ok:
        raise ValueError(label)


def check_bytes(label, data):
    """Open the file or inspect its content, independent of the job's verifier."""
    require(0 < len(data) <= 4 << 20, "bytes")
    if label in ("draw", "example"):
        from PIL import Image
        with Image.open(io.BytesIO(data), formats=["PNG"]) as picture:
            require(picture.size == ((40, 52) if label == "example" else (1024, 1024)), "dimensions")
            require(any(a < b for a, b in picture.convert("RGB").getextrema()), "color")
    elif label == "song":
        with wave.open(io.BytesIO(data)) as track:
            require(track.getparams()[:4] == (2, 2, 44100, 4 * 44100), "duration")
            frames = track.readframes(track.getnframes())
            require(len(frames) == 4 * 4 * 44100 and max(frames) > 0, "samples")
    elif label == "game":
        scene, _ = json.JSONDecoder().raw_decode(data.decode().split("const data=", 1)[1])
        require(scene["petals"] == 12 and scene["color"] == "#2040C8", "scene")
        for key in ("vertices", "faces"):
            require(len(base64.b64decode(scene[key], validate=True)) > 500, key)
        require(b"requestAnimationFrame" in data and b"addEventListener('keydown'" in data, "game input")
    elif label == "movie":
        require(data[4:8] == b"ftyp" and b"avc1" in data and b"mdat" in data, "video")
        # One video-only stream. Read dimensions and sample count from its movie header.
        count = data.index(b"stsz")
        track = data.index(b"tkhd")
        size = int.from_bytes(data[track-4:track], "big")
        require(80 <= size <= 112, "video track")
        require(struct.unpack_from(">II", data, track+size-12) == (720 << 16, 720 << 16), "video size")
        require(int.from_bytes(data[count+12:count+16], "big") == 48, "video frames")
    elif label == "document":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            item = z.getinfo("word/document.xml")
            require(item.file_size < 1 << 20 and b"blue rose opens at dawn" in z.read(item), "word content")
    else:
        raise ValueError("unknown check")


def type_and_approve(k, request):
    def editing(value):
        return value and value.get("ready") and value.get("editing") and not value.get("busy")

    # The page probe only focuses and observes the field. It never enters
    # the request, presses a button, posts to an API or fabricates an event.
    focus = k.page_json("(function(){const e=document.getElementById('command');e.focus();"
                        "return JSON.stringify({ok:document.activeElement===e&&e.value===''})})()")
    require(focus.get("ok"), "focus")
    for c in request:
        k.press([{" ": "space", ".": "period", ":": "colon"}.get(c, c)])
    check = k.page_json("JSON.stringify({ok:document.getElementById('command').value==="
                        + json.dumps(request) + "})")
    require(check.get("ok"), "entry")
    k.press(["enter"])
    draft = k._wait_intent(editing)
    require(draft.get("length") == len(request) and not draft.get("review") and not draft.get("task_id"), "draft")
    k.press(["enter"])
    plan = k._wait_intent(lambda x: editing(x) and x.get("review"), 40)
    require(plan and not plan.get("task_id") and not plan.get("approve_focused"), "review")
    for _ in range(8):
        k.press(["tab"])
        if (k.ping().get("intent") or {}).get("approve_focused"):
            break
    require(k._wait_intent(lambda x: x and x.get("approve_focused") and not x.get("busy"), 5), "approval focus")
    k.press(["enter"])
    done = k._wait_intent(lambda x: x and x.get("state") in ("done", "failed", "cancelled"), 100)
    require(done.get("state") == "done" and ID.fullmatch(done.get("task_id") or ""), "completed")
    return done["task_id"]


def verify(k, label, task_id):
    require(ID.fullmatch(task_id), "id")
    path = "/api/comp/intent/jobs/" + task_id
    status, record = k.Coord().call("GET", path)
    require(status == 200, "lookup")
    task = record["task"]
    require(task["id"] == task_id and task["state"] == "done", "receipt")
    status, data = k.Coord().call("GET", path + "/output", binary=True)
    require(status == 200, "download")
    digest = hashlib.sha256(data).hexdigest()
    require(any(item.get("name") == CASES[label][1] and item.get("sha256") == digest
                and item.get("bytes") == len(data) for item in task["outputs"]), "checksum")
    check_bytes(label, data)
    return {"id": task_id, "bytes": len(data), "sha256": digest}


# Fixed, synthetic Windows speech. These extra WAVs are absent unless explicitly
# supplied to the local test packager. Never listen to the machine's microphone.
SAMPLES = {
    "Zira-2.wav": (114882, "2fe6aac490d167212b1446a2c181cf2e28afe23e96cc6349ba93685a9d38f86c",
                   "create a game with a violet rose with eight petals"),
    "Zira-20.wav": (140452, "3cf8c991446c60bee64bac39f44082a44fff5b1c9d9e94616fc7002d41331955",
                   "show an example of tool number one hundred and twenty nine"),
    "Zira-25.wav": (73000, "6cbabe481acc98dd551d03eca96e60bf61428e99722831c3458ccf99ba09fef0",
                   None),
}


def speech_check(k, speech):
    require(speech.get("ready") is True and speech["engine"] == "debian-pocketsphinx-en-us"
            and speech.get("creator_guide") is True, "admission")
    require(isinstance(speech.get("generation"), str), "generation")
    generation = speech["generation"]
    results = {}
    for name, (size, digest, expected) in SAMPLES.items():
        path = ROOT / name
        require(not path.is_symlink() and path.is_file() and path.stat().st_size == size, "sample")
        with path.open("rb") as stream:
            data = stream.read(size + 1)
        require(len(data) == size and hashlib.sha256(data).hexdigest() == digest, "sample")
        request = {"mode": "draft", "guide": "creator", "generation": generation,
                   "audio_b64": base64.b64encode(data).decode("ascii"), "sample_rate": 16000}
        status, reply = k.Coord().call("POST", "/api/voice/utterance", request)
        if expected is None:
            require(status == 400 and "guided request" in reply.get("detail", ""), "near miss")
            results[name] = "refused"
        else:
            require(status == 200 and reply.get("text") == expected and reply.get("guide") == "creator"
                    and reply["engine"] == speech["engine"] and reply.get("persisted_audio") is False
                    and reply.get("offline") is True and {"command", "task_id", "approval", "audio_b64"}.isdisjoint(reply), "draft")
            results[name] = "exact editable draft"
        status, health = k.Coord().call("GET", "/api/health")
        require(status == 200 and health["speech_input"]["generation"] == generation, "session")
    return results


def run(boot):
    # This driver is not included in a product build. It will only
    # inject keystrokes on first boot of the private proof guest.
    require(boot in ("create", "reopen") and os.geteuid() == 0, "private proof only")
    require(Path(__file__).resolve() == ROOT / "creation_proof.py"
            and Path("/etc/systemd/system/hexgenie-focus6-proof.service").is_file()
            and Path("/usr/share/hexgenie/local-tools.lock").read_text().strip() == LOCK, "private proof only")
    sys.path.insert(0, str(ROOT))
    import h1a_kiosk_gates as k
    require(k.in_guest(), "guest")
    k.IN_GUEST = True
    status, health = k.Coord().call("GET", "/api/health")
    speech = health.get("speech_input", {}) if status == 200 else {}
    guided = speech.get("creator_guide") is True
    created, errors = {}, {}
    samples = {}
    if any(os.path.lexists(ROOT / name) for name in SAMPLES):
        try:
            samples = speech_check(k, speech)
        except Exception as exc:
            errors["speech"] = str(exc) if type(exc) is ValueError and str(exc).isalpha() and len(str(exc)) < 22 else type(exc).__name__
    if boot == "reopen":
        require(not STAMP.is_symlink() and STAMP.is_file() and STAMP.stat().st_size < 4096, "missing receipt")
        records = json.loads(STAMP.read_bytes())
    else:
        require(not os.path.lexists(STAMP) and k.wait_room()[0] and k.ping().get("intent") is None, "ready")
    try:
        for label, (request, _) in CASES.items():
            try:
                task_id = type_and_approve(k, request) if boot == "create" else records[label]["id"]
                row = verify(k, label, task_id)
                if boot == "reopen":
                    require(row == records[label], "changed")
                created[label] = row
            except ValueError as exc:
                errors[label] = str(exc) if str(exc).isalpha() and len(str(exc)) < 22 else "validation"
            except Exception as exc:
                errors[label] = type(exc).__name__
            finally:
                if boot == "create" and k.ping().get("intent"):
                    k.safe(lambda: k.press(["esc"]))
                    if not k._wait_intent(lambda x: x is None):
                        errors[label] = "close"
            if label in errors:
                # Never inject a request into an unexpected window.
                break
    finally:
        if "k" in k._KEYS:
            k._KEYS["k"].close()
    if boot == "create":
        STAMP.parent.mkdir(mode=0o700, exist_ok=True)
        with STAMP.open("x", encoding="utf-8") as stream:
            json.dump(created, stream)
    distinct = len({item["id"] for item in created.values()}) == len(CASES)
    return {"phase": boot, "pass": not errors and set(created) == set(CASES) and distinct and guided,
            "guided_available": guided, "synthetic": samples,
            "artifacts": {label: {field: row[field] for field in ("bytes", "sha256")}
                          for label, row in created.items()}, "errors": errors}


if __name__ == "__main__":
    print(json.dumps(run(*sys.argv[1:])))
