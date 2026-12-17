"""Windows-only fixed synthetic file turns. No CLI, devices or service."""
from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Thread
from types import MappingProxyType

from scaffold.runner import file_primitives as files, media_primitives as media, stage_receipt as stage
from scaffold.runner.file_primitives import _require

_HIVE = Path(__file__).resolve().parents[2]
if str(_HIVE) not in sys.path:
    sys.path.insert(0, str(_HIVE))
from scaffold.hive_root import HIVE_PKG  # noqa: E402

ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
LEDGER = ROOT / "ledger/overseer"
PACKET = LEDGER / "packets/W13-FILE/a1"
SHELL = Path("C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
LIB = Path("C:/Windows/Microsoft.NET/assembly/GAC_MSIL/System.Speech/v4.0_4.0.0.0__31bf3856ad364e35/System.Speech.dll")
HELPER = HIVE_PKG / "windows_speech.ps1"
PINS = MappingProxyType({
    SHELL: "95ce2acbc6cd9d7f4a22759d39a8d40fc2a53ceeecf068ef856849f0d2076961",
    LIB: "a5824a64a0e976fe257503c9c603e2bb04db47e42f99c2ea4ad8f44e3daefe38",
    HELPER: "122d0a8b1dda59b1e9d3cb717f21505a64602e3e9b77cc0df406da61389e0e38",
})
GRAMMAR = ("red kite", "blue lantern", "green garden")
ENGINE = "MS-1033-80-DESK"
VOICE = "Microsoft Zira Desktop"
RATE = 22050
CHILD_SECONDS = 12
QUIET = "4179345621c3f076244a8f33051eade9e9ef423f357c2048f4858a36cf8d9ccc"
TURN = ("cue_tts", "cue_asr", "reply_tts", "file_timing")
REVIEW = ("review_reel",)
# Three enrolled fictional guides. One response row and one edit plan each.
ACTORS = MappingProxyType({
    "FERN": ("garden", "f", 900, 12000),
    "RAMI": ("room", "r", 1400, 15000),
    "WISP": ("workshop", "w", 1900, 18000),
})

# Frozen whole-WAV fixtures from the independent enrollment pass.
WAV = MappingProxyType({
    "c0": "5446b2c7de969c1426595da3355b74447e9130b4d2cf8ea8e051ada658ff977b",
    "c1": "dd75a94412746b888788c166e0164e5a59b041b4b1f91a39da249bc1c35ee2d6",
    "c2": "d1108073a2337abbd7cf199269fb2e42f902bc7ed7574fc3e91f95ecec70857e",
    "f0": "dd569ba9553a494f2a0c2fb25a6312bc3b3327c17e6423a16f53139038866925",
    "f1": "66fa8a6a68af0a416a31518c95865198ae7af5994f8438f309542b8015625626",
    "f2": "62ac7f68b4642c08bc87dfedb3abb8b7634fd70f37fefb4754c599d33169a0cc",
    "r0": "461941448d2f8752659bb7a1342a2e9e07165642f707ba21bb356276a002609b",
    "r1": "994537c4e8a19732273e613fb94a9850545da41484775a01b6c72e01abbe8ae3",
    "r2": "7724a85336dd09c8c8a05aa87b8b461a57380c9f563970c66c1974a34e24cc05",
    "w0": "92258692d57fdaffb1986082d61a206c9d53233d41e4dc058deab4351d7378c7",
    "w1": "5579fbd6aa1f2e7996f4b42f3b4dd7535d555da13aa12d1f4584e31be416d6c6",
    "w2": "e8ab920101628aa3af97ec5b37c66094dd76c2afa5f62a5711c29237ef7e7ac2",
})

# No substitutions into code. IDs on stdin select only these literal phrases.
SYNTH = r"""
$ErrorActionPreference = 'Stop'
$lines = @{
    c0='red kite'; c1='blue lantern'; c2='green garden'
    f0='Look above the rose bed.'; f1='Turn toward the pond.'; f2='Take the shaded path.'
    r0='Look above the window.'; r1='Turn toward the desk.'; r2='Take the side door.'
    w0='Look above the workbench.'; w1='Turn toward the shelf.'; w2='Take the marked aisle.'
}
$id = [Console]::In.ReadToEnd()
if (!$lines.ContainsKey($id)) {throw 'phrase'}
Add-Type -AssemblyName System.Speech
$lib = [System.Speech.Synthesis.SpeechSynthesizer].Assembly.Location
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $lib).Hash -ne 'a5824a64a0e976fe257503c9c603e2bb04db47e42f99c2ea4ad8f44e3daefe38') {throw 'assembly'}
$buf = New-Object System.IO.MemoryStream
$tts = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $tts.SetOutputToWaveStream($buf)
    $tts.SelectVoice('Microsoft Zira Desktop')
    if ($tts.Voice.Name -cne 'Microsoft Zira Desktop') {throw 'voice'}
    $tts.Rate = 0
    $tts.Speak($lines[$id])
    $tts.SetOutputToNull()
    if ($buf.Length -gt 250000) {throw 'size'}
    $out = $buf.ToArray()
    [Console]::OpenStandardOutput().Write($out,0,$out.Length)
} finally { $tts.Dispose(); $buf.Dispose() }
"""


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _pins():
    identities = []
    for path, expected in PINS.items():
        stage._directory(path.parent)
        info = path.lstat()
        _require(path.resolve(strict=True) == path and info.st_size < 6_000_000
                 and sha(path.read_bytes()) == expected)
        identities.append(files._identity(info))
    return identities


def _native(directory, line, wav, check):
    """One private profile per child. Fixed 5 s recognizer, 12 s process budget."""
    check()
    _require(directory.parent == Path.cwd() and directory.parent.parent == PACKET)
    stage._directory(directory)
    before = _pins()
    command = [str(SHELL), "-NoProfile", "-NonInteractive", "-NoLogo"]
    with tempfile.TemporaryDirectory(dir=directory, prefix="native-") as temp:
        home = Path(temp)
        stage._directory(home)
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE",
            "NUMBER_OF_PROCESSORS", "PATHEXT", "OS"}}
        env.update(dict.fromkeys(("TMP", "TEMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME",
                                  "XDG_CACHE_HOME", "XDG_CONFIG_HOME"), temp))
        env.update(PATH=str(SHELL.parent) + r";C:\Windows\System32", PSModulePath=str(SHELL.parent / "Modules"),
                   PSModuleAnalysisCachePath=str(home / "module.cache"), POWERSHELL_TELEMETRY_OPTOUT="1",
                   DO_NOT_TRACK="1")
        if line is None:
            _require(type(wav) is bytes and len(wav) <= 250000
                     and sha(wav) in (WAV["c0"], WAV["c1"], WAV["c2"], QUIET))
            path = home / "cue.wav"
            with path.open("xb") as out:
                out.write(wav)
            identity = files._regular(path, 250000)
            _require(files._read(path, identity) == wav)
            command.extend(("-File", str(HELPER)))
            data = json.dumps(dict(recognizer_id=ENGINE, culture="en-US", phrases=GRAMMAR,
                                   wav=str(path), timeout_s=5)).encode("ascii")
        else:
            _require(type(line) is str and len(line) == 2 and line[0] in "cfrw" and line[1] in "012"
                     and wav is None)
            command.extend(("-Command", SYNTH))
            data = line.encode("ascii")
        check()
        # Drain at most the permitted output plus one byte, including diagnostics.
        limit = 65536 if line is None else 250000
        deadline = time.monotonic() + CHILD_SECONDS
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              cwd=temp, env=env, creationflags=subprocess.CREATE_NO_WINDOW) as child:
            output = []
            reader = Thread(target=lambda: output.append(child.stdout.read(limit + 1)))
            reader.start()
            try:
                child.stdin.write(data)
                child.stdin.close()
                while child.poll() is None:
                    check()
                    if time.monotonic() >= deadline:
                        raise TimeoutError
                    _require(not output or len(output[0]) <= limit)
                    time.sleep(0.02)
                _require(child.returncode == 0 and time.monotonic() < deadline)
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=3)
                reader.join(timeout=3)
                _require(not reader.is_alive() and _pins() == before)
            _require(len(output) == 1 and 0 < len(output[0]) <= limit)
            raw = output[0]
        check()
        if line is None:
            _require(files._regular(path, 250000) == identity and files._read(path, identity) == wav)
    _require(not os.path.lexists(temp))
    return raw


