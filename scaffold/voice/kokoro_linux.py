"""Optional, private CPU narration. Only the exact owner-staged English ONNX pair."""
from __future__ import annotations

import io
import re
import stat
import subprocess
import sys
import wave
from pathlib import Path

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
PACK = Path("/usr/share/hexgenie/models/kokoro-en")
REVISION = "1939ad2a8e416c0acfeecc08a694d14ef25f2231"
FILES = {
    "model.onnx": (325532232, "8fbea51ea711f2af382e88c833d9e288c6dc82ce5e98421ea61c058ce21a34cb"),
    "af_heart.bin": (522240, "d583ccff3cdca2f7fae535cb998ac07e9fcb90f09737b9a41fa2734ec44a8f0b"),
}
# Phoneme indices from the existing hexgrad/Kokoro-82M f3ff3571 config.json.
_VOCAB = {
    ';': 1, ':': 2, ',': 3, '.': 4, '!': 5, '?': 6, '\u2014': 9,
    '\u2026': 10, '"': 11, '(': 12, ')': 13, '\u201c': 14, '\u201d': 15, ' ': 16,
    '\u0303': 17, '\u02a3': 18, '\u02a5': 19, '\u02a6': 20, '\u02a8': 21, '\u1d5d': 22, '\uab67': 23,
    'A': 24, 'I': 25, 'O': 31, 'Q': 33, 'S': 35, 'T': 36, 'W': 39,
    'Y': 41, '\u1d4a': 42, 'a': 43, 'b': 44, 'c': 45, 'd': 46, 'e': 47,
    'f': 48, 'h': 50, 'i': 51, 'j': 52, 'k': 53, 'l': 54, 'm': 55,
    'n': 56, 'o': 57, 'p': 58, 'q': 59, 'r': 60, 's': 61, 't': 62,
    'u': 63, 'v': 64, 'w': 65, 'x': 66, 'y': 67, 'z': 68, '\u0251': 69,
    '\u0250': 70, '\u0252': 71, '\xe6': 72, '\u03b2': 75, '\u0254': 76, '\u0255': 77, '\xe7': 78,
    '\u0256': 80, '\xf0': 81, '\u02a4': 82, '\u0259': 83, '\u025a': 85, '\u025b': 86, '\u025c': 87,
    '\u025f': 90, '\u0261': 92, '\u0265': 99, '\u0268': 101, '\u026a': 102, '\u029d': 103, '\u026f': 110,
    '\u0270': 111, '\u014b': 112, '\u0273': 113, '\u0272': 114, '\u0274': 115, '\xf8': 116, '\u0278': 118,
    '\u03b8': 119, '\u0153': 120, '\u0279': 123, '\u027e': 125, '\u027b': 126, '\u0281': 128, '\u027d': 129,
    '\u0282': 130, '\u0283': 131, '\u0288': 132, '\u02a7': 133, '\u028a': 135, '\u028b': 136, '\u028c': 138,
    '\u0263': 139, '\u0264': 140, '\u03c7': 142, '\u028e': 143, '\u0292': 147, '\u0294': 148, '\u02c8': 156,
    '\u02cc': 157, '\u02d0': 158, '\u02b0': 162, '\u02b2': 164, '\u2193': 169, '\u2192': 171, '\u2197': 172,
    '\u2198': 173, '\u1d7b': 177,
}


def installed():
    from .system_voice import available
    try:
        if PACK.resolve() != PACK:
            return False
        for name, (size, _) in FILES.items():
            info = (PACK / name).lstat()
            if info.st_uid or info.st_mode & 0o222 or not stat.S_ISREG(info.st_mode) or info.st_size != size:
                return False
        return available()
    except InterruptedError:
        raise
    except OSError:
        return False


def validate(settings):
    text = settings.get("text")
    if (set(settings) - {"text", "voice"} or settings.get("voice", "af_heart") != "af_heart"
            or not isinstance(text, str) or not 0 < len(text.strip()) <= len(text) <= 1000
            or any(x in text for x in ("<", ">", "[[", "]]", "\0"))):
        raise ValueError("Use up to 1,000 characters of plain English text with the Heart voice.")
    return text


def tokens(ipa):
    # eSpeak uses diphthongs and affricates where the model uses single symbols.
    for src, dst in (("\u200d", ""), ("\u0361", ""), ("a\u026a", "I"), ("a\u028a", "W"),
                     ("e\u026a", "A"), ("o\u028a", "O"), ("\u0254\u026a", "Y"),
                     ("d\u0292", "\u02a4"), ("t\u0283", "\u02a7"), ("\u025d", "\u025c\u0279"),
                     ("g", "\u0261"), ("\u026b", "l")):
        ipa = ipa.replace(src, dst)
    ipa = " ".join(ipa.split())
    if not ipa or any(c not in _VOCAB for c in ipa):
        raise ValueError("Unsupported pronunciation")
    return [_VOCAB[c] for c in ipa]


def render(text, session, styles, phonemes):
    import numpy as np
    audio = io.BytesIO()
    frames = 0
    with wave.open(audio, "wb") as writer:
        writer.setparams((1, 2, 24000, 0, "NONE", ""))
        for chunk in re.findall(r"[^.!?\n]+[.!?]*", text):
            if not chunk.strip():
                continue
            ids = tokens(phonemes(chunk))
            for start in range(0, len(ids), 450):
                part = ids[start:start+450]
                signal = session.run(None, {"input_ids": np.array([[0, *part, 0]], dtype=np.int64),
                                    "style": styles[len(part)], "speed": np.ones(1, dtype=np.float32)})[0].ravel()
                frames += len(signal)
                if not signal.size or frames > 24000 * 180 or not np.isfinite(signal).all():
                    raise ValueError("Invalid voice result")
                writer.writeframes((np.clip(signal, -1, 1) * 32767).astype("<i2").tobytes())
    return audio.getvalue()


def load():
    import numpy as np
    import onnxruntime as ort
    from .private_dictation import checked
    if PACK.resolve() != PACK or {p.name for p in PACK.iterdir()} != FILES.keys():
        raise ValueError("Unexpected voice pack")
    for name, pin in FILES.items():
        checked(PACK / name, pin, installed=True)
    options = ort.SessionOptions()
    options.intra_op_num_threads, options.inter_op_num_threads = 3, 1
    session = ort.InferenceSession((PACK / "model.onnx").read_bytes(), sess_options=options,
                                   providers=["CPUExecutionProvider"])
    styles = np.fromfile(PACK / "af_heart.bin", dtype="<f4").reshape(510, 1, 256)
    return session, styles


def main():
    from . import system_voice
    text = validate({"text": sys.stdin.buffer.read(4001).decode("utf8")})
    if not installed():
        raise ValueError("Missing voice pack")

    def phones(chunk):
        return subprocess.run(["/usr/bin/espeak-ng", "--path=/" + system_voice._ARCH,
                               "-q", "--ipa", "-v", "en-us", "--stdin"], input=chunk.encode(),
                              stdout=subprocess.PIPE, check=True, timeout=10).stdout.decode()
    sys.stdout.buffer.write(render(text, *load(), phones))


if __name__ == "__main__":
    main()
