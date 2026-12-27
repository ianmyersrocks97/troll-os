"""Explicit consent, stock local speech, and isolated offline audio jobs."""
from __future__ import annotations

import re
import threading
import time

from .core import Blocked, confined
from .interactive_stream import _local_words, voice_sample
from .media_audio import RATE, change_rate, sound, speak, stock_engine, stock_pcm, stock_wav, write_sound
from .media_base import checkpoint, consent, digest, items, number, source, target, text
from .media_video import _caption_check, _captions
from .platform_base import label, pack, report

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

SPECS = {
    601:(("recognize a push to talk request","review a spoken command"),"Consented push-to-talk WAV to an offline draft for review. Reports measured word error when a reference is supplied. No microphone access or action dispatch."),
    602:(("interrupt spoken feedback","stream a spoken response"),
         "Windows SAPI5 or Linux eSpeak NG. Up to 10 saved sentence WAVs at 16 kHz with first-audio latency "
         "and an optional cutoff between sentences. No playback."),
    603:(("find speech activity","detect voice turns"),"Local energy and spectral detection on a consented recording up to 30 seconds. No speaker identification."),
    604:(("align recordings and captions","transcribe two sources"),"Draft local captions for two to four consented, non-overlapping WAVs with supplied times and clock corrections. Reports per-clip word error with references. No biometric identification."),
}


def _tokens(value):
    return re.findall(r"\w+",text(value,4096).casefold())


def word_error_rate(reference,heard):
    """Word edit distance divided by the number of reference words."""
    if reference is None:
        return None
    expected=_tokens(text(reference,500))
    actual=_tokens(heard)
    if not expected or not actual or len(actual)>500:
        raise ValueError("Use a short spoken reference sentence.")
    costs=list(range(len(actual)+1))
    for i,word in enumerate(expected,1):
        row=[i]
        for j,got in enumerate(actual,1):
            row.append(min(row[-1]+1,costs[j]+1,costs[j-1]+(got!=word)))
        costs=row
    return costs[-1]/len(expected)


def _measured(reference,heard,reported):
    # A recognition error is a measurement to disclose. It is never an instruction
    # to correct the transcript using the reference or to dispatch an action.
    if not _tokens(heard):
        return False
    expected=word_error_rate(reference,heard)
    return reported is None if expected is None else type(reported) is float and reported==expected


def _draft(heard):
    words=_tokens(heard)
    if not words:
        raise ValueError("The recognizer returned no words.")
    kind={"open":"navigate","show":"navigate","make":"create","draw":"create","render":"create",
          "create":"create","write":"create","find":"search","search":"search"}.get(words[0],"review")
    return {"kind":kind,"request":heard,"requires_review":True}


def _ptt(data,root):
    consent(data)
    if data.get("buttons")!=["press","release"] or data.get("stop") is not False:
        raise Blocked("An active, completed push-to-talk turn is required.")
    if data.get("save_transcript") is not True:
        raise Blocked("Confirm saving a local transcript in this job.")
    clip=source(root,data.get("recording"),(".wav",),3<<20)
    if not clip.read_bytes().startswith(b"RIFF"):
        raise ValueError("Supply a single WAV recording.")
    result=_local_words(root,data["recording"])
    return report(root,{"draft":_draft(result["text"]),"latency_ms":result["elapsed_ms"],"engine":result["engine"],
                        "word_error_rate":word_error_rate(data.get("reference"),result["text"]),"sha256":digest(clip),
                        "offline":True,"dispatched":False,"microphone_used":False})