def _samples(raw):
    """Zira's 18-byte WAVEFORMATEX, exact sizes, no other chunks."""
    _require(type(raw) is bytes and 46 < len(raw) <= 250000 and len(raw) % 2 == 0)
    _require(raw[:46] == struct.pack("<4sI8sIHHIIHHH4sI", b"RIFF", len(raw)-8, b"WAVEfmt ",
                                    18, 1, 1, RATE, RATE*2, 2, 16, 0, b"data", len(raw)-46))
    return struct.unpack_from(f"<{(len(raw)-46)//2}h", raw, 46)


def _choice(raw, cue, index):
    record = json.loads(raw)
    _require(type(record) is dict and "error" not in record)
    engine, assembly, result = record["recognizer"], record["assembly"], record["result"]
    _require(record["schema"] == "hive-native-speech-v1" and engine["id"] == ENGINE and engine["culture"] == "en-US"
             and assembly["sha256"] == PINS[LIB] and Path(assembly["location"]) == LIB
             and record["wav_sha256_before"] == record["wav_sha256_after"] == sha(cue) == WAV[f"c{index}"]
             and record["audio_format"] == dict(encoding="Pcm", sample_rate=RATE, bits=16, channels=1)
             and result["status"] == "recognized" and result["text"] == GRAMMAR[index]
             and type(result["confidence"]) in (int, float) and 0.80 <= result["confidence"] <= 1)
    return result["text"], result["confidence"]


