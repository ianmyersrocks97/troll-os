"""Offline, file-only SAPI fixture adapter. Never route speech to a speaker."""
import hashlib
import json
from pathlib import Path
import re
import time
import wave

ROOT = Path(__file__).resolve().parents[2]
RECEIPT = Path(__file__).with_name("w28-event.json")
PIN = "564a98d5361b5c6daf8c4772e230122c342020a85722c2e5a57617669b7993bd"
ZIRA = "Microsoft Zira Desktop - English (United States)"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def narration(raw):
    require(hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == PIN, "unreviewed receipt")
    event = json.loads(raw)
    require(event["state"] == "ACCEPTED" and event["checkpoint"] == "committed"
            and event["verified_checklists"] == 1 and event["superseded"] == "CANCELLED"
            and event["verified_spans"] == 4, "unsupported claim")
    # Recover the disposable fixture from its public sample seed, then validate both source hashes.
    from scaffold.runner.genie_notes import sample
    pair = next(iter(event["sources"])).split("-")[0]
    old, new = sample(pair)
    for i, data in enumerate((old, new), 1):
        require(hashlib.sha256(data).hexdigest() == event["sources"][f"{pair}-v{i}.txt"], "source drift")
    days = [int(re.fullmatch(rb"Review deadline: 2027-08-(\d\d)", doc.splitlines()[0])[1])
            for doc in (old, new)]
    require(days == [7, 8], "unsupported dates")
    return dict(event=event["job"], cursor=event["cursor"], evidence=PIN, days=days, seat="Notes",
                text="In this test, the review deadline moved from August seventh to August eighth. "
                     "After a restart, Notes saved one corrected checklist, with both sources cited.")


def speak(folder, *, mute=False, interrupt=False):
    line = narration(RECEIPT.read_bytes())
    if mute:
        return dict(muted=True, generated=False, event=line["event"])
    from win32com.client.dynamic import Dispatch
    path = folder / ("interrupt.wav" if interrupt else "narration.wav")
    require(not path.exists() and path.resolve() == path, "output already exists or redirected")
    voice = Dispatch("SAPI.SpVoice")
    tokens = voice.GetVoices()
    voice.Voice = next(tokens.Item(i) for i in range(tokens.Count) if tokens.Item(i).GetDescription() == ZIRA)
    stream = Dispatch("SAPI.SpFileStream")
    stream.Open(str(path), 3, False)
    try:
        voice.AudioOutputStream = stream
        voice.Rate = 0
        start = time.monotonic()
        voice.Speak(line["text"], 1 | 16)  # asynchronous, never XML
        if interrupt:
            voice.Speak("", 1 | 2 | 16)
        first = None
        while not voice.WaitUntilDone(2):
            if first is None and path.stat().st_size > 64:
                first = time.monotonic() - start
            if time.monotonic() - start > 30 or (ROOT/"STOP").exists() or (ROOT/"ledger/overseer/STOP").exists():
                voice.Speak("", 1 | 2 | 16)
                raise ValueError("stop")
    finally:
        stream.Close()
    elapsed = time.monotonic() - start
    with wave.open(str(path), "rb") as wav:
        seconds = wav.getnframes() / wav.getframerate()
        if not interrupt:
            require(seconds > 4 and any(wav.readframes(wav.getnframes())), "empty speech")
    return dict(line=line, voice=ZIRA, interrupted=interrupt, duration_s=seconds,
                first_file_data_s=first, elapsed_s=elapsed, live_playback=False)
