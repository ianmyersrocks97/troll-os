"""Ian's offline small.en pack. Fixed local data and native CPU inference only."""
import hashlib
import re
import stat
import sys
from pathlib import Path

ENGINE = "whisper-small.en-cpu"
# This covers cold USB reads and hashing as well as CPU recognition.
TIMEOUT = 180
PACK = Path("/usr/share/hexgenie/models/faster-whisper-small.en")
RUNTIME = Path("/usr/lib/hexgenie/private-dictation")
WHEEL = "ctranslate2-4.8.1-cp313-cp313-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"
WHEEL_PIN = (39529085, "4242a7f8e285f922525f4cffd5b1fb43cbacc61d0611cf54832e9c447d030840")
FILES = {
    "model.bin": (483545366, "62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a"),
    "config.json": (2657, "666a9605530ac1f61fa8177f3702b4dacec9966749e42610839fcc32661d5fae"),
    "tokenizer.json": (2128466, "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
    "vocabulary.txt": (422309, "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
}


def checked(path, pin, *, installed=False):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_size != pin[0]
            or installed and (info.st_uid or info.st_mode & 0o222)):
        raise ValueError("Unexpected private speech file")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != pin[1]:
            raise ValueError("Invalid private speech digest")


def present():
    try:
        if not (RUNTIME / "ctranslate2/__init__.py").is_file():
            return False
        for name, (size, _) in FILES.items():
            st = (PACK / name).lstat()
            if (not stat.S_ISREG(st.st_mode) or st.st_size != size or st.st_uid or st.st_mode & 0o222):
                return False
        return True
    except OSError:
        return False


def features(pcm):
    """Whisper's 16 kHz, 25 ms periodic Hann window and 80 Slaney Mel bands."""
    import numpy as np
    if not 0 < len(pcm) <= 960000 or len(pcm) % 2:
        raise ValueError("Expected up to 30 seconds of PCM16")
    audio = np.frombuffer(pcm, "<i2").astype(np.float32) / 32768
    if np.max(np.abs(audio)) < .003 or np.std(audio) < .0005:
        return None
    audio = np.pad(audio, (0, 480000 - len(audio)))
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(audio, 200, mode="reflect"), 400)[::160][:-1]
    power = np.abs(np.fft.rfft(frames * np.hanning(401)[:-1])) ** 2
    scale = np.log(6.4) / 27
    mel = np.linspace(0, 15 + np.log(8) / scale, 82)
    hz = np.where(mel < 15, mel * (200 / 3), 1000 * np.exp(scale * (mel - 15)))
    ramps = hz[:, None] - np.arange(201) * 40
    delta = np.diff(hz)[:, None]
    weights = np.maximum(0, np.minimum(-ramps[:-2] / delta[:-1], ramps[2:] / delta[1:]))
    weights *= 2 / (hz[2:] - hz[:-2])[:, None]
    spec = np.log10(np.maximum(1e-10, weights @ power.T))
    return np.ascontiguousarray(((np.maximum(spec, spec.max() - 8) + 4) / 4)[None], dtype=np.float32)


def speech_in(pcm):
    """Reject steady hum and hiss. Count loud frames even for a short word in a long capture."""
    import numpy as np
    frames = len(pcm) // 640
    if frames < 10:
        return False
    x = np.frombuffer(pcm, "<i2", count=frames * 320).reshape(frames, 320).astype(float)
    level = np.sqrt((x * x).mean(axis=1)) + 1
    loud = np.partition(level, -5)[-5]
    if loud < 40:
        return False
    if loud >= 2 * np.percentile(level, 10):
        return True
    # A tightly trimmed word may have no silence. Keep changing sounds, but
    # reject a stationary tone or flat, steady hiss before loading the model.
    power = np.abs(np.fft.rfft(x * np.hanning(320), axis=1)) ** 2
    fraction = power / (power.sum(axis=1, keepdims=True) + 1)
    concentrated = np.partition(fraction, -3, axis=1)[:, -3:].sum(axis=1)
    if np.median(concentrated) > .97:
        return False
    return bool(np.percentile(level, 90) > 1.20 * np.percentile(level, 10)
                or np.percentile(concentrated, 75) > .35)


def draft_text(text):
    # Reject subtitle artifacts, never turn them into a command.
    if re.fullmatch(r"\s*(?:(?:\[[^\]]*\]|\([^)]*\)|(?:thank you|thanks) for watching)[.!]?\s*)+", text, re.I):
        return ""
    return text.strip()


def decode(pcm, directory, *, desktop_draft=False):
    import ctranslate2 as ct
    from tokenizers import Tokenizer
    x = features(pcm)
    if x is None:
        return ""
    if ct.__version__ != "4.8.1":
        raise ValueError("Unexpected dictation runtime")
    tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
    model = ct.models.Whisper(str(directory), device="cpu", compute_type="int8", intra_threads=4, inter_threads=1)
    prompt = [tokenizer.token_to_id(t) for t in ("<|startoftranscript|>", "<|notimestamps|>")]
    if desktop_draft:
        # Fixed spelling context, no commands, past user speech or generated text substitution.
        names = tokenizer.encode(" Troll OS, Trollie, Gesture Lab.", add_special_tokens=False).ids
        prompt = [tokenizer.token_to_id("<|startofprev|>"), *names, *prompt]
    result, = model.generate(ct.StorageView.from_array(x), [prompt], beam_size=5,
                             return_scores=True, return_no_speech_prob=True)
    if result.no_speech_prob >= .6 or result.scores[0] < -1:
        return ""
    return draft_text(tokenizer.decode(result.sequences_ids[0], skip_special_tokens=True))


def main():
    pcm = sys.stdin.buffer.read(960001)
    if not 0 < len(pcm) <= 960000 or len(pcm) % 2:
        raise ValueError("Expected up to 30 seconds of PCM16")
    if not speech_in(pcm):
        return
    if not present() or PACK.resolve() != PACK or RUNTIME.resolve() != RUNTIME:
        raise ValueError("Missing private English dictation")
    if {file.name for file in PACK.iterdir()} != set(FILES):
        raise ValueError("Unexpected model contents")
    for name, pin in FILES.items():
        checked(PACK / name, pin, installed=True)
    sys.path.insert(0, str(RUNTIME))
    text = decode(pcm, PACK, desktop_draft=sys.argv[1:] == ["--desktop-draft"])
    sys.stdout.buffer.write(text.encode("utf8"))


if __name__ == "__main__":
    main()