def _envelope(raw):
    """Exact above-threshold runs and 220-frame peak mouth cues, end exclusive."""
    samples = _samples(raw)
    runs, activity = [], []
    start = None
    for i, sample in enumerate(samples):
        if abs(sample) >= 512:
            if start is None:
                start = i
        elif start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(samples)))
    for i in range(0, len(samples), 220):
        block = samples[i:i+220]
        activity.append((i, i+len(block), max(map(abs, block))))
    return tuple(runs), tuple(activity)


class Timeline:
    """Pull-only timing metadata. No queue, clock, renderer or audio device."""

    def __init__(self, activity, check):
        self._remaining = iter(activity)
        self._check = check
        self.paused = False

    def interrupt(self):
        self._remaining = iter(())

    def pull(self):
        try:
            self._check()
            return None if self.paused else next(self._remaining, None)
        except Exception:
            self.interrupt()
            return None


@dataclass(frozen=True, slots=True, repr=False)
class Turn:
    cue: bytes
    text: str
    confidence: float
    line: str
    reply: bytes
    first: int
    last: int
    end: int
    timeline: Timeline
    stage_ms: tuple


def manifest(actor, index, operations):
    """Closed enrollment. Host approval covers both exact WAVs before synthesis."""
    _require(type(actor) is str and actor in ACTORS and type(index) is int and index in range(3)
             and operations in (TURN, REVIEW))
    config = ACTORS[actor]
    work = f"HX-W13-{actor}-{index}"
    data = dict(work=work, actor=actor, config=config, voice=VOICE, routine=sha(SYNTH.encode("ascii")),
                grammar=GRAMMAR, engine=ENGINE, index=index, cue=WAV[f"c{index}"],
                reply=WAV[f"{config[1]}{index}"], operations=operations)
    return work, json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")


def _elapsed(start):
    return round((time.perf_counter() - start) * 1000, 3)