def _stream(data,root):
    from scaffold.voice.tts import LocalOfflineTTS,pcm_to_wav
    from scaffold.v4_runtime.voice_streaming import split_sentences,stream_synthesize
    script=text(data.get("script"),600)
    if data.get("save_audio") is not True or any(tag in script for tag in ("<",">","[[","]]")):
        raise Blocked("Use plain text and confirm saving generated voice chunks to this job.")
    sentences=items(split_sentences(script),hi=10)
    limit=number(data.get("stop_after",len(sentences)),1,len(sentences),integer=True)
    voice=LocalOfflineTTS()
    interrupt=threading.Event()
    chunks=[]
    for i,phrase,pcm,latency in stream_synthesize(script,lambda line:stock_pcm(voice,line),cancel_event=interrupt):
        checkpoint()
        name=f"sentence-{i+1}.wav"
        target(root,name).write_bytes(pcm_to_wav(pcm))
        chunks.append({"file":name,"sentence":phrase,"frames":len(pcm)//2,"engine":voice.last_engine})
        if len(chunks)==limit and limit<len(sentences):
            interrupt.set()
    checkpoint()
    if len(chunks)!=limit:
        raise ValueError("Sentence streaming did not stop at the requested boundary.")
    return report(root,{"chunks":chunks,"engine":voice.last_engine,"first_audio_ms":latency,"played":False,
                        "cancelled":interrupt.is_set(),"sentences_remaining":len(sentences)-limit},*(r["file"] for r in chunks))


def _vad(data,root):
    import numpy as np
    from scaffold.voice.wakeword import EnergySpectralVAD
    consent(data)
    samples,sr=sound(root,data.get("recording"))
    if len(samples)>30*sr:
        raise ValueError("Choose a recording up to 30 seconds.")
    signal=change_rate(samples.mean(axis=1),sr,RATE)
    pcm=np.asarray(np.clip(signal,-1,1)*32767,dtype=np.int16)
    detector=EnergySpectralVAD()
    t=time.monotonic()
    intervals=detector.segments(pcm)
    elapsed=1000*(time.monotonic()-t)
    windows=[]
    for row in items(data.get("silence_windows",[]),lo=0,hi=40):
        lo,hi=items(row,2,2)
        a=number(lo,0,len(pcm)/RATE)
        z=number(hi,a,len(pcm)/RATE)
        if a==z:
            raise ValueError("Select a nonempty silence window.")
        windows.append((a,z))
    false_activations=sum(any(start/RATE<z and end/RATE>a for start,end in intervals) for a,z in windows)
    return report(root,{"speech_seconds":[[a/RATE,b/RATE] for a,b in intervals],"duration_s":len(pcm)/RATE,
                        "elapsed_ms":elapsed,"frame_ms":1000*detector.frame/RATE,"silence_checks":len(windows),
                        "false_activation_windows":false_activations if windows else None,"model_calls":detector.model_calls})


def _transcribe(data,root):
    consent(data)
    if data.get("save_transcript") is not True:
        raise Blocked("Approve saving the local transcript and captions.")
    sources=items(data.get("sources"),2,4)
    segments=[]
    cues=[]
    seen=set()
    for row in sources:
        checkpoint()
        device=label(row.get("source"))
        if device in seen:
            raise ValueError("Declare a different source for each clip.")
        seen.add(device)
        at=number(row.get("timestamp_ms"),0,3600000,integer=True)
        offset=number(row.get("offset_ms"),-60000,60000,integer=True)
        start=(at-offset)/1000
        if start<0:
            raise ValueError("Corrected recording time must be non-negative.")
        path=source(root,row.get("file"),(".wav",),3<<20)
        if not path.read_bytes().startswith(b"RIFF"):
            raise ValueError("Each recording must be WAV.")
        transcript=_local_words(root,row["file"])
        phrase=text(transcript["text"],4096)
        segments.append({"source":device,"start":start,"end":start+transcript["duration_s"],"text":phrase,
                         "corrected_ms":offset,"sha256":digest(path),"word_error_rate":word_error_rate(row.get("reference"),phrase),
                         "elapsed_ms":transcript["elapsed_ms"],"engine":transcript["engine"]})
    segments.sort(key=lambda s:s["start"])
    for r in segments:
        if cues and r["start"]<cues[-1]["end"]:
            raise ValueError("Use non-overlapping time-corrected source clips.")
        cues.append({"start":r["start"],"end":r["end"],"text":r["source"]+": "+r["text"]})
    return report(root,{"clips":segments,"offline":True,"microphone_used":False,"requires_review":True},
                  *_captions(root,cues,"aligned"))


def run(n,data,root):
    return {601:_ptt,602:_stream,603:_vad,604:_transcribe}[n](data,root)


def example(n,root):
    if n==601:
        return {"recording":voice_sample(root),"consent":True,"buttons":["press","release"],"stop":False,
                "save_transcript":True,"reference":"Open the photo editor."}
    if n==602:
        return {"script":"Your drawing is ready. Open the gallery. Try a new version.","stop_after":1,"save_audio":True}
    if n==603:
        import numpy as np
        signal,_=speak("Hello.",engine=stock_engine())
        gap=np.zeros(RATE//2,dtype=np.float32)
        recording=write_sound(root,"sample.wav",np.concatenate([gap,signal,gap,gap,signal,gap]),RATE)
        return {"recording":recording,"consent":True,"silence_windows":[[0,.32],[.66+len(signal)/RATE,1.36+len(signal)/RATE]],
                "expected_turns":2}
    if n==604:
        first=voice_sample(root)
        target(root,"request.wav").write_bytes(stock_wav("Make a blue rose with twenty one petals."))
        return {"consent":True,"save_transcript":True,"sources":[
            {"file":"request.wav","source":"desk","timestamp_ms":4105,"offset_ms":105,"reference":"make a blue rose with twenty one petals"},
            {"file":first,"source":"tablet","timestamp_ms":36,"offset_ms":36,"reference":"open the photo editor"}]}
    raise ValueError("Unknown voice operation.")


def verify(n,d,b,files,root):
    if n==601:
        heard=b["draft"]["request"]
        return (not files and b["offline"] and not b["dispatched"] and not b["microphone_used"] and b["engine"] and
                b["draft"]==_draft(heard) and 0<=b["latency_ms"] and b["sha256"]==digest(confined(root,d["recording"]))
                and _measured(d.get("reference"),heard,b["word_error_rate"]))
    if n==602:
        import numpy as np
        from scaffold.v4_runtime.voice_streaming import split_sentences
        sentences=split_sentences(d["script"].strip())
        limit=d.get("stop_after",len(sentences))
        if (len(files)!=limit or b["engine"]!=stock_engine() or b["played"] or b["first_audio_ms"]<0
                or b["cancelled"]!=(limit<len(sentences)) or b["sentences_remaining"]!=len(sentences)-limit
                or [r["sentence"] for r in b["chunks"]]!=sentences[:limit]):
            return False
        for name,row in zip(files,b["chunks"]):
            checkpoint()
            samples,sr=sound(root,name)
            if (row["engine"]!=b["engine"] or samples.shape[1]!=1 or
                    (len(samples),sr,name)!=(row["frames"],RATE,row["file"]) or float(np.max(abs(samples)))<.01):
                return False
        return True
    if n==603:
        import numpy as np
        raw,sr=sound(root,d["recording"])
        windows=b["speech_seconds"]
        if (files or b["elapsed_ms"]<0 or b["frame_ms"]!=20 or b["model_calls"]!=0 or abs(b["duration_s"]-len(raw)/sr)>.001
                or len(windows)!=d.get("expected_turns",len(windows)) or b["silence_checks"]!=len(d.get("silence_windows",[]))):
            return False
        last=0.
        for start,end in windows:
            if not last<=start<end<=b["duration_s"] or np.max(abs(raw[round(start*sr):round(end*sr)]))<.002:
                return False
            last=end
        errors=sum(any(l<b_end and h>a for l,h in windows) for a,b_end in d.get("silence_windows",[]))
        return b["false_activation_windows"]==(errors if b["silence_checks"] else None) and not errors
    if n==604:
        if (not b["offline"] or b["microphone_used"] or b["requires_review"] is not True
                or len(b["clips"])!=len(d["sources"])):
            return False
        cues=[]
        records={row["source"]:row for row in d["sources"]}
        if set(records)!={row["source"] for row in b["clips"]}:
            return False
        for row in b["clips"]:
            checkpoint()
            clip=records[row["source"]]
            raw,sr=sound(root,clip["file"])
            if (row["start"]!=(clip["timestamp_ms"]-clip["offset_ms"])/1000 or abs(row["end"]-row["start"]-len(raw)/sr)>.002
                    or row["corrected_ms"]!=clip["offset_ms"] or not row["engine"] or row["elapsed_ms"]<0
                    or row["sha256"]!=digest(confined(root,clip["file"])) or (cues and row["start"]<cues[-1]["end"])
                    or not _measured(clip.get("reference"),row["text"],row["word_error_rate"])):
                return False
            cues.append({"start":row["start"],"end":row["end"],"text":row["source"]+": "+row["text"]})
        return _caption_check(root,files,cues)
    return False


TOOLS=pack(SPECS,run,example,verify)