class _Binding:
    """Host-only state. One work directory per character and cue, one attempt per task."""

    def __init__(self, host, actor, index, operations, grants):
        _require(type(host) is media.MediaHost and host._root == Path.cwd() and host._root.parent == PACKET)
        self.host = host
        self.work, self.approved = manifest(actor, index, operations)
        self.directory = host._root / self.work
        self.identity = stage._directory(self.directory)
        self.marker = self.directory / (operations[0] + ".used")
        _require(type(grants) is tuple and len(grants) == len(operations))
        self.grants = grants
        for grant, op in zip(grants, operations):
            _require(type(grant) is stage.Grant and grant.vault_ref is None
                     and type(grant.work_id) is str and grant.work_id == self.work
                     and type(grant.destination) is type(self.directory)
                     and str(grant.destination) == str(self.directory / op)
                     and type(grant.operation) is str and grant.operation == op
                     and type(grant.input_digest) is str
                     and grant.input_digest == sha(op.encode("ascii") + b"\0" + self.approved)
                     and type(grant.expires_ns) is int and grant.expires_ns <= time.time_ns() + 120_000_000_000)
        self.check()

    def check(self):
        _require(not any(os.path.lexists(p / "STOP") for p in (ROOT, PACKET, self.directory)))
        _require(os.path.samestat(self.identity, stage._directory(self.directory)))
        self.host._check(self.grants[0])
        for grant in self.grants:
            _require(grant.active() and not os.path.lexists(grant.destination))

    def permit(self, index):
        self.check()
        self.host._permit(self.grants[index])
        self.check()

    def claim(self, request):
        _require(type(request) is bytes and request == self.approved)
        for i in range(len(self.grants)):
            self.permit(i)
        # A failed attempt also consumes the slot. Never retry an ambiguous child.
        with self.marker.open("xb"):
            pass
        self.check()


def bind_turn(host, actor, index, grants):
    bound = _Binding(host, actor, index, TURN, grants)

    def submit(request):
        try:
            bound.claim(request)
            times = []

            def speech(step, line, wav=None):
                bound.permit(step)
                start = time.perf_counter()
                data = _native(bound.directory, line, wav, bound.check)
                times.append(_elapsed(start))
                if line is not None:
                    _require(sha(data) == WAV[line])
                return data

            cue = speech(0, f"c{index}")
            start = time.perf_counter()
            runs, _ = _envelope(cue)
            first, last = runs[0][0], runs[-1][1]
            # Require 100 ms of actual trailing quiet, rounded to whole samples.
            end = last + RATE // 10
            _require(end <= (len(cue) - 46) // 2)
            times.append(_elapsed(start))
            text, confidence = _choice(speech(1, None, cue), cue, index)
            line = ACTORS[actor][1] + str(GRAMMAR.index(text))
            reply = speech(2, line)
            bound.permit(3)
            start = time.perf_counter()
            audible, activity = _envelope(reply)
            _require(audible)
            times.append(_elapsed(start))
            bound.check()
            return Turn(cue, text, confidence, line, reply, first, last, end,
                        Timeline(activity, bound.check), tuple(times))
        except Exception:
            return "denied"

    return submit


def bind_review(host, actor, index, grants, edits):
    """Separate W04 consent and two W08 approvals for a synthetic review excerpt."""
    bound = _Binding(host, actor, index, REVIEW, grants)
    _, prefix, start, peak = ACTORS[actor]
    _require(type(edits) is tuple and len(edits) == 2)
    steps = []
    for grant, op, args in zip(edits, ("audio_trim", "audio_normalize"),
                               (dict(start=start, end=start+16000), dict(peak=peak))):
        _require(type(grant) is stage.Grant and type(grant.work_id) is str and grant.work_id == bound.work
                 and type(grant.operation) is str and grant.operation == op and type(grant.destination) is type(host._root)
                 and type(grant.expires_ns) is int and grant.expires_ns <= grants[0].expires_ns)
        call = host.bind_media(directory=grant.destination.parent, grant=grant)
        steps.append((call, dict(operation=op, capability="HIVE-324", work_id=bound.work, **args)))

    def submit(request, source):
        try:
            _require(type(source) is bytes and len(source) <= 250000 and sha(source) == WAV[f"{prefix}{index}"])
            bound.claim(request)
            _require(RATE <= min(len(_samples(source)), media.MAX_FRAMES))
            raw = media._header(RATE, 2, RATE*2) + source[46:46+RATE*2]
            times = []
            for call, args in steps:
                bound.check()
                _require(all(g.active() for g in edits))
                start_time = time.perf_counter()
                result = call(args, raw)
                _require(type(result) is media.Result and result.operation == args["operation"]
                         and result.capability == "HIVE-324")
                raw = result.value
                times.append(_elapsed(start_time))
            bound.check()
            _require(all(g.active() for g in edits))
            return raw, tuple(times)
        except Exception:
            return "denied"

    return submit
